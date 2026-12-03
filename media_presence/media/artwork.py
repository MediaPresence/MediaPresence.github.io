"""アルバムジャケット（GSMTC サムネイル）の抽出とローカルキャッシュ。

- WinRT `RandomAccessStreamReference` → バイト列
- マジックバイトで形式判定（拡張子/ContentType に頼らない）
- サイズ上限、例外は握りつぶす（アプリを落とさない）
- sha256 キーで `%APPDATA%/MediaPresence/cache/artwork` にアトミック保存
- **外部送信は行わない。** 端末内キャッシュのみ。
"""
from __future__ import annotations

import hashlib
import logging
import os
import tempfile
from dataclasses import dataclass

from .models import Artwork

log = logging.getLogger(__name__)

DEFAULT_MAX_BYTES = 8 * 1024 * 1024  # 8 MiB

# (signature, offset, mime, extension)
_MAGIC_SIGNATURES: tuple[tuple[bytes, int, str, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", 0, "image/png", "png"),
    (b"\xff\xd8\xff", 0, "image/jpeg", "jpg"),
    (b"GIF87a", 0, "image/gif", "gif"),
    (b"GIF89a", 0, "image/gif", "gif"),
    (b"BM", 0, "image/bmp", "bmp"),
    (b"II*\x00", 0, "image/tiff", "tif"),
    (b"MM\x00*", 0, "image/tiff", "tif"),
    (b"\x00\x00\x01\x00", 0, "image/x-icon", "ico"),
    (b"WEBP", 8, "image/webp", "webp"),  # RIFF....WEBP
)

_MIME_BY_EXT = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".gif": "image/gif", ".bmp": "image/bmp", ".tif": "image/tiff",
    ".tiff": "image/tiff", ".ico": "image/x-icon", ".webp": "image/webp",
}


def detect_image_format(data: bytes) -> tuple[str, str] | None:
    """マジックバイトから (mime, extension) を返す。不明なら None。"""
    if not data:
        return None
    # WEBP: 'RIFF' + size + 'WEBP'
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ("image/webp", "webp")
    for sig, offset, mime, ext in _MAGIC_SIGNATURES:
        if len(data) >= offset + len(sig) and data[offset:offset + len(sig)] == sig:
            return (mime, ext)
    return None


def sha256_key(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(slots=True)
class ArtworkCache:
    """ローカルキャッシュディレクトリへの保存。"""

    directory: str

    def store(self, data: bytes, mime: str, extension: str, cache_key: str) -> str | None:
        try:
            os.makedirs(self.directory, exist_ok=True)
            safe_ext = "".join(c for c in extension.lower() if c.isalnum()) or "bin"
            final_path = os.path.join(self.directory, f"{cache_key}.{safe_ext}")
            if os.path.exists(final_path):
                return final_path
            fd, tmp = tempfile.mkstemp(prefix=".tmp_", dir=self.directory)
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(data)
                os.replace(tmp, final_path)  # アトミック
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
            return final_path
        except Exception as exc:  # noqa: BLE001 - キャッシュ失敗は致命ではない
            log.debug("artwork cache store failed: %s", exc)
            return None


async def extract_artwork(
    thumbnail: object,
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    cache: ArtworkCache | None = None,
) -> Artwork | None:
    """GSMTC の `thumbnail` から `Artwork` を抽出。失敗時は None。決して例外を投げない。"""
    if thumbnail is None:
        return None
    try:
        stream = await thumbnail.open_read_async()  # type: ignore[attr-defined]
    except Exception as exc:  # noqa: BLE001
        log.debug("artwork open_read_async failed: %s", exc)
        return None
    if stream is None:
        return None
    try:
        size = int(getattr(stream, "size", 0) or 0)
    except (TypeError, ValueError):
        size = 0
    if size <= 0 or size > max_bytes:
        try:
            stream.close()
        except Exception:  # noqa: BLE001
            pass
        return None

    data = await _read_stream_bytes(stream, size)
    try:
        stream.close()
    except Exception:  # noqa: BLE001
        pass
    if not data:
        return None

    detected = detect_image_format(data)
    if detected is not None:
        mime, extension = detected
    else:
        # マジック不明でも ContentType をヒントに、最後は汎用に
        content_type = (getattr(stream, "content_type", "") or "").lower().strip()
        mime = content_type if content_type.startswith("image/") else "application/octet-stream"
        extension = _ext_for_mime(mime)

    key = sha256_key(data)
    path = None
    if cache is not None:
        path = cache.store(data, mime, extension, key)

    return Artwork(data=data, mime=mime, extension=extension, cache_key=key, path=path)


async def _read_stream_bytes(stream: object, size: int) -> bytes | None:
    """`IRandomAccessStream` から `size` バイトを読む。失敗時 None。"""
    reader = None
    try:
        from winsdk.windows.storage.streams import DataReader

        reader = DataReader(stream)  # type: ignore[arg-type]
        await reader.load_async(size)
        buf = bytearray(size)
        reader.read_bytes(buf)
        return bytes(buf)
    except Exception as exc:  # noqa: BLE001
        log.debug("artwork read_bytes failed: %s", exc)
        return None
    finally:
        if reader is not None:
            try:
                reader.detach_stream()
            except Exception:  # noqa: BLE001
                pass


def _ext_for_mime(mime: str) -> str:
    for ext, m in _MIME_BY_EXT.items():
        if m == mime:
            return ext.lstrip(".")
    return "bin"
