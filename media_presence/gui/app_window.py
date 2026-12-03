"""customtkinter メインウィンドウ。Windows 11 風のシンプルで現代的なデザイン。

- シングルスレッド（GUI スレッド）。状態は app listener → `root.after(0, ...)`。
- ウィンドウを閉じても終了せずトレイに格納。
- 日本語UI。ライト/ダークは Windows 11 の設定に追従（System）。
"""
from __future__ import annotations

import io
import json
import logging
import base64
import tkinter as tk
from typing import TYPE_CHECKING

log = logging.getLogger(__name__)

if TYPE_CHECKING:
    from ..app import MediaPresenceApp
    from ..media.models import MediaInfo
    from .tray import TrayController

try:
    import customtkinter as ctk
except Exception as exc:  # noqa: BLE001
    raise RuntimeError("customtkinter が必要です: pip install customtkinter") from exc


def _fmt_mmss(seconds: float) -> str:
    try:
        s = int(max(0.0, float(seconds)))
    except (TypeError, ValueError):
        s = 0
    m, sec = divmod(s, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}:{m:02d}:{sec:02d}"
    return f"{m}:{sec:02d}"



def _resource_base() -> str:
    import os
    import sys
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
        return base
    # media_presence/gui -> project root
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _apply_window_icon(root) -> None:
    """ウィンドウ/タスクバーアイコンを MediaPresence のアイコンにする（assets優先）。"""
    import os
    try:
        base = _resource_base()
        ico = os.path.join(base, "assets", "icon.ico")
        png = os.path.join(base, "assets", "icon.png")
        # AppUserModelID: python.exe 等ではなく MediaPresence としてタスクバーに表示
        try:
            import win32gui  # type: ignore
            win32gui.SetCurrentProcessExplicitAppUserModelID("MediaPresence")
        except Exception:  # noqa: BLE001
            pass
        applied = False
        if os.path.exists(ico):
            try:
                root.iconbitmap(ico)
                applied = True
            except Exception:  # noqa: BLE001
                applied = False
        if os.path.exists(png):
            try:
                import tkinter as _tk
                img = _tk.PhotoImage(file=png)
                root.iconphoto(True, img)
                root._icon_img = img  # 参照保持
                applied = True
            except Exception:  # noqa: BLE001
                pass
        if not applied:
            # フォールバック: 生成アイコン
            try:
                from .tray import _default_icon_image
                import io
                pil = _default_icon_image(64)
                buf = io.BytesIO(); pil.save(buf, "PNG")
                import tkinter as _tk
                img = _tk.PhotoImage(data=base64.b64encode(buf.getvalue()))
                root.iconphoto(True, img); root._icon_img = img
            except Exception:  # noqa: BLE001
                pass
    except Exception as exc:  # noqa: BLE001
        log.debug("apply window icon failed: %s", exc)
def run_gui(app: "MediaPresenceApp", minimized: bool = False) -> None:
    """GUI を起動してメインループを回す（app は start() 済み）。"""
    ctk.set_appearance_mode("System")
    ctk.set_default_color_theme("blue")

    root = ctk.CTk()
    root.title(app.tr("app.title"))
    _apply_window_icon(root)
    try:
        root.attributes("-topmost", bool(app.config.always_on_top))
    except Exception:  # noqa: BLE001
        pass
    root.geometry("560x560")
    root.minsize(460, 480)

    window = _MainWindow(app, root)
    # ミニプレイヤー（歌詞同期表示）
    from .mini_player import MiniPlayer
    mini = MiniPlayer(app, root)
    window.mini = mini
    app.on_mini_player_toggle = mini.toggle
    if app.config.mini_player_enabled:
        root.after(500, mini.show)
    # レスポンシブ: ウィンドウ幅に合わせて折返し幅を更新
    def _on_resize(event=None):
        try:
            if event is not None and getattr(event, "widget", None) is not root:
                return
            window.on_resize(root.winfo_width())
        except Exception:  # noqa: BLE001
            pass

    root.bind("<Configure>", _on_resize)

    # トレイ
    from .tray import TrayController

    tray = TrayController(
        app,
        on_show=lambda: root.after(0, window.show),
        on_hide=lambda: root.after(0, window.hide),
        on_quit=lambda: root.after(0, window.quit),
    )
    window.tray = tray
    tray.start()
    app.on_track_change = lambda info: tray.notify("MediaPresence", (info.title or "") + (" — " + info.artist if info.artist else ""))
    app.on_quit_request = lambda: root.after(0, window.quit)
    app.on_update_available = lambda version: tray.notify(
        "MediaPresence", f"v{version} が利用可能です（設定から更新できます）"
    )

    app.add_listener(lambda state: root.after(0, window.refresh_from_state))

    root.protocol("WM_DELETE_WINDOW", window.on_close_request)
    window.refresh_from_state()
    _on_resize()

    # 再生位置の軽量更新（1秒ごと、再生中のみ）。CPU 抑制のため最小限。
    def tick_position() -> None:
        window.update_position_label()
        window.update_stats()
        window.update_lyrics()
        root.after(500, tick_position)

    root.after(500, tick_position)
    if minimized:
        root.after(300, window.hide)

    try:
        root.mainloop()
    finally:
        mini.close()
        tray.stop()


