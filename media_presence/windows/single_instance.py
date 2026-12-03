"""単一インスタンス。Windows 名前付き Mutex。非Windowsは no-op(常に first)。"""
from __future__ import annotations

import logging
import sys

log = logging.getLogger(__name__)

MUTEX_NAME = "Local\\MediaPresenceSingleInstance"

try:
    import win32api  # type: ignore
    import win32event  # type: ignore
    import winerror  # type: ignore
except Exception:  # noqa: BLE001
    win32api = None  # type: ignore[assignment]
    win32event = None  # type: ignore[assignment]
    winerror = None  # type: ignore[assignment]


class SingleInstance:
    """`acquire()` → 最初の1つだけ True。"""

    def __init__(self, name: str = MUTEX_NAME) -> None:
        self.name = name
        self._handle = None
        self.acquired = False

    def acquire(self) -> bool:
        if sys.platform != "win32" or win32event is None:
            self.acquired = True
            return True
        try:
            self._handle = win32event.CreateMutex(None, False, self.name)
            last_error = win32api.GetLastError()
            already = winerror.ERROR_ALREADY_EXISTS
            if last_error == already:
                self.acquired = False
                self.release()
                return False
            self.acquired = True
            return True
        except Exception as exc:  # noqa: BLE001
            log.debug("single instance mutex failed: %s", exc)
            self.acquired = True  # 失敗時は許可（クラッシュしない）
            return True

    def release(self) -> None:
        try:
            if self._handle is not None and win32event is not None:
                win32event.CloseHandle(self._handle)
        except Exception:  # noqa: BLE001
            pass
        finally:
            self._handle = None
            self.acquired = False
