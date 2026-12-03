"""Windows GSMTC (Global System Media Transport Controls) からのメディア情報取得。

- WinRT `Windows.Media.Control` を `winsdk` 経由で使用。
- **Windows 標準メディア プレーヤーを優先**（Win11 `Microsoft.ZuneMusic...Microsoft.ZuneMusic`、
  レガシー `Microsoft.WindowsMediaPlayer` 等）。
- すべての WinRT 呼び出しを例外安全に。情報欠損でも `MediaInfo` を返し、クラッシュしない。

実機 (Win11 + Media Player) で API 名・型・enum を確認済み:
  manager.request_async / get_sessions / get_current_session / source_app_user_model_id
  try_get_media_properties_async / get_playback_info / get_timeline_properties
  PlaybackStatus {CLOSED=0,OPENED=1,CHANGING=2,STOPPED=3,PLAYING=4,PAUSED=5}
  MediaPlaybackType {UNKNOWN=0,MUSIC=1,VIDEO=2,IMAGE=3}
  timeline.position(timedelta) / start_time / end_time / last_updated_time(aware UTC)
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any

from .artwork import ArtworkCache, extract_artwork
from .models import MediaInfo, PlaybackStatus, PlaybackType, is_music_playback

log = logging.getLogger(__name__)

# 優先するメディアプレーヤー（source_app_user_model_id の部分一致, 小文字）
DEFAULT_PREFERRED_PLAYER_SUBSTRINGS: tuple[str, ...] = (
    "zunemusic",                    # Win11 メディア プレーヤー (Microsoft.ZuneMusic...)
    "microsoft.zunemusic",
    "microsoft.windowsmediaplayer", # レガシー Windows Media Player
    "windowsmediaplayer",
    "windows.mediaplayer",
    "mediaplayer",
    "music.ui",
    "music",
)

_WINRT_IMPORT_ERROR = (
    "Windows Runtime (winsdk) が利用できません。Windows 11 上で "
    "`pip install winsdk` してください。"
)


def _timedelta_to_seconds(value: Any) -> float:
    if value is None:
        return 0.0
    try:
        # datetime.timedelta
        total = getattr(value, "total_seconds", None)
        if callable(total):
            return float(total())
        # WinRT TimeSpan は 100ns 単位の int の場合に備える
        return float(value) / 10_000_000.0
    except (TypeError, ValueError):
        return 0.0


def _datetime_to_epoch_seconds(value: Any) -> float:
    if value is None:
        return 0.0
    try:
        if isinstance(value, datetime):
            dt = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
            return dt.timestamp()
        # WinRT DateTime は 1601-01-01 UTC からの 100ns 単位の場合に備える
        ticks = float(value)
        if ticks <= 0:
            return 0.0
        EPOCH_1601 = 11644473600.0  # 1601→1970 の秒差
        return ticks / 10_000_000.0 - EPOCH_1601
    except (TypeError, ValueError):
        return 0.0


def _safe_text(value: Any) -> str:
    if value is None:
        return ""
    try:
        return str(value).strip()
    except Exception:  # noqa: BLE001
        return ""


def _safe_int(value: Any) -> int:
    try:
        n = int(value)
        return n if n >= 0 else 0
    except (TypeError, ValueError):
        return 0


class GsmtcMediaSource:
    """GSMTC セッションマネージャのラッパ。例外安全。"""

    def __init__(
        self,
        *,
        preferred_player_substrings: tuple[str, ...] = DEFAULT_PREFERRED_PLAYER_SUBSTRINGS,
        artwork_cache: ArtworkCache | None = None,
        artwork_enabled: bool = True,
        music_only: bool = True,
    ) -> None:
        self._preferred = tuple(s.lower() for s in preferred_player_substrings if s)
        self._manager: Any = None
        self._artwork_cache = artwork_cache
        self._artwork_enabled = artwork_enabled
        self._music_only = bool(music_only)

    @staticmethod
    def is_available() -> bool:
        try:
            import winsdk.windows.media.control  # noqa: F401
            return True
        except Exception:  # noqa: BLE001
            return False

    async def _ensure_manager(self) -> Any:
        if self._manager is not None:
            return self._manager
        try:
            from winsdk.windows.media.control import (
                GlobalSystemMediaTransportControlsSessionManager as SessionManager,
            )
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(_WINRT_IMPORT_ERROR) from exc
        self._manager = await SessionManager.request_async()
        return self._manager

    def reset_manager(self) -> None:
        self._manager = None

    # ---- セッション選択 ----
    def _preference_score(self, source_app: str) -> int:
        s = source_app.lower()
        score = 0
        for i, needle in enumerate(self._preferred):
            if needle and needle in s:
                # 先頭（より優先度高い）ほど大きく
                score = max(score, len(self._preferred) - i)
                break
        return score

    def _session_source(self, session: Any) -> str:
        try:
            return _safe_text(getattr(session, "source_app_user_model_id", ""))
        except Exception:  # noqa: BLE001
            return ""

    def _select_session(self, manager: Any, sessions: list[Any], current: Any) -> Any | None:
        if not sessions and current is None:
            return None

        def active_score(session: Any, source: str) -> int:
            sc = 0
            ptype = PlaybackType.UNKNOWN
            try:
                pi = session.get_playback_info()
                status = PlaybackStatus.from_winrt(getattr(pi, "playback_status", None))
                if status == PlaybackStatus.PLAYING:
                    sc += 4
                elif status == PlaybackStatus.PAUSED:
                    sc += 2
                elif status.is_active:
                    sc += 1
                ptype = PlaybackType.from_winrt(getattr(pi, "playback_type", None))
            except Exception:  # noqa: BLE001
                pass
            if ptype == PlaybackType.MUSIC:
                sc += 1
            # 音楽のみモードでは動画/ブラウザセッションを大きく減点。
            # 他に音楽セッションが無ければ従来どおり選択はされるが、
            # app 側の最終ゲートで共有は止まる（制御対象も音楽側に寄せる）。
            if not is_music_playback(ptype, source, music_only=self._music_only):
                sc -= 1000
            return sc

        scored: list[tuple[int, int, int, Any]] = []
        for idx, session in enumerate(sessions):
            source = self._session_source(session)
            pref = self._preference_score(source)
            act = active_score(session, source)
            # current session を軽く優遇
            is_current = 1 if (current is not None and session is current) else 0
            scored.append((pref, act + is_current, -idx, session))
        if current is not None and current not in sessions:
            source = self._session_source(current)
            scored.append((self._preference_score(source), active_score(current, source) + 1, 1, current))

        if not scored:
            return current
        scored.sort(key=lambda t: (t[0], t[1], t[2]), reverse=True)
        # 優先プレイヤーにマッチしない場合でも、現在/アクティブなものを返す
        return scored[0][3]

    # ---- 読み取り ----
    async def read_current(self) -> MediaInfo:
        """現在のメディア情報を1サンプル取得。決して例外を投げない。"""
        try:
            manager = await self._ensure_manager()
        except Exception as exc:  # noqa: BLE001
            log.warning("GSMTC manager unavailable: %s", exc)
            return MediaInfo(status=PlaybackStatus.CLOSED, has_media=False, captured_at=time.time())

        try:
            current = manager.get_current_session()
        except Exception as exc:  # noqa: BLE001
            log.debug("get_current_session failed: %s", exc)
            current = None
        try:
            sessions = list(manager.get_sessions())
        except Exception as exc:  # noqa: BLE001
            log.debug("get_sessions failed: %s", exc)
            sessions = []

        session = self._select_session(manager, sessions, current)
        if session is None:
            return MediaInfo(status=PlaybackStatus.CLOSED, has_media=False, captured_at=time.time())

        return await self._read_session(session)

    async def _read_session(self, session: Any) -> MediaInfo:
        source_app = self._session_source(session)
        info = MediaInfo(source_app=source_app, has_media=True, captured_at=time.time())

        # --- playback info ---
        try:
            pi = session.get_playback_info()
            info.status = PlaybackStatus.from_winrt(getattr(pi, "playback_status", None))
            info.playback_type = PlaybackType.from_winrt(getattr(pi, "playback_type", None))
            rate = getattr(pi, "playback_rate", None)
            if isinstance(rate, (int, float)) and rate > 0:
                info.playback_rate = float(rate)
            try:
                info.is_shuffle = bool(getattr(pi, "is_shuffle_active", False))
                arm = getattr(pi, "auto_repeat_mode", None)
                info.repeat_mode = (getattr(arm, "name", None) or str(arm or "none")).lower()
            except Exception:
                pass
        except Exception as exc:  # noqa: BLE001
            log.debug("get_playback_info failed: %s", exc)

        # --- timeline ---
        try:
            tl = session.get_timeline_properties()
            position = _timedelta_to_seconds(getattr(tl, "position", None))
            start = _timedelta_to_seconds(getattr(tl, "start_time", None))
            end = _timedelta_to_seconds(getattr(tl, "end_time", None))
            info.position_s = max(0.0, position - start)
            duration = end - start
            info.duration_s = duration if duration > 0 else 0.0
            info.position_updated_at = _datetime_to_epoch_seconds(getattr(tl, "last_updated_time", None))
            if info.duration_s > 0:
                info.position_s = min(info.position_s, info.duration_s)
        except Exception as exc:  # noqa: BLE001
            log.debug("get_timeline_properties failed: %s", exc)

        # --- media properties ---
        try:
            props = await session.try_get_media_properties_async()
        except Exception as exc:  # noqa: BLE001
            log.debug("try_get_media_properties_async failed: %s", exc)
            props = None
        if props is not None:
            info.title = _safe_text(getattr(props, "title", ""))
            info.artist = _safe_text(getattr(props, "artist", ""))
            info.album = _safe_text(getattr(props, "album_title", ""))
            info.album_artist = _safe_text(getattr(props, "album_artist", ""))
            info.track_number = _safe_int(getattr(props, "track_number", 0))
            try:
                info.genres = [str(g) for g in (getattr(props, "genres", None) or [])]
            except Exception:
                info.genres = []
            info.total_tracks = _safe_int(getattr(props, "album_track_count", 0))
            # メディア種別は props 優先
            try:
                ptype = PlaybackType.from_winrt(getattr(props, "playback_type", None))
                if ptype != PlaybackType.UNKNOWN:
                    info.playback_type = ptype
            except Exception:  # noqa: BLE001
                pass
            if self._artwork_enabled:
                try:
                    info.artwork = await extract_artwork(
                        getattr(props, "thumbnail", None),
                        cache=self._artwork_cache,
                    )
                except Exception as exc:  # noqa: BLE001
                    log.debug("artwork extraction failed: %s", exc)
                    info.artwork = None

        if not info.position_updated_at:
            info.position_updated_at = info.captured_at
        return info