class _MainWindow:
    def __init__(self, app: "MediaPresenceApp", root: ctk.CTk) -> None:
        self.app = app
        self.root = root
        self.tray: TrayController | None = None
        self._artwork_ctk = None
        self._artwork_key = None
        self._visible = True

        pad = 16
        root.grid_columnconfigure(0, weight=1)

        # ---- ヘッダ ----
        header = ctk.CTkFrame(root, corner_radius=0, fg_color=("gray92", "gray14"))
        header.grid(row=0, column=0, sticky="ew")
        header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(header, text=app.tr("app.title"), font=ctk.CTkFont(size=20, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=pad, pady=(12, 0))
        ctk.CTkLabel(header, text=app.tr("app.subtitle"), text_color=("gray40", "gray60"),
                     font=ctk.CTkFont(size=12)).grid(row=1, column=0, sticky="w", padx=pad, pady=(0, 12))

        # メニュータブ（再生 / 設定 / 機能一覧 / 使い方）
        self.tabview = ctk.CTkTabview(root, corner_radius=12)
        self.tabview.grid(row=1, column=0, sticky="nsew", padx=12, pady=(8, 12))
        root.grid_rowconfigure(1, weight=1)
        tab_play = self.tabview.add("再生・状態")
        tab_settings = self.tabview.add("設定")
        tab_features = self.tabview.add("機能一覧")
        tab_usage = self.tabview.add("使い方")
        tab_detail = self.tabview.add("詳細設定")
        tab_history = self.tabview.add(app.tr("tab.history"))
        tab_integrations = self.tabview.add(app.tr("tab.integrations"))
        try:
            self.tabview.configure(command=self._on_tab_changed)
        except Exception:  # noqa: BLE001
            pass

        body = ctk.CTkScrollableFrame(tab_play, corner_radius=0, fg_color="transparent")
        body.pack(fill="both", expand=True)
        body.grid_columnconfigure(0, weight=1)
        settings_body = ctk.CTkScrollableFrame(tab_settings, corner_radius=0, fg_color="transparent")
        settings_body.pack(fill="both", expand=True)
        settings_body.grid_columnconfigure(0, weight=1)

        _features_text = """
■ メディア連携 (GSMTC)
 ・Windows標準メディアプレーヤーを優先検出
 ・曲名 / アーティスト / アルバム / アルバムアーティスト
 ・アルバムジャケット抽出 (端末内キャッシュ/GUI表示)
 ・再生状態 (再生中/一時停止/停止/切替)
 ・再生位置 / 総時間 / トラックn/N / ジャンル
 ・シャッフル / リピート / 再生速度 / ソースアプリ

■ Discord Rich Presence
 ・Listening表示 / 曲名 / アーティスト / アルバム
 ・再生経過 (timestamps start/end・進捗バー)
 ・一時停止 (進行停止+表示) / 停止 (クリア)
 ・large_image / large_text / small_image / small_text
 ・buttons (最大2) / party (n/N) / status_display_type
 ・details/state/large/small url
 ・カスタム表示テンプレート (変数拡張: genre/repeat/rate/残り時間 等)
 ・large_text / small_text / ボタンのテンプレート
 ・開始時刻オフセット / endタイムスタンプ / activity type
 ・送信統計 (送信/クリア/エラー)
 ・接続状態表示 / 再接続 / 未起動でも動作

■ 新しい機能
 ・再生履歴・統計 (端末内のみ / 回数・視聴時間・人気曲/アーティスト・CSV出力)
 ・グローバルホットキー (Ctrl+Alt+P 等。既定OFF)
 ・歌詞 (.lrc) の同期表示 / コンパクトなミニプレイヤー
 ・外部連携: 汎用Webhook / Last.fm Scrobble (**既定OFF・オプトイン**)

■ デスクトップ
 ・Windows 11風GUI / タスクトレイ常駐
 ・Windows起動時自動起動 / 自動更新ON-OFF
 ・曲変化トレイ通知 / 言語 ja-en / テーマ
 ・設定の書き出し/読み込み / キャッシュ消去
 ・単一インスタンス / EXE単体

■ セキュリティ
 ・外部連携は既定OFF。有効化した場合のみ外部通信が発生します
 ・Discord は client_id(公開ID) のみ。token は不要
 ・ログに曲情報を記録しない / 履歴は端末内のみ

※ 音量・再生・停止は「本体」(Windowsメディアプレーヤー)でも操作できます。
※ 言語変更はアプリの再起動が必要です。
"""
        ft = ctk.CTkTextbox(tab_features, wrap="word", font=ctk.CTkFont(size=13))
        ft.pack(fill="both", expand=True, padx=8, pady=8)
        ft.insert("1.0", _features_text.strip())
        ft.configure(state="disabled")
        _usage_text = """1. Discord デスクトップを起動
2. dist\MediaPresence.exe を起動 (初期言語=日本語)
3. Windowsメディアプレーヤーで曲を再生 (音量・再生は本体で)
4. Discordプロフィールで Listening to MediaPresence を確認

・曲変更/一時停止/停止は自動反映 (自動更新ON)
・トレイから 表示/非表示・自動更新・自動起動・再接続・終了・ミニプレイヤー
・設定タブ: Application ID / テンプレート / 言語 / テーマ / ホットキー / 歌詞
・履歴・統計タブ: 再生回数/視聴時間/人気曲・CSV書き出し
・外部連携タブ: Webhook / Last.fm (既定OFF。有効化すると外部通信します)
・言語を変えた時はアプリの再起動が必要です
"""
        ut = ctk.CTkTextbox(tab_usage, wrap="word", font=ctk.CTkFont(size=13))
        ut.pack(fill="both", expand=True, padx=8, pady=8)
        ut.insert("1.0", _usage_text.strip())
        ut.configure(state="disabled")

        # ---- 現在の再生 ----
        now_card = ctk.CTkFrame(body, corner_radius=12)
        now_card.grid(row=0, column=0, sticky="ew", padx=pad, pady=(pad, 8))
        now_card.grid_columnconfigure(1, weight=1)

        self.artwork_label = ctk.CTkLabel(now_card, text="♪", width=96, height=96,
                                          fg_color=("gray85", "gray20"), corner_radius=10,
                                          font=ctk.CTkFont(size=40))
        self.artwork_label.grid(row=0, column=0, rowspan=4, padx=pad, pady=pad)

        self.status_badge = ctk.CTkLabel(now_card, text=app.tr("playback.unknown"),
                                         corner_radius=8, fg_color=("gray80", "gray25"),
                                         font=ctk.CTkFont(size=12, weight="bold"), width=80, height=24)
        self.status_badge.grid(row=0, column=1, sticky="w", padx=(0, pad), pady=(pad, 2))

        self.title_label = ctk.CTkLabel(now_card, text=app.tr("field.unknown_title"),
                                        font=ctk.CTkFont(size=16, weight="bold"), anchor="w", justify="left", wraplength=380)
        self.title_label.grid(row=1, column=1, sticky="ew", padx=(0, pad))
        self.artist_label = ctk.CTkLabel(now_card, text="", text_color=("gray35", "gray65"),
                                         anchor="w", justify="left", wraplength=380)
        self.artist_label.grid(row=2, column=1, sticky="ew", padx=(0, pad))
        self.album_label = ctk.CTkLabel(now_card, text="", text_color=("gray45", "gray55"),
                                        anchor="w", justify="left", wraplength=380, font=ctk.CTkFont(size=12))
        self.album_label.grid(row=3, column=1, sticky="ew", padx=(0, pad), pady=(0, 4))

        # 進捗
        self.position_label = ctk.CTkLabel(now_card, text="0:00 / 0:00", text_color=("gray40", "gray60"),
                                           font=ctk.CTkFont(size=12))
        self.position_label.grid(row=4, column=0, columnspan=2, sticky="e", padx=pad, pady=(0, 4))
        self.progress = ctk.CTkProgressBar(now_card, height=8, corner_radius=4)
        self.progress.set(0)
        self.progress.grid(row=5, column=0, columnspan=2, sticky="ew", padx=pad, pady=(0, 4))

        # 歌詞（.lrc が見つかった場合のみ表示）
        self.lyric_hint = ctk.CTkLabel(now_card, text="", font=ctk.CTkFont(size=12),
                                       text_color=("#005a9e", "#4fc3f7"), wraplength=380,
                                       justify="center", anchor="center")
        self.lyric_hint.grid(row=6, column=0, columnspan=2, sticky="ew", padx=pad, pady=(0, 8))

        # 音量（Windows Core Audio）。本体再生はそのまま、音量/再生停止は専用アプリから
        # ---- 状態 ----
        status_card = ctk.CTkFrame(body, corner_radius=12)
        status_card.grid(row=1, column=0, sticky="ew", padx=pad, pady=8)
        status_card.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(status_card, text=app.tr("section.status"), font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=pad, pady=(pad, 6))

        ctk.CTkLabel(status_card, text=app.tr("status.discord"), anchor="w").grid(row=1, column=0, sticky="w", padx=pad)
        self.discord_status_label = ctk.CTkLabel(status_card, text="—", anchor="w")
        self.discord_status_label.grid(row=1, column=1, sticky="w", padx=(0, pad))

        ctk.CTkLabel(status_card, text=app.tr("player.source"), anchor="w").grid(row=2, column=0, sticky="w", padx=pad, pady=(4, pad))
        self.player_status_label = ctk.CTkLabel(status_card, text=app.tr("player.not_detected"), anchor="w")
        self.player_status_label.grid(row=2, column=1, sticky="w", padx=(0, pad), pady=(4, pad))
        ctk.CTkLabel(status_card, text="Presence", anchor="w").grid(row=3, column=0, sticky="w", padx=pad, pady=(0, pad))
        self.stats_label = ctk.CTkLabel(status_card, text="送信0 / クリア0 / エラー0", anchor="w", text_color=("gray45", "gray55"))
        self.stats_label.grid(row=3, column=1, sticky="w", padx=(0, pad), pady=(0, pad))

        # ---- 設定 ----
        settings_card = ctk.CTkFrame(settings_body, corner_radius=12)
        settings_card.grid(row=0, column=0, sticky="ew", padx=pad, pady=pad)
        settings_card.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(settings_card, text=app.tr("section.settings"), font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=pad, pady=(pad, 6))

        self.auto_update_var = tk.BooleanVar(value=app.state.auto_update)
        ctk.CTkSwitch(settings_card, text=app.tr("setting.auto_update"), variable=self.auto_update_var,
                      command=self._on_toggle_auto_update).grid(row=1, column=0, sticky="w", padx=pad, pady=4)

        self.autostart_var = tk.BooleanVar(value=app.state.autostart)
        ctk.CTkSwitch(settings_card, text=app.tr("setting.autostart"), variable=self.autostart_var,
                      command=self._on_toggle_autostart).grid(row=2, column=0, sticky="w", padx=pad, pady=4)
        self.topmost_var = tk.BooleanVar(value=app.config.always_on_top)
        ctk.CTkSwitch(settings_card, text="常に最前面に表示", variable=self.topmost_var,
                      command=self._on_toggle_topmost).grid(row=3, column=0, sticky="w", padx=pad, pady=4)
        self.autoadjust_var = tk.BooleanVar(value=app.config.auto_adjust)
        ctk.CTkSwitch(settings_card, text="自動調整（ウィンドウ追従）", variable=self.autoadjust_var,
                      command=self._on_toggle_autoadjust).grid(row=4, column=0, sticky="w", padx=pad, pady=4)

        ctk.CTkLabel(settings_card, text=app.tr("setting.discord_client_id"), anchor="w").grid(row=3, column=0, sticky="w", padx=pad, pady=(8, 2))
        self.client_id_entry = ctk.CTkEntry(settings_card, placeholder_text="123456789012345678")
        self.client_id_entry.insert(0, app.config.discord_client_id)
        self.client_id_entry.grid(row=4, column=0, sticky="ew", padx=pad)
        ctk.CTkLabel(settings_card, text=app.tr("setting.discord_client_id_hint"), text_color=("gray45", "gray55"),
                     font=ctk.CTkFont(size=11), anchor="w", justify="left", wraplength=460).grid(row=5, column=0, sticky="w", padx=pad, pady=(2, 4))

        ctk.CTkLabel(settings_card, text=app.tr("setting.artwork_asset_key"), anchor="w").grid(row=6, column=0, sticky="w", padx=pad, pady=(4, 2))
        self.artwork_key_entry = ctk.CTkEntry(settings_card, placeholder_text="music")
        self.artwork_key_entry.insert(0, app.config.artwork_asset_key)
        self.artwork_key_entry.grid(row=7, column=0, sticky="ew", padx=pad, pady=(0, 4))

        # ボタン
        # 追加: 通知 / 言語 / テーマ / キャッシュ
        self.notify_var = tk.BooleanVar(value=app.config.notify_on_track_change)
        ctk.CTkSwitch(settings_card, text="曲の変化を通知", variable=self.notify_var,
                      command=lambda: app.set_notify_on_track_change(bool(self.notify_var.get()))).grid(row=8, column=0, sticky="w", padx=pad, pady=4)
        row = ctk.CTkFrame(settings_card, fg_color="transparent"); row.grid(row=9, column=0, sticky="ew", padx=pad, pady=2); row.grid_columnconfigure((0,1,2), weight=1)
        ctk.CTkOptionMenu(row, values=["ja","en"], command=app.set_language, variable=tk.StringVar(value=app._lang)).grid(row=0, column=0, padx=2, sticky="ew")
        ctk.CTkLabel(settings_card, text="言語変更は再起動が必要です", text_color=("gray45", "gray55"), font=ctk.CTkFont(size=11)).grid(row=10, column=0, sticky="w", padx=pad, pady=(0, 2))
        ctk.CTkOptionMenu(row, values=["system","light","dark"], command=app.set_theme, variable=tk.StringVar(value=app.config.theme)).grid(row=0, column=1, padx=2, sticky="ew")
        ctk.CTkButton(row, text="キャッシュ消去", command=lambda: app.clear_artwork_cache(), fg_color=("gray70","gray30"), hover_color=("gray60","gray35")).grid(row=0, column=2, padx=2, sticky="ew")
        btns = ctk.CTkFrame(settings_card, fg_color="transparent")
        btns.grid(row=11, column=0, sticky="ew", padx=pad, pady=(8, pad))
        btns.grid_columnconfigure((0, 1, 2, 3), weight=1)
        ctk.CTkButton(btns, text=app.tr("button.save"), command=self._on_save_settings).grid(row=0, column=0, padx=2, sticky="ew")
        ctk.CTkButton(btns, text=app.tr("button.refresh"), command=app.refresh_now,
                      fg_color=("gray70", "gray30"), hover_color=("gray60", "gray35")).grid(row=0, column=1, padx=2, sticky="ew")
        ctk.CTkButton(btns, text=app.tr("button.reconnect"), command=app.reconnect_discord,
                      fg_color=("gray70", "gray30"), hover_color=("gray60", "gray35")).grid(row=0, column=2, padx=2, sticky="ew")
        ctk.CTkButton(btns, text=app.tr("button.quit"), command=self.quit,
                      fg_color=("#c42b1c", "#a3261a"), hover_color=("#a3261a", "#8a1f15")).grid(row=0, column=3, padx=2, sticky="ew")
        ctk.CTkButton(settings_card, text=app.tr("button.mini_player"),
                      command=lambda: app._toggle_mini_player(),
                      fg_color=("gray70", "gray30"), hover_color=("gray60", "gray35")).grid(
            row=18, column=0, sticky="ew", padx=pad, pady=(4, 2))

        # ---- プライバシー / アプリ自動更新 ----
        self.music_only_var = tk.BooleanVar(value=app.config.music_only)
        ctk.CTkSwitch(settings_card, text="音楽のみ共有（動画のタイトルは送らない）",
                      variable=self.music_only_var, command=self._on_toggle_music_only).grid(
            row=20, column=0, sticky="w", padx=pad, pady=4)
        self.app_update_var = tk.BooleanVar(value=app.config.app_update_enabled)
        ctk.CTkSwitch(settings_card, text="最新版を自動確認（GitHub Releases）",
                      variable=self.app_update_var, command=self._on_toggle_app_update).grid(
            row=21, column=0, sticky="w", padx=pad, pady=4)
        self.update_auto_var = tk.BooleanVar(value=app.config.update_auto_install)
        ctk.CTkSwitch(settings_card, text="見つかったら自動更新して再起動",
                      variable=self.update_auto_var, command=self._on_toggle_update_auto).grid(
            row=22, column=0, sticky="w", padx=pad, pady=4)
        ctk.CTkLabel(settings_card, text="更新先リポジトリ（owner/repo）", anchor="w").grid(
            row=23, column=0, sticky="w", padx=pad, pady=(6, 2))
        self.update_repo_entry = ctk.CTkEntry(settings_card, placeholder_text="MediaPresence/MediaPresence.github.io")
        self.update_repo_entry.insert(0, app.config.update_repo)
        self.update_repo_entry.grid(row=24, column=0, sticky="ew", padx=pad)
        ctk.CTkButton(settings_card, text="リポジトリを保存", command=self._save_update_repo,
                      fg_color=("gray70", "gray30"), hover_color=("gray60", "gray35")).grid(
            row=25, column=0, sticky="ew", padx=pad, pady=4)
        self.update_status_label = ctk.CTkLabel(settings_card, text="", anchor="w",
                                                text_color=("gray45", "gray55"))
        self.update_status_label.grid(row=26, column=0, sticky="w", padx=pad)
        upd_btns = ctk.CTkFrame(settings_card, fg_color="transparent")
        upd_btns.grid(row=27, column=0, sticky="ew", padx=pad, pady=(4, pad))
        upd_btns.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkButton(upd_btns, text="今すぐ確認", command=app.check_update_now,
                      fg_color=("gray70", "gray30"), hover_color=("gray60", "gray35")).grid(
            row=0, column=0, padx=2, sticky="ew")
        ctk.CTkButton(upd_btns, text="更新を適用して再起動", command=app.apply_update_now,
                      fg_color=("gray70", "gray30"), hover_color=("gray60", "gray35")).grid(
            row=0, column=1, padx=2, sticky="ew")
        ctk.CTkLabel(settings_card, text="※ 自動確認/自動更新は外部通信します（規定OFF）",
                     text_color=("gray45", "gray55"), font=ctk.CTkFont(size=11), anchor="w").grid(
            row=28, column=0, sticky="w", padx=pad, pady=(0, 4))

        # 言語ヒント
        ctk.CTkLabel(settings_card, text=app.tr("player.preferred_hint"), text_color=("gray45", "gray55"),
                     font=ctk.CTkFont(size=11)).grid(row=12, column=0, sticky="w", padx=pad, pady=(0, pad))
        # カスタム表示テンプレート / 設定のエクスポート・インポート
        ctk.CTkLabel(settings_card, text="表示テンプレート details", anchor="w").grid(row=13, column=0, sticky="w", padx=pad, pady=(4, 2))
        self.details_tpl = ctk.CTkEntry(settings_card, placeholder_text="{title} - {artist} [{n}/{total}]")
        self.details_tpl.insert(0, app.config.details_template)
        self.details_tpl.grid(row=14, column=0, sticky="ew", padx=pad)
        ctk.CTkLabel(settings_card, text="表示テンプレート state", anchor="w").grid(row=15, column=0, sticky="w", padx=pad, pady=(4, 2))
        self.state_tpl = ctk.CTkEntry(settings_card, placeholder_text="{album} {position}/{duration}")
        self.state_tpl.insert(0, app.config.state_template)
        self.state_tpl.grid(row=16, column=0, sticky="ew", padx=pad)
        iorow = ctk.CTkFrame(settings_card, fg_color="transparent")
        iorow.grid(row=17, column=0, sticky="ew", padx=pad, pady=(8, 2))
        iorow.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkButton(iorow, text="設定を書き出す", command=self._export_cfg, fg_color=("gray70", "gray30"), hover_color=("gray60", "gray35")).grid(row=0, column=0, padx=2, sticky="ew")
        ctk.CTkButton(iorow, text="設定を読み込む", command=self._import_cfg, fg_color=("gray70", "gray30"), hover_color=("gray60", "gray35")).grid(row=0, column=1, padx=2, sticky="ew")

        # ---- 追加機能（ホットキー / 歌詞 / 履歴） ----
        extras = ctk.CTkFrame(settings_body, corner_radius=12)
        extras.grid(row=1, column=0, sticky="ew", padx=pad, pady=(0, pad))
        extras.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(extras, text="追加機能", font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=pad, pady=(pad, 6))

        self.hotkeys_var = tk.BooleanVar(value=app.config.hotkeys_enabled)
        ctk.CTkSwitch(extras, text="グローバルホットキー（Windows）", variable=self.hotkeys_var,
                      command=self._on_toggle_hotkeys).grid(row=1, column=0, columnspan=2,
                                                            sticky="w", padx=pad, pady=2)
        self.hk_entries: dict[str, object] = {}
        hk_labels = {
            "play_pause": "再生/一時停止", "next": "次の曲", "previous": "前の曲", "stop": "停止",
            "copy": "曲情報をコピー", "mute": "ミュート", "mini_player": "ミニプレイヤー",
        }
        hk_row = 2
        for action, label in hk_labels.items():
            ctk.CTkLabel(extras, text=label, anchor="w").grid(
                row=hk_row, column=0, sticky="w", padx=pad, pady=2)
            e = ctk.CTkEntry(extras, placeholder_text="Ctrl+Alt+P")
            e.insert(0, str(app.config.hotkeys.get(action, "")))
            e.grid(row=hk_row, column=1, sticky="ew", padx=(0, pad), pady=2)
            self.hk_entries[action] = e
            hk_row += 1
        ctk.CTkButton(extras, text="ホットキーを保存", command=self._save_hotkeys,
                      fg_color=("gray70", "gray30"), hover_color=("gray60", "gray35")).grid(
            row=hk_row, column=0, columnspan=2, sticky="ew", padx=pad, pady=4)

        self.lyrics_var = tk.BooleanVar(value=app.config.lyrics_enabled)
        ctk.CTkSwitch(extras, text="歌詞 (.lrc) を表示", variable=self.lyrics_var,
                      command=lambda: app.set_lyrics_enabled(bool(self.lyrics_var.get()))).grid(
            row=hk_row + 1, column=0, columnspan=2, sticky="w", padx=pad, pady=2)
        self.lyrics_file_entry = ctk.CTkEntry(extras, placeholder_text="歌詞ファイル (.lrc) のパス（任意）")
        self.lyrics_file_entry.insert(0, app.config.lyrics_file)
        self.lyrics_file_entry.grid(row=hk_row + 2, column=1, sticky="ew", padx=(0, pad), pady=2)
        ctk.CTkLabel(extras, text="歌詞ファイル", anchor="w").grid(
            row=hk_row + 2, column=0, sticky="w", padx=pad, pady=2)
        ctk.CTkButton(extras, text="選択…", command=self._pick_lyrics_file,
                      fg_color=("gray70", "gray30")).grid(row=hk_row + 3, column=1, sticky="e",
                                                          padx=(0, pad), pady=2)

        self.history_var = tk.BooleanVar(value=app.config.history_enabled)
        ctk.CTkSwitch(extras, text="再生履歴を記録（端末内のみ）", variable=self.history_var,
                      command=lambda: app.set_history_enabled(bool(self.history_var.get()))).grid(
            row=hk_row + 4, column=0, columnspan=2, sticky="w", padx=pad, pady=2)
        self.mini_start_var = tk.BooleanVar(value=app.config.mini_player_enabled)
        ctk.CTkSwitch(extras, text="起動時にミニプレイヤーを開く", variable=self.mini_start_var,
                      command=lambda: app.set_mini_player_enabled(bool(self.mini_start_var.get()))).grid(
            row=hk_row + 5, column=0, columnspan=2, sticky="w", padx=pad, pady=(2, pad))

        # ---- 詳細設定（全機能をGUIから操作） ----
        detail_body = ctk.CTkScrollableFrame(tab_detail, corner_radius=0, fg_color="transparent")
        detail_body.pack(fill="both", expand=True)
        detail_body.grid_columnconfigure(0, weight=1)
        card = ctk.CTkFrame(detail_body, corner_radius=12)
        card.grid(row=0, column=0, sticky="ew", padx=pad, pady=pad)
        card.grid_columnconfigure(1, weight=1)
        cfg = app.config
        r = 0

        def row(label, widget):
            nonlocal r
            ctk.CTkLabel(card, text=label, anchor="w").grid(row=r, column=0, sticky="w", padx=pad, pady=3)
            widget.grid(row=r, column=1, sticky="ew", padx=(0, pad), pady=3)
            r += 1

        def entry(val=""):
            e = ctk.CTkEntry(card)
            if val:
                e.insert(0, str(val))
            return e

        self.d_appname = entry(cfg.app_name); row("Discord表示名", self.d_appname)
        self.d_paused = entry(cfg.paused_label); row("一時停止の文言", self.d_paused)
        self.d_stopped = entry(cfg.stopped_label); row("停止の文言", self.d_stopped)
        self.d_showartist = tk.BooleanVar(value=cfg.show_artist)
        self.d_showalbum = tk.BooleanVar(value=cfg.show_album)
        self.d_showtrack = tk.BooleanVar(value=cfg.show_track_number)
        self.d_stoppedpres = tk.BooleanVar(value=cfg.presence_when_stopped)
        checks = ctk.CTkFrame(card, fg_color="transparent")
        ctk.CTkCheckBox(checks, text="アーティスト表示", variable=self.d_showartist).grid(row=0, column=0, sticky="w", padx=2)
        ctk.CTkCheckBox(checks, text="アルバム表示", variable=self.d_showalbum).grid(row=0, column=1, sticky="w", padx=2)
        ctk.CTkCheckBox(checks, text="トラックn/N", variable=self.d_showtrack).grid(row=1, column=0, sticky="w", padx=2)
        ctk.CTkCheckBox(checks, text="停止時も表示", variable=self.d_stoppedpres).grid(row=1, column=1, sticky="w", padx=2)
        row("表示オプション", checks)

        self.d_statusdisp = ctk.CTkOptionMenu(card, values=["既定", "名前", "アーティスト", "曲"])
        self.d_statusdisp.set({0: "既定", 1: "名前", 2: "アーティスト", 3: "曲"}.get(cfg.status_display_type or 0, "既定"))
        row("メンバーリスト表示", self.d_statusdisp)

        self.d_smallkey = entry(cfg.small_image_key); row("小アイコンのアセット名", self.d_smallkey)
        self.d_smalltext = entry(cfg.small_text); row("小アイコンのテキスト", self.d_smalltext)
        self.d_partyid = entry(cfg.party_id); row("party ID（任意）", self.d_partyid)
        self.d_durl = entry(cfg.details_url); row("details URL（任意）", self.d_durl)
        self.d_surl = entry(cfg.state_url); row("state URL（任意）", self.d_surl)
        self.d_lurl = entry(cfg.large_url); row("large URL（任意）", self.d_lurl)
        self.d_smurl = entry(cfg.small_url); row("small URL（任意）", self.d_smurl)

        # buttons 2組
        btns = list(cfg.buttons or [])
        self.d_btn_label = []
        self.d_btn_url = []
        for i in range(2):
            lab = entry(btns[i].get("label", "") if i < len(btns) and isinstance(btns[i], dict) else "")
            url = entry(btns[i].get("url", "") if i < len(btns) and isinstance(btns[i], dict) else "")
            self.d_btn_label.append(lab); self.d_btn_url.append(url)
            holder = ctk.CTkFrame(card, fg_color="transparent")
            lab.grid(in_=holder, row=0, column=0, sticky="ew", padx=2)
            url.grid(in_=holder, row=0, column=1, sticky="ew", padx=2)
            holder.grid_columnconfigure((0, 1), weight=1)
            row(f"ボタン{i+1} label / url(http(s))", holder)

        self.d_update = entry(cfg.update_interval_ms); row("更新間隔(ms) 再生中", self.d_update)
        self.d_pausedint = entry(cfg.paused_interval_ms); row("更新間隔(ms) 一時停止", self.d_pausedint)
        self.d_idleint = entry(cfg.idle_interval_ms); row("更新間隔(ms) 未検出", self.d_idleint)
        self.d_mindelta = entry(cfg.min_position_delta_ms); row("シーク検知しきい値(ms)", self.d_mindelta)
        self.d_preferred = entry(",".join(cfg.preferred_player_substrings)); row("優先プレイヤー(カンマ区切り)", self.d_preferred)

        # Discord 表示の更なる拡張
        self.d_largetpl = entry(cfg.large_text_template); row("large_text テンプレート", self.d_largetpl)
        self.d_smalltpl = entry(cfg.small_text_template); row("small_text テンプレート", self.d_smalltpl)
        self.d_tsoffset = entry(cfg.timestamp_offset_s); row("開始時刻オフセット(秒)", self.d_tsoffset)
        self.d_atype = ctk.CTkOptionMenu(card, values=["2 Listening", "0 Playing", "3 Watching", "5 Competing"])
        self.d_atype.set({0: "0 Playing", 2: "2 Listening", 3: "3 Watching", 5: "5 Competing"}.get(
            int(cfg.activity_type or 2), "2 Listening"))
        row("Activity type", self.d_atype)
        self.d_showend = tk.BooleanVar(value=cfg.show_end_timestamp)
        self.d_btntpl = tk.BooleanVar(value=cfg.button_templates_enabled)
        extras_checks = ctk.CTkFrame(card, fg_color="transparent")
        ctk.CTkCheckBox(extras_checks, text="end タイムスタンプを送る", variable=self.d_showend).grid(row=0, column=0, sticky="w", padx=2)
        ctk.CTkCheckBox(extras_checks, text="ボタンもテンプレート展開", variable=self.d_btntpl).grid(row=0, column=1, sticky="w", padx=2)
        row("追加オプション", extras_checks)

        ctk.CTkButton(card, text="詳細設定を保存（再起動で反映）", command=self._save_detail).grid(
            row=r, column=0, columnspan=2, sticky="ew", padx=pad, pady=(10, pad))

        # ---- 履歴・統計タブ ----
        hist_body = ctk.CTkScrollableFrame(tab_history, corner_radius=0, fg_color="transparent")
        hist_body.pack(fill="both", expand=True)
        hist_body.grid_columnconfigure(0, weight=1)
        hcard = ctk.CTkFrame(hist_body, corner_radius=12)
        hcard.grid(row=0, column=0, sticky="ew", padx=pad, pady=pad)
        hcard.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(hcard, text=app.tr("section.history"),
                     font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=pad, pady=(pad, 6))
        self.history_summary = ctk.CTkLabel(hcard, text="読み込み中…", justify="left", anchor="w",
                                            font=ctk.CTkFont(size=12))
        self.history_summary.grid(row=1, column=0, sticky="w", padx=pad)
        ctk.CTkLabel(hcard, text="人気の曲 / アーティスト", font=ctk.CTkFont(size=12, weight="bold")).grid(
            row=2, column=0, sticky="w", padx=pad, pady=(10, 2))
        self.history_top = ctk.CTkTextbox(hcard, height=130, wrap="word", font=ctk.CTkFont(size=12))
        self.history_top.grid(row=3, column=0, sticky="ew", padx=pad)
        self.history_top.configure(state="disabled")
        ctk.CTkLabel(hcard, text="最近再生した曲", font=ctk.CTkFont(size=12, weight="bold")).grid(
            row=4, column=0, sticky="w", padx=pad, pady=(10, 2))
        self.history_recent = ctk.CTkTextbox(hcard, height=180, wrap="word", font=ctk.CTkFont(size=12))
        self.history_recent.grid(row=5, column=0, sticky="ew", padx=pad)
        self.history_recent.configure(state="disabled")
        hbtns = ctk.CTkFrame(hcard, fg_color="transparent")
        hbtns.grid(row=6, column=0, sticky="ew", padx=pad, pady=(8, pad))
        hbtns.grid_columnconfigure((0, 1, 2), weight=1)
        ctk.CTkButton(hbtns, text=app.tr("button.refresh"), command=self._refresh_history,
                      fg_color=("gray70", "gray30")).grid(row=0, column=0, padx=2, sticky="ew")
        ctk.CTkButton(hbtns, text=app.tr("button.export_csv"), command=self._export_history,
                      fg_color=("gray70", "gray30")).grid(row=0, column=1, padx=2, sticky="ew")
        ctk.CTkButton(hbtns, text=app.tr("button.clear"), command=self._clear_history,
                      fg_color=("#c42b1c", "#a3261a")).grid(row=0, column=2, padx=2, sticky="ew")

        # ---- 外部連携タブ（既定OFF・オプトイン） ----
        int_body = ctk.CTkScrollableFrame(tab_integrations, corner_radius=0, fg_color="transparent")
        int_body.pack(fill="both", expand=True)
        int_body.grid_columnconfigure(0, weight=1)
        icard = ctk.CTkFrame(int_body, corner_radius=12)
        icard.grid(row=0, column=0, sticky="ew", padx=pad, pady=pad)
        icard.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(icard, text=app.tr("section.integrations"),
                     font=ctk.CTkFont(size=14, weight="bold")).grid(row=0, column=0, columnspan=2,
                                                                    sticky="w", padx=pad, pady=(pad, 4))
        ctk.CTkLabel(icard, text="⚠ 有効化すると曲情報が外部へ送信されます。既定はOFFです。",
                     text_color=("#c42b1c", "#ff7b72"), font=ctk.CTkFont(size=11),
                     wraplength=420, justify="left").grid(row=1, column=0, columnspan=2, sticky="w",
                                                          padx=pad, pady=(0, 8))
        self.int_enabled = tk.BooleanVar(value=app.config.integrations_enabled)
        ctk.CTkSwitch(icard, text="外部連携を許可する（マスター）", variable=self.int_enabled).grid(
            row=2, column=0, columnspan=2, sticky="w", padx=pad, pady=2)
        self.webhook_enabled = tk.BooleanVar(value=app.config.webhook_enabled)
        ctk.CTkSwitch(icard, text="Webhook", variable=self.webhook_enabled).grid(
            row=3, column=0, columnspan=2, sticky="w", padx=pad, pady=2)
        def int_entry(val=""):
            e = ctk.CTkEntry(icard)
            if val:
                e.insert(0, str(val))
            return e

        def row_widget(label: str, widget: object, r: int) -> None:
            ctk.CTkLabel(icard, text=label, anchor="w").grid(row=r, column=0, sticky="w", padx=pad, pady=3)
            widget.grid(row=r, column=1, sticky="ew", padx=(0, pad), pady=3)

        self.webhook_url = int_entry(app.config.webhook_url)
        row_widget("Webhook URL (http/https)", self.webhook_url, 4)
        self.webhook_events = ctk.CTkOptionMenu(icard, values=["both", "nowplaying", "scrobble"])
        self.webhook_events.set(app.config.webhook_events)
        row_widget("送信イベント", self.webhook_events, 5)
        self.webhook_headers = int_entry(json.dumps(app.config.webhook_headers, ensure_ascii=False))
        row_widget("追加ヘッダ (JSON)", self.webhook_headers, 6)
        self.lastfm_enabled = tk.BooleanVar(value=app.config.lastfm_enabled)
        ctk.CTkSwitch(icard, text="Last.fm Scrobble", variable=self.lastfm_enabled).grid(
            row=7, column=0, columnspan=2, sticky="w", padx=pad, pady=2)
        self.lastfm_key = int_entry(app.config.lastfm_api_key)
        row_widget("API key", self.lastfm_key, 8)
        self.lastfm_secret = int_entry(app.config.lastfm_api_secret)
        self.lastfm_secret.configure(show="*")
        row_widget("API secret (署名用)", self.lastfm_secret, 9)
        self.lastfm_session = int_entry(app.config.lastfm_session_key)
        self.lastfm_session.configure(show="*")
        row_widget("Session key", self.lastfm_session, 10)
        ctk.CTkLabel(icard, text="※ 認証情報は有効化した場合のみ config.json に保存されます。",
                     text_color=("gray45", "gray55"), font=ctk.CTkFont(size=11),
                     wraplength=420, justify="left").grid(row=11, column=0, columnspan=2, sticky="w",
                                                          padx=pad, pady=(2, 4))
        ibtns = ctk.CTkFrame(icard, fg_color="transparent")
        ibtns.grid(row=12, column=0, columnspan=2, sticky="ew", padx=pad, pady=6)
        ibtns.grid_columnconfigure((0, 1, 2), weight=1)
        ctk.CTkButton(ibtns, text="保存", command=self._save_integrations).grid(row=0, column=0, padx=2, sticky="ew")
        ctk.CTkButton(ibtns, text=app.tr("button.test"), command=self._test_webhook,
                      fg_color=("gray70", "gray30")).grid(row=0, column=1, padx=2, sticky="ew")
        ctk.CTkButton(ibtns, text="状態を更新", command=self._refresh_integration_status,
                      fg_color=("gray70", "gray30")).grid(row=0, column=2, padx=2, sticky="ew")
        self.integration_status = ctk.CTkLabel(icard, text="送信 0 / エラー 0", anchor="w",
                                               text_color=("gray45", "gray55"))
        self.integration_status.grid(row=13, column=0, columnspan=2, sticky="w", padx=pad, pady=(0, pad))

    def on_resize(self, width: int) -> None:
        """ウィンドウ幅に合わせてテキスト折返しを調整（レスポンシブ）。"""
        if not self.app.config.auto_adjust:
            return
        try:
            wrap = max(170, min(560, int(width) - 190))
            for label in (getattr(self, "title_label", None), getattr(self, "artist_label", None),
                          getattr(self, "album_label", None)):
                if label is not None:
                    label.configure(wraplength=wrap)
        except Exception:  # noqa: BLE001
            pass

    # ---- トレイ連携 ----
    def on_close_request(self) -> None:
        self.hide()  # 閉じても終了しない

    def show(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self._visible = True

    def hide(self) -> None:
        self.root.withdraw()
        self._visible = False

    def quit(self) -> None:
        self.root.quit()
        self.root.destroy()

    # ---- 設定 ----
    def _on_toggle_auto_update(self) -> None:
        self.app.set_auto_update(bool(self.auto_update_var.get()))

    def _on_toggle_music_only(self) -> None:
        self.app.set_music_only(bool(self.music_only_var.get()))

    def _on_toggle_app_update(self) -> None:
        self.app.set_app_update_enabled(bool(self.app_update_var.get()))

    def _on_toggle_update_auto(self) -> None:
        self.app.set_update_auto_install(bool(self.update_auto_var.get()))

    def _save_update_repo(self) -> None:
        self.app.set_update_repo(self.update_repo_entry.get().strip())

    def _on_toggle_autoadjust(self) -> None:
        on = bool(self.autoadjust_var.get())
        self.app.set_auto_adjust(on)
        if on:
            self.on_resize(self.root.winfo_width())

    def _on_toggle_topmost(self) -> None:
        on = bool(self.topmost_var.get())
        self.app.set_always_on_top(on)
        try:
            self.root.attributes("-topmost", on)
        except Exception:  # noqa: BLE001
            pass

    def _on_toggle_autostart(self) -> None:
        ok = self.app.set_autostart(bool(self.autostart_var.get()))
        if not ok:
            self.autostart_var.set(self.app.state.autostart)

    # ---- 追加機能のハンドラ ----
    def _on_toggle_hotkeys(self) -> None:
        ok = self.app.set_hotkeys_enabled(bool(self.hotkeys_var.get()))
        if not ok and self.hotkeys_var.get():
            self.hotkeys_var.set(False)

    def _save_hotkeys(self) -> None:
        bindings = {action: entry.get().strip() for action, entry in self.hk_entries.items()}
        self.app.set_hotkeys(bindings)

    def _pick_lyrics_file(self) -> None:
        try:
            from tkinter import filedialog
            path = filedialog.askopenfilename(filetypes=[("LRC", "*.lrc"), ("All", "*.*")])
            if path:
                self.lyrics_file_entry.delete(0, "end")
                self.lyrics_file_entry.insert(0, path)
                self.app.set_lyrics_file(path)
        except Exception as exc:  # noqa: BLE001
            log.debug("lyrics file pick failed: %s", exc)

    def _on_tab_changed(self, tab: str | None = None) -> None:
        try:
            current = self.tabview.get()
        except Exception:  # noqa: BLE001
            current = tab or ""
        if current == self.app.tr("tab.history") and hasattr(self, "history_summary"):
            self._refresh_history()
        if current == self.app.tr("tab.integrations") and hasattr(self, "integration_status"):
            self._refresh_integration_status()

    def _refresh_history(self) -> None:
        try:
            stats = self.app.history_stats()
            self.history_summary.configure(text=(
                f"再生回数 {stats['total_plays']} ・ 視聴時間 {_fmt_mmss(stats['total_listened_s'])} "
                f"・ 曲 {stats['unique_tracks']} ・ アーティスト {stats['unique_artists']} "
                f"・ 完了 {stats['completed']}"
            ))
            tops = stats.get("top_tracks", [])
            artists = stats.get("top_artists", [])
            top_text = "\n".join(
                f"{i+1}. {x['label']}  ({x['count']}回 / {_fmt_mmss(x['listened_s'])})"
                for i, x in enumerate(tops)
            ) or "（まだありません）"
            artist_text = "\n".join(
                f"{i+1}. {x['artist']}  ({x['count']}回)" for i, x in enumerate(artists)
            )
            self.history_top.configure(state="normal")
            self.history_top.delete("1.0", "end")
            self.history_top.insert("1.0", top_text + ("\n\n■ アーティスト\n" + artist_text if artist_text else ""))
            self.history_top.configure(state="disabled")
            recent = self.app.recent_history(20)
            text = "\n".join(
                f"{r.ended_at and __import__('datetime').datetime.fromtimestamp(r.ended_at).strftime('%m/%d %H:%M') or ''}  "
                f"{r.title or '（曲名なし）'}" + (f" — {r.artist}" if r.artist else "")
                + f"  [{_fmt_mmss(r.listened_s)}]"
                for r in recent
            ) or "（まだありません）"
            self.history_recent.configure(state="normal")
            self.history_recent.delete("1.0", "end")
            self.history_recent.insert("1.0", text)
            self.history_recent.configure(state="disabled")
        except Exception as exc:  # noqa: BLE001
            log.debug("history refresh failed: %s", exc)

    def _clear_history(self) -> None:
        try:
            n = self.app.clear_history()
            self._refresh_history()
            self.history_summary.configure(text=f"{n}件を削除しました")
        except Exception as exc:  # noqa: BLE001
            log.debug("history clear failed: %s", exc)

    def _export_history(self) -> None:
        try:
            from tkinter import filedialog
            path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")])
            if path:
                self.app.export_history_csv(path)
        except Exception as exc:  # noqa: BLE001
            log.debug("history export failed: %s", exc)

    def _save_integrations(self) -> None:
        cfg = self.app.config
        cfg.integrations_enabled = bool(self.int_enabled.get())
        cfg.webhook_enabled = bool(self.webhook_enabled.get())
        cfg.webhook_url = self.webhook_url.get().strip()
        cfg.webhook_events = self.webhook_events.get()
        try:
            headers = json.loads(self.webhook_headers.get() or "{}")
            cfg.webhook_headers = {str(k): str(v) for k, v in headers.items()} if isinstance(headers, dict) else {}
        except Exception:  # noqa: BLE001
            cfg.webhook_headers = {}
        cfg.lastfm_enabled = bool(self.lastfm_enabled.get())
        cfg.lastfm_api_key = self.lastfm_key.get().strip()
        cfg.lastfm_api_secret = self.lastfm_secret.get().strip()
        cfg.lastfm_session_key = self.lastfm_session.get().strip()
        cfg.save()
        self.app.apply_integration_settings()
        self._refresh_integration_status()

    def _refresh_integration_status(self) -> None:
        try:
            st = self.app.integration_stats()
            self.integration_status.configure(text=(
                f"Webhook 送信{st.get('webhook_sent', 0)} / エラー{st.get('webhook_errors', 0)}"
                f" ・ Last.fm 送信{st.get('lastfm_sent', 0)} / エラー{st.get('lastfm_errors', 0)}"
                f" ・ 未送信{st.get('skipped', 0)}"
            ))
        except Exception as exc:  # noqa: BLE001
            log.debug("integration status failed: %s", exc)

    def _test_webhook(self) -> None:
        import threading

        def worker() -> None:
            ok = self.app.test_webhook()
            self.root.after(0, lambda: self.integration_status.configure(
                text=("接続テスト: 成功" if ok else "接続テスト: 失敗（設定/URLを確認）")))

        threading.Thread(target=worker, daemon=True).start()

    def update_lyrics(self) -> None:
        try:
            text = self.app.lyrics_line() if self.app.config.lyrics_enabled else ""
            if getattr(self, "_last_lyric", None) != text:
                self._last_lyric = text
                self.lyric_hint.configure(text=text)
        except Exception as exc:  # noqa: BLE001
            log.debug("lyrics update failed: %s", exc)


    def _save_detail(self) -> None:
        cfg = self.app.config
        cfg.app_name = self.d_appname.get().strip() or "MediaPresence"
        cfg.paused_label = self.d_paused.get().strip() or "一時停止"
        cfg.stopped_label = self.d_stopped.get().strip() or "停止"
        cfg.show_artist = bool(self.d_showartist.get())
        cfg.show_album = bool(self.d_showalbum.get())
        cfg.show_track_number = bool(self.d_showtrack.get())
        cfg.presence_when_stopped = bool(self.d_stoppedpres.get())
        cfg.status_display_type = {"既定": None, "名前": 0, "アーティスト": 1, "曲": 2}.get(self.d_statusdisp.get())
        cfg.small_image_key = self.d_smallkey.get().strip()
        cfg.small_text = self.d_smalltext.get().strip()
        cfg.party_id = self.d_partyid.get().strip()
        cfg.details_url = self.d_durl.get().strip()
        cfg.state_url = self.d_surl.get().strip()
        cfg.large_url = self.d_lurl.get().strip()
        cfg.small_url = self.d_smurl.get().strip()
        btns = []
        for lab, url in zip(self.d_btn_label, self.d_btn_url):
            l, u = lab.get().strip(), url.get().strip()
            if l and u.startswith(("http://", "https://")):
                btns.append({"label": l, "url": u})
        cfg.buttons = btns
        for attr, w in (("update_interval_ms", self.d_update), ("paused_interval_ms", self.d_pausedint),
                        ("idle_interval_ms", self.d_idleint), ("min_position_delta_ms", self.d_mindelta)):
            try:
                setattr(cfg, attr, max(100, int(w.get().strip())))
            except Exception:  # noqa: BLE001
                pass
        cfg.preferred_player_substrings = [s.strip() for s in self.d_preferred.get().split(",") if s.strip()]
        cfg.large_text_template = self.d_largetpl.get().strip()
        cfg.small_text_template = self.d_smalltpl.get().strip()
        try:
            cfg.timestamp_offset_s = int(self.d_tsoffset.get().strip() or 0)
        except Exception:  # noqa: BLE001
            cfg.timestamp_offset_s = 0
        cfg.activity_type = int(self.d_atype.get().split()[0])
        cfg.show_end_timestamp = bool(self.d_showend.get())
        cfg.button_templates_enabled = bool(self.d_btntpl.get())
        cfg.save()
        self.app._notify()

    def _on_save_settings(self) -> None:
        self.app.set_discord_client_id(self.client_id_entry.get().strip())
        self.app.set_artwork_asset_key(self.artwork_key_entry.get().strip())
        self.app.config.details_template = self.details_tpl.get().strip()
        self.app.config.state_template = self.state_tpl.get().strip()
        self.app.config.save()
        self.app._wake_threadsafe()

    def _export_cfg(self) -> None:
        try:
            from tkinter import filedialog
            path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON", "*.json")])
            if path:
                self.app.export_config(path)
        except Exception as exc:  # noqa: BLE001
            log.debug("export failed: %s", exc)

    def _import_cfg(self) -> None:
        try:
            from tkinter import filedialog
            path = filedialog.askopenfilename(filetypes=[("JSON", "*.json")])
            if path:
                self.app.import_config(path)
        except Exception as exc:  # noqa: BLE001
            log.debug("import failed: %s", exc)



    # ---- 状態反映 ----
    def refresh_from_state(self) -> None:
        try:
            self._refresh_from_state_impl()
        except Exception as exc:  # noqa: BLE001
            log.debug("refresh_from_state error: %s", exc)

    def _refresh_from_state_impl(self) -> None:
        app = self.app
        st = app.state
        media = st.media

        # 状態バッジ
        if media.is_playing:
            self.status_badge.configure(text=app.tr("playback.playing"), fg_color=("#d6f5dd", "#1f3d2a"))
        elif media.is_paused:
            self.status_badge.configure(text=app.tr("playback.paused"), fg_color=("#fff3cd", "#3d3a1f"))
        else:
            self.status_badge.configure(text=app.tr("playback.stopped"), fg_color=("gray80", "gray25"))

        title = media.title or app.tr("field.unknown_title")
        self.title_label.configure(text=title)
        self.artist_label.configure(text=media.artist or app.tr("field.unknown_artist"))
        self.album_label.configure(text=media.album or app.tr("field.unknown_album"))

        self._update_artwork(media)
        self.update_position_label()

        # Discord 状態
        dstat = st.discord_status
        self.discord_status_label.configure(text=app.tr(dstat.label_key))

        # プレイヤー検出
        if st.player_detected:
            self.player_status_label.configure(
                text=f"{app.tr('player.detected')}: {_short_source(st.player_source)}")
        else:
            self.player_status_label.configure(text=app.tr("player.not_detected"))

        # スイッチ同期
        if self.auto_update_var.get() != st.auto_update:
            self.auto_update_var.set(st.auto_update)
        if self.music_only_var.get() != st.music_only:
            self.music_only_var.set(st.music_only)
        if self.app_update_var.get() != st.app_update_enabled:
            self.app_update_var.set(st.app_update_enabled)
        if self.autostart_var.get() != st.autostart:
            self.autostart_var.set(st.autostart)
        if getattr(self, "update_status_label", None) is not None:
            text = st.update_status or ("未設定（リポジトリを入力）" if not self.app.config.update_repo else "")
            if self.update_status_label.cget("text") != text:
                self.update_status_label.configure(text=text)

    def update_stats(self) -> None:
        try:
            st = self.app.presence_stats()
            self.stats_label.configure(text=f"送信{st.get('updates_sent', 0)} / クリア{st.get('clears', 0)} / エラー{st.get('errors', 0)}")
        except Exception:  # noqa: BLE001
            pass

    def update_position_label(self) -> None:
        try:
            media = self.app.state.media
            pos = media.effective_position_s()
            dur = media.duration_s or 0.0
            self.position_label.configure(text=f"{_fmt_mmss(pos)} / {_fmt_mmss(dur)}")
            frac = (pos / dur) if dur > 0 else 0.0
            self.progress.set(max(0.0, min(1.0, frac)))
        except Exception as exc:  # noqa: BLE001
            log.debug("position update error: %s", exc)

    def _update_artwork(self, media: "MediaInfo") -> None:
        key = media.artwork.cache_key if media.artwork else None
        if key == self._artwork_key and self._artwork_ctk is not None:
            return
        self._artwork_key = key
        if not media.artwork:
            self.artwork_label.configure(image=None, text="♪")
            self._artwork_ctk = None
            return
        try:
            from PIL import Image

            img = Image.open(io.BytesIO(media.artwork.data))
            img = img.convert("RGBA")
            img.thumbnail((96, 96))
            self._artwork_ctk = ctk.CTkImage(light_image=img, dark_image=img, size=(96, 96))
            self.artwork_label.configure(image=self._artwork_ctk, text="")
        except Exception as exc:  # noqa: BLE001
            log.debug("artwork display failed: %s", exc)
            self.artwork_label.configure(image=None, text="♪")
            self._artwork_ctk = None


def _short_source(source: str) -> str:
    if not source:
        return ""
    # 表示は末尾のパッケージ名程度に（個人情報を出さない）
    parts = source.split("!")
    tail = parts[-1] if parts else source
    return tail

