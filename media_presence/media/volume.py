"""音量制御（Windows Core Audio, pycaw 経由。fallback winmm）。

- **マスター音量** get/set/mute
- **音楽プレイヤー個別音量**（Win11メディアプレーヤー ZuneMusic / WMP 等）
- `waveOutSetVolume` フォールバック（pycaw不在時）
- すべて例外安全。**追加通信なし。**

注: 実際の音量変化は実Windows/オーディオデバイスでの確認が必要（本環境ではAPI動作のみ確認）。
"""
from __future__ import annotations

import logging

log = logging.getLogger(__name__)

MUSIC_PLAYER_NAME_SUBSTRINGS = ("zunemusic", "windowsmediaplayer", "mediaplayer", "media.player", "media player", "microsoft.media.player", "groove", "music")


def _clamp01(v: float) -> float:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1.0, v))


def _pycaw_speaker():
    from pycaw.pycaw import AudioUtilities
    return AudioUtilities.GetSpeakers()


class VolumeControl:
    # ---- マスター ----
    def get_master_volume(self) -> float | None:
        try:
            return float(_pycaw_speaker().EndpointVolume.GetMasterVolumeLevelScalar())
        except Exception as exc:  # noqa: BLE001
            log.debug("get_master_volume failed: %s", exc)
            return self._winmm_get_volume()

    def set_master_volume(self, volume: float) -> bool:
        v = _clamp01(volume)
        try:
            _pycaw_speaker().EndpointVolume.SetMasterVolumeLevelScalar(v, None)
            return True
        except Exception as exc:  # noqa: BLE001
            log.debug("set_master_volume pycaw failed: %s; try winmm", exc)
            return self._winmm_set_volume(v)

    def adjust_master_volume(self, delta: float) -> float | None:
        cur = self.get_master_volume()
        if cur is None:
            return None
        new = _clamp01(cur + float(delta))
        self.set_master_volume(new)
        return new

    def get_muted(self) -> bool | None:
        try:
            return bool(_pycaw_speaker().EndpointVolume.GetMute())
        except Exception as exc:  # noqa: BLE001
            log.debug("get_muted failed: %s", exc); return None

    def set_muted(self, muted: bool) -> bool:
        try:
            _pycaw_speaker().EndpointVolume.SetMute(bool(muted), None); return True
        except Exception as exc:  # noqa: BLE001
            log.debug("set_muted failed: %s", exc); return False

    def toggle_mute(self) -> bool | None:
        cur = self.get_muted()
        if cur is None:
            return None
        self.set_muted(not cur)
        return not cur

    # ---- 音楽プレイヤー個別 ----
    def set_music_player_volume(self, volume: float, name_substrings: tuple[str, ...] = MUSIC_PLAYER_NAME_SUBSTRINGS) -> bool:
        return self.set_app_volume(volume, name_substrings)

    def set_app_volume(self, volume: float, name_substrings: tuple[str, ...]) -> bool:
        v = _clamp01(volume)
        sessions = self._sessions()
        ok = False
        for session in sessions:
            name = _session_name(session).lower()
            if not any(sub in name for sub in name_substrings):
                continue
            try:
                session.SimpleAudioVolume.SetMasterVolume(v, None)
                ok = True
            except Exception as exc:  # noqa: BLE001
                log.debug("app volume failed: %s", exc)
        return ok

    def get_music_player_volume(self, name_substrings: tuple[str, ...] = MUSIC_PLAYER_NAME_SUBSTRINGS) -> float | None:
        for session in self._sessions():
            name = _session_name(session).lower()
            if any(sub in name for sub in name_substrings):
                try:
                    return float(session.SimpleAudioVolume.GetMasterVolume())
                except Exception:  # noqa: BLE001
                    continue
        return None

    def _sessions(self) -> list:
        try:
            from pycaw.pycaw import AudioUtilities
            return list(AudioUtilities.GetAllSessions())
        except Exception as exc:  # noqa: BLE001
            log.debug("sessions failed: %s", exc); return []

    # ---- winmm fallback (master wave out) ----
    def _winmm_get_volume(self) -> float | None:
        try:
            import ctypes
            vol = ctypes.c_ulong()
            if ctypes.windll.winmm.waveOutGetVolume(0, ctypes.byref(vol)) != 0:
                return None
            left = vol.value & 0xFFFF
            right = (vol.value >> 16) & 0xFFFF
            return max(left, right) / 0xFFFF
        except Exception:  # noqa: BLE001
            return None

    def _winmm_set_volume(self, volume: float) -> bool:
        try:
            import ctypes
            v = int(_clamp01(volume) * 0xFFFF)
            both = (v << 16) | v
            return ctypes.windll.winmm.waveOutSetVolume(0, both) == 0
        except Exception:  # noqa: BLE001
            return False


def _session_name(session) -> str:
    """pycaw の `session.Process` は psutil.Process。`proc.name` は**メソッド**なので呼ぶ。"""
    try:
        proc = session.Process
        if proc is None:
            return ""
        name = getattr(proc, "name", "")
        if callable(name):
            try:
                name = name()  # psutil.Process.name() → "ZuneMusic.exe"
            except Exception:  # noqa: BLE001
                name = ""
        if isinstance(name, bytes):
            name = name.decode("utf-8", "replace")
        return str(name) if name else ""
    except Exception:  # noqa: BLE001
        return ""
