"""再生履歴・統計。すべて **端末内の JSON** に保存し、外部通信はしない。

- 曲が変わった/停止した時点で `PlayRecord` を 1 件追加。
- 短すぎる再生（既定 30 秒未満かつ 50% 未満）はノイズとして除外。
- 件数上限で自動trim。壊れたJSON/欠損でも安全に起動。
- ログには曲情報を出さない（呼び出し側も同様）。
"""
from __future__ import annotations

import csv
import json
import logging
import os
import tempfile
import threading
import time
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Any

log = logging.getLogger(__name__)

HISTORY_FILENAME = "history.json"


@dataclass
class PlayRecord:
    track_key: str = ""
    title: str = ""
    artist: str = ""
    album: str = ""
    source_app: str = ""
    started_at: float = 0.0
    ended_at: float = 0.0
    duration_s: float = 0.0
    completed: bool = False
    playback_type: str = ""

    @property
    def listened_s(self) -> float:
        return max(0.0, float(self.ended_at or 0.0) - float(self.started_at or 0.0))

    @classmethod
    def from_dict(cls, data: Any) -> "PlayRecord | None":
        if not isinstance(data, dict):
            return None
        rec = cls()
        for k in rec.__dataclass_fields__:
            v = data.get(k)
            try:
                if k in ("started_at", "ended_at", "duration_s"):
                    setattr(rec, k, float(v or 0.0))
                elif k == "completed":
                    setattr(rec, k, bool(v))
                else:
                    setattr(rec, k, str(v or ""))
            except (TypeError, ValueError):
                pass
        return rec


class HistoryStore:
    """スレッドセーフな履歴ストア。読み書きはアトミック。"""

    def __init__(self, path: str, max_records: int = 5000) -> None:
        self.path = path
        self.max_records = max(100, int(max_records or 5000))
        self._lock = threading.RLock()
        self._records: list[PlayRecord] = self._load()

    # ---- 永続化 ----
    def _load(self) -> list[PlayRecord]:
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            items = raw.get("records", []) if isinstance(raw, dict) else []
            out: list[PlayRecord] = []
            if isinstance(items, list):
                for item in items:
                    rec = PlayRecord.from_dict(item)
                    if rec is not None:
                        out.append(rec)
            return out[-self.max_records:]
        except FileNotFoundError:
            return []
        except Exception as exc:  # noqa: BLE001
            log.debug("history load failed: %s", exc)
            return []

    def _save(self) -> None:
        try:
            directory = os.path.dirname(self.path) or "."
            os.makedirs(directory, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".hist_", dir=directory)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump({"version": 1, "records": [asdict(r) for r in self._records]},
                              f, ensure_ascii=False)
                os.replace(tmp, self.path)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
        except Exception as exc:  # noqa: BLE001
            log.debug("history save failed: %s", exc)

    # ---- 操作 ----
    def add(self, record: PlayRecord) -> None:
        if not record.title and not record.artist:
            return
        with self._lock:
            self._records.append(record)
            if len(self._records) > self.max_records:
                del self._records[: len(self._records) - self.max_records]
            self._save()

    def all(self) -> list[PlayRecord]:
        with self._lock:
            return list(self._records)

    def recent(self, limit: int = 20) -> list[PlayRecord]:
        limit = max(0, int(limit))
        with self._lock:
            return list(self._records[-limit:])[::-1]

    def clear(self) -> int:
        with self._lock:
            n = len(self._records)
            self._records.clear()
            self._save()
            return n

    def export_csv(self, path: str) -> bool:
        try:
            with self._lock:
                rows = [asdict(r) for r in self._records]
            directory = os.path.dirname(path) or "."
            os.makedirs(directory, exist_ok=True)
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(PlayRecord.__dataclass_fields__))
                writer.writeheader()
                writer.writerows(rows)
            return True
        except Exception as exc:  # noqa: BLE001
            log.debug("history export failed: %s", exc)
            return False

    # ---- 統計 ----
    def stats(self, *, top_n: int = 5) -> dict[str, Any]:
        with self._lock:
            records = list(self._records)
        count = len(records)
        listened = sum(r.listened_s for r in records)
        tracks: Counter[str] = Counter()
        track_listened: dict[str, float] = defaultdict(float)
        track_labels: dict[str, str] = {}
        artists: Counter[str] = Counter()
        artist_listened: dict[str, float] = defaultdict(float)
        by_day: Counter[str] = Counter()

        for r in records:
            key = r.track_key or f"{r.title}|{r.artist}|{r.album}"
            if key:
                tracks[key] += 1
                track_listened[key] += r.listened_s
                track_labels.setdefault(key, " — ".join(p for p in (r.title, r.artist) if p))
            if r.artist:
                artists[r.artist] += 1
                artist_listened[r.artist] += r.listened_s
            if r.started_at:
                try:
                    day = datetime.fromtimestamp(r.started_at).date().isoformat()
                    by_day[day] += 1
                except (ValueError, OSError, OverflowError):
                    pass

        top_tracks = [
            {
                "key": k,
                "label": track_labels.get(k, k),
                "count": n,
                "listened_s": round(track_listened.get(k, 0.0), 1),
            }
            for k, n in tracks.most_common(max(0, top_n))
        ]
        top_artists = [
            {"artist": a, "count": n, "listened_s": round(artist_listened.get(a, 0.0), 1)}
            for a, n in artists.most_common(max(0, top_n))
        ]
        days = [
            {"date": d, "count": n}
            for d, n in sorted(by_day.items())[-30:]
        ]
        return {
            "total_plays": count,
            "total_listened_s": round(listened, 1),
            "unique_tracks": len(tracks),
            "unique_artists": len(artists),
            "completed": sum(1 for r in records if r.completed),
            "last_played_at": records[-1].ended_at if records else 0.0,
            "top_tracks": top_tracks,
            "top_artists": top_artists,
            "by_day": days,
        }


def format_duration(seconds: float) -> str:
    """履歴表示用の長さ（例: 3時間12分 / 45分 / 12秒）。"""
    s = int(max(0.0, float(seconds or 0.0)))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h:
        return f"{h}時間{m}分"
    if m:
        return f"{m}分{sec}秒"
    return f"{sec}秒"


def is_listen_worthy(listened_s: float, duration_s: float, min_s: int = 30, min_percent: int = 50) -> bool:
    """短すぎる再生を履歴に入れるか。"""
    listened_s = max(0.0, float(listened_s or 0.0))
    duration_s = max(0.0, float(duration_s or 0.0))
    if listened_s >= max(0.0, float(min_s or 0.0)):
        return True
    if duration_s > 0 and listened_s / duration_s * 100.0 >= max(0.0, float(min_percent or 0.0)):
        return True
    return False
