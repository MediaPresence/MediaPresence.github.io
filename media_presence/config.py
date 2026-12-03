"""アプリ設定。`%APPDATA%/MediaPresence/config.json` に保存。

**認証情報は保存しない。** discord_client_id は公開ID。
壊れたJSON/欠損でもデフォルトで動作。アトミック書込。
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import asdict, dataclass, field, fields

log = logging.getLogger(__name__)

APP_DIR_NAME = "MediaPresence"

DEFAULT_PREFERRED_SUBSTRINGS = [
    "zunemusic", "microsoft.windowsmediaplayer", "windowsmediaplayer",
    "windows.mediaplayer", "mediaplayer", "music",
]

# 開発者の内蔵 Application ID。**新規設定/復元先としては使用しない**。
# 利用者が開発者のままの状態に戻れないよう、明示的に禁止する。
DEVELOPER_DISCORD_APPLICATION_ID = "1576895177153449995"


def app_data_dir() -> str:
    """設定/キャッシュ/ログのベースディレクトリ。"""
    override = os.environ.get("MEDIAPRESENCE_HOME", "").strip()
    if override:
        base = override
    else:
        appdata = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME")
        if appdata:
            base = os.path.join(appdata, APP_DIR_NAME)
        else:
            base = os.path.join(os.path.expanduser("~"), f".{APP_DIR_NAME.lower()}")
    return base


def config_path() -> str:
    return os.path.join(app_data_dir(), "config.json")


@dataclass
class AppConfig:
    # Discord
    discord_client_id: str = ""                   # 利用者自身の Discord Application ID（開発者の内蔵IDは不可）
    artwork_asset_key: str = ""           # Discord Dev Portal 登録アセット名（任意）
    artwork_enabled: bool = True
    presence_when_stopped: bool = False
    app_name: str = "MediaPresence"
    # Discord 表示オプション
    show_artist: bool = True
    show_album: bool = True
    show_track_number: bool = False
    small_image_key: str = ""
    small_text: str = ""
    status_display_type: int | None = None
    buttons: list = field(default_factory=list)   # [{label,url}] 最大2、http(s)
    details_template: str = ""   # 例 {title} - {artist} [{n}/{total}]
    state_template: str = ""     # 例 {album} {position}/{duration}
    party_id: str = ""
    details_url: str = ""
    state_url: str = ""
    large_url: str = ""
    small_url: str = ""
    paused_label: str = "一時停止"
    stopped_label: str = "停止"
    # Discord 表示の更なる拡張
    large_text_template: str = ""      # 例 {album} ({artist})
    small_text_template: str = ""      # 例 {status} {position}/{duration}
    show_end_timestamp: bool = True    # end を送って進捗バーにする
    timestamp_offset_s: int = 0        # 開始時刻の調整（秒）
    activity_type: int = 2             # 0/2/3/5 のみ許可（音楽は 2）
    button_templates_enabled: bool = False  # ボタンの label/url もテンプレート展開

    # 動作
    auto_update: bool = True              # メディア監視→Discord 反映の ON/OFF（アプリ更新ではない）
    music_only: bool = True               # 音楽のみ共有（動画/ブラウザのタイトルを共有しない）
    autostart: bool = False               # Windows 起動時に自動起動
    preferred_player_substrings: list[str] = field(default_factory=lambda: list(DEFAULT_PREFERRED_SUBSTRINGS))
    update_interval_ms: int = 1000        # 再生中のポーリング
    paused_interval_ms: int = 2000        # 一時停止時
    idle_interval_ms: int = 5000          # セッション無し時
    min_position_delta_ms: int = 1500     # シーク検知しきい値

    # UI
    language: str = "ja"                  # 日本語対応（en フォールバック）
    theme: str = "system"                 # system / light / dark
    log_level: str = "INFO"
    notify_on_track_change: bool = False  # トレイ通知
    single_instance: bool = True          # 単一インスタンス
    always_on_top: bool = False           # 常に最前面（既定OFF）
    auto_adjust: bool = True              # ウィンドウサイズ追従の自動調整（既定ON）
    resume_on_start: bool = True         # 続きから再生
    resume_position: bool = True          # 曲ごとの続き位置を記憶

    # 再生履歴・統計（ローカルのみ）
    history_enabled: bool = True
    history_max_records: int = 5000
    history_min_listen_s: int = 30       # この秒数以上聴いた曲を履歴に残す
    history_min_percent: int = 50        # 曲長のこの割合以上も履歴に残す

    # グローバルホットキー（既定OFF・Windows）
    hotkeys_enabled: bool = False
    hotkeys: dict = field(default_factory=lambda: {
        "play_pause": "Ctrl+Alt+P",
        "next": "Ctrl+Alt+Right",
        "previous": "Ctrl+Alt+Left",
        "stop": "Ctrl+Alt+S",
        "copy": "Ctrl+Alt+C",
        "mute": "Ctrl+Alt+M",
        "mini_player": "Ctrl+Alt+N",
    })

    # 歌詞 / ミニプレイヤー
    lyrics_enabled: bool = True
    lyrics_dir: str = ""                 # 空なら %APPDATA%/MediaPresence/lyrics
    lyrics_file: str = ""                # 明示指定した .lrc（任意）
    mini_player_enabled: bool = False    # 起動時にミニプレイヤーを開く

    # 外部連携（既定OFF・オプトイン。有効化すると外部通信が発生します）
    integrations_enabled: bool = False
    webhook_enabled: bool = False
    webhook_url: str = ""
    webhook_events: str = "both"         # nowplaying / scrobble / both
    webhook_headers: dict = field(default_factory=dict)
    lastfm_enabled: bool = False
    lastfm_api_key: str = ""
    lastfm_api_secret: str = ""          # 署名用。ユーザが明示的に有効化した場合のみ保存
    lastfm_session_key: str = ""         # 同上
    scrobble_min_s: int = 30
    scrobble_min_percent: int = 50

    # アプリ本体の自動更新（既定OFF・オプトイン。有効化すると外部通信が発生します）
    app_update_enabled: bool = True       # 最新版の確認をバックグラウンドで自動的に行う
    update_auto_install: bool = False     # 見つかった場合に自動ダウンロード→適用→再起動
    update_repo: str = "MediaPresence/MediaPresence.github.io"  # 公式リポジトリ（既定OFFなので通信なし）
    update_check_interval_h: int = 24     # 自動チェック間隔（時間）
    update_last_check_at: float = 0.0     # 最終チェック時刻（epoch s）
    update_seen_version: str = ""         # 適用/通知済みバージョン（再通知防止）

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2)

    @classmethod
    def from_dict(cls, data: dict) -> "AppConfig":
        known = {f.name for f in fields(cls)}
        kwargs = {k: v for k, v in (data or {}).items() if k in known}
        # 型の安全性を最低限担保
        cfg = cls()
        for k, v in kwargs.items():
            cur = getattr(cfg, k)
            try:
                if isinstance(cur, bool):
                    setattr(cfg, k, bool(v))
                elif isinstance(cur, int):
                    setattr(cfg, k, int(v))
                elif isinstance(cur, float):
                    setattr(cfg, k, float(v))
                elif isinstance(cur, list):
                    if isinstance(v, list):
                        if k == "buttons":
                            setattr(cfg, k, v)  # list[dict] はそのまま
                        else:
                            setattr(cfg, k, [str(x) for x in v])
                    else:
                        setattr(cfg, k, cur)
                elif isinstance(cur, dict):
                    if isinstance(v, dict):
                        setattr(cfg, k, {str(a): str(b) for a, b in v.items()})
                    else:
                        setattr(cfg, k, dict(cur))
                elif isinstance(cur, str):
                    setattr(cfg, k, str(v))
                else:
                    setattr(cfg, k, v)
            except (TypeError, ValueError):
                log.debug("config field %s invalid, keeping default", k)
        # 開発者の内蔵 Application ID は許可しない（開発者のままに戻せない）。
        if cfg.discord_client_id.strip() == DEVELOPER_DISCORD_APPLICATION_ID:
            cfg.discord_client_id = ""
        return cfg

    def save(self, path: str | None = None) -> bool:
        path = path or config_path()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".cfg_", dir=os.path.dirname(path))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(self.to_json())
                os.replace(tmp, path)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
            return True
        except Exception as exc:  # noqa: BLE001
            log.warning("config save failed: %s", exc)
            return False

    @classmethod
    def load(cls, path: str | None = None) -> "AppConfig":
        path = path or config_path()
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return cls.from_dict(data)
        except FileNotFoundError:
            pass
        except (json.JSONDecodeError, OSError, ValueError) as exc:
            log.warning("config load failed (%s); using defaults", exc)
        return cls()
