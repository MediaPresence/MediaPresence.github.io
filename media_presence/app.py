"""MediaPresence オーケストレータ。

- GUI スレッド ↔ asyncio スレッドの橋渡し。
- `AsyncRuntime`: Windows Proactor ループを専用スレッドで常駐。
- `MediaWatcher`: GSMTC ポーリング + 変化検知 + auto_update。
- `PresenceController`: Discord 同期。
- 状態を listeners に通知（GUI/トレイが GUI スレッドへマーシャリング）。
"""
from __future__ import annotations

from pathlib import Path

import asyncio
import os
import logging
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from . import __version__
from .config import AppConfig, app_data_dir
from .discord.presence import DiscordStatus, PresenceController
from .history import HistoryStore, PlayRecord, is_listen_worthy
from .hotkeys import HotkeyManager
from .i18n import t
from .integrations import IntegrationConfig, IntegrationDispatcher
from .logging_setup import setup_logging
from .lyrics import LyricsStore
from .media.artwork import ArtworkCache
from .media.gsmtc import DEFAULT_PREFERRED_PLAYER_SUBSTRINGS, GsmtcMediaSource
from .media.models import MediaInfo, PlaybackStatus
from .media.resume import track_key

log = logging.getLogger(__name__)


# ---------------- AsyncRuntime ----------------
class AsyncRuntime:
    """専用スレッドで asyncio ループを常駐させる。"""

    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()

    @property
    def loop(self) -> asyncio.AbstractEventLoop:
        if self._loop is None:
            raise RuntimeError("asyncio runtime not started")
        return self._loop

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="MediaPresenceAsyncio", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=10.0)

    def _run(self) -> None:
        if sys.platform == "win32":
            try:
                asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())  # type: ignore[attr-defined]
            except Exception:  # noqa: BLE001
                pass
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        self._ready.set()
        try:
            loop.run_forever()
        finally:
            try:
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:  # noqa: BLE001
                pass
            loop.close()

    def submit(self, coro: Any) -> "asyncio.Future[Any]":
        """別スレッドから coroutine を投入。"""
        return asyncio.run_coroutine_threadsafe(coro, self.loop)

    def call_soon_threadsafe(self, fn: Callable[..., None], *args: Any) -> None:
        self.loop.call_soon_threadsafe(fn, *args)

    def stop(self) -> None:
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None
        self._loop = None


# ---------------- 状態 ----------------
@dataclass
class AppState:
    media: MediaInfo = field(default_factory=MediaInfo)
    discord_status: DiscordStatus = DiscordStatus.DISCONNECTED
    player_detected: bool = False
    player_source: str = ""
    auto_update: bool = True
    music_only: bool = True
    autostart: bool = False
    app_update_enabled: bool = False
    update_available: str = ""
    update_status: str = ""


