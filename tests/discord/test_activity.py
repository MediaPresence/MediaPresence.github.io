"""Discord Activity 生成の個別テスト。"""
import json

from media_presence.discord.activity import build_activity
from media_presence.media.models import Artwork, MediaInfo, PlaybackStatus

NOW_MS = 1_700_000_000_000


def playing(**kw):
    base = dict(
        has_media=True, status=PlaybackStatus.PLAYING, title="曲名", artist="アーティスト",
        album="アルバム", duration_s=200.0, position_s=10.0, position_updated_at=NOW_MS / 1000.0,
        captured_at=NOW_MS / 1000.0,
    )
    base.update(kw)
    return MediaInfo(**base)


def test_playing_basic_fields_and_type_listening():
    a = build_activity(playing(), now_ms=NOW_MS)
    assert a is not None
    assert a["type"] == 2  # Listening
    assert a["name"] == "MediaPresence"
    assert a["details"] == "曲名"          # 日本語OK
    assert a["state"] == "アーティスト"
    assert a["assets"]["large_text"] == "アルバム"
    assert a["instance"] is False
    # JSON シリアライズ可能 + UTF-8
    json.dumps(a, ensure_ascii=False)


def test_timestamps_ms_start_end():
    a = build_activity(playing(position_s=10.0, duration_s=200.0, position_updated_at=NOW_MS / 1000.0), now_ms=NOW_MS)
    ts = a["timestamps"]
    assert ts["start"] == NOW_MS - 10_000
    assert ts["end"] == ts["start"] + 200_000
    # ミリ秒単位であること（曲長が 200s=200000ms になる）
    assert ts["end"] - ts["start"] == 200_000


def test_paused_removes_timestamps_and_marks():
    a = build_activity(playing(status=PlaybackStatus.PAUSED), now_ms=NOW_MS, paused_label="一時停止")
    assert "timestamps" not in a
    assert "一時停止" in a["state"]
    assert "アーティスト" in a["state"]  # アーティスト保持


def test_paused_without_artist():
    a = build_activity(playing(status=PlaybackStatus.PAUSED, artist=""), now_ms=NOW_MS, paused_label="Paused")
    assert a["state"] == "Paused"


def test_stopped_clears_presence():
    assert build_activity(playing(status=PlaybackStatus.STOPPED), now_ms=NOW_MS) is None
    assert build_activity(playing(status=PlaybackStatus.CLOSED), now_ms=NOW_MS) is None
    assert build_activity(playing(status=PlaybackStatus.OPENED), now_ms=NOW_MS) is None
    assert build_activity(MediaInfo(has_media=False, status=PlaybackStatus.PLAYING), now_ms=NOW_MS) is None


def test_stopped_minimal_when_enabled():
    a = build_activity(playing(status=PlaybackStatus.STOPPED), now_ms=NOW_MS, presence_when_stopped=True, stopped_label="停止")
    assert a is not None and a["state"] == "停止" and "timestamps" not in a


def test_empty_fields_omitted_and_truncated():
    a = build_activity(playing(title="", artist="", album=""), now_ms=NOW_MS)
    assert "details" not in a
    assert "state" not in a
    assert "assets" not in a or "large_text" not in a.get("assets", {})
    long_title = "あ" * 300
    a2 = build_activity(playing(title=long_title), now_ms=NOW_MS)
    assert len(a2["details"]) <= 128


def test_duration_zero_no_end():
    a = build_activity(playing(duration_s=0.0), now_ms=NOW_MS)
    assert "end" not in a["timestamps"]
    assert "start" in a["timestamps"]


def test_artwork_large_image_priority(tmp_path):
    art = Artwork(data=b"x", cache_key="k", mime="image/png", extension="png", url="https://example.com/a.png")
    a = build_activity(playing(artwork=art), artwork_asset_key="music", now_ms=NOW_MS)
    assert a["assets"]["large_image"] == "https://example.com/a.png"  # 公開URL優先

    art2 = Artwork(data=b"x", cache_key="k", mime="image/png", extension="png")  # URL無し
    a2 = build_activity(playing(artwork=art2), artwork_asset_key="music", now_ms=NOW_MS)
    assert a2["assets"]["large_image"] == "music"  # 登録アセット

    a3 = build_activity(playing(artwork=art2), artwork_asset_key="", now_ms=NOW_MS)
    assert "large_image" not in a3.get("assets", {})  # ローカル画像は送れない

    a4 = build_activity(playing(artwork=art), artwork_asset_key="music", artwork_enabled=False, now_ms=NOW_MS)
    assert "large_image" not in a4.get("assets", {})
