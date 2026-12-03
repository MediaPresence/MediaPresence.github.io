"""タスクトレイ (pystray)。メニューは日本語。GUI スレッドへマーシャリング。"""
from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING, Callable

from .. import __version__

log = logging.getLogger(__name__)

if TYPE_CHECKING:
    from ..app import MediaPresenceApp


def _default_icon_image(size: int = 64):
    """PIL で簡単なアイコンを生成（assets/icon.png が無い場合）。"""
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # Windows 11 風アクセントの丸角正方形 + 音符風の縦棒
    d.rounded_rectangle([4, 4, size - 4, size - 4], radius=14, fill=(88, 101, 242, 255))
    d.rectangle([size * 0.34, size * 0.26, size * 0.44, size * 0.66], fill=(255, 255, 255, 255))
    d.ellipse([size * 0.24, size * 0.56, size * 0.44, size * 0.74], fill=(255, 255, 255, 255))
    d.rectangle([size * 0.60, size * 0.22, size * 0.70, size * 0.58], fill=(255, 255, 255, 255))
    d.ellipse([size * 0.50, size * 0.48, size * 0.70, size * 0.66], fill=(255, 255, 255, 255))
    return img


def _load_icon():
    try:
        from PIL import Image
        from .. import __file__ as pkg_init  # noqa
        import os

        assets = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(pkg_init))), "assets", "icon.png")
        # PyInstaller frozen
        if not os.path.exists(assets):
            import sys
            base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(sys.executable))
            assets = os.path.join(base, "assets", "icon.png")
        if os.path.exists(assets):
            return Image.open(assets)
    except Exception as exc:  # noqa: BLE001
        log.debug("icon load failed: %s", exc)
    return _default_icon_image()


class TrayController:
    def __init__(
        self,
        app: "MediaPresenceApp",
        *,
        on_show: Callable[[], None],
        on_hide: Callable[[], None],
        on_quit: Callable[[], None],
    ) -> None:
        self.app = app
        self.on_show = on_show
        self.on_hide = on_hide
        self.on_quit = on_quit
        self._icon = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        try:
            import pystray
        except Exception as exc:  # noqa: BLE001
            log.warning("pystray unavailable; tray disabled: %s", exc)
            return

        app = self.app
        tr = app.tr

        menu = pystray.Menu(
            pystray.MenuItem(tr("tray.show"), lambda *_: self.on_show(), default=True),
            pystray.MenuItem(tr("tray.hide"), lambda *_: self.on_hide()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                tr("tray.auto_update"),
                lambda *_: app.toggle_auto_update(),
                checked=lambda *_: app.state.auto_update,
            ),
            pystray.MenuItem(
                tr("tray.music_only"),
                lambda *_: app.set_music_only(not app.state.music_only),
                checked=lambda *_: app.state.music_only,
            ),
            pystray.MenuItem(
                tr("tray.app_update"),
                lambda *_: app.toggle_app_update(),
                checked=lambda *_: app.state.app_update_enabled,
            ),
            pystray.MenuItem(tr("tray.check_update"), lambda *_: app.check_update_now()),
            pystray.MenuItem(tr("tray.apply_update"), lambda *_: app.apply_update_now()),
            pystray.MenuItem(
                tr("tray.autostart"),
                lambda *_: app.set_autostart(not app.state.autostart),
                checked=lambda *_: app.state.autostart,
            ),
            pystray.MenuItem(
                "常に最前面",
                lambda *_: app.set_always_on_top(not app.config.always_on_top),
                checked=lambda *_: app.config.always_on_top,
            ),
            pystray.MenuItem(
                "自動調整",
                lambda *_: app.set_auto_adjust(not app.config.auto_adjust),
                checked=lambda *_: app.config.auto_adjust,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(tr("tray.refresh"), lambda *_: app.refresh_now()),
            pystray.MenuItem(tr("tray.reconnect"), lambda *_: app.reconnect_discord()),
            pystray.MenuItem("⏵ 続きから", lambda *_: app.resume_last()),
            pystray.MenuItem(tr("tray.copy"), lambda *_: app.copy_now_playing()),
            pystray.MenuItem(tr("tray.mini_player"), lambda *_: app._toggle_mini_player()),
            pystray.MenuItem(tr("tray.hotkeys"), lambda *_: app.set_hotkeys_enabled(not app.config.hotkeys_enabled),
                             checked=lambda *_: app.config.hotkeys_enabled),
            pystray.MenuItem(tr("tray.about"), lambda *_: self.notify("MediaPresence", f"v{__version__}")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(tr("tray.quit"), lambda *_: self.on_quit()),
        )

        self._icon = pystray.Icon(
            "MediaPresence",
            _load_icon(),
            app.tr("tray.tooltip"),
            menu,
        )
        try:
            self._icon.run_detached()
        except Exception as exc:  # noqa: BLE001
            log.warning("tray start failed: %s", exc)

    def notify(self, title: str, message: str) -> None:
        try:
            if self._icon is not None:
                self._icon.notify(message, title)
        except Exception:  # noqa: BLE001
            pass

    def stop(self) -> None:
        try:
            if self._icon is not None:
                self._icon.stop()
        except Exception:  # noqa: BLE001
            pass
        self._icon = None
