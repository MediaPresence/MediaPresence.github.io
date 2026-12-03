from media_presence.lyrics import LyricsStore, line_at, parse_lrc
from media_presence.media.models import MediaInfo


LRC = """[ar:Artist]
[ti:Song]
[00:00.00]First line
[00:12.50]Second line
[01:03]Third line
[01:05.20][01:10.30]Repeated line
No timestamp here
"""


def test_parse_lrc():
    lines = parse_lrc(LRC)
    assert [l.text for l in lines] == ["First line", "Second line", "Third line", "Repeated line", "Repeated line"]
    assert [l.time_s for l in lines] == [0.0, 12.5, 63.0, 65.2, 70.3]


def test_line_at():
    lines = parse_lrc(LRC)
    assert line_at(lines, 0)[1].text == "First line"
    assert line_at(lines, 13)[1].text == "Second line"
    assert line_at(lines, 64)[1].text == "Third line"
    assert line_at(lines, 66)[1].text == "Repeated line"
    idx, line = line_at(lines, -5)
    assert idx == -1 and line is None
    assert line_at([], 1) == (-1, None)


def test_find_file_by_title_and_artist(tmp_path):
    d = tmp_path / "lyrics"
    d.mkdir()
    (d / "Artist - Song.lrc").write_text(LRC, encoding="utf-8")
    store = LyricsStore(str(d))
    media = MediaInfo(title="Song", artist="Artist")
    assert store.find_file(media).endswith("Artist - Song.lrc")
    lines = store.for_media(media)
    assert len(lines) == 5


def test_find_file_next_to_media(tmp_path):
    media_file = tmp_path / "track.mp3"
    media_file.write_bytes(b"x")
    (tmp_path / "track.lrc").write_text("[00:01.00]Hi", encoding="cp932")
    store = LyricsStore(str(tmp_path / "none"))
    media = MediaInfo(title="Something", artist="Someone", file_path=str(media_file))
    assert store.find_file(media).endswith("track.lrc")
    assert store.for_media(media)[0].text == "Hi"


def test_explicit_file_and_cache(tmp_path):
    p = tmp_path / "custom.lrc"
    p.write_text("[00:05.00]Hello", encoding="utf-8")
    store = LyricsStore(str(tmp_path), explicit_file=str(p))
    media = MediaInfo(title="X", artist="Y")
    assert store.find_file(media) == str(p)
    assert store.for_media(media)[0].text == "Hello"
    p.write_text("[00:06.00]Changed", encoding="utf-8")
    store.clear_cache()
    assert store.for_media(media)[0].time_s == 6.0
