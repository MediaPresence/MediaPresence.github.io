from media_presence.discord.activity import build_activity
from media_presence.media.models import MediaInfo, PlaybackStatus


def _info():
    return MediaInfo(
        title="Title", artist="Artist", album="Album", album_artist="AlbumArtist",
        track_number=2, total_tracks=10, duration_s=180.0, position_s=30.0,
        genres=["J-Pop"], is_shuffle=True, repeat_mode="list", playback_rate=1.5,
        source_app="App!Package", status=PlaybackStatus.PLAYING, has_media=True,
    )


def test_extended_template_variables():
    a = build_activity(_info(), details_template="{title}/{album_artist}/{genre}/{n}/{total}",
                       state_template="{shuffle}/{repeat}/{rate}/{remaining}")
    assert a["details"] == "Title/AlbumArtist/J-Pop/2/10"
    assert a["state"] == "ON/list/1.5/2:30"


def test_large_small_text_templates():
    a = build_activity(_info(), large_text_template="{album} - {source}",
                       small_text_template="{status} {position}",
                       small_image_key="badge")
    assert a["assets"]["large_text"] == "Album - Package"
    assert a["assets"]["small_text"] == "再生中 0:30"


def test_timestamp_options_and_activity_type():
    a = build_activity(_info(), now_ms=1000000, show_end_timestamp=False,
                       timestamp_offset_s=10, activity_type=3)
    assert a["type"] == 3
    assert a["timestamps"] == {"start": 1000000 - 30000 + 10000}
    b = build_activity(_info(), now_ms=1000000, activity_type=9)
    assert b["type"] == 2  # invalid falls back


def test_button_templates():
    buttons = [{"label": "Listen {title}", "url": "https://example.com/{artist}"}]
    a = build_activity(_info(), buttons=buttons, button_templates_enabled=True)
    assert a["buttons"] == [{"label": "Listen Title", "url": "https://example.com/Artist"}]
    b = build_activity(_info(), buttons=buttons)
    assert b["buttons"][0]["label"] == "Listen {title}"
