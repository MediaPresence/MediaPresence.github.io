"""実機 (Windows 11 + GSMTC) スモーク。`pytest -m live` で実行。

WinRT が無い環境 / セッション無しでは自動 skip。
個人情報なので曲名・アーティスト等の中身は出力しない。
"""
import pytest

from media_presence.media.gsmtc import GsmtcMediaSource

pytestmark = pytest.mark.live


async def test_live_gsmtc_read_does_not_crash():
    if not GsmtcMediaSource.is_available():
        pytest.skip("winsdk / WinRT not available")
    src = GsmtcMediaSource()
    info = await src.read_current()  # 決して例外を投げない
    # 状態のみ確認（内容は出力しない）
    assert info.status is not None
    if info.has_media:
        assert isinstance(info.title, str)
        assert isinstance(info.artist, str)
        assert isinstance(info.album, str)
        assert info.duration_s >= 0.0
        assert info.position_s >= 0.0
