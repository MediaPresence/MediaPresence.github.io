import time

from media_presence.app import MediaPresenceApp
from media_presence.config import AppConfig
from media_presence.media.models import MediaInfo, PlaybackStatus


def _playing(title="A", artist="B"):
    return MediaInfo(title=title, artist=artist, album="Album", source_app="Player",
                     status=PlaybackStatus.PLAYING, has_media=True, duration_s=200.0)


def test_track_playback_records_history(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIAPRESENCE_HOME", str(tmp_path))
    app = MediaPresenceApp()
    now = time.time()
    app._track_playback(_playing())
    app._active_listened = 120.0
    app._finish_play(now + 120)
    records = app.history.all()
    assert len(records) == 1
    assert records[0].title == "A"
    assert records[0].listened_s == 120.0
    assert app.history_stats()["total_plays"] == 1
    app.stop()


def test_short_play_is_not_recorded(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIAPRESENCE_HOME", str(tmp_path))
    app = MediaPresenceApp()
    app._track_playback(_playing())
    app._active_listened = 2.0
    app._finish_play(time.time() + 2)
    assert app.history.all() == []
    app.stop()


def test_changing_status_keeps_session(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIAPRESENCE_HOME", str(tmp_path))
    app = MediaPresenceApp()
    app._track_playback(_playing())
    changing = _playing()
    changing.status = PlaybackStatus.CHANGING
    app._track_playback(changing)
    assert app._active_key != ""  # セッションは維持
    app.stop()


def test_hotkey_action_dispatch(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIAPRESENCE_HOME", str(tmp_path))
    app = MediaPresenceApp()
    called = []
    app.control_play_pause = lambda: called.append("play_pause")
    app.copy_now_playing = lambda: called.append("copy")
    app._on_hotkey("play_pause")
    app._on_hotkey("copy")
    app._on_hotkey("unknown")
    assert called == ["play_pause", "copy"]
    app.stop()


def test_config_drives_integrations(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIAPRESENCE_HOME", str(tmp_path))
    cfg = AppConfig(integrations_enabled=True, webhook_enabled=True,
                    webhook_url="https://example.com/hook")
    app = MediaPresenceApp(cfg)
    assert app.integrations.webhook_active
    app.config.integrations_enabled = False
    app.apply_integration_settings()
    assert not app.integrations.webhook_active
    app.stop()
