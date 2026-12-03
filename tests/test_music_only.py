"""動画（YouTube 等）のタイトルを共有しないためのテスト。"""
from media_presence.discord.activity import build_activity
from media_presence.media.models import (
    MediaInfo,
    PlaybackStatus,
    PlaybackType,
    is_music_playback,
)
from tests.media.test_gsmtc import FakeManager, FakeSession


def test_is_music_playback():
    assert is_music_playback(PlaybackType.MUSIC, "Microsoft.ZuneMusic") is True
    assert is_music_playback(PlaybackType.VIDEO, "Microsoft.ZuneMusic") is False
    assert is_music_playback(PlaybackType.IMAGE, "") is False
    # UNKNOWN は音楽プレイヤーを取りこぼさないため許可
    assert is_music_playback(PlaybackType.UNKNOWN, "Some.Music.Player") is True
    # ただしブラウザ（YouTube 等）は除外
    assert is_music_playback(PlaybackType.UNKNOWN, "Google.Chrome") is False
    # Edge は AUMID に "msedge" が無いので別名も検出する
    assert is_music_playback(PlaybackType.MUSIC, "Microsoft.MicrosoftEdge_8wekyb3d8bbwe") is False
    assert is_music_playback(PlaybackType.MUSIC, "com.microsoft.emmx") is False
    # ブラウザが MUSIC と報告してきても除外
    assert is_music_playback(PlaybackType.MUSIC, "Google.Chrome") is False
    # 動画サイト名がタイトルにあれば除外
    assert is_music_playback(PlaybackType.MUSIC, "Some.Player", title="Example - YouTube") is False
    assert is_music_playback(PlaybackType.VIDEO, "Google.Chrome", music_only=False) is True


def test_media_info_is_shareable():
    music = MediaInfo(title="曲", playback_type=PlaybackType.MUSIC, status=PlaybackStatus.PLAYING, has_media=True)
    video = MediaInfo(title="動画", playback_type=PlaybackType.VIDEO, status=PlaybackStatus.PLAYING, has_media=True)
    browser = MediaInfo(title="YouTube", playback_type=PlaybackType.UNKNOWN,
                        source_app="msedge.exe", status=PlaybackStatus.PLAYING, has_media=True)
    assert music.is_shareable() is True
    assert video.is_shareable() is False
    assert browser.is_shareable() is False
    assert video.is_shareable(False) is True


def test_build_activity_drops_video():
    video = MediaInfo(title="動画タイトル", artist="誰か", playback_type=PlaybackType.VIDEO,
                      status=PlaybackStatus.PLAYING, has_media=True)
    assert build_activity(video) is None
    # ブラウザが MUSIC と報告してくる YouTube も送らない
    browser = MediaInfo(title="動画 - YouTube", playback_type=PlaybackType.MUSIC,
                        source_app="Google.Chrome", status=PlaybackStatus.PLAYING, has_media=True)
    assert build_activity(browser) is None
    # 音楽のみモードをOFFにすると従来どおりタイトルを送る
    assert build_activity(video, music_only=False) is not None


def test_session_selection_prefers_music_over_playing_video():
    from media_presence.media.gsmtc import GsmtcMediaSource

    src = GsmtcMediaSource(artwork_enabled=False, music_only=True)
    video = FakeSession(source="Google.Chrome", status="PLAYING", ptype="VIDEO")
    music = FakeSession(source="Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic",
                        status="PAUSED", ptype="MUSIC")
    chosen = src._select_session(FakeManager([video, music], video), [video, music], video)
    assert chosen is music

    # 音楽のみOFFなら従来のスコア（優先プレイヤー名が無ければ再生中が選ばれる）
    src_all = GsmtcMediaSource(artwork_enabled=False, music_only=False, preferred_player_substrings=())
    video2 = FakeSession(source="A.Video.App", status="PLAYING", ptype="VIDEO")
    music2 = FakeSession(source="B.Music.App", status="PAUSED", ptype="MUSIC")
    chosen_all = src_all._select_session(FakeManager([video2, music2], video2), [video2, music2], video2)
    assert chosen_all is video2
