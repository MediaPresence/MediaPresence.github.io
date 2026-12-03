"""Discord Activity (Rich Presence) 生成。純粋関数で副作用なし。

公式仕様（docs.discord.com/developers/events/gateway-events#activity-object）:
- type: 0 Playing / 1 Streaming / 2 Listening / 3 Watching / 5 Competing。
  SET_ACTIVITY では 0/2/3/5 のみ許可。音楽なので **2 (Listening)**。
- details / state: 1–128 文字。空は省略（空文字は弾かれる）。
- timestamps.start / end: **Unix epoch ミリ秒**。Listening/Watching で start+end → 進捗バー。
- assets.large_image / small_image: アプリ登録アセットキー **または** 公開URL（Discordメディアプロキシ）。
  ローカル画像バイトは送れない（§ docs/DESIGN.md）。
- buttons: 最大2、label≤32、url(http/https)。 
- status_display_type: 0 name / 1 state / 2 details（メンバーリスト表示）。
- name: 表示名。アプリ名。
"""
from __future__ import annotations

from typing import Any

from ..media.models import MediaInfo, PlaybackStatus, clamp_text

ACTIVITY_TYPE_LISTENING = 2
APP_NAME = "MediaPresence"
MAX_FIELD_LEN = 128
MAX_BUTTON_LABEL_LEN = 32
MAX_BUTTONS = 2

DEFAULT_PAUSED_LABEL = "一時停止"
DEFAULT_STOPPED_LABEL = "停止"

# status_display_type
STATUS_DISPLAY_NAME = 0
STATUS_DISPLAY_STATE = 1
STATUS_DISPLAY_DETAILS = 2


def _clean(s: str | None, limit: int = MAX_FIELD_LEN) -> str:
    return clamp_text(s or "", limit)


