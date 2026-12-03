"""続きから再生（ResumeStore）。

- 直近の再生状態（ソース/曲/位置/内蔵URI）を `%APPDATA%/MediaPresence/resume.json` に保存。
- 曲ごとの最終位置も保持（`positions`）。
- **ローカルのみ・外部送信なし・ログに記録しない。** 個人情報は外部へ出さない。
- 壊れたJSON/欠損でも安全。
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import asdict, dataclass, field

log = logging.getLogger(__name__)

RESUME_FILENAME = "resume.json"


def track_key(title: str, artist: str, album: str, source_app: str = "") -> str:
    return "|".join([(title or "").strip(), (artist or "").strip(), (album or "").strip(), (source_app or "").strip()])


@dataclass
class ResumePoint:
    track_key: str = ""
    title: str = ""
    artist: str = ""
    album: str = ""
    source_app: str = ""
    position_s: float = 0.0
    duration_s: float = 0.0
    saved_at: float = 0.0
    builtin_uri: str | None = None          # 内蔵プレイヤーで開いていたURI
    was_playing: bool = False


@dataclass
class ResumeData:
    last: ResumePoint | None = None
    positions: dict[str, float] = field(default_factory=dict)  # track_key -> position_s


class ResumeStore:
    def __init__(self, path: str) -> None:
        self.path = path
        self._data = self._load()

    # ---- 永続化 ----
    def _load(self) -> ResumeData:
        try:
            with open(self.path, encoding="utf-8") as f:
                raw = json.load(f)
            last = raw.get("last")
            lp = ResumePoint(**last) if isinstance(last, dict) else None
            positions = raw.get("positions") or {}
            positions = {str(k): float(v) for k, v in positions.items() if isinstance(v, (int, float))}
            return ResumeData(last=lp, positions=positions)
        except FileNotFoundError:
            return ResumeData()
        except Exception as exc:  # noqa: BLE001
            log.debug("resume load failed: %s", exc)
            return ResumeData()

    def _save(self) -> None:
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            payload = {"last": asdict(self._data.last) if self._data.last else None, "positions": self._data.positions}
            fd, tmp = tempfile.mkstemp(prefix=".resume_", dir=os.path.dirname(self.path) or ".")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(payload, f, ensure_ascii=False)
                os.replace(tmp, self.path)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
        except Exception as exc:  # noqa: BLE001
            log.debug("resume save failed: %s", exc)

    # ---- 操作 ----
    def save_last(self, point: ResumePoint) -> None:
        self._data.last = point
        if point.track_key and point.position_s > 0:
            self._data.positions[point.track_key] = max(0.0, point.position_s)
            self._trim()
        self._save()

    def _trim(self) -> None:
        if len(self._data.positions) > 500:
            for k in list(self._data.positions)[: len(self._data.positions) - 500]:
                self._data.positions.pop(k, None)

    def update_position(self, key: str, position_s: float) -> None:
        if not key:
            return
        self._data.positions[key] = max(0.0, float(position_s))
        self._trim()
        self._save()

    def clear_position(self, key: str) -> None:
        if self._data.positions.pop(key, None) is not None:
            self._save()

    def last(self) -> ResumePoint | None:
        return self._data.last

    def position_for(self, key: str) -> float | None:
        return self._data.positions.get(key)
