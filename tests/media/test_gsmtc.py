"""GSMTC 取得処理の個別テスト（偽 WinRT セッション + 実機 skip 付き）。"""
from datetime import datetime, timedelta, timezone

from media_presence.media.gsmtc import (
    GsmtcMediaSource,
    _datetime_to_epoch_seconds,
    _timedelta_to_seconds,
)
from media_presence.media.models import PlaybackStatus, PlaybackType


# ---- 純粋な変換 ----
def test_timedelta_to_seconds():
    assert _timedelta_to_seconds(timedelta(seconds=5, milliseconds=500)) == 5.5
    assert _timedelta_to_seconds(None) == 0.0
    assert _timedelta_to_seconds(10_000_000) == 1.0  # 100ns 単位 int
    assert _timedelta_to_seconds("bad") == 0.0


def test_datetime_to_epoch_seconds():
    dt = datetime(1970, 1, 1, 0, 0, 1, tzinfo=timezone.utc)
    assert _datetime_to_epoch_seconds(dt) == 1.0
    naive = datetime(1970, 1, 1, 0, 0, 1)
    assert _datetime_to_epoch_seconds(naive) == 1.0
    assert _datetime_to_epoch_seconds(None) == 0.0
    assert _datetime_to_epoch_seconds(0) == 0.0


# ---- 偽セッション ----
class FakeStatus:
    def __init__(self, name): self.name = name; self.value = 0


class FakeTimeline:
    def __init__(self, position=10.0, start=0.0, end=200.0, last_updated=None):
        self.position = timedelta(seconds=position)
        self.start_time = timedelta(seconds=start)
        self.end_time = timedelta(seconds=end)
        self.min_seek_time = timedelta(0)
        self.max_seek_time = timedelta(seconds=end)
        self.last_updated_time = last_updated or datetime(2026, 1, 1, tzinfo=timezone.utc)


class FakePlaybackInfo:
    def __init__(self, status="PLAYING", ptype="MUSIC", rate=1.0):
        self.playback_status = FakeStatus(status)
        self.playback_type = FakeStatus(ptype)
        self.playback_rate = rate
        self.controls = None


class FakeProps:
    def __init__(self, title="Song", artist="Artist", album="Album", album_artist="AA",
                 track=1, total=10, ptype="MUSIC", thumbnail=None):
        self.title = title; self.artist = artist; self.album_title = album
        self.album_artist = album_artist; self.track_number = track
        self.album_track_count = total; self.subtitle = ""; self.genres = []
        self.playback_type = FakeStatus(ptype); self.thumbnail = thumbnail


class FakeSession:
    def __init__(self, source="Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic", **kw):
        self.source_app_user_model_id = source
        self._status = kw.get("status", "PLAYING")
        self._ptype = kw.get("ptype", "MUSIC")
        self._timeline = kw.get("timeline", FakeTimeline())
        self._props = kw.get("props", FakeProps(ptype=self._ptype))
        self._raise_props = kw.get("raise_props", False)

    def get_playback_info(self):
        return FakePlaybackInfo(self._status, self._ptype)

    def get_timeline_properties(self):
        return self._timeline

    async def try_get_media_properties_async(self):
        if self._raise_props:
            raise RuntimeError("boom")
        return self._props


class FakeManager:
    def __init__(self, sessions, current=None):
        self._sessions = sessions
        self._current = current

    def get_sessions(self):
        return list(self._sessions)

    def get_current_session(self):
        return self._current


async def test_read_session_maps_all_fields():
    src = GsmtcMediaSource(artwork_enabled=False)
    session = FakeSession()
    info = await src._read_session(session)
    assert info.status == PlaybackStatus.PLAYING
    assert info.title == "Song"
    assert info.artist == "Artist"
    assert info.album == "Album"
    assert info.album_artist == "AA"
    assert info.track_number == 1 and info.total_tracks == 10
    assert info.playback_type == PlaybackType.MUSIC
    assert info.duration_s == 200.0
    assert info.position_s == 10.0
    assert info.has_media is True
    assert info.source_app.startswith("Microsoft.ZuneMusic")
    assert info.position_updated_at > 0


async def test_missing_fields_do_not_crash():
    src = GsmtcMediaSource(artwork_enabled=False)
    props = FakeProps(title="", artist="", album="", album_artist="", track=0, total=0, ptype="UNKNOWN", thumbnail=None)
    session = FakeSession(props=props, timeline=FakeTimeline(position=0, start=0, end=0))
    info = await src._read_session(session)
    assert info.title == "" and info.artist == "" and info.album == ""
    assert info.duration_s == 0.0 and info.position_s == 0.0
    # 位置クランプ
    assert info.effective_position_s() >= 0


async def test_props_exception_returns_defaults():
    src = GsmtcMediaSource(artwork_enabled=False)
    session = FakeSession(raise_props=True)
    info = await src._read_session(session)
    assert info.has_media is True  # セッションはある
    assert info.title == "" and info.artist == ""
    assert info.duration_s == 200.0  # timeline は取れている


async def test_no_session_returns_closed():
    src = GsmtcMediaSource(artwork_enabled=False)
    # _select_session を直接テスト
    mgr = FakeManager([], None)
    assert src._select_session(mgr, [], None) is None


def test_session_preference_prefers_windows_media_player():
    src = GsmtcMediaSource(artwork_enabled=False)
    other = FakeSession(source="Some.Other.App", status="PLAYING")
    media_player = FakeSession(source="Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic", status="PAUSED")
    chosen = src._select_session(FakeManager([other, media_player], other), [other, media_player], other)
    assert chosen is media_player


def test_session_falls_back_to_active_when_no_preferred():
    src = GsmtcMediaSource(artwork_enabled=False)
    a = FakeSession(source="A.App", status="PAUSED")
    b = FakeSession(source="B.App", status="PLAYING")
    chosen = src._select_session(FakeManager([a, b], a), [a, b], a)
    assert chosen is b  # 再生中を優先


async def test_read_current_handles_manager_failure(monkeypatch):
    src = GsmtcMediaSource(artwork_enabled=False)

    async def bad_ensure():
        raise RuntimeError("winrt missing")

    monkeypatch.setattr(src, "_ensure_manager", bad_ensure)
    info = await src.read_current()
    assert isinstance(info, object) and not info.has_media and info.status == PlaybackStatus.CLOSED


def test_changing_status_mapping():
    s = FakeSession(status="CHANGING")
    pi = s.get_playback_info()
    assert PlaybackStatus.from_winrt(pi.playback_status) == PlaybackStatus.CHANGING
