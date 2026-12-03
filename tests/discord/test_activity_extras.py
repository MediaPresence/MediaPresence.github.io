"""Discord 追加表示オプションのテスト。"""
from media_presence.discord.activity import build_activity, _clean_buttons
from media_presence.media.models import MediaInfo, PlaybackStatus

NOW = 1_700_000_000_000


def playing(**kw):
    base = dict(has_media=True, status=PlaybackStatus.PLAYING, title="t", artist="a", album="al",
                track_number=3, total_tracks=12, duration_s=100.0, position_s=1.0,
                position_updated_at=NOW / 1000.0, captured_at=NOW / 1000.0)
    base.update(kw)
    return MediaInfo(**base)


def test_buttons_validation():
    btns = [
        {"label": "Open", "url": "https://example.com"},
        {"label": "", "url": "https://x"},            # label空 → 除外
        {"label": "bad", "url": "ftp://x"},           # 非http → 除外
        {"label": "noul"},                            # url無し → 除外
        {"label": "Third", "url": "http://y"},        # 3つ目 → 最大2で除外
        "notadict",
    ]
    out = _clean_buttons(btns)
    assert len(out) == 2
    assert out[0] == {"label": "Open", "url": "https://example.com"}
    assert out[1]["url"] == "http://y"
    # ラベル長制限
    assert len(_clean_buttons([{"label": "x" * 99, "url": "https://a"}])[0]["label"]) <= 32


def test_buttons_in_activity():
    a = build_activity(playing(), buttons=[{"label": "GitHub", "url": "https://github.com"}], now_ms=NOW)
    assert a["buttons"] == [{"label": "GitHub", "url": "https://github.com"}]


def test_small_image_and_text():
    a = build_activity(playing(), small_image_key="paused_icon", small_text="x", now_ms=NOW)
    assert a["assets"]["small_image"] == "paused_icon"
    assert a["assets"]["small_text"] == "x"


def test_small_text_paused_default():
    a = build_activity(playing(status=PlaybackStatus.PAUSED), small_image_key="ic", paused_label="一時停止", now_ms=NOW)
    assert a["assets"]["small_image"] == "ic"
    assert a["assets"]["small_text"] == "一時停止"


def test_status_display_type():
    a = build_activity(playing(), status_display_type=2, now_ms=NOW)
    assert a["status_display_type"] == 2


def test_show_artist_album_toggles():
    a = build_activity(playing(), show_artist=False, show_album=False, now_ms=NOW)
    assert "a" not in (a.get("state") or "")
    assert a["assets"].get("large_text") == "t"  # large_text=title fallback


def test_show_track_number():
    a = build_activity(playing(), show_track_number=True, now_ms=NOW)
    assert "3/12" in a["details"]
