r"""Discord RPC over IPC (named pipe) — 自前の軽量 asyncio クライアント。

公式仕様 (docs.discord.com/developers/topics/rpc):
- Windows パイプ `\\.\pipe\discord-ipc-{n}` (n=0..9)。`\\?\pipe\` も許容。
- フレーム `<uint32_le opcode><uint32_le length><json utf-8>`。
- opcode: 0 HANDSHAKE, 1 FRAME, 2 CLOSE, 3 PING, 4 PONG。
- handshake `{"v":1,"client_id":"..."}` → `READY` dispatch。
- コマンド `{"cmd","args","nonce"}` → nonce 一致応答。evt=ERROR → `DiscordRPCError`。
- **client_id のみ。OAuth トークン/シークレットは不要・保存しない。**
- Discord 未起動/切断は例外 → 呼び出し側がバックオフ再接続。アプリは落とさない。
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import struct
import sys
import uuid
from enum import IntEnum
from typing import Any, Callable

log = logging.getLogger(__name__)

PIPE_PREFIXES_WINDOWS = (r"\\.\pipe\discord-ipc-", r"\\?\pipe\discord-ipc-")
PIPE_COUNT = 10
RPC_VERSION = 1

HEADER = struct.Struct("<II")


class Opcode(IntEnum):
    HANDSHAKE = 0
    FRAME = 1
    CLOSE = 2
    PING = 3
    PONG = 4


class DiscordIPCError(Exception):
    """IPC 層の汎用エラー。"""


class DiscordNotRunning(DiscordIPCError):
    """Discord のパイプが見つからない。"""


class DiscordRPCError(DiscordIPCError):
    """Discord が evt=ERROR を返した。"""

    def __init__(self, code: int | None, message: str, data: Any = None):
        super().__init__(f"Discord RPC error {code}: {message}")
        self.code = code
        self.message = message
        self.data = data


def encode_frame(opcode: int, payload: dict[str, Any] | None) -> bytes:
    body = json.dumps(payload or {}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return HEADER.pack(int(opcode), len(body)) + body


def decode_frames(buffer: bytearray) -> list[tuple[int, dict[str, Any]]]:
    """バッファから完全なフレームを取り出す（in-place で消費）。"""
    frames: list[tuple[int, dict[str, Any]]] = []
    while True:
        if len(buffer) < HEADER.size:
            break
        opcode, length = HEADER.unpack(bytes(buffer[:HEADER.size]))
        if length < 0 or length > 64 * 1024 * 1024:  # 不正長は捨てる
            raise DiscordIPCError(f"invalid frame length: {length}")
        if len(buffer) < HEADER.size + length:
            break
        body = bytes(buffer[HEADER.size:HEADER.size + length])
        del buffer[:HEADER.size + length]
        try:
            payload = json.loads(body.decode("utf-8")) if body else {}
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            log.debug("dropping malformed frame: %s", exc)
            continue
        if not isinstance(payload, dict):
            payload = {"data": payload}
        frames.append((opcode, payload))
    return frames


class _PipeProtocol(asyncio.Protocol):
    def __init__(self) -> None:
        self.transport: asyncio.BaseTransport | None = None
        self.buffer = bytearray()
        self.frames: asyncio.Queue[tuple[int, dict[str, Any]]] = asyncio.Queue()
        self.closed = asyncio.Event()
        self.connected = asyncio.Event()

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport
        self.connected.set()

    def data_received(self, data: bytes) -> None:
        self.buffer += data
        try:
            for opcode, payload in decode_frames(self.buffer):
                self.frames.put_nowait((opcode, payload))
        except DiscordIPCError as exc:
            log.debug("frame decode error: %s", exc)

    def connection_lost(self, exc: Exception | None) -> None:
        self.closed.set()
        self.frames.put_nowait((int(Opcode.CLOSE), {"_evt": "LOST", "message": str(exc) if exc else ""}))

    def write(self, data: bytes) -> None:
        if self.transport is not None and not self.transport.is_closing():
            self.transport.write(data)


class DiscordIPC:
    """1 つの Discord IPC 接続。"""

    def __init__(self, client_id: str, *, timeout: float = 10.0, pipe_addresses: list[str] | None = None) -> None:
        self.client_id = (client_id or "").strip()
        self.timeout = timeout
        self._pipe_addresses = pipe_addresses
        self._proto: _PipeProtocol | None = None
        self._transport: asyncio.BaseTransport | None = None
        self._pending: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._reader_task: asyncio.Task[None] | None = None
        self._connected = False
        self.ready_data: dict[str, Any] = {}
        self.on_disconnect: Callable[[], None] | None = None

    # ---- 状態 ----
    @property
    def connected(self) -> bool:
        return self._connected and self._proto is not None and not self._proto.closed.is_set()

    @property
    def configured(self) -> bool:
        return bool(self.client_id)

    # ---- 接続 ----
    async def connect(self) -> bool:
        """パイプを見つけて handshake→READY。失敗時は例外。"""
        if not self.configured:
            raise DiscordIPCError("client_id is not configured")
        await self.close(silent=True)

        loop = asyncio.get_running_loop()
        proto = _PipeProtocol()
        transport: asyncio.BaseTransport | None = None
        last_err: Exception | None = None

        for address in (self._pipe_addresses or _candidate_pipe_addresses()):
            try:
                transport, _ = await loop.create_pipe_connection(lambda: proto, address)
                break
            except (FileNotFoundError, OSError, ConnectionError, NotImplementedError) as exc:
                last_err = exc
                continue
        if transport is None:
            raise DiscordNotRunning(f"no discord-ipc pipe found: {last_err}")

        self._proto = proto
        self._transport = transport
        try:
            await asyncio.wait_for(proto.connected.wait(), self.timeout)
        except asyncio.TimeoutError as exc:
            await self.close(silent=True)
            raise DiscordIPCError("pipe connect timeout") from exc

        # handshake
        self._send(Opcode.HANDSHAKE, {"v": RPC_VERSION, "client_id": self.client_id})
        try:
            ready = await self._wait_for_ready(self.timeout)
        except Exception:
            await self.close(silent=True)
            raise
        # READY 確認後に読み取りタスクを開始（READY の取り合いを避ける）
        self.ready_data = ready
        self._connected = True
        self._reader_task = asyncio.ensure_future(self._read_loop())
        return True

    async def _wait_for_ready(self, timeout: float) -> dict[str, Any]:
        assert self._proto is not None
        while True:
            opcode, payload = await asyncio.wait_for(self._proto.frames.get(), timeout)
            if opcode == int(Opcode.PING):
                self._send(Opcode.PONG, payload)
                continue
            if opcode == int(Opcode.CLOSE):
                raise DiscordIPCError("connection closed during handshake")
            if payload.get("evt") == "READY":
                return payload.get("data", {}) or {}
            if payload.get("evt") == "ERROR":
                d = payload.get("data", {}) or {}
                raise DiscordRPCError(d.get("code"), d.get("message", "handshake error"), d)

    async def _read_loop(self) -> None:
        assert self._proto is not None
        try:
            while True:
                opcode, payload = await self._proto.frames.get()
                await self._dispatch(opcode, payload)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.debug("read loop ended: %s", exc)
        finally:
            self._fail_pending()
            self._connected = False
            cb = self.on_disconnect
            if cb is not None:
                try:
                    cb()
                except Exception:  # noqa: BLE001
                    pass

    async def _dispatch(self, opcode: int, payload: dict[str, Any]) -> None:
        if opcode == int(Opcode.PING):
            self._send(Opcode.PONG, payload)
            return
        if opcode == int(Opcode.PONG):
            return
        if opcode == int(Opcode.CLOSE):
            raise DiscordIPCError("received CLOSE")
        if opcode != int(Opcode.FRAME):
            return
        nonce = payload.get("nonce")
        if nonce and nonce in self._pending:
            fut = self._pending.pop(nonce)
            if not fut.done():
                if payload.get("evt") == "ERROR":
                    d = payload.get("data", {}) or {}
                    fut.set_exception(DiscordRPCError(d.get("code"), d.get("message", "error"), d))
                else:
                    fut.set_result(payload)

    def _fail_pending(self) -> None:
        for fut in self._pending.values():
            if not fut.done():
                fut.set_exception(DiscordIPCError("connection closed"))
        self._pending.clear()

    # ---- 送信 ----
    def _send(self, opcode: Opcode, payload: dict[str, Any] | None) -> None:
        if self._proto is not None:
            self._proto.write(encode_frame(int(opcode), payload))

    async def send_command(
        self,
        cmd: str,
        args: dict[str, Any] | None = None,
        *,
        evt: str | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        if not self.connected:
            raise DiscordIPCError("not connected")
        nonce = uuid.uuid4().hex
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._pending[nonce] = fut
        payload: dict[str, Any] = {"cmd": cmd, "args": args or {}, "nonce": nonce}
        if evt is not None:
            payload["evt"] = evt
        try:
            self._send(Opcode.FRAME, payload)
            return await asyncio.wait_for(fut, timeout or self.timeout)
        except asyncio.TimeoutError as exc:
            self._pending.pop(nonce, None)
            raise DiscordIPCError(f"command {cmd} timed out") from exc
        except Exception:
            self._pending.pop(nonce, None)
            raise

    async def ping(self) -> None:
        self._send(Opcode.PING, {})

    async def close(self, *, silent: bool = False) -> None:
        try:
            if self._connected:
                try:
                    self._send(Opcode.CLOSE, {})
                except Exception:  # noqa: BLE001
                    pass
        finally:
            self._connected = False
            if self._reader_task is not None:
                self._reader_task.cancel()
                try:
                    await self._reader_task
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass
                self._reader_task = None
            if self._transport is not None:
                try:
                    self._transport.close()
                except Exception:  # noqa: BLE001
                    pass
                self._transport = None
            self._fail_pending()
            if not silent and self.on_disconnect is not None:
                try:
                    self.on_disconnect()
                except Exception:  # noqa: BLE001
                    pass


def _candidate_pipe_addresses() -> list[str]:
    if sys.platform == "win32":
        addrs: list[str] = []
        for n in range(PIPE_COUNT):
            addrs.append(PIPE_PREFIXES_WINDOWS[0] + str(n))
        for n in range(PIPE_COUNT):
            addrs.append(PIPE_PREFIXES_WINDOWS[1] + str(n))
        return addrs
    # 非Windows フォールバック（本アプリは Win11 ターゲットだがテスト等のため）
    bases = [
        os.environ.get("XDG_RUNTIME_DIR", ""),
        os.environ.get("TMPDIR", ""),
        os.environ.get("TMP", ""),
        os.environ.get("TEMP", ""),
        "/tmp",
    ]
    addrs = []
    for base in bases:
        if not base:
            continue
        for n in range(PIPE_COUNT):
            addrs.append(os.path.join(base, f"discord-ipc-{n}"))
    return addrs
