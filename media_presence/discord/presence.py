"""PresenceController: Discord 接続 + 変更検知 + 再送 + クリア + バックオフ再接続。"""
from __future__ import annotations

import asyncio
import enum
import logging
import os
from typing import Any, Callable

from ..media.models import MediaInfo, PlaybackStatus
from .activity import build_activity
from .ipc import DiscordIPC, DiscordIPCError

log = logging.getLogger(__name__)

ENV_CLIENT_ID = "MEDIAPRESENCE_DISCORD_CLIENT_ID"


class DiscordStatus(str, enum.Enum):
    NOT_CONFIGURED = "not_configured"
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    ERROR = "error"

    @property
    def label_key(self) -> str:
        return f"discord.status.{self.value}"


def resolve_client_id(config_value: str = "") -> str:
    """config 値 + env override。開発者の内蔵IDは使用しない。"""
    try:
        from ..config import DEVELOPER_DISCORD_APPLICATION_ID
    except Exception:  # noqa: BLE001
        DEVELOPER_DISCORD_APPLICATION_ID = "1576895177153449995"
    env = os.environ.get(ENV_CLIENT_ID, "").strip()
    chosen = (env or config_value or "").strip()
    if chosen == DEVELOPER_DISCORD_APPLICATION_ID:
        return ""
    return chosen


