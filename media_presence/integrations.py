"""外部連携（既定OFF・オプトイン）。

**有効化すると外部通信が発生します。** 既定では一切送信しません。
対応:
- 汎用 Webhook: ユーザー指定の http(s) URL へ JSON を POST。
- Last.fm Scrobble: track.updateNowPlaying / track.scrobble（公式 API、MD5 署名）。

認証情報（api_secret / session_key / webhook headers）は、ユーザーが明示的に
有効化した場合のみ config.json に保存されます。既定では空です。
送信失敗・タイムアウトはログに記録せず、例外でアプリを落としません。
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional

from .media.models import MediaInfo

log = logging.getLogger(__name__)

LASTFM_ENDPOINT = "https://ws.audioscrobbler.com/2.0/"
VALID_EVENTS = ("nowplaying", "scrobble", "both")


def is_http_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse((url or "").strip())
    except Exception:  # noqa: BLE001
        return False
    return parsed.scheme.lower() in ("http", "https") and bool(parsed.netloc)


def sign_lastfm(params: Dict[str, str], secret: str) -> str:
    """Last.fm API 署名（パラメータをキー順に連結し secret を付けて MD5）。"""
    items = sorted((k, v) for k, v in params.items() if k not in ("api_sig", "format"))
    raw = "".join(f"{k}{v}" for k, v in items) + (secret or "")
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


@dataclass
class IntegrationConfig:
    integrations_enabled: bool = False
    webhook_enabled: bool = False
    webhook_url: str = ""
    webhook_events: str = "both"
    webhook_headers: Dict[str, str] | None = None
    lastfm_enabled: bool = False
    lastfm_api_key: str = ""
    lastfm_api_secret: str = ""
    lastfm_session_key: str = ""
    scrobble_min_s: int = 30
    scrobble_min_percent: int = 50

    @classmethod
    def from_app_config(cls, cfg: Any) -> "IntegrationConfig":
        return cls(
            integrations_enabled=bool(getattr(cfg, "integrations_enabled", False)),
            webhook_enabled=bool(getattr(cfg, "webhook_enabled", False)),
            webhook_url=str(getattr(cfg, "webhook_url", "") or ""),
            webhook_events=str(getattr(cfg, "webhook_events", "both") or "both"),
            webhook_headers=dict(getattr(cfg, "webhook_headers", {}) or {}),
            lastfm_enabled=bool(getattr(cfg, "lastfm_enabled", False)),
            lastfm_api_key=str(getattr(cfg, "lastfm_api_key", "") or ""),
            lastfm_api_secret=str(getattr(cfg, "lastfm_api_secret", "") or ""),
            lastfm_session_key=str(getattr(cfg, "lastfm_session_key", "") or ""),
            scrobble_min_s=int(getattr(cfg, "scrobble_min_s", 30) or 30),
            scrobble_min_percent=int(getattr(cfg, "scrobble_min_percent", 50) or 50),
        )


def http_post(url: str, data: bytes, headers: Dict[str, str], timeout: float = 5.0) -> str:
    """同期 HTTP POST。テストでは差し替え可能。"""
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(65536).decode("utf-8", errors="replace")


class IntegrationDispatcher:
    """送信は asyncio ループを塞がないよう `to_thread` で実行。"""

    def __init__(self, config: IntegrationConfig, *, post: Callable[..., str] | None = None) -> None:
        self.config = config
        self._post = post or http_post
        self.stats = {
            "webhook_sent": 0, "webhook_errors": 0,
            "lastfm_sent": 0, "lastfm_errors": 0, "skipped": 0,
        }

    def configure(self, config: IntegrationConfig) -> None:
        self.config = config

    # ---- 判定 ----
    @property
    def webhook_active(self) -> bool:
        c = self.config
        return bool(c.integrations_enabled and c.webhook_enabled
                    and c.webhook_events in VALID_EVENTS and is_http_url(c.webhook_url))

    @property
    def lastfm_active(self) -> bool:
        c = self.config
        return bool(c.integrations_enabled and c.lastfm_enabled
                    and c.lastfm_api_key and c.lastfm_session_key)

    def _wants(self, event: str) -> bool:
        events = self.config.webhook_events
        return events == "both" or events == event

    # ---- API ----
    async def now_playing(self, info: MediaInfo) -> None:
        if not (self.webhook_active or self.lastfm_active):
            self.stats["skipped"] += 1
            return
        if self.webhook_active and self._wants("nowplaying"):
            await self._send_webhook(self._payload("nowplaying", info))
        if self.lastfm_active:
            params = self._lastfm_common(info)
            params["method"] = "track.updateNowPlaying"
            await self._send_lastfm(params)

    async def scrobble(self, info: MediaInfo, *, listened_s: float = 0.0,
                       started_at: float | None = None, completed: bool = True) -> None:
        if not (self.webhook_active or self.lastfm_active):
            self.stats["skipped"] += 1
            return
        if self.webhook_active and self._wants("scrobble"):
            await self._send_webhook(self._payload("scrobble", info, listened_s=listened_s, completed=completed))
        if self.lastfm_active:
            params = self._lastfm_common(info)
            params["method"] = "track.scrobble"
            params["timestamp"] = str(int(started_at or time.time()))
            await self._send_lastfm(params)

    async def send_test(self) -> bool:
        """接続テスト（Webhook が有効な場合のみ）。"""
        if not self.webhook_active:
            return False
        return await self._send_webhook({"event": "test", "source": "MediaPresence"})

    # ---- ペイロード ----
    def _payload(self, event: str, info: MediaInfo, *, listened_s: float = 0.0,
                 completed: bool = True) -> Dict[str, Any]:
        return {
            "event": event,
            "title": info.title or "",
            "artist": info.artist or "",
            "album": info.album or "",
            "duration_s": round(float(info.duration_s or 0.0), 1),
            "listened_s": round(max(0.0, float(listened_s or 0.0)), 1),
            "completed": bool(completed),
            "timestamp": int(time.time()),
        }

    def _lastfm_common(self, info: MediaInfo) -> Dict[str, str]:
        params: Dict[str, str] = {
            "api_key": self.config.lastfm_api_key,
            "sk": self.config.lastfm_session_key,
            "artist": info.artist or "",
            "track": info.title or "",
        }
        if info.album:
            params["album"] = info.album
        if info.duration_s and info.duration_s > 0:
            params["duration"] = str(int(info.duration_s))
        return params

    async def _send_webhook(self, payload: Dict[str, Any]) -> bool:
        try:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers = {"Content-Type": "application/json; charset=utf-8",
                       "User-Agent": "MediaPresence/1.0"}
            for k, v in (self.config.webhook_headers or {}).items():
                if k and v and isinstance(k, str) and isinstance(v, str):
                    headers[k] = v
            url = self.config.webhook_url
            post = self._post
            await asyncio.to_thread(post, url, body, headers, 5.0)
            self.stats["webhook_sent"] += 1
            return True
        except Exception as exc:  # noqa: BLE001
            self.stats["webhook_errors"] += 1
            log.debug("webhook failed: %s", type(exc).__name__)
            return False

    async def _send_lastfm(self, params: Dict[str, str]) -> bool:
        try:
            params = dict(params)
            params["api_sig"] = sign_lastfm(params, self.config.lastfm_api_secret)
            params["format"] = "json"
            body = urllib.parse.urlencode(params).encode("utf-8")
            post = self._post
            await asyncio.to_thread(post, LASTFM_ENDPOINT, body,
                                    {"Content-Type": "application/x-www-form-urlencoded",
                                     "User-Agent": "MediaPresence/1.0"}, 5.0)
            self.stats["lastfm_sent"] += 1
            return True
        except Exception as exc:  # noqa: BLE001
            self.stats["lastfm_errors"] += 1
            log.debug("last.fm failed: %s", type(exc).__name__)
            return False
