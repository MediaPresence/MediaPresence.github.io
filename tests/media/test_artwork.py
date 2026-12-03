"""アルバムジャケット抽出の個別テスト。"""
import pytest

from media_presence.media import artwork as artwork_mod
from media_presence.media.artwork import (
    ArtworkCache,
    detect_image_format,
    extract_artwork,
    sha256_key,
)

# 最小 PNG (1x1) バイト
PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c626001000000ffff03000006000557bfabd40000000049454e44ae426082"
)
JPEG_MIN = bytes.fromhex("ffd8ffe000104a46494600010100000100010000ffd9")
GIF_MIN = b"GIF89a" + b"\x00" * 10
BMP_MIN = b"BM" + b"\x00" * 20
WEBP_MIN = b"RIFF" + (4).to_bytes(4, "little") + b"WEBP" + b"\x00" * 4


def test_detect_image_format():
    assert detect_image_format(PNG_1PX) == ("image/png", "png")
    assert detect_image_format(JPEG_MIN) == ("image/jpeg", "jpg")
    assert detect_image_format(GIF_MIN)[0] == "image/gif"
    assert detect_image_format(BMP_MIN) == ("image/bmp", "bmp")
    assert detect_image_format(WEBP_MIN) == ("image/webp", "webp")
    assert detect_image_format(b"not an image") is None
    assert detect_image_format(b"") is None


def test_sha256_key_stable():
    assert sha256_key(b"abc") == sha256_key(b"abc")
    assert sha256_key(b"abc") != sha256_key(b"abd")


def test_artwork_cache_store(tmp_path):
    cache = ArtworkCache(directory=str(tmp_path / "art"))
    key = sha256_key(PNG_1PX)
    p = cache.store(PNG_1PX, "image/png", "png", key)
    assert p is not None
    with open(p, "rb") as f:
        assert f.read() == PNG_1PX
    assert cache.store(PNG_1PX, "image/png", "png", key) == p


class FakeStream:
    def __init__(self, data, content_type="image/png"):
        self.data = data
        self.size = len(data)
        self.content_type = content_type
        self.closed = False

    def close(self):
        self.closed = True


class FakeThumbnail:
    def __init__(self, stream=None, raise_on_open=False):
        self._stream = stream
        self._raise = raise_on_open

    async def open_read_async(self):
        if self._raise:
            raise RuntimeError("open failed")
        return self._stream


@pytest.fixture
def patch_read(monkeypatch):
    """_read_stream_bytes を差し替えて WinRT DataReader 依存を排除。"""
    captured = {}

    async def fake_read(stream, size):
        data = getattr(stream, "data", b"")
        captured["size"] = size
        return bytes(data[:size]) if data else None

    monkeypatch.setattr(artwork_mod, "_read_stream_bytes", fake_read)
    return captured


async def test_extract_artwork_success(tmp_path, patch_read):
    stream = FakeStream(PNG_1PX)
    cache = ArtworkCache(directory=str(tmp_path / "c"))
    art = await extract_artwork(FakeThumbnail(stream), cache=cache)
    assert art is not None
    assert art.data == PNG_1PX
    assert art.mime == "image/png" and art.extension == "png"
    assert art.cache_key == sha256_key(PNG_1PX)
    assert art.path is not None
    assert stream.closed is True


async def test_extract_artwork_none_and_empty(patch_read):
    assert await extract_artwork(None) is None
    assert await extract_artwork(FakeThumbnail(FakeStream(b""))) is None
    assert await extract_artwork(FakeThumbnail(None)) is None
    assert await extract_artwork(FakeThumbnail(stream=None, raise_on_open=True)) is None


async def test_extract_artwork_size_limit(patch_read):
    big = PNG_1PX + b"\x00" * (9 * 1024 * 1024)
    stream = FakeStream(big)
    assert await extract_artwork(FakeThumbnail(stream), max_bytes=1024) is None
    assert stream.closed is True


async def test_extract_artwork_unknown_format_still_returns(patch_read):
    stream = FakeStream(b"\x00\x01\x02\x03random", content_type="image/png")
    art = await extract_artwork(FakeThumbnail(stream))
    assert art is not None  # 例外にしない


async def test_extract_artwork_read_failure_safe(monkeypatch):
    async def none_read(stream, size):
        return None
    monkeypatch.setattr(artwork_mod, "_read_stream_bytes", none_read)
    art = await extract_artwork(FakeThumbnail(FakeStream(PNG_1PX)))
    assert art is None
