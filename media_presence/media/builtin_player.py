"""内蔵の軽量メディアプレーヤー（WinRT `Windows.Media.Playback.MediaPlayer`）。

- MediaPresence 自身から再生（ファイル / URL）。
- WinRT MediaPlayer は **GSMTC セッションを自動登録** → このアプリでも検出・Discordに反映され得る。
- Windows標準メディアプレーヤー優先は維持。これは「その場から再生」の任意機能。
- すべて例外安全。WinRT不在/再生不可でもクラッシュしない。
- 追加依存なし。非同期。

注: 本クラスの**実際の音声出力**は実Windowsでの確認が必要（テスト環境では音声未検証）。
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)


class BuiltinPlayer:
    def __init__(self) -> None:
        self._player: Any = None

    @staticmethod
    def is_available() -> bool:
        try:
            from winsdk.windows.media.playback import MediaPlayer  # noqa: F401
            return True
        except Exception:  # noqa: BLE001
            return False

    def _ensure(self) -> Any:
        if self._player is not None:
            return self._player
        from winsdk.windows.media.playback import MediaPlayer

        self._player = MediaPlayer()
        try:
            self._player.audio_category = self._player.audio_category  # noop; 安全
        except Exception:  # noqa: BLE001
            pass
        return self._player

    # ---- 操作 ----
    def open_uri(self, uri: str, *, autoplay: bool = True) -> bool:
        """ファイルパス / file:// / http(s) URL を開いて再生。"""
        try:
            from winsdk.windows.foundation import Uri
            from winsdk.windows.media.core import MediaSource

            if not uri:
                return False
            u = uri.strip()
            if "://" not in u:
                # ローカルパス → file://
                p = Path(u)
                u = p.resolve().as_uri()
            player = self._ensure()
            player.source = MediaSource.create_from_uri(Uri(u))
            if autoplay:
                player.play()
            return True
        except Exception as exc:  # noqa: BLE001
            log.debug("builtin open_uri failed: %s", exc)
            return False

    def open_file(self, path: str, *, autoplay: bool = True) -> bool:
        return self.open_uri(path, autoplay=autoplay)

    def play(self) -> bool:
        try:
            self._ensure().play(); return True
        except Exception as exc:  # noqa: BLE001
            log.debug("builtin play failed: %s", exc); return False

    def pause(self) -> bool:
        try:
            self._ensure().pause(); return True
        except Exception as exc:  # noqa: BLE001
            log.debug("builtin pause failed: %s", exc); return False

    def toggle_play_pause(self) -> bool:
        try:
            p = self._ensure()
            st = getattr(p, "playback_session", None)
            playing = False
            if st is not None:
                pb = getattr(st, "playback_state", None)
                playing = getattr(pb, "name", str(pb)).upper() == "PLAYING"
            if playing:
                p.pause()
            else:
                p.play()
            return True
        except Exception as exc:  # noqa: BLE001
            log.debug("builtin toggle failed: %s", exc); return False

    def stop(self) -> bool:
        try:
            self._ensure().pause(); return True
        except Exception as exc:  # noqa: BLE001
            log.debug("builtin stop failed: %s", exc); return False

    def set_volume(self, volume: float) -> bool:
        try:
            self._ensure().volume = max(0.0, min(1.0, float(volume))); return True
        except Exception as exc:  # noqa: BLE001
            log.debug("builtin volume failed: %s", exc); return False


    def seek_to(self, seconds: float) -> bool:
        try:
            from datetime import timedelta
            self._ensure().position = timedelta(seconds=max(0.0, float(seconds)))
            return True
        except Exception as exc:  # noqa: BLE001
            log.debug("builtin seek failed: %s", exc); return False

    @property
    def position_s(self) -> float:
        try:
            return float(self._ensure().position.total_seconds())
        except Exception:  # noqa: BLE001
            return 0.0

    @property
    def duration_s(self) -> float:
        try:
            d = self._ensure().natural_duration
            return float(d.total_seconds()) if d else 0.0
        except Exception:  # noqa: BLE001
            return 0.0

    def set_playback_rate(self, rate: float) -> bool:
        try:
            if rate <= 0:
                return False
            self._ensure().playback_rate = float(rate); return True
        except Exception as exc:  # noqa: BLE001
            log.debug("builtin rate failed: %s", exc); return False

    def close(self) -> None:
        try:
            if self._player is not None:
                self._player.pause()
                self._player.source = None
        except Exception:  # noqa: BLE001
            pass
        finally:
            self._player = None
