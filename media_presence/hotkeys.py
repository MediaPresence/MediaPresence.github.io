"""Windows グローバルホットキー（オプトイン）。

- `user32.RegisterHotKey` + メッセージ-only ウィンドウで WM_HOTKEY を受信。
- 専用スレッドでメッセージループを回し、GUI/asyncio をブロックしない。
- 衝突時は登録をスキップするだけ（例外で落とさない）。
- Windows 以外 / pywin32 未使用でも安全に no-op（ctypes のみ依存）。
"""
from __future__ import annotations

import logging
import re
import threading
from dataclasses import dataclass
from typing import Callable, Dict, Optional, Tuple

log = logging.getLogger(__name__)

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
HWND_MESSAGE = -3

VK_NAMES: Dict[str, int] = {
    "BACK": 0x08, "TAB": 0x09, "ENTER": 0x0D, "RETURN": 0x0D,
    "SHIFT": 0x10, "CTRL": 0x11, "CONTROL": 0x11, "ALT": 0x12,
    "SPACE": 0x20, "ESC": 0x1B, "ESCAPE": 0x1B,
    "LEFT": 0x25, "UP": 0x26, "RIGHT": 0x27, "DOWN": 0x28,
    "INSERT": 0x2D, "DELETE": 0x2E,
    "HOME": 0x24, "END": 0x23, "PGUP": 0x21, "PGDN": 0x22,
    "PLAYPAUSE": 0xB3, "MEDIA_PLAY_PAUSE": 0xB3,
    "NEXT": 0xB0, "MEDIA_NEXT_TRACK": 0xB0,
    "PREV": 0xB1, "PREVIOUS": 0xB1, "MEDIA_PREV_TRACK": 0xB1,
    "MUTE": 0xAD, "VOLUME_MUTE": 0xAD,
    "VOLUP": 0xAF, "VOLDOWN": 0xAE,
}
for _i in range(1, 13):
    VK_NAMES[f"F{_i}"] = 0x70 + _i - 1
for _ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
    VK_NAMES[_ch] = ord(_ch)
for _d in range(10):
    VK_NAMES[str(_d)] = 0x30 + _d

_MOD_NAMES = {"ALT": MOD_ALT, "CTRL": MOD_CONTROL, "CONTROL": MOD_CONTROL,
              "SHIFT": MOD_SHIFT, "WIN": MOD_WIN, "SUPER": MOD_WIN}
_MOD_LABELS = {MOD_CONTROL: "Ctrl", MOD_ALT: "Alt", MOD_SHIFT: "Shift", MOD_WIN: "Win"}
_MOD_ORDER = (MOD_CONTROL, MOD_ALT, MOD_SHIFT, MOD_WIN)

_VK_LABELS = {v: k for k, v in VK_NAMES.items()}
for _k, _v in {"LEFT": 0x25, "UP": 0x26, "RIGHT": 0x27, "DOWN": 0x28,
               "PLAYPAUSE": 0xB3, "NEXT": 0xB0, "PREV": 0xB1, "MUTE": 0xAD,
               "SPACE": 0x20, "ESC": 0x1B, "ENTER": 0x0D}.items():
    _VK_LABELS[_v] = _k


@dataclass(frozen=True)
class Hotkey:
    action: str
    modifiers: int
    vk: int

    @property
    def label(self) -> str:
        return format_combo(self.modifiers, self.vk)


def parse_combo(text: str) -> Optional[Tuple[int, int]]:
    """'Ctrl+Alt+P' → (modifiers, vk)。不正なら None。"""
    if not isinstance(text, str):
        return None
    parts = [p.strip() for p in text.split("+") if p.strip()]
    if not parts:
        return None
    if len(parts) == 1 and parts[0].upper() in _MOD_NAMES:
        return None  # 修飾キーのみ
    mods = 0
    key = None
    for part in parts:
        upper = part.upper()
        if upper in _MOD_NAMES and len(parts) > 1:
            mods |= _MOD_NAMES[upper]
            continue
        if key is not None:
            return None  # キーが2つある
        if upper in VK_NAMES:
            key = VK_NAMES[upper]
        elif len(part) == 1 and part.isprintable():
            key = ord(part.upper())
        else:
            return None
    if key is None:
        return None
    return mods, key


def format_combo(modifiers: int, vk: int) -> str:
    names = [_MOD_LABELS[bit] for bit in _MOD_ORDER if modifiers & bit]
    names.append(_VK_LABELS.get(vk, f"VK({vk})"))
    return "+".join(names)


