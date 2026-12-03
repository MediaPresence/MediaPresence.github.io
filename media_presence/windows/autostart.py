"""Windows 起動時の自動起動設定。

HKCU\Software\Microsoft\Windows\CurrentVersion\Run に値 "MediaPresence" を設定/削除。
管理者権限は不要（HKCU）。EXE(frozen)/開発実行の両対応。**非Windowsでは no-op。**
"""
from __future__ import annotations

import logging
import os
import sys

log = logging.getLogger(__name__)

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "MediaPresence"

try:
    import winreg  # type: ignore
except Exception:  # noqa: BLE001 - 非Windows
    winreg = None  # type: ignore[assignment]


def is_supported() -> bool:
    return sys.platform == "win32" and winreg is not None


def build_command(extra_args: tuple[str, ...] = ("--minimized",)) -> str:
    """自動起動コマンドライン。"""
    args = " ".join(extra_args)
    if getattr(sys, "frozen", False):
        exe = sys.executable
        return f'"{exe}" {args}'.strip()
    # 開発実行: pythonw で無窓起動（無ければ python）
    py = sys.executable
    pyw = os.path.join(os.path.dirname(py), "pythonw.exe")
    launcher = pyw if os.path.exists(pyw) else py
    # パッケージ起動
    return f'"{launcher}" -m media_presence {args}'.strip()


def is_enabled(value_name: str = VALUE_NAME, key_path: str = RUN_KEY_PATH) -> bool:
    if not is_supported():
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, value_name)
            return bool(value)
    except FileNotFoundError:
        return False
    except OSError as exc:
        log.debug("autostart read failed: %s", exc)
        return False


def set_enabled(
    enabled: bool,
    *,
    command: str | None = None,
    value_name: str = VALUE_NAME,
    key_path: str = RUN_KEY_PATH,
) -> bool:
    """自動起動を ON/OFF。成功で True。"""
    if not is_supported():
        log.debug("autostart not supported on this platform")
        return False
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            if enabled:
                winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, command or build_command())
            else:
                try:
                    winreg.DeleteValue(key, value_name)
                except FileNotFoundError:
                    pass
        return True
    except OSError as exc:
        log.warning("autostart update failed: %s", exc)
        return False
