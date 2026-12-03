"""Discord RPC 連携処理の個別テスト。

- フレーム codec（encode/decode）
- **偽 Discord サーバ**を Windows 名前付きパイプに立てて handshake→READY→SET_ACTIVITY→nonce を検証
- Discord 未起動ケース
"""
import asyncio
import json
import sys
import threading

import pytest

from media_presence.discord.ipc import (
    DiscordIPC,
    DiscordIPCError,
    DiscordNotRunning,
    DiscordRPCError,
    Opcode,
    decode_frames,
    encode_frame,
)

# ---------- codec ----------
def test_encode_decode_roundtrip():
    payload = {"cmd": "SET_ACTIVITY", "args": {"こんにちは": "世界"}, "nonce": "n1"}
    data = encode_frame(int(Opcode.FRAME), payload)
    assert data[:4] == b"\x01\x00\x00\x00"  # opcode LE
    length = int.from_bytes(data[4:8], "little")
    assert length == len(data) - 8
    buf = bytearray(data)
    frames = decode_frames(buf)
    assert len(frames) == 1
    op, got = frames[0]
    assert op == int(Opcode.FRAME)
    assert got == payload
    assert len(buf) == 0


def test_decode_frames_partial_and_multiple():
    a = encode_frame(1, {"a": 1})
    b = encode_frame(1, {"b": 2})
    buf = bytearray(a[:5])  # 不完全
    assert decode_frames(buf) == []
    buf = bytearray(a + b)  # 2フレーム
    frames = decode_frames(buf)
    assert len(frames) == 2 and frames[0][1] == {"a": 1} and frames[1][1] == {"b": 2}
    assert len(buf) == 0


def test_decode_drops_malformed():
    body = b"{not json"
    raw = (1).to_bytes(4, "little") + len(body).to_bytes(4, "little") + body
    buf = bytearray(raw + encode_frame(1, {"ok": True}))
    frames = decode_frames(buf)
    assert len(frames) == 1 and frames[0][1] == {"ok": True}


# ---------- 偽 Discord サーバ (Windows named pipe) ----------
def _winpipe_server(pipe_name, ready_event, received, responses, stop_event):
    import win32file
    import win32pipe

    PIPE = r"\\.\pipe\%s" % pipe_name
    handle = win32pipe.CreateNamedPipe(
        PIPE,
        win32pipe.PIPE_ACCESS_DUPLEX,
        win32pipe.PIPE_TYPE_BYTE | win32pipe.PIPE_READMODE_BYTE | win32pipe.PIPE_WAIT,
        1, 65536, 65536, 0, None,
    )
    ready_event.set()
    try:
        win32pipe.ConnectNamedPipe(handle, None)
    except Exception:
        pass

    buf = bytearray()
    while not stop_event.is_set():
        try:
            hr, data = win32file.ReadFile(handle, 65536)
        except Exception:
            break
        if not data:
            break
        buf += data
        # 完全フレームを取り出す
        while True:
            if len(buf) < 8:
                break
            opcode = int.from_bytes(buf[:4], "little")
            length = int.from_bytes(buf[4:8], "little")
            if len(buf) < 8 + length:
                break
            body = bytes(buf[8:8 + length])
            del buf[:8 + length]
            try:
                payload = json.loads(body.decode("utf-8")) if body else {}
            except Exception:
                payload = {}
            received.append((opcode, payload))
            resp = responses(payload) if callable(responses) else responses
            if resp is not None:
                out = encode_frame(resp[0], resp[1])
                try:
                    win32file.WriteFile(handle, out)
                except Exception:
                    break
    try:
        win32file.CloseHandle(handle)
    except Exception:
        pass


@pytest.mark.skipif(sys.platform != "win32", reason="Windows named pipe test")
async def test_fake_discord_handshake_ready_setactivity():
    ready = threading.Event()
    received = []
    stop = threading.Event()

    def responder(payload):
        # handshake(opcode0) → READY
        if "client_id" in payload and payload.get("v") == 1 and not payload.get("cmd"):
            return (int(Opcode.FRAME), {"cmd": "DISPATCH", "evt": "READY", "data": {"v": 1, "user": {}}})
        # コマンド → nonce echo
        if payload.get("nonce"):
            return (int(Opcode.FRAME), {"cmd": payload.get("cmd"), "nonce": payload["nonce"], "data": None})
        return None

    pipe_name = "mediapresence-test-pipe"
    t = threading.Thread(target=_winpipe_server, args=(pipe_name, ready, received, responder, stop), daemon=True)
    t.start()
    assert ready.wait(2.0)

    ipc = DiscordIPC("123456789012345678", pipe_addresses=[r"\\.\pipe\mediapresence-test-pipe"])
    try:
        ok = await asyncio.wait_for(ipc.connect(), 5.0)
        assert ok and ipc.connected
        # handshake 受信確認
        assert any(op == 0 and p.get("client_id") == "123456789012345678" for op, p in received)

        activity = {"name": "MediaPresence", "type": 2, "details": "曲"}
        await asyncio.wait_for(ipc.send_command("SET_ACTIVITY", {"pid": 1, "activity": activity}), 5.0)
        # SET_ACTIVITY 受信確認
        seen = [p for op, p in received if p.get("cmd") == "SET_ACTIVITY"]
        assert seen and seen[0]["args"]["activity"]["details"] == "曲"
    finally:
        await ipc.close(silent=True)
        stop.set()
        t.join(timeout=2.0)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows named pipe test")
async def test_discord_error_event_raises():
    ready = threading.Event(); received = []; stop = threading.Event()

    def responder(payload):
        if "client_id" in payload and not payload.get("cmd"):
            return (int(Opcode.FRAME), {"cmd": "DISPATCH", "evt": "READY", "data": {}})
        if payload.get("nonce"):
            return (int(Opcode.FRAME), {"cmd": payload.get("cmd"), "nonce": payload["nonce"],
                                        "evt": "ERROR", "data": {"code": 4006, "message": "nope"}})
        return None

    t = threading.Thread(target=_winpipe_server, args=("mediapresence-test-pipe", ready, received, responder, stop), daemon=True)
    t.start(); assert ready.wait(2.0)
    ipc = DiscordIPC("1", pipe_addresses=[r"\\.\pipe\mediapresence-test-pipe"])
    try:
        await asyncio.wait_for(ipc.connect(), 5.0)
        with pytest.raises(DiscordRPCError):
            await asyncio.wait_for(ipc.send_command("SET_ACTIVITY", {}), 5.0)
    finally:
        await ipc.close(silent=True); stop.set(); t.join(timeout=2.0)


async def test_discord_not_running():
    # どのパイプにもサーバが無い前提（テスト環境で Discord 非起動）。ただし実Discordが動いていたら skip。
    ipc = DiscordIPC("123")
    try:
        await asyncio.wait_for(ipc.connect(), 3.0)
        pytest.skip("Discord appears to be running; skipping not-running test")
    except (DiscordNotRunning, DiscordIPCError, asyncio.TimeoutError, OSError):
        pass  # 期待: 例外で、クラッシュしない
    finally:
        await ipc.close(silent=True)


async def test_not_configured():
    ipc = DiscordIPC("")
    with pytest.raises(DiscordIPCError):
        await ipc.connect()

