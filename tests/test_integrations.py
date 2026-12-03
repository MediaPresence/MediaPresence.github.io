import asyncio

from media_presence.config import AppConfig
from media_presence.integrations import (
    IntegrationConfig,
    IntegrationDispatcher,
    is_http_url,
    sign_lastfm,
)
from media_presence.media.models import MediaInfo, PlaybackStatus


def _info():
    return MediaInfo(title="曲", artist="アーティスト", album="アルバム", duration_s=120,
                     status=PlaybackStatus.PLAYING, has_media=True)


def test_defaults_are_off():
    cfg = AppConfig()
    dispatcher = IntegrationDispatcher(IntegrationConfig.from_app_config(cfg))
    assert not dispatcher.webhook_active
    assert not dispatcher.lastfm_active
    asyncio.run(dispatcher.now_playing(_info()))
    asyncio.run(dispatcher.scrobble(_info(), listened_s=100))
    assert dispatcher.stats["skipped"] == 2
    assert dispatcher.stats["webhook_sent"] == 0


def test_url_and_signature():
    assert is_http_url("https://example.com/hook")
    assert is_http_url("http://localhost:8080")
    assert not is_http_url("file:///etc/passwd")
    assert not is_http_url("")
    sig = sign_lastfm({"b": "2", "a": "1", "format": "json", "api_sig": "x"}, "secret")
    assert sig == __import__("hashlib").md5(b"a1b2secret").hexdigest()


def test_webhook_events_and_payload(monkeypatch):
    sent = []

    def fake_post(url, data, headers, timeout):
        sent.append((url, data, headers))
        return "ok"

    cfg = IntegrationConfig(
        integrations_enabled=True, webhook_enabled=True,
        webhook_url="https://example.com/hook", webhook_events="scrobble",
        webhook_headers={"X-Test": "1"},
    )
    d = IntegrationDispatcher(cfg, post=fake_post)
    asyncio.run(d.now_playing(_info()))
    assert not sent  # only scrobble events
    asyncio.run(d.scrobble(_info(), listened_s=100, completed=True))
    assert len(sent) == 1
    import json
    body = json.loads(sent[0][1].decode("utf-8"))
    assert body["event"] == "scrobble"
    assert body["title"] == "曲"
    assert body["listened_s"] == 100.0
    assert sent[0][2]["X-Test"] == "1"
    assert d.stats["webhook_sent"] == 1


def test_lastfm_params(monkeypatch):
    sent = []

    def fake_post(url, data, headers, timeout):
        sent.append((url, data))
        return '{"ok":true}'

    cfg = IntegrationConfig(
        integrations_enabled=True, lastfm_enabled=True,
        lastfm_api_key="key", lastfm_api_secret="secret", lastfm_session_key="sk",
    )
    d = IntegrationDispatcher(cfg, post=fake_post)
    asyncio.run(d.now_playing(_info()))
    from urllib.parse import parse_qs
    params = parse_qs(sent[0][1].decode("utf-8"))
    assert params["method"] == ["track.updateNowPlaying"]
    assert params["artist"] == ["アーティスト"]
    assert "api_sig" in params and "format" in params
    asyncio.run(d.scrobble(_info(), listened_s=100, started_at=1000))
    params2 = parse_qs(sent[1][1].decode("utf-8"))
    assert params2["method"] == ["track.scrobble"]
    assert params2["timestamp"] == ["1000"]
    assert d.stats["lastfm_sent"] == 2


def test_post_failure_is_swallowed():
    def boom(*a, **k):
        raise OSError("offline")

    cfg = IntegrationConfig(integrations_enabled=True, webhook_enabled=True,
                            webhook_url="https://example.com", webhook_events="both")
    d = IntegrationDispatcher(cfg, post=boom)
    assert asyncio.run(d.send_test()) is False
    assert d.stats["webhook_errors"] == 1