def parse_bindings(bindings: dict) -> dict[str, Hotkey]:
    """設定辞書 → 有効なホットキーだけの辞書（action -> Hotkey）。"""
    out: dict[str, Hotkey] = {}
    used: set[tuple[int, int]] = set()
    if not isinstance(bindings, dict):
        return out
    for action, combo in bindings.items():
        parsed = parse_combo(str(combo or ""))
        if parsed is None:
            continue
        if parsed in used:
            continue
        used.add(parsed)
        out[str(action)] = Hotkey(str(action), parsed[0], parsed[1])
    return out


# ---- Windows API ----
try:  # pragma: no cover - Windows 以外では None
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
except Exception:  # noqa: BLE001
    user32 = None  # type: ignore[assignment]
    kernel32 = None  # type: ignore[assignment]
    wintypes = None  # type: ignore[assignment]
    ctypes = None  # type: ignore[assignment]


class HotkeyManager:
    """ホットキーの登録/解除を行う。dispatch(action) は別スレッドで呼ばれる。"""

    def __init__(self, dispatch: Callable[[str], None]) -> None:
        self.dispatch = dispatch
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._bindings: dict[str, Hotkey] = {}
        self._valid = False

    def apply(self, bindings: dict) -> bool:
        """バインディングを差し替える（再登録）。Windows 以外は False。"""
        self.stop()
        parsed = parse_bindings(bindings)
        if not parsed or user32 is None or ctypes is None:
            return False
        self._bindings = parsed
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="MediaPresenceHotkeys", daemon=True)
        self._thread.start()
        self._valid = True
        return True

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive() and user32 is not None and ctypes is not None:
            try:
                user32.PostThreadMessageW(thread.ident, WM_QUIT, 0, 0)
            except Exception as exc:  # noqa: BLE001
                log.debug("hotkey stop failed: %s", exc)
        self._thread = None
        self._bindings = {}
        self._valid = False

    @property
    def is_running(self) -> bool:
        return bool(self._valid and self._thread is not None and self._thread.is_alive())

    def _run(self) -> None:  # pragma: no cover - Windows 実機のみ
        assert user32 is not None and kernel32 is not None and ctypes is not None and wintypes is not None
        hwnd = None
        registered: list[int] = []
        try:
            wndproc_type = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
                                              wintypes.WPARAM, wintypes.LPARAM)

            def wndproc(hwnd_arg, msg, wparam, lparam):  # noqa: ANN001
                if msg == WM_HOTKEY:
                    action = None
                    for hid, hk in enumerate(self._bindings.values(), start=1):
                        if hid == int(wparam):
                            action = hk.action
                            break
                    if action:
                        threading.Thread(target=self._safe_dispatch, args=(action,), daemon=True).start()
                    return 0
                return user32.DefWindowProcW(hwnd_arg, msg, wparam, lparam)

            proc = wndproc_type(wndproc)
            wc = ctypes.WNDCLASSW()
            wc.lpfnWndProc = proc
            wc.hInstance = kernel32.GetModuleHandleW(None)
            wc.lpszClassName = "MediaPresenceHotkeyClass"
            user32.RegisterClassW(ctypes.byref(wc))
            hwnd = user32.CreateWindowExW(0, wc.lpszClassName, "MediaPresenceHotkeys", 0,
                                          0, 0, 0, 0, HWND_MESSAGE, 0, 0, 0)
            if not hwnd:
                log.debug("hotkey window creation failed")
                return
            for hid, hk in enumerate(self._bindings.values(), start=1):
                if user32.RegisterHotKey(hwnd, hid, hk.modifiers, hk.vk):
                    registered.append(hid)
                else:
                    log.debug("hotkey registration failed: %s", hk.label)
            msg = wintypes.MSG()
            while not self._stop.is_set():
                res = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if res <= 0:
                    break
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception as exc:  # noqa: BLE001
            log.debug("hotkey loop error: %s", exc)
        finally:
            try:
                if hwnd:
                    for hid in registered:
                        user32.UnregisterHotKey(hwnd, hid)
                    user32.DestroyWindow(hwnd)
            except Exception:  # noqa: BLE001
                pass

    def _safe_dispatch(self, action: str) -> None:
        try:
            self.dispatch(action)
        except Exception as exc:  # noqa: BLE001
            log.debug("hotkey action error: %s", exc)