# ---------------- App ----------------
class MediaPresenceApp:
    def __init__(self, config: AppConfig | None = None) -> None:
        self.config = config or AppConfig.load()
        self.runtime = AsyncRuntime()
        self.state = AppState(
            auto_update=self.config.auto_update,
            music_only=self.config.music_only,
            autostart=self.config.autostart,
            app_update_enabled=self.config.app_update_enabled,
        )
        self._listeners: list[Callable[[AppState], None]] = []
        self.on_track_change: Callable[[MediaInfo], None] | None = None
        self._last_track_key: str = ""
        self._watcher_task: asyncio.Task[None] | None = None
        self._wake = None  # asyncio.Event in loop
        self._source: GsmtcMediaSource | None = None
        self.control = None
        from .media.builtin_player import BuiltinPlayer
        self.builtin_player = BuiltinPlayer()
        from .media.resume import ResumeStore
        self.resume = ResumeStore(os_path_join(app_data_dir(), "resume.json"))
        self._builtin_uri = None
        self.presence: PresenceController | None = None
        self._lang = self.config.language or "ja"
        self._lock = threading.Lock()
        self._running = False
        self.on_quit_request: Callable[[], None] | None = None
        self.on_update_available: Callable[[str], None] | None = None
        self._update_task: asyncio.Task[None] | None = None
        self._update_wake = None  # asyncio.Event in loop
        self._update_info: Any = None
        self._update_applying = False

        # 再生履歴 / 外部連携 / 歌詞 / ホットキー
        self.history = HistoryStore(
            os_path_join(app_data_dir(), "history.json"),
            max_records=self.config.history_max_records,
        )
        self.integrations = IntegrationDispatcher(IntegrationConfig.from_app_config(self.config))
        self.lyrics = LyricsStore(
            directory=self.config.lyrics_dir or os_path_join(app_data_dir(), "lyrics"),
            explicit_file=self.config.lyrics_file,
        )
        self.hotkeys = HotkeyManager(self._on_hotkey)
        self.on_mini_player_toggle: Callable[[], None] | None = None
        # 現在再生中のセッション（履歴/スクロブル用）
        self._active_key: str = ""
        self._active_info: MediaInfo | None = None
        self._active_started_at: float = 0.0
        self._active_listened: float = 0.0
        self._active_last_poll: float = 0.0
        self._active_completed: bool = False

    # ---- listeners ----
    def add_listener(self, cb: Callable[[AppState], None]) -> None:
        self._listeners.append(cb)

    def _notify(self) -> None:
        snapshot = self.state
        for cb in list(self._listeners):
            try:
                cb(snapshot)
            except Exception as exc:  # noqa: BLE001
                log.debug("listener error: %s", exc)

    # ---- i18n ----
    def tr(self, key: str, **fmt: object) -> str:
        return t(key, self._lang, **fmt)

    # ---- lifecycle ----
    def start(self) -> None:
        setup_logging(self.config.log_level)
        log.info("MediaPresence %s starting", __version__)
        self.runtime.start()
        self._running = True
        self.apply_hotkeys()
        self.runtime.submit(self._async_start())

    async def _async_start(self) -> None:
        self._wake = asyncio.Event()
        artwork_cache = ArtworkCache(directory=os_path_join(app_data_dir(), "cache", "artwork"))
        preferred = tuple(self.config.preferred_player_substrings) or DEFAULT_PREFERRED_PLAYER_SUBSTRINGS
        self._source = GsmtcMediaSource(
            preferred_player_substrings=preferred,
            artwork_cache=artwork_cache,
            artwork_enabled=self.config.artwork_enabled,
            music_only=self.config.music_only,
        )
        from .media.control import PlaybackControl
        self.control = PlaybackControl(self._source)
        self.presence = PresenceController(
            client_id=self.config.discord_client_id,
            app_name=self.config.app_name,
            artwork_asset_key=self.config.artwork_asset_key,
            artwork_enabled=self.config.artwork_enabled,
            presence_when_stopped=self.config.presence_when_stopped,
            min_position_delta_ms=self.config.min_position_delta_ms,
            show_artist=self.config.show_artist,
            show_album=self.config.show_album,
            show_track_number=self.config.show_track_number,
            buttons=self.config.buttons,
            small_image_key=self.config.small_image_key,
            small_text=self.config.small_text,
            status_display_type=self.config.status_display_type,
            party_id=getattr(self.config, "party_id", ""),
            details_url=getattr(self.config, "details_url", ""),
            state_url=getattr(self.config, "state_url", ""),
            large_url=getattr(self.config, "large_url", ""),
            small_url=getattr(self.config, "small_url", ""),
            details_template=self.config.details_template,
            state_template=self.config.state_template,
            large_text_template=self.config.large_text_template,
            small_text_template=self.config.small_text_template,
            show_end_timestamp=self.config.show_end_timestamp,
            timestamp_offset_s=self.config.timestamp_offset_s,
            activity_type=self.config.activity_type,
            button_templates_enabled=self.config.button_templates_enabled,
            music_only=self.config.music_only,
        )
        self.presence.on_status_change = self._on_discord_status
        await self.presence.start()
        self._notify()
        self._watcher_task = asyncio.ensure_future(self._watcher_loop())
        self._update_wake = asyncio.Event()
        self._update_task = asyncio.ensure_future(self._update_loop())

    async def _watcher_loop(self) -> None:
        assert self._source is not None and self.presence is not None and self._wake is not None
        paused_label = self.config.paused_label or self.tr("discord.paused")
        stopped_label = self.config.stopped_label or self.tr("discord.stopped")
        while self._running:
            interval = self.config.idle_interval_ms / 1000.0
            try:
                if self.state.auto_update:
                    info = await self._source.read_current()
                    if self._shareable(info):
                        self._update_media_state(info)
                        await self.presence.update(info, paused_label=paused_label, stopped_label=stopped_label)
                        interval = self._interval_for(info)
                    else:
                        # 動画（YouTube 等）/ブラウザ: タイトルを一切共有しない。
                        # Discord をクリアし、GUI・履歴・外部連携も止める。
                        blocked = MediaInfo(
                            status=PlaybackStatus.CLOSED,
                            source_app=info.source_app,
                            captured_at=info.captured_at,
                            has_media=False,
                        )
                        self._update_media_state(blocked)
                        # clear() ではなく空情報で update() すると _last_media も更新され、
                        # Discord 再接続時に古い曲が復活しない。
                        await self.presence.update(
                            blocked, paused_label=paused_label, stopped_label=stopped_label
                        )
                        interval = self.config.idle_interval_ms / 1000.0
                else:
                    # auto_update OFF: メディアを読まず presence も更新しない
                    interval = max(interval, self.config.idle_interval_ms / 1000.0)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                log.debug("watcher iteration error: %s", exc)
                interval = self.config.idle_interval_ms / 1000.0
            # sleep か wake か
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=interval)
                self._wake.clear()
            except asyncio.TimeoutError:
                pass

    def _shareable(self, info: MediaInfo) -> bool:
        """音楽のみモードで共有してよいか（設定はライブ反映）。"""
        try:
            return bool(info.is_shareable(bool(getattr(self.config, "music_only", True))))
        except Exception:  # noqa: BLE001
            return False

    def _interval_for(self, info: MediaInfo) -> float:
        if info.is_playing:
            return self.config.update_interval_ms / 1000.0
        if info.is_paused:
            return self.config.paused_interval_ms / 1000.0
        return self.config.idle_interval_ms / 1000.0

    def _update_media_state(self, info: MediaInfo) -> None:
        shareable = self._shareable(info)
        if not shareable:
            # 保険: どの経路から来ても動画情報を状態に残さない
            info = MediaInfo(
                status=PlaybackStatus.CLOSED,
                source_app=info.source_app,
                captured_at=info.captured_at,
                has_media=False,
            )
        # 内蔵プレイヤーで開いているファイルがあれば歌詞検索用に渡す
        if shareable and self._builtin_uri and not getattr(info, "file_path", ""):
            try:
                from urllib.parse import unquote, urlparse
                parsed = urlparse(self._builtin_uri)
                if parsed.scheme == "file":
                    info.file_path = unquote(parsed.path)
            except Exception:  # noqa: BLE001
                pass
        self.state.media = info
        self.state.player_detected = info.has_media and info.status.is_active
        self.state.player_source = info.source_app
        # 履歴 / スクロブルのセッション追跡
        self._track_playback(info)
        # 曲変更通知（軽量・debounce 済み。任意）
        key = f"{info.title}|{info.artist}|{info.album}"
        if info.has_media and key != self._last_track_key and info.title:
            self._last_track_key = key
            if self.config.notify_on_track_change and self.on_track_change is not None:
                try:
                    self.on_track_change(info)
                except Exception as exc:  # noqa: BLE001
                    log.debug("on_track_change error: %s", exc)
        elif not info.has_media:
            self._last_track_key = ""
        self._notify()

    # ---- 再生セッション（履歴 / 外部連携）----
    def _track_playback(self, info: MediaInfo) -> None:
        """ポーリングごとの再生時間を積算し、曲変化/停止でセッションを確定。"""
        if info.status == PlaybackStatus.CHANGING:
            return  # 曲切替中は前のセッションを維持（presence と同じ方針）
        now = time.time()
        if not self._shareable(info):
            # 動画の再生時間は履歴にも Webhook/Last.fm にも送らない
            self._finish_play(now)
            return
        key = track_key(info.title, info.artist, info.album, info.source_app) if info.has_media else ""
        usable = bool(key and (info.title or info.artist) and info.status.is_active)
        if not usable:
            self._finish_play(now)
            return
        if key != self._active_key:
            self._finish_play(now)
            self._active_key = key
            self._active_info = info
            self._active_started_at = now
            self._active_listened = 0.0
            self._active_last_poll = now
            self._active_completed = False
            self._dispatch_now_playing(info)
        if info.status == PlaybackStatus.PLAYING and self._active_last_poll:
            delta = now - self._active_last_poll
            # サスペンド等で極端に飛んだ場合は積算しない
            if 0.0 < delta < 60.0:
                self._active_listened += delta
        self._active_last_poll = now
        if info.duration_s > 0 and info.effective_position_s(now) >= info.duration_s * 0.95:
            self._active_completed = True

    def _finish_play(self, now: float | None = None) -> None:
        if not self._active_key or self._active_info is None:
            return
        now = now or time.time()
        info = self._active_info
        if not self._shareable(info):
            self._active_key = ""
            self._active_info = None
            return
        listened = self._active_listened
        duration = float(info.duration_s or 0.0)
        completed = self._active_completed
        started = self._active_started_at
        self._active_key = ""
        self._active_info = None
        try:
            if not self.config.history_enabled or not is_listen_worthy(
                listened, duration, self.config.history_min_listen_s, self.config.history_min_percent
            ):
                return
            record = PlayRecord(
                track_key=track_key(info.title, info.artist, info.album, info.source_app),
                title=info.title, artist=info.artist, album=info.album,
                source_app=info.source_app, started_at=started, ended_at=now,
                duration_s=duration, completed=completed,
                playback_type=getattr(info.playback_type, "value", ""),
            )
            self.history.add(record)
        except Exception as exc:  # noqa: BLE001
            log.debug("history record failed: %s", exc)
        self._dispatch_scrobble(info, listened, started, completed)

    def _dispatch_now_playing(self, info: MediaInfo) -> None:
        if not (self.integrations.webhook_active or self.integrations.lastfm_active):
            return
        try:
            self.runtime.submit(self.integrations.now_playing(info))
        except Exception as exc:  # noqa: BLE001
            log.debug("now playing dispatch failed: %s", exc)

    def _dispatch_scrobble(self, info: MediaInfo, listened: float, started: float, completed: bool) -> None:
        if not (self.integrations.webhook_active or self.integrations.lastfm_active):
            return
        try:
            self.runtime.submit(
                self.integrations.scrobble(info, listened_s=listened, started_at=started, completed=completed)
            )
        except Exception as exc:  # noqa: BLE001
            log.debug("scrobble dispatch failed: %s", exc)

    # ---- データ参照（GUI用）----
    def history_stats(self) -> dict:
        return self.history.stats()

    def recent_history(self, limit: int = 20) -> list:
        return self.history.recent(limit)

    def clear_history(self) -> int:
        return self.history.clear()

    def export_history_csv(self, path: str) -> bool:
        return self.history.export_csv(path)

    def current_lyrics(self) -> list:
        if not self.config.lyrics_enabled:
            return []
        return self.lyrics.for_media(self.state.media)

    def lyrics_line(self, position_s: float | None = None) -> str:
        from .lyrics import line_at
        lines = self.current_lyrics()
        if not lines:
            return ""
        pos = self.state.media.effective_position_s() if position_s is None else position_s
        _, line = line_at(lines, pos)
        return line.text if line else ""

    def integration_stats(self) -> dict:
        return dict(self.integrations.stats)

    def set_integrations_from_config(self) -> None:
        self.integrations.configure(IntegrationConfig.from_app_config(self.config))

    def apply_hotkeys(self) -> bool:
        if not self.config.hotkeys_enabled:
            self.hotkeys.stop()
            return False
        return self.hotkeys.apply(self.config.hotkeys)

    def _on_hotkey(self, action: str) -> None:
        handlers = {
            "play_pause": self.control_play_pause,
            "next": self.control_next,
            "previous": self.control_previous,
            "stop": self.control_stop,
            "copy": self.copy_now_playing,
            "mute": self.toggle_mute,
            "mini_player": self._toggle_mini_player,
        }
        handler = handlers.get(action)
        if handler is not None:
            handler()

    def _toggle_mini_player(self) -> None:
        if self.on_mini_player_toggle is not None:
            try:
                self.on_mini_player_toggle()
            except Exception as exc:  # noqa: BLE001
                log.debug("mini player toggle failed: %s", exc)

    def copy_now_playing(self) -> bool:
        """今の曲をクリップボードへ（外部送信なし）。"""
        text = self.now_playing_text()
        if not text:
            return False
        try:
            import win32clipboard  # type: ignore
            win32clipboard.OpenClipboard()
            try:
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
            finally:
                win32clipboard.CloseClipboard()
            return True
        except Exception as exc:  # noqa: BLE001
            log.debug("clipboard failed: %s", exc)
            return False

    def test_webhook(self) -> bool:
        fut = None
        try:
            fut = self.runtime.submit(self.integrations.send_test())
            return bool(fut.result(timeout=6.0))
        except Exception as exc:  # noqa: BLE001
            log.debug("webhook test failed: %s", exc)
            return False

    def _on_discord_status(self, status: DiscordStatus) -> None:
        self.state.discord_status = status
        self._notify()

    def stop(self) -> None:
        self._running = False
        try:
            self.hotkeys.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            self._finish_play(time.time())
        except Exception:  # noqa: BLE001
            pass
        if self._watcher_task is not None or self.presence is not None:
            try:
                fut = self.runtime.submit(self._async_stop())
                fut.result(timeout=4.0)
            except Exception as exc:  # noqa: BLE001
                log.debug("async stop error: %s", exc)
        self.runtime.stop()

    async def _async_stop(self) -> None:
        if self._watcher_task is not None:
            self._watcher_task.cancel()
            self._watcher_task = None
        if self._update_task is not None:
            self._update_task.cancel()
            self._update_task = None
        try:
            self.save_resume_point()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.builtin_player.close()
        except Exception:  # noqa: BLE001
            pass
        if self.presence is not None:
            try:
                await asyncio.wait_for(self.presence.stop(), timeout=3.0)
            except Exception:  # noqa: BLE001 - 終了処理はベストエフォート
                pass

    # ---- 操作（GUI/トレイから。別スレッド安全）----
    def set_auto_update(self, enabled: bool) -> None:
        self.state.auto_update = bool(enabled)
        self.config.auto_update = bool(enabled)
        self.config.save()
        self._wake_threadsafe()
        self._notify()

    def toggle_auto_update(self) -> bool:
        self.set_auto_update(not self.state.auto_update)
        return self.state.auto_update

    def set_music_only(self, enabled: bool) -> None:
        """音楽のみ共有するか（ライブ反映）。"""
        self.config.music_only = bool(enabled)
        self.state.music_only = bool(enabled)
        if self.presence is not None:
            self.presence.music_only = bool(enabled)
        if self._source is not None:
            setattr(self._source, "_music_only", bool(enabled))
        self.config.save()
        if not enabled:
            self._finish_play(time.time())
        self._wake_threadsafe()
        self._notify()

    def set_auto_adjust(self, enabled: bool) -> None:
        self.config.auto_adjust = bool(enabled)
        self.config.save()
        self._notify()

    def set_always_on_top(self, enabled: bool) -> None:
        self.config.always_on_top = bool(enabled)
        self.config.save()
        self._notify()

    def set_autostart(self, enabled: bool) -> bool:
        from .windows.autostart import is_enabled, set_enabled
        ok = set_enabled(bool(enabled))
        self.config.autostart = is_enabled() if ok else self.config.autostart
        self.state.autostart = self.config.autostart
        if ok:
            self.config.save()
        self._notify()
        return ok

    def set_discord_client_id(self, client_id: str) -> None:
        """利用者自身の Discord Application ID を設定する。

        空や開発者の内蔵IDへは**戻せない**（開発者のままにしない）。
        不正な値は ``ValueError``。
        """
        from .config import DEVELOPER_DISCORD_APPLICATION_ID
        cid = (client_id or "").strip()
        if not cid:
            raise ValueError("Application ID を空にはできません。利用者自身の Discord Application ID を入力してください。")
        if cid == DEVELOPER_DISCORD_APPLICATION_ID:
            raise ValueError("開発者の Application ID には戻せません。利用者自身の Discord Application ID を入力してください。")
        self.config.discord_client_id = cid
        self.config.save()
        if self.presence is not None:
            p = self.presence
            self.runtime.call_soon_threadsafe(lambda: p.set_client_id(cid))
        self._notify()

    def set_artwork_asset_key(self, key: str) -> None:
        self.config.artwork_asset_key = key.strip()
        self.config.save()
        if self.presence is not None:
            self.presence.artwork_asset_key = key.strip()
        self._wake_threadsafe()
        self._notify()

    def reconnect_discord(self) -> None:
        if self.presence is not None:
            p = self.presence
            self.runtime.call_soon_threadsafe(lambda: asyncio.ensure_future(p._reconnect_now()))
        self._notify()

    def refresh_now(self) -> None:
        self._wake_threadsafe()

    def _wake_threadsafe(self) -> None:
        ev = self._wake
        if ev is not None:
            self.runtime.call_soon_threadsafe(ev.set)

    # ---- アプリ本体の自動更新（既定OFF・オプトイン）----
    def set_app_update_enabled(self, enabled: bool) -> None:
        self.config.app_update_enabled = bool(enabled)
        self.state.app_update_enabled = bool(enabled)
        self.config.save()
        self._wake_update_threadsafe()
        self._notify()

    def toggle_app_update(self) -> bool:
        self.set_app_update_enabled(not self.state.app_update_enabled)
        return self.state.app_update_enabled

    def set_update_repo(self, repo: str) -> None:
        from .updater import normalize_repo
        self.config.update_repo = normalize_repo(repo)
        self.config.save()
        self._wake_update_threadsafe()
        self._notify()

    def set_update_auto_install(self, enabled: bool) -> None:
        self.config.update_auto_install = bool(enabled)
        self.config.save()
        self._notify()

    def _wake_update_threadsafe(self) -> None:
        ev = self._update_wake
        if ev is not None:
            self.runtime.call_soon_threadsafe(ev.set)

    def check_update_now(self) -> None:
        """手動での更新確認（GUI/トレイから）。"""
        try:
            self.runtime.submit(self._async_check_update())
        except Exception as exc:  # noqa: BLE001
            log.debug("check update failed to submit: %s", exc)

    def apply_update_now(self) -> None:
        """ダウンロード・検証・適用して再起動する。"""
        try:
            self.runtime.submit(self._async_apply_update())
        except Exception as exc:  # noqa: BLE001
            log.debug("apply update failed to submit: %s", exc)

    def _request_quit(self) -> None:
        cb = self.on_quit_request
        if cb is not None:
            try:
                cb()
            except Exception as exc:  # noqa: BLE001
                log.debug("quit request failed: %s", exc)

    async def _update_loop(self) -> None:
        assert self._update_wake is not None
        try:
            await asyncio.sleep(10.0)  # 起動直後は Discord/GUI を優先
        except asyncio.CancelledError:
            return
        while self._running:
            try:
                from .updater import normalize_repo
                if self.state.app_update_enabled and normalize_repo(self.config.update_repo):
                    hours = max(1, int(getattr(self.config, "update_check_interval_h", 24) or 24))
                    last = float(getattr(self.config, "update_last_check_at", 0.0) or 0.0)
                    if time.time() - last >= hours * 3600:
                        await self._async_check_update()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                log.debug("update loop error: %s", exc)
            try:
                await asyncio.wait_for(self._update_wake.wait(), timeout=3600.0)
                self._update_wake.clear()
            except asyncio.TimeoutError:
                pass

    async def _async_check_update(self) -> Any:
        from .updater import fetch_latest, is_newer, normalize_repo

        if self._update_applying:
            return None
        repo = normalize_repo(self.config.update_repo)
        if not repo:
            self.state.update_status = "未設定（リポジトリを入力）"
            self.state.update_available = ""
            self._notify()
            return None
        self.state.update_status = "確認中…"
        self._notify()
        info = await asyncio.to_thread(fetch_latest, repo, timeout=10.0)
        self.config.update_last_check_at = time.time()
        self.config.save()
        if info is None:
            self.state.update_status = "確認に失敗しました"
            self.state.update_available = ""
            self._notify()
            return None
        if is_newer(info.version, __version__):
            self.state.update_available = info.version
            self.state.update_status = f"v{info.version} があります"
            self._update_info = info
            if self.on_update_available is not None:
                try:
                    self.on_update_available(info.version)
                except Exception as exc:  # noqa: BLE001
                    log.debug("update callback error: %s", exc)
            if self.config.update_auto_install:
                await self._async_apply_update(info)
        else:
            self.state.update_available = ""
            self.state.update_status = "最新です"
            self._update_info = None
        self._notify()
        return info

    async def _async_apply_update(self, info: Any = None) -> bool:
        from .updater import (
            download_file, expected_sha256, fetch_latest, normalize_repo,
            safe_exe_from_zip, spawn_applier, verify_sha256,
        )

        if self._update_applying:
            return False
        info = info or self._update_info
        if info is None:
            repo = normalize_repo(self.config.update_repo)
            if repo:
                info = await asyncio.to_thread(fetch_latest, repo, timeout=10.0)
        if info is None:
            self.state.update_status = "更新情報がありません"
            self._notify()
            return False

        self._update_applying = True
        self.state.update_status = "ダウンロード中…"
        self._notify()
        try:
            dest = os_path_join(app_data_dir(), "cache", "updates")
            zip_path = await asyncio.to_thread(download_file, info.zip_url, dest, timeout=60.0)
            if not zip_path:
                self.state.update_status = "ダウンロード失敗"
                self._notify()
                return False
            expected = ""
            if info.sha256_url:
                hash_path = await asyncio.to_thread(
                    download_file, info.sha256_url, dest, timeout=20.0, prefix="mp_hash_"
                )
                if hash_path:
                    expected = await asyncio.to_thread(expected_sha256, hash_path)
                    try:
                        os.unlink(hash_path)
                    except OSError:
                        pass
            if not expected or not await asyncio.to_thread(verify_sha256, zip_path, expected):
                self.state.update_status = "署名検証に失敗しました"
                self._notify()
                return False
            new_exe = await asyncio.to_thread(safe_exe_from_zip, zip_path, dest)
            if not new_exe:
                self.state.update_status = "EXE の取出しに失敗しました"
                self._notify()
                return False
            target = sys.executable if getattr(sys, "frozen", False) else ""
            if not target:
                self.state.update_status = "開発環境では自動適用できません"
                self._notify()
                return False
            args = ("--minimized",) if self.config.autostart else ()
            ok = await asyncio.to_thread(
                spawn_applier, target, new_exe, os.getpid(),
                relaunch_args=args, cleanup_paths=(zip_path,),
            )
            if not ok:
                self.state.update_status = "適用の開始に失敗しました"
                self._notify()
                return False
            self.config.update_seen_version = info.version
            self.config.save()
            self.state.update_status = "再起動して適用します"
            self._notify()
            await asyncio.sleep(1.0)
            self.runtime.call_soon_threadsafe(self._request_quit)
            return True
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.debug("apply update error: %s", exc)
            self.state.update_status = "更新に失敗しました"
            self._notify()
            return False
        finally:
            self._update_applying = False

    # ---- 再生制御 (GSMTC) ----
    def _control(self):
        return getattr(self, "control", None)

    def control_play_pause(self) -> None:
        if self._control() is not None:
            self.runtime.submit(self._control().toggle_play_pause())
            self._wake_threadsafe()

    def control_play(self) -> None:
        if self._control() is not None:
            self.runtime.submit(self._control().play())
            self._wake_threadsafe()

    def control_pause(self) -> None:
        if self._control() is not None:
            self.runtime.submit(self._control().pause())
            self._wake_threadsafe()

    def control_stop(self) -> None:
        if self._control() is not None:
            self.runtime.submit(self._control().stop())
            self._wake_threadsafe()

    def control_next(self) -> None:
        if self._control() is not None:
            self.runtime.submit(self._control().next())
            self._wake_threadsafe()

    def control_previous(self) -> None:
        if self._control() is not None:
            self.runtime.submit(self._control().previous())
            self._wake_threadsafe()

    def control_seek_to(self, seconds: float) -> None:
        if self._control() is not None:
            self.runtime.submit(self._control().seek_to_seconds(seconds))
            self._wake_threadsafe()


    # ---- 内蔵プレイヤー (その場から再生) ----

    def builtin_play(self) -> None: self.builtin_player.play(); self._wake_threadsafe()
    def builtin_pause(self) -> None: self.builtin_player.pause(); self._wake_threadsafe()
    def builtin_toggle_play_pause(self) -> None: self.builtin_player.toggle_play_pause(); self._wake_threadsafe()
    def builtin_stop(self) -> None: self.builtin_player.stop(); self._wake_threadsafe()
    def builtin_set_volume(self, v: float) -> None: self.builtin_player.set_volume(v)
    def builtin_set_playback_rate(self, r: float) -> None: self.builtin_player.set_playback_rate(r)



    # ---- 設定のエクスポート/インポート ----
    def export_config(self, path: str) -> bool:
        """設定をJSONに保存（認証情報なし・公開IDのみ）。"""
        try:
            return self.config.save(path)
        except Exception as exc:  # noqa: BLE001
            log.debug("export_config failed: %s", exc)
            return False

    def import_config(self, path: str) -> bool:
        """設定をJSONから読込。再起動で全反映。"""
        try:
            new = type(self.config).load(path)
            self.config = new
            self._lang = new.language or "ja"
            self.history.max_records = new.history_max_records
            self.lyrics.directory = new.lyrics_dir or os_path_join(app_data_dir(), "lyrics")
            self.lyrics.explicit_file = new.lyrics_file
            self.lyrics.clear_cache()
            self.set_integrations_from_config()
            self.apply_hotkeys()
            new.save()
            self._notify()
            return True
        except Exception as exc:  # noqa: BLE001
            log.debug("import_config failed: %s", exc)
            return False

    def presence_stats(self) -> dict:
        if self.presence is not None:
            return dict(self.presence.stats)
        return {}

    # ---- 音量制御 (Windows Core Audio) ----
    def _volume(self):
        if getattr(self, "_volume_ctl", None) is None:
            from .media.volume import VolumeControl
            self._volume_ctl = VolumeControl()
        return self._volume_ctl

    def get_master_volume(self): return self._volume().get_master_volume()
    def set_master_volume(self, v: float) -> bool: return self._volume().set_master_volume(v)
    def adjust_master_volume(self, delta: float): return self._volume().adjust_master_volume(delta)
    def toggle_mute(self): return self._volume().toggle_mute()
    def set_music_player_volume(self, v: float) -> bool: return self._volume().set_music_player_volume(v)
    def get_music_player_volume(self): return self._volume().get_music_player_volume()
    # ---- 続きから再生 (Resume) ----
    def save_resume_point(self) -> None:
        """現在の再生を保存（停止/終了時や定期）。"""
        try:
            m = self.state.media
            key = track_key(m.title, m.artist, m.album, m.source_app)
            pos = m.effective_position_s()
            # 内蔵プレイヤー優先で位置を取る
            if self.builtin_player is not None and self._builtin_uri:
                pos = self.builtin_player.position_s or pos
            from .media.resume import ResumePoint
            self.resume.save_last(ResumePoint(
                track_key=key, title=m.title, artist=m.artist, album=m.album,
                source_app=m.source_app, position_s=pos, duration_s=m.duration_s,
                saved_at=__import__("time").time(), builtin_uri=self._builtin_uri,
                was_playing=m.is_playing,
            ))
        except Exception as exc:  # noqa: BLE001
            log.debug("save_resume_point error: %s", exc)

    def resume_position_for_current(self) -> float | None:
        """今の曲の保存済み続き位置。"""
        try:
            m = self.state.media
            key = track_key(m.title, m.artist, m.album, m.source_app)
            return self.resume.position_for(key)
        except Exception:  # noqa: BLE001
            return None

    def resume_last(self) -> bool:
        """続きから再生。内蔵URIなら再オープン+シーク、そうでなければGSMTCシーク+再生。"""
        try:
            last = self.resume.last()
            if last is None:
                return False
            if last.builtin_uri and self.builtin_player is not None:
                ok = self.builtin_player.open_uri(last.builtin_uri, autoplay=False)
                if ok and last.position_s > 0:
                    self.builtin_player.seek_to(last.position_s)
                self.builtin_player.play()
                self._builtin_uri = last.builtin_uri
                return ok
            # 外部プレイヤー(GSMTC)
            if self._control() is not None:
                if last.position_s > 0:
                    self.runtime.submit(self._control().seek_to_seconds(last.position_s))
                self.runtime.submit(self._control().play())
                self._wake_threadsafe()
                return True
            return False
        except Exception as exc:  # noqa: BLE001
            log.debug("resume_last error: %s", exc)
            return False

    def resume_current_track(self) -> bool:
        """今の曲を保存済みの続き位置から。"""
        try:
            pos = self.resume_position_for_current()
            if pos is None or pos <= 0:
                return False
            if self._control() is not None:
                self.runtime.submit(self._control().seek_to_seconds(pos))
                self._wake_threadsafe()
                return True
            return False
        except Exception:  # noqa: BLE001
            return False

    def builtin_open_file(self, path: str, autoplay: bool = True, resume: bool = False) -> bool:
        try:
            from .media.resume import track_key
            ok = self.builtin_player.open_file(path, autoplay=autoplay)
            if ok:
                self._builtin_uri = Path(path).resolve().as_uri() if "://" not in path else path
                if resume:
                    key = track_key(Path(path).name, "", "", "builtin")
                    saved = self.resume.position_for(key)
                    if saved and saved > 0:
                        self.builtin_player.seek_to(saved)
            return ok
        except Exception:  # noqa: BLE001
            return False

    # ---- 設定ライブ変更 ----
    def set_language(self, lang: str) -> None:
        self._lang = lang or "ja"
        self.config.language = self._lang
        self.config.save()
        self._notify()

    def set_theme(self, theme: str) -> None:
        self.config.theme = theme or "system"
        self.config.save()
        try:
            import customtkinter as ctk
            ctk.set_appearance_mode({"light": "Light", "dark": "Dark"}.get(self.config.theme, "System"))
        except Exception:  # noqa: BLE001
            pass
        self._notify()

    def set_notify_on_track_change(self, enabled: bool) -> None:
        self.config.notify_on_track_change = bool(enabled)
        self.config.save()
        self._notify()

    def set_hotkeys_enabled(self, enabled: bool) -> bool:
        self.config.hotkeys_enabled = bool(enabled)
        self.config.save()
        ok = self.apply_hotkeys()
        self._notify()
        return ok

    def set_hotkeys(self, bindings: dict) -> bool:
        self.config.hotkeys = dict(bindings or {})
        self.config.save()
        ok = self.apply_hotkeys() if self.config.hotkeys_enabled else True
        self._notify()
        return ok

    def set_history_enabled(self, enabled: bool) -> None:
        self.config.history_enabled = bool(enabled)
        if not enabled:
            self._finish_play(time.time())
        self.config.save()
        self._notify()

    def set_lyrics_enabled(self, enabled: bool) -> None:
        self.config.lyrics_enabled = bool(enabled)
        self.config.save()
        self._notify()

    def set_lyrics_file(self, path: str) -> None:
        self.config.lyrics_file = (path or "").strip()
        self.lyrics.explicit_file = self.config.lyrics_file
        self.lyrics.clear_cache()
        self.config.save()
        self._notify()

    def set_mini_player_enabled(self, enabled: bool) -> None:
        self.config.mini_player_enabled = bool(enabled)
        self.config.save()
        self._notify()

    def apply_integration_settings(self) -> None:
        """設定変更を外部連携ディスパッチャへ反映（再起動不要）。"""
        self.set_integrations_from_config()
        self._notify()

    def clear_artwork_cache(self) -> int:
        n = 0
        d = os_path_join(app_data_dir(), "cache", "artwork")
        try:
            if os.path.isdir(d):
                for name in os.listdir(d):
                    try:
                        os.unlink(os.path.join(d, name))
                        n += 1
                    except OSError:
                        pass
        except Exception:  # noqa: BLE001
            pass
        return n

    def now_playing_text(self) -> str:
        m = self.state.media
        if not self._shareable(m):
            return ""
        parts = [m.title or "", m.artist or "", m.album or ""]
        return " ・ ".join(p for p in parts if p)


def os_path_join(*parts: str) -> str:
    import os
    return os.path.join(*parts)


def run_app(minimized: bool = False) -> None:
    """GUI 起動。単一インスタンス。"""
    from .gui.app_window import run_gui
    app = MediaPresenceApp()
    if app.config.single_instance:
        from .windows.single_instance import SingleInstance
        instance = SingleInstance()
        if not instance.acquire():
            log.info("another instance is running; exiting")
            return
        try:
            app.start()
            run_gui(app, minimized=minimized)
        finally:
            app.stop()
            instance.release()
        return
    app.start()
    try:
        run_gui(app, minimized=minimized)
    finally:
        app.stop()
