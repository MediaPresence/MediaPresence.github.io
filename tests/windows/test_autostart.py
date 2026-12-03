"""Windows 自動起動 (winreg)。winreg をモックして検証。"""
import sys

import pytest

from media_presence.windows import autostart


class FakeKey:
    def __init__(self, store, path):
        self.store = store; self.path = path
    def __enter__(self): return self
    def __exit__(self, *a): return False


class FakeWinreg:
    HKEY_CURRENT_USER = "HKCU"
    KEY_READ = 1
    REG_SZ = 1
    def __init__(self): self.data = {}
    def OpenKey(self, hive, path, reserved, access):
        if (hive, path) not in self.data:
            raise FileNotFoundError(path)
        return FakeKey(self.data, (hive, path))
    def CreateKey(self, hive, path):
        self.data.setdefault((hive, path), {})
        return FakeKey(self.data, (hive, path))
    def QueryValueEx(self, key, name):
        vals = key.store[key.path]
        if name not in vals:
            raise FileNotFoundError(name)
        return (vals[name], self.REG_SZ)
    def SetValueEx(self, key, name, reserved, typ, value):
        key.store.setdefault(key.path, {})[name] = value
    def DeleteValue(self, key, name):
        vals = key.store.get(key.path, {})
        if name not in vals:
            raise FileNotFoundError(name)
        del vals[name]


@pytest.fixture
def fake_reg(monkeypatch):
    reg = FakeWinreg()
    monkeypatch.setattr(autostart, "winreg", reg)
    monkeypatch.setattr(autostart, "is_supported", lambda: True)
    return reg


def test_enable_disable(fake_reg):
    assert autostart.is_enabled() is False
    assert autostart.set_enabled(True, command='"C:\\app\\MediaPresence.exe" --minimized') is True
    assert autostart.is_enabled() is True
    assert autostart.set_enabled(False) is True
    assert autostart.is_enabled() is False


def test_set_value_contents(fake_reg):
    autostart.set_enabled(True, command='"X"')
    key = (fake_reg.HKEY_CURRENT_USER, autostart.RUN_KEY_PATH)
    assert fake_reg.data[key][autostart.VALUE_NAME] == '"X"'


def test_disable_missing_is_ok(fake_reg):
    assert autostart.set_enabled(False) is True


def test_unsupported_platform(monkeypatch):
    monkeypatch.setattr(autostart, "is_supported", lambda: False)
    assert autostart.is_enabled() is False
    assert autostart.set_enabled(True) is False


def test_build_command_frozen(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\apps\MediaPresence.exe")
    cmd = autostart.build_command()
    assert cmd.startswith('"C:\\apps\\MediaPresence.exe"') and "--minimized" in cmd