class PresenceController:
    """Discord への presence 同期。アプリの asyncio スレッド上で動く。"""

    def __init__(
        self,
        *,
        client_id: str = "",
        app_name: str = "MediaPresence",
        artwork_asset_key: str = "",
        artwork_enabled: bool = True,
        presence_when_stopped: bool = False,
        min_position_delta_ms: int = 1500,
        reconnect_initial_delay: float = 2.0,
        reconnect_max_delay: float = 30.0,
        pid: int | None = None,
        # 追加表示オプション
        show_artist: bool = True,
        show_album: bool = True,
        show_track_number: bool = False,
        buttons: list[dict] | None = None,
        small_image_key: str = "",
        small_text: str = "",
        status_display_type: int | None = None,
        party_id: str = "",
        details_url: str = "",
        state_url: str = "",
        large_url: str = "",
        small_url: str = "",
        details_template: str = "",
        state_template: str = "",
        # 拡張
        large_text_template: str = "",
        small_text_template: str = "",
        show_end_timestamp: bool = True,
        timestamp_offset_s: int = 0,
        activity_type: int = 2,
        button_templates_enabled: bool = False,
        music_only: bool = True,
    ) -> None:
        self._client_id = resolve_client_id(client_id)
        self.app_name = app_name
        self.artwork_asset_key = artwork_asset_key
        self.artwork_enabled = artwork_enabled
        self.presence_when_stopped = presence_when_stopped
        self.min_position_delta_ms = min_position_delta_ms
        self.show_artist = show_artist
        self.show_album = show_album
        self.show_track_number = show_track_number
        self.buttons = buttons or []
        self.small_image_key = small_image_key
        self.small_text = small_text
        self.status_display_type = status_display_type
        self.party_id = party_id
        self.details_url = details_url
        self.state_url = state_url
        self.large_url = large_url
        self.small_url = small_url
        self.details_template = details_template
        self.state_template = state_template
        self.large_text_template = large_text_template
        self.small_text_template = small_text_template
        self.show_end_timestamp = show_end_timestamp
        self.timestamp_offset_s = timestamp_offset_s
        self.activity_type = activity_type
        self.button_templates_enabled = button_templates_enabled
        self.music_only = bool(music_only)
        self.stats = {"updates_sent": 0, "clears": 0, "errors": 0, "reconnects": 0, "last_update_at": 0.0}
        self.reconnect_initial_delay = reconnect_initial_delay
        self.reconnect_max_delay = reconnect_max_delay
        self.pid = pid if pid is not None else os.getpid()

        self._ipc = DiscordIPC(self._client_id)
        self._ipc.on_disconnect = self._on_disconnect
        self.status = DiscordStatus.NOT_CONFIGURED if not self._client_id else DiscordStatus.DISCONNECTED
        self.on_status_change: Callable[[DiscordStatus], None] | None = None

        self._last_activity_sent: dict[str, Any] | None = None
        self._last_core: tuple | None = None
        self._last_start_ms: int | None = None
        self._last_end_ms: int | None = None
        self._cleared = True
        self._last_media: MediaInfo | None = None
        self._reconnect_task: asyncio.Task[None] | None = None
        self._running = False

    # ---- ライフサイクル ----
    async def start(self) -> None:
        self._running = True
        if not self._client_id:
            self._set_status(DiscordStatus.NOT_CONFIGURED)
            return
        self._schedule_reconnect(0.0)

    async def stop(self) -> None:
        self._running = False
        if self._reconnect_task is not None:
            self._reconnect_task.cancel()
            self._reconnect_task = None
        # 終了前に presence をクリア
        try:
            if self._ipc.connected:
                await self.clear()
        except Exception:  # noqa: BLE001
            pass
        await self._ipc.close()
        self._set_status(DiscordStatus.DISCONNECTED if self._client_id else DiscordStatus.NOT_CONFIGURED)

    def set_client_id(self, client_id: str) -> None:
        client_id = resolve_client_id(client_id)
        if client_id == self._client_id:
            return
        self._client_id = client_id
        # 再接続
        asyncio.ensure_future(self._reconnect_now())

    async def _reconnect_now(self) -> None:
        await self._ipc.close(silent=True)
        self._last_core = None
        if not self._client_id:
            self._set_status(DiscordStatus.NOT_CONFIGURED)
            return
        if self._running:
            self._schedule_reconnect(0.0)

    # ---- 接続ループ ----
    def _schedule_reconnect(self, delay: float) -> None:
        if self._reconnect_task is not None and not self._reconnect_task.done():
            return
        self._reconnect_task = asyncio.ensure_future(self._connect_loop(delay))

    async def _connect_loop(self, initial_delay: float) -> None:
        delay = initial_delay
        while self._running:
            if not self._client_id:
                self._set_status(DiscordStatus.NOT_CONFIGURED)
                return
            if self._ipc.connected:
                return
            self._set_status(DiscordStatus.CONNECTING)
            try:
                self._ipc.client_id = self._client_id
                await self._ipc.connect()
                self.stats["reconnects"] += 1
                self._set_status(DiscordStatus.CONNECTED)
                await self._resend_last()
                return
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                log.debug("discord connect failed: %s", exc)
                self._set_status(DiscordStatus.DISCONNECTED)
                await asyncio.sleep(delay)
                delay = min(self.reconnect_max_delay, max(self.reconnect_initial_delay, delay * 2))
        return

    def _on_disconnect(self) -> None:
        self._connected_cleanup()
        if self._running and self._client_id:
            self._set_status(DiscordStatus.DISCONNECTED)
            try:
                self._schedule_reconnect(self.reconnect_initial_delay)
            except RuntimeError:
                pass

    def _connected_cleanup(self) -> None:
        self._last_core = None
        self._cleared = True

    # ---- presence ----
    async def update(self, info: MediaInfo, *, paused_label: str = "一時停止", stopped_label: str = "停止") -> None:
        """メディア更新を反映。変化が無ければ送信しない。CHANGING は無視。"""
        self._last_media = info
        if info.status == PlaybackStatus.CHANGING:
            return
        if not self._ipc.connected:
            return  # 再接続後 _resend_last で送る

        activity = build_activity(
            info,
            app_name=self.app_name,
            artwork_asset_key=self.artwork_asset_key,
            artwork_enabled=self.artwork_enabled,
            paused_label=paused_label,
            stopped_label=stopped_label,
            presence_when_stopped=self.presence_when_stopped,
            show_artist=self.show_artist,
            show_album=self.show_album,
            show_track_number=self.show_track_number,
            buttons=self.buttons,
            small_image_key=self.small_image_key,
            small_text=self.small_text,
            paused_small_text=paused_label,
            status_display_type=self.status_display_type,
            party_id=self.party_id,
            details_url=self.details_url,
            state_url=self.state_url,
            large_url=self.large_url,
            small_url=self.small_url,
            details_template=self.details_template,
            state_template=self.state_template,
            large_text_template=self.large_text_template,
            small_text_template=self.small_text_template,
            show_end_timestamp=self.show_end_timestamp,
            timestamp_offset_s=self.timestamp_offset_s,
            activity_type=self.activity_type,
            button_templates_enabled=self.button_templates_enabled,
            music_only=self.music_only,
        )
        await self._apply_activity(activity)

    async def clear(self) -> None:
        await self._apply_activity(None)

    async def _apply_activity(self, activity: dict[str, Any] | None) -> None:
        if not self._ipc.connected:
            return
        if not self._should_send(activity):
            return
        try:
            await self._ipc.send_command("SET_ACTIVITY", {"pid": self.pid, "activity": activity})
            self.stats["updates_sent"] += 1
            import time
            self.stats["last_update_at"] = time.time()
            if activity is None:
                self.stats["clears"] += 1
            self._last_activity_sent = activity
            self._record_sent(activity)
        except DiscordIPCError as exc:
            # RPC エラー(例: 4006/4000)はクラッシュさせない。接続は維持し状態だけ示す。
            log.debug("SET_ACTIVITY failed: %s", exc)
            self.stats["errors"] += 1
            self._set_status(DiscordStatus.ERROR)
        except Exception as exc:  # noqa: BLE001
            log.debug("SET_ACTIVITY error: %s", exc)

    def _should_send(self, activity: dict[str, Any] | None) -> bool:
        if activity is None:
            return not self._cleared
        core = _core_of(activity)
        start = (activity.get("timestamps") or {}).get("start")
        end = (activity.get("timestamps") or {}).get("end")
        if self._last_core is None:
            return True
        if core != self._last_core:
            return True
        # シーク/ドリフト検知（再生中の start のズレ）
        if start is not None and self._last_start_ms is not None:
            if abs(int(start) - int(self._last_start_ms)) >= self.min_position_delta_ms:
                return True
        elif (start is None) != (self._last_start_ms is None):
            return True
        if end != self._last_end_ms:
            return True
        return False

    def _record_sent(self, activity: dict[str, Any] | None) -> None:
        if activity is None:
            self._last_core = None
            self._last_start_ms = None
            self._last_end_ms = None
            self._cleared = True
        else:
            self._last_core = _core_of(activity)
            ts = activity.get("timestamps") or {}
            self._last_start_ms = ts.get("start")
            self._last_end_ms = ts.get("end")
            self._cleared = False

    async def _resend_last(self) -> None:
        self._last_core = None
        if self._last_media is not None:
            await self.update(self._last_media)
        elif not self._cleared:
            await self.clear()

    # ---- 状態 ----
    def _set_status(self, status: DiscordStatus) -> None:
        if status != self.status:
            self.status = status
            cb = self.on_status_change
            if cb is not None:
                try:
                    cb(status)
                except Exception:  # noqa: BLE001
                    pass


def _core_of(activity: dict[str, Any] | None) -> tuple:
    if activity is None:
        return (None,)
    assets = activity.get("assets") or {}
    return (
        activity.get("name"),
        activity.get("type"),
        activity.get("details"),
        activity.get("state"),
        assets.get("large_image"),
        assets.get("large_text"),
        assets.get("small_image"),
        assets.get("small_text"),
        assets.get("large_url"),
        assets.get("small_url"),
        json_freeze(activity.get("buttons")),
        activity.get("status_display_type"),
        json_freeze(activity.get("party")),
        activity.get("details_url"),
        activity.get("state_url"),
    )


def json_freeze(obj: Any) -> Any:
    if isinstance(obj, list):
        return tuple(json_freeze(x) for x in obj)
    if isinstance(obj, dict):
        return tuple(sorted((k, json_freeze(v)) for k, v in obj.items()))
    return obj
