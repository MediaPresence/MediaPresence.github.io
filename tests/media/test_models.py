from media_presence.media.models import MediaInfo, PlaybackStatus, PlaybackType, clamp_text


def test_playback_status_from_winrt_names_and_ints():
    class FakeEnum:
        def __init__(self, name, value):
            self.name = name
            self.value = value

    assert PlaybackStatus.from_winrt(FakeEnum("PLAYING", 4)) == PlaybackStatus.PLAYING
    assert PlaybackStatus.from_winrt(FakeEnum("PAUSED", 5)) == PlaybackStatus.PAUSED
    assert PlaybackStatus.from_winrt(4) == PlaybackStatus.PLAYING
    assert PlaybackStatus.from_winrt(0) == PlaybackStatus.CLOSED
    assert PlaybackStatus.from_winrt("nonsense") == PlaybackStatus.STOPPED
    assert PlaybackStatus.from_winrt(None) == PlaybackStatus.STOPPED


def test_playback_type_from_winrt():
    class E:
        name = "MUSIC"; value = 1
    assert PlaybackType.from_winrt(E()) == PlaybackType.MUSIC
    assert PlaybackType.from_winrt(1) == PlaybackType.MUSIC
    assert PlaybackType.from_winrt(99) == PlaybackType.UNKNOWN
    assert PlaybackType.from_winrt(None) == PlaybackType.UNKNOWN


def test_effective_position_interpolation_and_clamp():
    info = MediaInfo(status=PlaybackStatus.PLAYING, position_s=10.0, duration_s=100.0,
                     position_updated_at=1000.0, playback_rate=1.0)
    assert info.effective_position_s(now=1005.0) == 15.0
    assert info.effective_position_s(now=2000.0) == 100.0  # clamp to duration
    # paused は補間しない
    info.status = PlaybackStatus.PAUSED
    assert info.effective_position_s(now=2000.0) == 10.0
    # 負にしない
    assert MediaInfo(status=PlaybackStatus.PLAYING, position_s=-5.0).effective_position_s(now=1.0) >= 0.0


def test_estimated_start_epoch_ms():
    info = MediaInfo(position_s=5.0, position_updated_at=100.0, captured_at=100.0)
    assert info.estimated_start_epoch_ms(now_ms=200_000) == 100_000 - 5000
    # last_updated 無し → now - position
    info2 = MediaInfo(position_s=5.0)
    assert info2.estimated_start_epoch_ms(now_ms=200_000) == 195_000


def test_duration_ms_and_fingerprint():
    info = MediaInfo(title="t", artist="a", album="al", duration_s=12.3, has_media=True,
                     status=PlaybackStatus.PLAYING)
    assert info.duration_ms == 12300
    fp = info.fingerprint()
    assert fp[1] == "t" and fp[2] == "a" and fp[3] == "al"


def test_clamp_text_truncation_and_strip():
    assert clamp_text("  hi  ") == "hi"
    assert clamp_text("x" * 200, 10) == "x" * 9 + "…"
    assert clamp_text(None) == ""
    assert clamp_text(123) == "123"
