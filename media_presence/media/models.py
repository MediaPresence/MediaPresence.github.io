"""メディア情報のデータモデル。すべてのフィールドは欠損しても安全。"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum


class PlaybackStatus(str, Enum):
    """GSMTC `GlobalSystemMediaTransportControlsSessionPlaybackStatus` に対応。"""

    CLOSED = "closed"        # 0
    OPENED = "opened"        # 1
    CHANGING = "changing"    # 2
    STOPPED = "stopped"      # 3
    PLAYING = "playing"      # 4
    PAUSED = "paused"        # 5

    @classmethod
    def from_winrt(cls, value: object) -> "PlaybackStatus":
        """WinRT 列挙値を堅牢に変換する（未知値は STOPPED）。"""
        if isinstance(value, cls):
            return value
        # winsdk の列挙は .name（大文字）/.value（数値）を持つ
        name = getattr(value, "name", None)
        if isinstance(name, str):
            try:
                return cls[name.upper()]
            except KeyError:
                pass
        try:
            num = int(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return cls.STOPPED
        return _WINRT_STATUS_BY_INT.get(num, cls.STOPPED)

    @property
    def is_active(self) -> bool:
        """プレゼンスを出すべき（実質的にメディアが載っている）状態か。"""
        return self in (PlaybackStatus.PLAYING, PlaybackStatus.PAUSED)


# Windows SDK の数値（CLOSED=0, OPENED=1, CHANGING=2, STOPPED=3, PLAYING=4, PAUSED=5）
_WINRT_STATUS_BY_INT = {
    0: PlaybackStatus.CLOSED,
    1: PlaybackStatus.OPENED,
    2: PlaybackStatus.CHANGING,
    3: PlaybackStatus.STOPPED,
    4: PlaybackStatus.PLAYING,
    5: PlaybackStatus.PAUSED,
}


class PlaybackType(str, Enum):
    UNKNOWN = "unknown"   # 0
    MUSIC = "music"       # 1
    VIDEO = "video"       # 2
    IMAGE = "image"       # 3

    @classmethod
    def from_winrt(cls, value: object) -> "PlaybackType":
        if isinstance(value, cls):
            return value
        name = getattr(value, "name", None)
        if isinstance(name, str):
            try:
                return cls[name.upper()]
            except KeyError:
                pass
        try:
            num = int(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return cls.UNKNOWN
        return {0: cls.UNKNOWN, 1: cls.MUSIC, 2: cls.VIDEO, 3: cls.IMAGE}.get(num, cls.UNKNOWN)


# ブラウザの GSMTC セッションは YouTube 等の動画が多く、
# 種別が UNKNOWN になるプレイヤーもあるため、音楽のみモードでは除外する。
# Edge の AUMID は `Microsoft.MicrosoftEdge...` / `com.microsoft.emmx` なので
# `msedge` だけでは取りこぼす点に注意。
BROWSER_SOURCE_SUBSTRINGS = (
    "chrome", "chromium", "microsoftedge", "msedge", "emmx", "edge",
    "firefox", "opera", "brave", "vivaldi", "youtube", "browser",
    "webkit", "safari", "electron",
)

# ブラウザが「MUSIC」と報告してくる動画サービス名（タイトルに含まれる）
VIDEO_TITLE_HINTS = (
    "youtube", "youtu.be", "niconico", "nicovideo", "bilibili", "vimeo",
    "netflix", "prime video", "hulu", "disney+", "abema", "tver",
    "dailymotion", "twitch",
)


def is_browser_source(source_app: str) -> bool:
    """ソースアプリ ID がブラウザなら True。"""
    src = (source_app or "").lower()
    return any(needle in src for needle in BROWSER_SOURCE_SUBSTRINGS)


def is_music_playback(
    playback_type: PlaybackType,
    source_app: str = "",
    *,
    music_only: bool = True,
    title: str = "",
) -> bool:
    """共有してよい（音楽）セッションか。

    - ``music_only=False``: すべて共有（従来互換）。
    - ブラウザ由来、または動画サイト名がタイトルにある場合は、
      GSMTC が ``MUSIC`` と報告していても共有しない（プライバシー優先）。
    - ``VIDEO`` / ``IMAGE``: 共有しない。
    - その他（``UNKNOWN`` 含む）: 音楽プレイヤーの取りこぼしを防ぐため許可。
    """
    if not music_only:
        return True
    if is_browser_source(source_app):
        return False
    if any(hint in (title or "").lower() for hint in VIDEO_TITLE_HINTS):
        return False
    if playback_type in (PlaybackType.VIDEO, PlaybackType.IMAGE):
        return False
    return True


@dataclass(slots=True)
class Artwork:
    """取得したアルバムジャケット。端末内にのみ保持。"""

    data: bytes
    mime: str = "image/png"
    extension: str = "png"
    cache_key: str = ""
    path: str | None = None
    url: str | None = None  # 公開URLを持つプレイヤー向け（Discord メディアプロキシ用）


@dataclass(slots=True)
class MediaInfo:
    """1 サンプリング時点のメディア情報。すべて任意。"""

    status: PlaybackStatus = PlaybackStatus.STOPPED
    title: str = ""
    artist: str = ""
    album: str = ""
    album_artist: str = ""
    track_number: int = 0
    total_tracks: int = 0
    duration_s: float = 0.0
    position_s: float = 0.0
    position_updated_at: float = 0.0   # timeline.last_updated_time (epoch s, UTC)
    captured_at: float = 0.0           # 本アプリがサンプリングした時刻 (epoch s)
    playback_rate: float = 1.0
    source_app: str = ""
    is_shuffle: bool = False
    repeat_mode: str = "none"
    genres: list[str] = field(default_factory=list)
    playback_type: PlaybackType = PlaybackType.UNKNOWN
    artwork: Artwork | None = None
    has_media: bool = False
    file_path: str = ""                  # 内蔵プレイヤー等で分かる場合のみ（歌詞検索用）

    # ---- 派生値 ----
    @property
    def is_playing(self) -> bool:
        return self.status == PlaybackStatus.PLAYING

    @property
    def is_paused(self) -> bool:
        return self.status == PlaybackStatus.PAUSED

    @property
    def is_video(self) -> bool:
        """GSMTC が動画/画像と報告したセッション。"""
        return self.playback_type in (PlaybackType.VIDEO, PlaybackType.IMAGE)

    def is_shareable(self, music_only: bool = True) -> bool:
        """音楽のみモードで外部共有してよい情報か。"""
        return is_music_playback(
            self.playback_type, self.source_app, music_only=music_only, title=self.title
        )

    def effective_position_s(self, now: float | None = None) -> float:
        """現在の推定再生位置（秒）。再生中は last_updated から補間。"""
        pos = max(0.0, float(self.position_s or 0.0))
        if self.is_playing:
            base = now if now is not None else time.time()
            anchor = self.position_updated_at or self.captured_at or base
            rate = self.playback_rate if self.playback_rate and self.playback_rate > 0 else 1.0
            pos = pos + max(0.0, base - anchor) * rate
        if self.duration_s and self.duration_s > 0:
            pos = min(pos, self.duration_s)
        return max(0.0, pos)

    def estimated_start_epoch_ms(self, now_ms: int | None = None) -> int:
        """再生開始時刻の推定 Unix epoch ミリ秒。"""
        if now_ms is None:
            now_ms = int(time.time() * 1000)
        anchor_ms = int((self.position_updated_at or self.captured_at or (now_ms / 1000.0)) * 1000.0)
        position_ms = int(max(0.0, self.position_s or 0.0) * 1000.0)
        start = anchor_ms - position_ms
        # last_updated が不正(未来/0)なら now - position にフォールバック
        if not self.position_updated_at and not self.captured_at:
            start = now_ms - position_ms
        return start

    @property
    def duration_ms(self) -> int:
        try:
            d = int(max(0.0, float(self.duration_s or 0.0)) * 1000.0)
        except (TypeError, ValueError):
            d = 0
        return d

    @property
    def has_track_info(self) -> bool:
        return bool(self.title or self.artist or self.album)

    def fingerprint(self) -> tuple:
        """Discord 再送要否判定用の安定キー。"""
        return (
            self.status.value,
            self.title,
            self.artist,
            self.album,
            self.album_artist,
            round(self.duration_s or 0.0, 1),
            self.source_app,
            self.artwork.cache_key if self.artwork else None,
            self.has_media,
        )


def _safe_str(value: object) -> str:
    if value is None:
        return ""
    try:
        return str(value)
    except Exception:
        return ""


def clamp_text(value: object, limit: int = 128) -> str:
    """空白整理 + 長さクランプ。空文字を返すこともある。"""
    s = _safe_str(value).strip()
    if len(s) <= limit:
        return s
    return s[: max(0, limit - 1)].rstrip() + "…"
