from media_presence.hotkeys import (
    MOD_ALT,
    MOD_CONTROL,
    HotkeyManager,
    format_combo,
    parse_bindings,
    parse_combo,
)


def test_parse_combo():
    assert parse_combo("Ctrl+Alt+P") == (MOD_CONTROL | MOD_ALT, ord("P"))
    assert parse_combo("ctrl + shift + Right") == (MOD_CONTROL | 0x4, 0x27)
    assert parse_combo("F5") == (0, 0x74)
    assert parse_combo("Alt+MEDIA_PLAY_PAUSE") == (MOD_ALT, 0xB3)
    assert parse_combo("") is None
    assert parse_combo("Ctrl+") is None
    assert parse_combo("Ctrl+A+B") is None
    assert parse_combo("NoSuchKey") is None


def test_format_combo():
    assert format_combo(MOD_CONTROL | MOD_ALT, ord("P")) == "Ctrl+Alt+P"
    assert format_combo(0, 0x27) == "RIGHT"


def test_parse_bindings_dedupe_and_invalid():
    parsed = parse_bindings({
        "a": "Ctrl+Alt+P",
        "b": "Ctrl+Alt+P",   # duplicate
        "c": "bad comb",
        "d": "F9",
    })
    assert set(parsed) == {"a", "d"}
    assert parsed["a"].label == "Ctrl+Alt+P"


def test_manager_without_windows(monkeypatch):
    import media_presence.hotkeys as hk
    monkeypatch.setattr(hk, "user32", None)
    mgr = HotkeyManager(lambda action: None)
    assert mgr.apply({"a": "Ctrl+Alt+P"}) is False
    assert not mgr.is_running
    mgr.stop()
