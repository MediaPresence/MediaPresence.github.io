"""歌詞 (.lrc) の読み込みと同期表示用ロジック。

- 外部サービスへは問い合わせない。ローカルの .lrc のみ。
- 複数タイムスタンプ / メタデータタグ / 日本語 UTF-8 に対応。
- 破損・文字コード違いでも落ちない（utf-8-sig → cp932 フォールバック）。
"""
from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

if TYPE_CHECKING:  # pragma: no cover
    from .media.models import MediaInfo

log = logging.getLogger(__name__)

_TIMESTAMP = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]")
_META = re.compile(r"^\[(?:ar|ti|al|by|length|offset|re|ve|author)\s*:", re.IGNORECASE)
_INVALID = re.compile(r'[\\/:*?"<>|]+')


@dataclass(frozen=True)
class LyricLine:
    time_s: float
    text: str


def _safe_name(value: str) -> str:
    return _INVALID.sub("_", (value or "").strip()).strip()[:120]


def parse_lrc(text: str) -> List[LyricLine]:
    """LRC テキスト → 時刻順の行。タイムスタンプの無い行は無視。"""
    out: List[LyricLine] = []
    if not text:
        return out
    for raw in text.replace("\r\n", "\n").split("\n"):
        stripped = raw.strip()
        if not stripped or _META.match(stripped):
            continue
        stamps = list(_TIMESTAMP.finditer(stripped))
        if not stamps:
            continue
        body = _TIMESTAMP.sub("", stripped).strip()
        if not body:
            continue
        for m in stamps:
            minutes = int(m.group(1))
            seconds = int(m.group(2))
            frac = m.group(3)
            fraction = float(f"0.{frac}") if frac else 0.0
            t = minutes * 60 + seconds + fraction
            out.append(LyricLine(time_s=round(t, 3), text=body))
    out.sort(key=lambda line: line.time_s)
    return out


def line_at(lines: List[LyricLine], position_s: float, tolerance: float = 0.15) -> Tuple[int, Optional[LyricLine]]:
    """再生位置に対応する行を返す（見つからなければ (-1, None)）。"""
    if not lines:
        return -1, None
    target = float(position_s or 0.0) + max(0.0, float(tolerance))
    lo, hi, found = 0, len(lines) - 1, -1
    while lo <= hi:
        mid = (lo + hi) // 2
        if lines[mid].time_s <= target:
            found = mid
            lo = mid + 1
        else:
            hi = mid - 1
    return (found, lines[found]) if found >= 0 else (-1, None)


class LyricsStore:
    """ローカル .lrc を探索・キャッシュする。"""

    def __init__(self, directory: str = "", explicit_file: str = "") -> None:
        self.directory = directory
        self.explicit_file = explicit_file
        self._cache: Dict[str, Tuple[float, List[LyricLine]]] = {}

    def _read(self, path: str) -> str:
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                return f.read()
        except UnicodeDecodeError:
            try:
                with open(path, "r", encoding="cp932") as f:
                    return f.read()
            except Exception:  # noqa: BLE001
                return ""
        except Exception as exc:  # noqa: BLE001
            log.debug("lyrics read failed: %s", exc)
            return ""

    def load(self, path: str) -> List[LyricLine]:
        if not path:
            return []
        try:
            mtime = os.path.getmtime(path)
            cached = self._cache.get(path)
            if cached and cached[0] == mtime:
                return cached[1]
        except OSError:
            return []
        lines = parse_lrc(self._read(path))
        self._cache[path] = (mtime, lines)
        return lines

    def find_file(self, media: "MediaInfo") -> str:
        """再生中の曲に対応する .lrc のパス（無ければ ''）。"""
        title = _safe_name(getattr(media, "title", "") or "")
        artist = _safe_name(getattr(media, "artist", "") or "")
        if not title and not artist:
            return ""
        candidates: List[str] = []
        explicit = (self.explicit_file or "").strip()
        if explicit:
            candidates.append(explicit)
        file_path = (getattr(media, "file_path", "") or "").strip()
        if file_path:
            if "://" in file_path:
                try:
                    from urllib.parse import unquote, urlparse
                    parsed = urlparse(file_path)
                    if parsed.scheme == "file":
                        file_path = unquote(parsed.path)
                except Exception:  # noqa: BLE001
                    file_path = ""
            if file_path and "://" not in file_path:
                p = Path(file_path)
                candidates.append(str(p.with_suffix(".lrc")))
                candidates.append(str(p.parent / f"{p.stem}.lrc"))
        if self.directory:
            candidates.append(os.path.join(self.directory, f"{artist} - {title}.lrc"))
            candidates.append(os.path.join(self.directory, f"{artist}_{title}.lrc"))
            candidates.append(os.path.join(self.directory, f"{title}.lrc"))
        for candidate in candidates:
            try:
                if candidate and os.path.isfile(candidate):
                    return candidate
            except Exception:  # noqa: BLE001
                continue
        return ""

    def for_media(self, media: "MediaInfo") -> List[LyricLine]:
        path = self.find_file(media)
        return self.load(path) if path else []

    def clear_cache(self) -> None:
        self._cache.clear()
