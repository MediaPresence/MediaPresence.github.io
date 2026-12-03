"""GSMTC 再生制御（PlaybackControl）のテスト。"""
import pytest

from media_presence.media.control import PlaybackControl, RepeatMode


class FakeControls:
    is_play_enabled = True
    is_pause_enabled = True
    is_play_pause_toggle_enabled = True
    is_stop_enabled = True
    is_next_enabled = True
    is_previous_enabled = True
    is_playback_position_enabled = True
    is_shuffle_enabled = True
    is_repeat_enabled = True
    is_playback_rate_enabled = True


class FakePlaybackInfo:
    controls = FakeControls()


class FakeSession:
    def __init__(self):
        self.calls = []
    def get_playback_info(self): return FakePlaybackInfo()
    async def try_play_async(self): self.calls.append("play"); return True
    async def try_pause_async(self): self.calls.append("pause"); return True
    async def try_toggle_play_pause_async(self): self.calls.append("toggle"); return True
    async def try_stop_async(self): self.calls.append("stop"); return True
    async def try_skip_next_async(self): self.calls.append("next"); return True
    async def try_skip_previous_async(self): self.calls.append("prev"); return True
    async def try_change_playback_position_async(self, ts): self.calls.append(("seek", ts.total_seconds())); return True
    async def try_change_shuffle_active_async(self, a): self.calls.append(("shuffle", a)); return True
    async def try_change_playback_rate_async(self, r): self.calls.append(("rate", r)); return True


class FakeSource:
    def __init__(self, session): self._s = session
    async def _ensure_manager(self): return object()
    def _select_session(self, manager, sessions, current): return self._s


async def test_controls_invoke():
    s = FakeSession()
    c = PlaybackControl(FakeSource(s))
    assert await c.play() is True
    assert await c.pause() is True
    assert await c.toggle_play_pause() is True
    assert await c.stop() is True
    assert await c.next() is True
    assert await c.previous() is True
    assert await c.seek_to_seconds(12.5) is True
    assert await c.set_shuffle(True) is True
    assert await c.set_playback_rate(1.5) is True
    assert "play" in s.calls and ("seek", 12.5) in s.calls and ("rate", 1.5) in s.calls


async def test_no_session_safe():
    c = PlaybackControl(FakeSource(None))
    assert await c.play() is False
    assert await c.next() is False


async def test_method_missing_safe():
    class Bare:
        def get_playback_info(self): return FakePlaybackInfo()
    c = PlaybackControl(FakeSource(Bare()))
    assert await c.play() is False  # try_play_async 無し → no-op


async def test_exception_safe():
    class Boom(FakeSession):
        async def try_play_async(self): raise RuntimeError("boom")
    c = PlaybackControl(FakeSource(Boom()))
    assert await c.play() is False


def test_repeat_mode_enum():
    assert RepeatMode.NONE.value == "none"
    assert RepeatMode.TRACK.value == "track"
    assert RepeatMode.LIST.value == "list"


async def test_seek_negative_clamped():
    s = FakeSession(); c = PlaybackControl(FakeSource(s))
    await c.seek_to_seconds(-5)
    assert ("seek", 0.0) in s.calls
