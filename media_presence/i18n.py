"""簡易 i18n。既定 日本語(ja)、en フォールバック。UTF-8。"""
from __future__ import annotations

DEFAULT_LANG = "ja"

# key -> {lang: text}
STRINGS: dict[str, dict[str, str]] = {
    "app.title": {"ja": "MediaPresence", "en": "MediaPresence"},
    "app.subtitle": {"ja": "Windows メディア プレーヤー → Discord", "en": "Windows Media → Discord"},

    "section.now_playing": {"ja": "現在の再生", "en": "Now Playing"},
    "section.status": {"ja": "状態", "en": "Status"},
    "section.settings": {"ja": "設定", "en": "Settings"},

    "field.title": {"ja": "曲名", "en": "Title"},
    "field.artist": {"ja": "アーティスト", "en": "Artist"},
    "field.album": {"ja": "アルバム", "en": "Album"},
    "field.unknown_title": {"ja": "（再生情報なし）", "en": "(no media)"},
    "field.unknown_artist": {"ja": "不明なアーティスト", "en": "Unknown artist"},
    "field.unknown_album": {"ja": "不明なアルバム", "en": "Unknown album"},

    "playback.playing": {"ja": "再生中", "en": "Playing"},
    "playback.paused": {"ja": "一時停止", "en": "Paused"},
    "playback.stopped": {"ja": "停止", "en": "Stopped"},
    "playback.unknown": {"ja": "不明", "en": "Unknown"},
    "label.paused_discord": {"ja": "一時停止", "en": "Paused"},
    "label.stopped_discord": {"ja": "停止", "en": "Stopped"},

    "position.format": {"ja": "{pos} / {dur}", "en": "{pos} / {dur}"},

    "discord.status.not_configured": {"ja": "未設定（Application ID が必要）", "en": "Not configured"},
    "discord.status.disconnected": {"ja": "未接続", "en": "Disconnected"},
    "discord.status.connecting": {"ja": "接続中…", "en": "Connecting…"},
    "discord.status.connected": {"ja": "接続済み", "en": "Connected"},
    "discord.status.error": {"ja": "エラー", "en": "Error"},
    "status.discord": {"ja": "Discord 接続", "en": "Discord"},

    "player.detected": {"ja": "検出", "en": "Detected"},
    "player.not_detected": {"ja": "未検出", "en": "Not detected"},
    "player.source": {"ja": "メディアプレーヤー", "en": "Media player"},
    "player.preferred_hint": {"ja": "Windows 標準メディア プレーヤーを優先", "en": "Prefers Windows Media Player"},

    "setting.auto_update": {"ja": "自動更新", "en": "Auto update"},  # Discord 反映の意味（従来互換）
    "setting.auto_update_hint": {
        "ja": "曲の変化に合わせて Discord を自動更新（アプリ本体の更新ではありません）",
        "en": "Update Discord automatically (not the app itself)",
    },
    "setting.music_only": {"ja": "音楽のみ共有（動画を除外）", "en": "Music only (exclude videos)"},
    "setting.app_update": {"ja": "最新版を自動確認", "en": "Check for app updates"},
    "setting.update_auto_install": {"ja": "自動更新して再起動", "en": "Install updates automatically"},
    "setting.update_repo": {"ja": "更新先リポジトリ（owner/repo）", "en": "Update repository (owner/repo)"},
    "setting.autostart": {"ja": "Windows 起動時に自動起動", "en": "Start with Windows"},
    "setting.discord_client_id": {"ja": "Discord Application ID", "en": "Discord Application ID"},
    "setting.discord_client_id_hint": {
        "ja": "Discord Developer Portal で作成したアプリの ID（シークレットは不要）",
        "en": "Application ID from Discord Developer Portal (no secret needed)",
    },
    "setting.artwork_asset_key": {"ja": "ジャケット用アセット名（任意）", "en": "Artwork asset key (optional)"},
    "setting.language": {"ja": "言語", "en": "Language"},

    "button.save": {"ja": "保存", "en": "Save"},
    "button.refresh": {"ja": "更新", "en": "Refresh"},
    "button.reconnect": {"ja": "再接続", "en": "Reconnect"},
    "button.hide": {"ja": "トレイに隠す", "en": "Hide to tray"},
    "button.quit": {"ja": "終了", "en": "Quit"},

    "tray.show": {"ja": "表示", "en": "Show"},
    "tray.hide": {"ja": "非表示", "en": "Hide"},
    "tray.auto_update": {"ja": "自動更新", "en": "Auto update"},
    "tray.autostart": {"ja": "Windows起動時に自動起動", "en": "Start with Windows"},
    "tray.reconnect": {"ja": "Discord に再接続", "en": "Reconnect Discord"},
    "tray.refresh": {"ja": "今すぐ更新", "en": "Refresh now"},
    "tray.quit": {"ja": "終了", "en": "Quit"},
    "tray.music_only": {"ja": "音楽のみ共有（動画を除外）", "en": "Music only (exclude videos)"},
    "tray.app_update": {"ja": "最新版を自動確認", "en": "Check for app updates"},
    "tray.check_update": {"ja": "更新を確認", "en": "Check for updates"},
    "tray.apply_update": {"ja": "更新を適用して再起動", "en": "Apply update and restart"},
    "tray.about": {"ja": "MediaPresence について", "en": "About MediaPresence"},
    "tray.tooltip": {"ja": "MediaPresence", "en": "MediaPresence"},

    "about.text": {"ja": "MediaPresence\nWindows メディア → Discord Rich Presence", "en": "MediaPresence\nWindows Media → Discord Rich Presence"},

    # Discord に送るラベル
    "discord.paused": {"ja": "一時停止", "en": "Paused"},
    "discord.stopped": {"ja": "停止", "en": "Stopped"},

    # 追加機能
    "tab.playback": {"ja": "再生・状態", "en": "Playback"},
    "tab.settings": {"ja": "設定", "en": "Settings"},
    "tab.features": {"ja": "機能一覧", "en": "Features"},
    "tab.usage": {"ja": "使い方", "en": "Usage"},
    "tab.advanced": {"ja": "詳細設定", "en": "Advanced"},
    "tab.history": {"ja": "履歴・統計", "en": "History"},
    "tab.integrations": {"ja": "外部連携", "en": "Integrations"},
    "mini.title": {"ja": "ミニプレイヤー", "en": "Mini Player"},
    "button.mini_player": {"ja": "ミニプレイヤー", "en": "Mini player"},
    "button.clear": {"ja": "クリア", "en": "Clear"},
    "button.export_csv": {"ja": "CSV書き出し", "en": "Export CSV"},
    "button.test": {"ja": "接続テスト", "en": "Test"},
    "button.check_update": {"ja": "今すぐ確認", "en": "Check now"},
    "button.apply_update": {"ja": "更新を適用して再起動", "en": "Apply and restart"},
    "tray.mini_player": {"ja": "ミニプレイヤー", "en": "Mini player"},
    "tray.copy": {"ja": "今の曲をコピー", "en": "Copy current track"},
    "tray.hotkeys": {"ja": "グローバルホットキー", "en": "Global hotkeys"},
    "section.history": {"ja": "再生履歴・統計", "en": "History & stats"},
    "section.integrations": {"ja": "外部連携（既定OFF）", "en": "Integrations (off by default)"},
}


def t(key: str, lang: str = DEFAULT_LANG, **fmt: object) -> str:
    entry = STRINGS.get(key)
    if not entry:
        text = key
    else:
        text = entry.get(lang) or entry.get(DEFAULT_LANG) or key
    if fmt:
        try:
            return text.format(**fmt)
        except (KeyError, IndexError, ValueError):
            return text
    return text
