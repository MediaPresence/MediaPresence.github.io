"""`python -m media_presence` エントリポイント。

`--minimized`: 起動時にトレイへ（現状は GUI 起動 + 後で隠す用。Win11自動起動から付与）。
`--no-gui`: GUI 無しで asyncio のみ（動作確認用スモーク）。
"""
from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="media_presence", description="MediaPresence")
    parser.add_argument("--minimized", action="store_true", help="起動時にトレイに格納")
    parser.add_argument("--no-gui", action="store_true", help="GUI を起動しない（診断用）")
    parser.add_argument("--check", action="store_true", help="自己診断を実行して終了")
    args = parser.parse_args(argv)

    from .app import MediaPresenceApp, run_app

    if args.check:
        return _self_check()

    if args.no_gui:
        import time
        app = MediaPresenceApp()
        app.start()
        try:
            time.sleep(3)
        finally:
            app.stop()
        return 0

    # GUI 起動
    run_app(minimized=args.minimized)
    return 0


def _self_check() -> int:
    """GSMTC / Discord の個別スモーク。`--check`。"""
    import os

    from .app import AsyncRuntime
    from .discord.activity import build_activity
    from .discord.presence import resolve_client_id
    from .media.gsmtc import GsmtcMediaSource
    from .media.models import MediaInfo
    from .windows.autostart import is_supported

    print("MediaPresence self-check")
    print("  platform:", sys.platform)
    print("  GSMTC available:", GsmtcMediaSource.is_available())
    print("  autostart supported:", is_supported())
    from .config import AppConfig
    cfg = AppConfig.load()
    print("  Discord client_id configured:", bool(resolve_client_id(cfg.discord_client_id)))
    print("  Discord status (config+env):", "OK" if resolve_client_id(cfg.discord_client_id) else "未設定")
    from .media.models import PlaybackStatus
    print("  build_activity smoke:", bool(build_activity(
        MediaInfo(title="x", artist="y", has_media=True, status=PlaybackStatus.PLAYING))))
    from .config import app_data_dir
    from .history import HistoryStore
    import os
    hs = HistoryStore(os.path.join(app_data_dir(), "history.json"), max_records=cfg.history_max_records)
    print("  history records:", len(hs.all()))
    from .integrations import IntegrationConfig, IntegrationDispatcher
    di = IntegrationDispatcher(IntegrationConfig.from_app_config(cfg))
    print("  external integrations:", "enabled" if (di.webhook_active or di.lastfm_active) else "disabled (default)")
    from .hotkeys import parse_bindings
    print("  hotkey bindings:", len(parse_bindings(cfg.hotkeys)))

    rt = AsyncRuntime()
    rt.start()
    try:
        if GsmtcMediaSource.is_available():
            src = GsmtcMediaSource()
            info = rt.submit(src.read_current()).result(timeout=10)
            print("  GSMTC read ok:", info.status.value, "has_media:", info.has_media, "source:", bool(info.source_app))
            print("    title set:", bool(info.title), "artist set:", bool(info.artist), "album set:", bool(info.album),
                  "artwork:", info.artwork is not None, "duration_s>0:", info.duration_s > 0)
            # NOTE: 個人情報なので実際の曲名/アーティストは出力しない
    except Exception as exc:  # noqa: BLE001
        print("  GSMTC read FAILED:", type(exc).__name__, exc)
    finally:
        rt.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