def build_activity(
    info: MediaInfo,
    *,
    app_name: str = APP_NAME,
    artwork_asset_key: str = "",
    artwork_enabled: bool = True,
    paused_label: str = DEFAULT_PAUSED_LABEL,
    now_ms: int | None = None,
    presence_when_stopped: bool = False,
    stopped_label: str = DEFAULT_STOPPED_LABEL,
    # 表示切替
    show_artist: bool = True,
    show_album: bool = True,
    show_track_number: bool = False,
    # 追加 Discord オプション
    buttons: list[dict[str, Any]] | None = None,
    small_image_key: str = "",
    small_text: str = "",
    paused_small_text: str = "",
    status_display_type: int | None = None,
    # party + urls（Discord公式フィールド最大化）
    party_id: str = "",
    details_url: str = "",
    state_url: str = "",
    large_url: str = "",
    small_url: str = "",
    details_template: str = "",
    state_template: str = "",
    # 更なる拡張
    large_text_template: str = "",
    small_text_template: str = "",
    show_end_timestamp: bool = True,
    timestamp_offset_s: int = 0,
    activity_type: int = ACTIVITY_TYPE_LISTENING,
    button_templates_enabled: bool = False,
    music_only: bool = True,
) -> dict[str, Any] | None:
    """MediaInfo → Discord Activity。None は「presence をクリア」を意味する。"""
    import time

    if now_ms is None:
        now_ms = int(time.time() * 1000)

    # 音楽のみモード: 動画/ブラウザのタイトルは一切 Discord へ送らない（保険）
    if not info.is_shareable(music_only):
        return None

    # 停止系はクリア（または最小表示）
    if not info.has_media or info.status in (
        PlaybackStatus.STOPPED,
        PlaybackStatus.CLOSED,
        PlaybackStatus.OPENED,
    ):
        if presence_when_stopped and info.has_media:
            return _minimal_stopped(info, app_name, stopped_label, now_ms)
        return None
    # CHANGING は呼び出し側 (PresenceController) が前回状態を維持するため無視する。

    title = _clean(info.title)
    artist = _clean(info.artist)
    album = _clean(info.album)

    paused = info.status == PlaybackStatus.PAUSED

    # トラック番号
    title_display = title
    if show_track_number and title and info.track_number > 0:
        if info.total_tracks > 0:
            title_display = _clean(f"{title}  ({info.track_number}/{info.total_tracks})")
        else:
            title_display = _clean(f"{title}  (#{info.track_number})")

    # state: アーティスト + 一時停止ラベル（アーティスト自体は保持）
    state_parts: list[str] = []
    if show_artist and artist:
        state_parts.append(artist)
    if paused:
        state_parts.append(paused_label)
    state = _clean(" ・ ".join(state_parts)) if state_parts else (paused_label if paused else "")

    activity: dict[str, Any] = {
        "name": _clean(app_name) or APP_NAME,
        "type": int(activity_type) if int(activity_type or 0) in (0, 2, 3, 5) else ACTIVITY_TYPE_LISTENING,
        "created_at": now_ms,
        "instance": False,
    }
    # カスタム表示テンプレート。利用可能な変数を拡張。
    position_s = info.effective_position_s()
    duration_s = float(info.duration_s or 0.0)
    ctx = {
        "title": info.title, "artist": info.artist, "album": info.album,
        "album_artist": info.album_artist, "n": str(info.track_number or ""),
        "total": str(info.total_tracks or ""), "status": paused_label if paused else "再生中",
        "position": _mmss(position_s), "duration": _mmss(duration_s),
        "position_s": str(int(position_s)), "duration_s": str(int(duration_s)),
        "remaining": _mmss(max(0.0, duration_s - position_s)),
        "genre": ", ".join(info.genres or []), "repeat": info.repeat_mode or "none",
        "shuffle": "ON" if info.is_shuffle else "OFF", "rate": str(info.playback_rate or 1.0),
        "source": _short_source(info.source_app),
    }
    if details_template:
        title_display = _clean(_format_template(details_template, ctx)) or title_display
    if state_template:
        state = _clean(_format_template(state_template, ctx)) or state
    if title_display:
        activity["details"] = title_display
        if details_url.strip().lower().startswith(("http://", "https://")):
            activity["details_url"] = details_url.strip()
    if state:
        activity["state"] = state
        if state_url.strip().lower().startswith(("http://", "https://")):
            activity["state_url"] = state_url.strip()
    if status_display_type is not None:
        activity["status_display_type"] = int(status_display_type)


    # timestamps: 再生中のみ。Unix ms。offset と end 表示を設定可能。
    if info.is_playing and not paused:
        try:
            offset_ms = int(float(timestamp_offset_s or 0) * 1000.0)
        except (TypeError, ValueError):
            offset_ms = 0
        start_ms = int(info.estimated_start_epoch_ms(now_ms)) + offset_ms
        timestamps: dict[str, int] = {"start": start_ms}
        duration_ms = info.duration_ms
        if show_end_timestamp and duration_ms > 0:
            end_ms = start_ms + duration_ms
            if end_ms > start_ms:
                timestamps["end"] = end_ms
        activity["timestamps"] = timestamps

    # assets
    assets: dict[str, Any] = {}
    large_text = (album if show_album else "") or title
    if large_text_template:
        large_text = _clean(_format_template(large_text_template, ctx)) or large_text
    if large_text:
        assets["large_text"] = _clean(large_text)

    large_image = _resolve_large_image(info, artwork_asset_key, artwork_enabled)
    if large_image:
        assets["large_image"] = large_image

    if (small_image_key or "").strip():
        assets["small_image"] = small_image_key.strip()
        st = paused_small_text if (paused and paused_small_text) else small_text
        if small_text_template:
            st = _clean(_format_template(small_text_template, ctx)) or st
        if st:
            assets["small_text"] = _clean(st)
        elif paused:
            assets["small_text"] = _clean(paused_label)
    if large_url.strip().lower().startswith(("http://", "https://")) and ("large_image" in assets):
        assets["large_url"] = large_url.strip()
    if small_url.strip().lower().startswith(("http://", "https://")) and ("small_image" in assets):
        assets["small_url"] = small_url.strip()
    if assets:
        activity["assets"] = assets


    # party: トラック n/N を size に（Discord公式）。曲が変わっても id は安定キー。
    if info.track_number > 0 or info.total_tracks > 0:
        cur = max(1, int(info.track_number or 1))
        total = int(info.total_tracks or 0)
        maxn = total if total >= cur else cur
        activity["party"] = {
            "id": (party_id.strip() or _clean(f"MediaPresence:{info.album or info.artist or info.title or 'track'}", 100)),
            "size": [cur, maxn],
        }
    # buttons（最大2、検証済み）。テンプレート展開は http(s) 検証の前に行う。
    if button_templates_enabled and buttons:
        expanded: list[dict[str, Any]] = []
        for b in buttons:
            if not isinstance(b, dict):
                continue
            expanded.append({
                "label": _format_template(str(b.get("label", "")), ctx),
                "url": _format_template(str(b.get("url", "")), ctx),
            })
        buttons = expanded
    cleaned_buttons = _clean_buttons(buttons)
    if cleaned_buttons:
        activity["buttons"] = cleaned_buttons

    return activity



