"""音量制御 VolumeControl のテスト（clamping + 例外安全 + セッションマッチ）。"""
from media_presence.media.volume import VolumeControl, _clamp01, _session_name


def test_clamp01():
    assert _clamp01(1.5) == 1.0 and _clamp01(-1) == 0.0 and _clamp01(0.3) == 0.3
    assert _clamp01("bad") == 0.0


def test_exception_safe_no_audio(monkeypatch):
    v = VolumeControl()
    # pycaw を壊す
    monkeypatch.setattr("media_presence.media.volume._pycaw_speaker", lambda: (_ for _ in ()).throw(RuntimeError("no audio")))
    # winmm も失敗
    monkeypatch.setattr(v, "_winmm_get_volume", lambda: None)
    monkeypatch.setattr(v, "_winmm_set_volume", lambda vol: False)
    assert v.get_master_volume() is None
    assert v.set_master_volume(0.5) is False
    assert v.set_muted(True) is False


def test_app_volume_matches_name(monkeypatch):
    class P:
        def __init__(self, name): self.name = name
    class Simple:
        def __init__(self): self.set_to = None
        def SetMasterVolume(self, v, _): self.set_to = v
    class Sess:
        def __init__(self, name):
            self.Process = P(name); self.SimpleAudioVolume = Simple()
    s1 = Sess("Microsoft.ZuneMusic"); s2 = Sess("SomeGame")
    v = VolumeControl()
    monkeypatch.setattr(v, "_sessions", lambda: [s1, s2])
    assert v.set_music_player_volume(0.4) is True
    assert s1.SimpleAudioVolume.set_to == 0.4
    assert s2.SimpleAudioVolume.set_to is None


def test_session_name_safe():
    class S: Process = None
    assert _session_name(S()) == ""
    assert _session_name(object()) == ""


def test_session_name_psutil_method():
    """pycaw の Process は psutil.Process で .name はメソッド。"""
    class Proc:
        def name(self): return "Microsoft.Media.Player.exe"
    class S: Process = Proc()
    assert _session_name(S()) == "Microsoft.Media.Player.exe"
