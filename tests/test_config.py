"""設定の保存/読込。認証情報は保存しない。"""
import json

from media_presence.config import AppConfig


def test_defaults():
    c = AppConfig()
    assert c.auto_update is True
    assert c.language == "ja"
    assert c.discord_client_id == ""  # 開発者の内蔵IDは既定にしない。利用者自身のIDを入れる
    assert "zunemusic" in c.preferred_player_substrings


def test_roundtrip(tmp_path):
    p = tmp_path / "config.json"
    c = AppConfig(discord_client_id="123", auto_update=False, language="ja", artwork_asset_key="music")
    assert c.save(str(p))
    loaded = AppConfig.load(str(p))
    assert loaded.discord_client_id == "123"
    assert loaded.auto_update is False
    assert loaded.artwork_asset_key == "music"


def test_corrupt_json_uses_defaults(tmp_path):
    p = tmp_path / "config.json"
    p.write_text("{not valid json", encoding="utf-8")
    c = AppConfig.load(str(p))
    assert c.auto_update is True


def test_unknown_keys_ignored(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"auto_update": False, "evil_secret": "x", "unknown": 1}), encoding="utf-8")
    c = AppConfig.load(str(p))
    assert c.auto_update is False
    assert not hasattr(c, "evil_secret")


def test_no_credentials_field():
    names = {f for f in AppConfig.__dataclass_fields__}
    for forbidden in ("token", "secret", "password", "access_token", "client_secret", "refresh_token"):
        assert forbidden not in names


def test_type_safety():
    c = AppConfig.from_dict({"auto_update": "yes", "update_interval_ms": "500", "language": 123})
    assert c.auto_update is True  # bool("yes")
    assert c.update_interval_ms == 500
    assert c.language == "123"


def test_music_only_and_update_defaults(tmp_path):
    c = AppConfig()
    assert c.music_only is True
    assert c.app_update_enabled is True  # バックグラウンドで自動的に更新確認
    assert c.update_auto_install is False
    assert c.update_repo == "MediaPresence/MediaPresence.github.io"
    assert c.update_check_interval_h == 24

    data = {"music_only": False, "app_update_enabled": True,
            "update_auto_install": True, "update_repo": "owner/MediaPresence"}
    p = tmp_path / "cfg.json"
    AppConfig.from_dict(data).save(str(p))
    loaded = AppConfig.load(str(p))
    assert loaded.music_only is False
    assert loaded.app_update_enabled is True
    assert loaded.update_auto_install is True
    assert loaded.update_repo == "owner/MediaPresence"


def test_new_feature_defaults_off_and_roundtrip(tmp_path):
    c = AppConfig()
    assert c.hotkeys_enabled is False
    assert c.integrations_enabled is False
    assert c.webhook_enabled is False
    assert c.lastfm_enabled is False
    assert c.history_enabled is True
    assert c.hotkeys["play_pause"] == "Ctrl+Alt+P"

    data = {
        "hotkeys_enabled": True,
        "hotkeys": {"play_pause": "Ctrl+Shift+P"},
        "integrations_enabled": True,
        "webhook_headers": {"X-Test": "1"},
        "activity_type": 3,
        "show_end_timestamp": False,
        "large_text_template": "{album}",
    }
    p = tmp_path / "config.json"
    AppConfig.from_dict(data).save(str(p))
    loaded = AppConfig.load(str(p))
    assert loaded.hotkeys_enabled is True
    assert loaded.hotkeys == {"play_pause": "Ctrl+Shift+P"}
    assert loaded.webhook_headers == {"X-Test": "1"}
    assert loaded.activity_type == 3
    assert loaded.show_end_timestamp is False
    assert loaded.large_text_template == "{album}"
