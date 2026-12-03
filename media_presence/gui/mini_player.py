"""コンパクトなミニプレイヤー（歌詞同期表示つき）。

- メインウィンドウとは別の `CTkToplevel`。閉じても破棄せず非表示にする。
- 状態は app.state を 200ms ごとに軽量ポール（追加スレッド/通信なし）。
- 失敗してもアプリ本体に影響しないよう、すべて例外安全。
"""
from __future__ import annotations

import io
import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover
    from ..app import MediaPresenceApp

log = logging.getLogger(__name__)

try:
    import customtkinter as ctk
except Exception as exc:  # noqa: BLE001
    raise RuntimeError("customtkinter が必要です: pip install customtkinter") from exc


def _fmt(seconds: float) -> str:
    try:
        s = int(max(0.0, float(seconds)))
    except (TypeError, ValueError):
        s = 0
    m, sec = divmod(s, 60)
    return f"{m}:{sec:02d}"


class MiniPlayer:
    def __init__(self, app: "MediaPresenceApp", master: Any) -> None:
        self.app = app
        self.master = master
        self.window: Any = None
        self._art: Any = None
        self._art_key = None
        self._visible = False
        self._tick_id = None

    def toggle(self) -> None:
        if self._visible:
            self.hide()
        else:
            self.show()

    def show(self) -> None:
        try:
            if self.window is None:
                self._build()
            self.window.deiconify()
            self.window.lift()
            self._visible = True
            self._tick()
        except Exception as exc:  # noqa: BLE001
            log.debug("mini player show failed: %s", exc)

    def hide(self) -> None:
        self._visible = False
        try:
            if self.window is not None:
                if self._tick_id is not None:
                    self.window.after_cancel(self._tick_id)
                self.window.withdraw()
        except Exception:  # noqa: BLE001
            pass

    def close(self) -> None:
        self.hide()
        try:
            if self.window is not None:
                self.window.destroy()
        except Exception:  # noqa: BLE001
            pass
        self.window = None

    def _build(self) -> None:
        w = ctk.CTkToplevel(self.master)
        w.title(self.app.tr("mini.title"))
        w.geometry("340x460")
        w.minsize(280, 360)
        try:
            w.attributes("-topmost", bool(self.app.config.always_on_top))
        except Exception:  # noqa: BLE001
            pass
        w.protocol("WM_DELETE_WINDOW", self.hide)
        w.grid_columnconfigure(0, weight=1)

        self.art_label = ctk.CTkLabel(w, text="♪", width=240, height=240, corner_radius=14,
                                      fg_color=("gray85", "gray20"), font=ctk.CTkFont(size=64))
        self.art_label.grid(row=0, column=0, padx=16, pady=(16, 8))

        self.title_label = ctk.CTkLabel(w, text="", font=ctk.CTkFont(size=15, weight="bold"),
                                        wraplength=300, justify="center")
        self.title_label.grid(row=1, column=0, padx=12)
        self.artist_label = ctk.CTkLabel(w, text="", font=ctk.CTkFont(size=12),
                                         text_color=("gray40", "gray60"), wraplength=300, justify="center")
        self.artist_label.grid(row=2, column=0, padx=12)

        self.lyric_label = ctk.CTkLabel(w, text="", font=ctk.CTkFont(size=13),
                                        wraplength=300, justify="center")
        self.lyric_label.grid(row=3, column=0, padx=12, pady=(10, 4), sticky="n")
        w.grid_rowconfigure(3, weight=1)

        self.position_label = ctk.CTkLabel(w, text="0:00 / 0:00", font=ctk.CTkFont(size=11),
                                           text_color=("gray45", "gray55"))
        self.position_label.grid(row=4, column=0, sticky="e", padx=16)
        self.progress = ctk.CTkProgressBar(w, height=6, corner_radius=3)
        self.progress.set(0.0)
        self.progress.grid(row=5, column=0, sticky="ew", padx=16, pady=(0, 8))

        controls = ctk.CTkFrame(w, fg_color="transparent")
        controls.grid(row=6, column=0, pady=(0, 14))
        ctk.CTkButton(controls, text="⏮", width=52, command=self.app.control_previous).grid(row=0, column=0, padx=6)
        ctk.CTkButton(controls, text="⏯", width=52, command=self.app.control_play_pause).grid(row=0, column=1, padx=6)
        ctk.CTkButton(controls, text="⏭", width=52, command=self.app.control_next).grid(row=0, column=2, padx=6)
        ctk.CTkButton(controls, text="⧉", width=36, command=self.app.copy_now_playing,
                      fg_color=("gray70", "gray30")).grid(row=0, column=3, padx=6)
        self.window = w

    def _tick(self) -> None:
        if not self._visible or self.window is None:
            return
        try:
            media = self.app.state.media
            self.title_label.configure(text=media.title or self.app.tr("field.unknown_title"))
            self.artist_label.configure(text=media.artist or "")
            self.lyric_label.configure(text=self.app.lyrics_line())
            pos = media.effective_position_s()
            dur = media.duration_s or 0.0
            self.position_label.configure(text=f"{_fmt(pos)} / {_fmt(dur)}")
            self.progress.set(max(0.0, min(1.0, pos / dur)) if dur > 0 else 0.0)
            self._update_art(media)
            self._tick_id = self.window.after(200, self._tick)
        except Exception as exc:  # noqa: BLE001
            log.debug("mini player tick failed: %s", exc)

    def _update_art(self, media: Any) -> None:
        key = media.artwork.cache_key if media.artwork else None
        if key == self._art_key:
            return
        self._art_key = key
        if not media.artwork:
            self.art_label.configure(image=None, text="♪")
            self._art = None
            return
        try:
            from PIL import Image
            img = Image.open(io.BytesIO(media.artwork.data)).convert("RGBA")
            img.thumbnail((240, 240))
            self._art = ctk.CTkImage(light_image=img, dark_image=img, size=(240, 240))
            self.art_label.configure(image=self._art, text="")
        except Exception as exc:  # noqa: BLE001
            log.debug("mini artwork failed: %s", exc)
            self.art_label.configure(image=None, text="♪")
            self._art = None