def _mmss(sec: float) -> str:
    try:
        s = int(max(0.0, float(sec or 0.0)))
    except (TypeError, ValueError):
        s = 0
    m, ss = divmod(s, 60)
    h, m = divmod(m, 60)
    return (f"{h}:{m:02d}:{ss:02d}" if h else f"{m}:{ss:02d}")


def _short_source(source: str) -> str:
    """ソースアプリ名を短く（個人情報の多い完全 ID を出さない）。"""
    text = str(source or "")
    if "!" in text:
        text = text.rsplit("!", 1)[-1]
    return text[:64]


def _format_template(template: str, ctx: dict) -> str:
    """未知プレースホルダ/不正書式でも安全に文字列を返す。"""
    from collections import defaultdict
    class SafeDict(defaultdict):
        def __missing__(self, key): return ""
    try:
        return template.format_map(SafeDict(lambda: "", ctx))
    except Exception:  # noqa: BLE001
        try:
            return str(template)
        except Exception:  # noqa: BLE001
            return ""
def _clean_buttons(buttons: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    if not buttons:
        return out
    for b in buttons:
        if len(out) >= MAX_BUTTONS:
            break
        if not isinstance(b, dict):
            continue
        label = _clean(str(b.get("label", "")), MAX_BUTTON_LABEL_LEN)
        url = str(b.get("url", "")).strip()
        if not label or not url:
            continue
        if not url.lower().startswith(("https://", "http://")):
            continue  # Discord は http(s) のみ
        out.append({"label": label, "url": url})
    return out


def _minimal_stopped(info: MediaInfo, app_name: str, stopped_label: str, now_ms: int) -> dict[str, Any]:
    activity: dict[str, Any] = {
        "name": _clean(app_name) or APP_NAME,
        "type": ACTIVITY_TYPE_LISTENING,
        "created_at": now_ms,
        "instance": False,
        "state": _clean(stopped_label),
    }
    title = _clean(info.title)
    if title:
        activity["details"] = title
    return activity


def _resolve_large_image(info: MediaInfo, artwork_asset_key: str, artwork_enabled: bool) -> str | None:
    if not artwork_enabled:
        return None
    art = info.artwork
    if art is not None and art.url:
        url = art.url.strip()
        if url.lower().startswith(("https://", "http://")):
            return url
    key = (artwork_asset_key or "").strip()
    if key:
        return key
    return None


def _core_of(activity: dict[str, Any] | None) -> tuple:
    if activity is None:
        return (None,)
    assets = activity.get("assets") or {}
    return (
        activity.get("name"),
        activity.get("type"),
        activity.get("details"),
        activity.get("state"),
        assets.get("large_image"),
        assets.get("large_text"),
        assets.get("small_image"),
        assets.get("small_text"),
        assets.get("large_url"),
        assets.get("small_url"),
        json_freeze(activity.get("buttons")),
        activity.get("status_display_type"),
        json_freeze(activity.get("party")),
        activity.get("details_url"),
        activity.get("state_url"),
    )


def json_freeze(obj: Any) -> Any:
    if isinstance(obj, list):
        return tuple(json_freeze(x) for x in obj)
    if isinstance(obj, dict):
        return tuple(sorted((k, json_freeze(v)) for k, v in obj.items()))
    return obj


def fingerprint_with_start(activity: dict[str, Any] | None) -> tuple:
    """再送要否判定用。"""
    if activity is None:
        return (None,)
    ts = activity.get("timestamps") or {}
    return (_core_of(activity), ts.get("start"), ts.get("end"))
