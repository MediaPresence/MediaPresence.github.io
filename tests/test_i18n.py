from media_presence.i18n import t


def test_japanese_default():
    assert t("playback.playing") == "再生中"
    assert t("playback.paused") == "一時停止"
    assert t("playback.stopped") == "停止"
    assert t("setting.auto_update", "ja") == "自動更新"
    assert t("setting.autostart", "ja") == "Windows 起動時に自動起動"


def test_english_fallback():
    assert t("playback.playing", "en") == "Playing"
    assert t("nonexistent.key", "ja") == "nonexistent.key"


def test_format():
    assert t("position.format", "ja", pos="1:00", dur="3:00") == "1:00 / 3:00"
