"""続きから再生 ResumeStore のテスト。"""
from media_presence.media.resume import ResumePoint, ResumeStore, track_key


def test_track_key():
    assert track_key("t", "a", "al", "src") == "t|a|al|src"
    assert track_key("", "", "", "") == "|||"


def test_save_and_load_last(tmp_path):
    p = tmp_path / "resume.json"
    s = ResumeStore(str(p))
    assert s.last() is None
    s.save_last(ResumePoint(track_key="k", title="t", artist="a", position_s=12.0, duration_s=100.0, was_playing=True))
    s2 = ResumeStore(str(p))  # 再読込
    last = s2.last()
    assert last is not None and last.title == "t" and last.position_s == 12.0
    assert s2.position_for("k") == 12.0


def test_per_track_positions_and_clear(tmp_path):
    s = ResumeStore(str(tmp_path / "r.json"))
    s.update_position("k1", 5.0); s.update_position("k2", 9.0)
    assert s.position_for("k1") == 5.0 and s.position_for("k2") == 9.0
    s.clear_position("k1"); assert s.position_for("k1") is None


def test_corrupt_safe(tmp_path):
    p = tmp_path / "r.json"; p.write_text("{bad", encoding="utf-8")
    s = ResumeStore(str(p)); assert s.last() is None and s.position_for("x") is None


def test_positions_capped(tmp_path):
    s = ResumeStore(str(tmp_path / "r.json"))
    for i in range(600):
        s.update_position(f"k{i}", 1.0)
    # 内部確認
    assert len(s._data.positions) <= 500
