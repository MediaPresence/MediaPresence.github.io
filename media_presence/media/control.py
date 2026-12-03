"""GSMTC 再生制御（読み取りだけでなく操作も）。

公式 `GlobalSystemMediaTransportControlsSession.try_*_async` を使用。
- `controls.is_*` を確認し、未対応は安全に no-op（False）。
- すべて例外安全。アプリは落とさない。
"""
from __future__ import annotations

import logging
from datetime import timedelta
from enum import Enum
from typing import Any

log = logging.getLogger(__name__)


class RepeatMode(str, Enum):
    NONE = "none"
    TRACK = "track"
    LIST = "list"


class PlaybackControl:
    """現在セッションに対する操作。"""

    def __init__(self, source: Any) -> None:
        # source: GsmtcMediaSource
        self._source = source

    async def _session(self) -> Any | None:
        try:
            manager = await self._source._ensure_manager()  # noqa: SLF001
        except Exception as exc:  # noqa: BLE001
            log.debug("control: manager unavailable: %s", exc)
            return None
        try:
            current = manager.get_current_session()
        except Exception:  # noqa: BLE001
            current = None
        try:
            sessions = list(manager.get_sessions())
        except Exception:  # noqa: BLE001
            sessions = []
        return self._source._select_session(manager, sessions, current)  # noqa: SLF001

    @staticmethod
    def _enabled(session: Any, flag: str) -> bool:
        try:
            c = session.get_playback_info().controls
            return bool(getattr(c, flag, False))
        except Exception:  # noqa: BLE001
            return True  # 不明なら試みる

    async def _invoke(self, method_name: str, *args: Any, control_flag: str | None = None) -> bool:
        session = await self._session()
        if session is None:
            return False
        if control_flag is not None and not self._enabled(session, control_flag):
            return False
        method = getattr(session, method_name, None)
        if method is None:
            return False
        try:
            result = method(*args)
            if hasattr(result, "__await__") or asyncio_is_awaitable(result):
                result = await result
            return bool(result) if result is not None else True
        except Exception as exc:  # noqa: BLE001
            log.debug("control %s failed: %s", method_name, exc)
            return False

    # ---- 操作 ----
    async def play(self) -> bool:
        return await self._invoke("try_play_async", control_flag="is_play_enabled")

    async def pause(self) -> bool:
        return await self._invoke("try_pause_async", control_flag="is_pause_enabled")

    async def toggle_play_pause(self) -> bool:
        return await self._invoke("try_toggle_play_pause_async", control_flag="is_play_pause_toggle_enabled")

    async def stop(self) -> bool:
        return await self._invoke("try_stop_async", control_flag="is_stop_enabled")

    async def next(self) -> bool:
        return await self._invoke("try_skip_next_async", control_flag="is_next_enabled")

    async def previous(self) -> bool:
        return await self._invoke("try_skip_previous_async", control_flag="is_previous_enabled")

    async def seek_to_seconds(self, seconds: float) -> bool:
        secs = max(0.0, float(seconds))
        return await self._invoke("try_change_playback_position_async", timedelta(seconds=secs),
                                  control_flag="is_playback_position_enabled")

    async def set_shuffle(self, active: bool) -> bool:
        return await self._invoke("try_change_shuffle_active_async", bool(active), control_flag="is_shuffle_enabled")

    async def set_repeat_mode(self, mode: RepeatMode) -> bool:
        from winsdk.windows.media import MediaPlaybackAutoRepeatMode
        mapping = {
            RepeatMode.NONE: MediaPlaybackAutoRepeatMode.NONE,
            RepeatMode.TRACK: MediaPlaybackAutoRepeatMode.TRACK,
            RepeatMode.LIST: MediaPlaybackAutoRepeatMode.LIST,
        }
        return await self._invoke("try_change_auto_repeat_mode_async", mapping[mode], control_flag="is_repeat_enabled")

    async def set_playback_rate(self, rate: float) -> bool:
        r = float(rate)
        if r <= 0:
            return False
        return await self._invoke("try_change_playback_rate_async", r, control_flag="is_playback_rate_enabled")


def asyncio_is_awaitable(obj: Any) -> bool:
    import inspect
    return inspect.isawaitable(obj)
