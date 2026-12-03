"""PresenceController の変更検知・再送抑制・クリア・再接続。"""

from media_presence.discord.presence import PresenceController, DiscordStatus, resolve_client_id
from media_presence.media.models import MediaInfo, PlaybackStatus

NOW = 1_700_000_000.0


def mk(**kw):
    base = dict(has_media=True, status=PlaybackStatus.PLAYING, title="t", artist="a", album="al",
                duration_s=200.0, position_s=10.0, position_updated_at=NOW, captured_at=NOW)
    base.update(kw)
    return MediaInfo(**base)


class FakeIPC:
    def __init__(self):
        self.connected = True
        self.sent = []
        self.client_id = "x"

    async def send_command(self, cmd, args, **kw):
        self.sent.append((cmd, args))
        return {"cmd": cmd}

    async def connect(self):
        self.connected = True
        return True

    async def close(self, **kw):
        self.connected = False

    async def ping(self):
        pass


def make_controller(**kw):
    c = PresenceController(client_id="123", **kw)
    c._ipc = FakeIPC()  # type: ignore[assignment]
    return c


async def test_only_send_on_change():
    c = make_controller()
    await c.update(mk(), paused_label="一時停止")
    assert len(c._ipc.sent) == 1
    # 同じ状態・ほぼ同じ位置 → 再送しない
    await c.update(mk(position_s=11.0, position_updated_at=NOW + 1.0), paused_label="一時停止")
    assert len(c._ipc.sent) == 1


async def test_track_change_resends():
    c = make_controller()
    await c.update(mk())
    await c.update(mk(title="t2"))
    assert len(c._ipc.sent) == 2
    assert c._ipc.sent[-1][1]["activity"]["details"] == "t2"


async def test_seek_resends():
    c = make_controller(min_position_delta_ms=1500)
    await c.update(mk(position_s=10.0, position_updated_at=NOW))
    n = len(c._ipc.sent)
    # 位置が 1.5s 以上ズレる（シーク）→ 再送
    await c.update(mk(position_s=10.0 + 5.0, position_updated_at=NOW + 0.0))
    assert len(c._ipc.sent) > n


async def test_paused_then_playing():
    c = make_controller()
    await c.update(mk(status=PlaybackStatus.PLAYING))
    await c.update(mk(status=PlaybackStatus.PAUSED))
    assert "timestamps" not in c._ipc.sent[-1][1]["activity"]
    await c.update(mk(status=PlaybackStatus.PLAYING))
    assert "timestamps" in c._ipc.sent[-1][1]["activity"]


async def test_stopped_clears_once():
    c = make_controller()
    await c.update(mk())
    await c.clear()
    n = len(c._ipc.sent)
    assert c._ipc.sent[-1][1]["activity"] is None
    await c.clear()  # 既にクリア済み → 再送しない
    assert len(c._ipc.sent) == n


async def test_changing_ignored():
    c = make_controller()
    await c.update(mk())
    n = len(c._ipc.sent)
    await c.update(mk(status=PlaybackStatus.CHANGING, title="x"))
    assert len(c._ipc.sent) == n


async def test_not_connected_does_nothing():
    c = make_controller()
    c._ipc.connected = False  # type: ignore[attr-defined]
    await c.update(mk())
    assert c._ipc.sent == []


def test_resolve_client_id_env(monkeypatch):
    monkeypatch.setenv("MEDIAPRESENCE_DISCORD_CLIENT_ID", "999")
    assert resolve_client_id("111") == "999"
    monkeypatch.delenv("MEDIAPRESENCE_DISCORD_CLIENT_ID")
    assert resolve_client_id("111") == "111"
    assert resolve_client_id("") == ""


def test_not_configured_status():
    c = PresenceController(client_id="")
    assert c.status == DiscordStatus.NOT_CONFIGURED
