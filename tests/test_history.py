import csv
import os
import time

from media_presence.history import (
    HistoryStore,
    PlayRecord,
    format_duration,
    is_listen_worthy,
)


def _rec(title="Song", artist="Artist", key="k1", listened=100.0, completed=True, at=None):
    at = at or time.time()
    return PlayRecord(
        track_key=key, title=title, artist=artist, album="Album", source_app="Player",
        started_at=at - listened, ended_at=at, duration_s=200.0,
        completed=completed,
    )


def test_add_recent_and_stats(tmp_path):
    store = HistoryStore(str(tmp_path / "history.json"))
    store.add(_rec("A", "Artist", "a", 100))
    store.add(_rec("B", "Artist", "b", 60, completed=False))
    store.add(_rec("A", "Artist", "a", 120))

    assert len(store.all()) == 3
    recent = store.recent(2)
    assert len(recent) == 2
    assert recent[0].title == "A"  # newest first

    stats = store.stats()
    assert stats["total_plays"] == 3
    assert stats["unique_tracks"] == 2
    assert stats["unique_artists"] == 1
    assert stats["completed"] == 2
    assert stats["total_listened_s"] == 280.0
    assert stats["top_tracks"][0]["count"] == 2
    assert stats["top_artists"][0]["artist"] == "Artist"
    assert stats["by_day"]


def test_persist_and_corrupt(tmp_path):
    p = str(tmp_path / "history.json")
    store = HistoryStore(p)
    store.add(_rec())
    assert len(HistoryStore(p).all()) == 1

    with open(p, "w", encoding="utf-8") as f:
        f.write("{broken json")
    assert HistoryStore(p).all() == []


def test_prune(tmp_path):
    store = HistoryStore(str(tmp_path / "h.json"), max_records=100)
    for i in range(150):
        store.add(_rec(f"T{i}", key=f"k{i}"))
    assert len(store.all()) == 100
    assert store.all()[0].title == "T50"


def test_clear_and_export(tmp_path):
    p = str(tmp_path / "h.json")
    store = HistoryStore(p)
    store.add(_rec("曲", "アーティスト"))
    out = str(tmp_path / "h.csv")
    assert store.export_csv(out)
    with open(out, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert rows[0]["title"] == "曲"
    assert store.clear() == 1
    assert store.all() == []


def test_listen_worthy_and_format():
    assert is_listen_worthy(31, 300)
    assert is_listen_worthy(10, 20, min_s=30, min_percent=50)
    assert not is_listen_worthy(5, 300)
    assert format_duration(3725) == "1時間2分"
    assert format_duration(65) == "1分5秒"
