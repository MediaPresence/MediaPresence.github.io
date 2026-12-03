# MediaPresence — 設計書

本書は `MediaPresence` の全体設計を記述する。実装の前に設計を確定し、その後
開発指示書「6. 開発・テスト」の順序で段階的に実装・検証する。

- プロジェクト名: MediaPresence
- 開発言語: Python 3.10+
- 対象OS: Windows 11
- 配布形態: PyInstaller による単一 EXE（`MediaPresence.exe`）

---

## 1. 目的と完成条件

Windows 11 標準「メディア プレーヤー」等で再生している音楽情報を
Windows GSMTC (Global System Media Transport Controls) から取得し、
Discord Rich Presence としてプロフィールに反映する常駐デスクトップアプリ。

完成条件（開発指示書 7 章）を満たす:

1. Win11 メディア プレーヤーで再生 → Discord に反映
2. 曲変更 → Discord 表示も更新
3. アーティスト名が正しく表示
4. アルバム情報を取得
5. ジャケット画像を表示できる範囲で対応（§6 を参照）
6. 再生時間が正しく反映
7. 一時停止・停止を適切に処理
8. タスクトレイから操作可能
9. Windows 起動時に自動起動可能
10. EXE 単体で動作

---

## 2. レイヤード構成

```
┌──────────────────────────────────────────────┐
│ GUI (customtkinter, Windows 11 風, 日本語)    │  media_presence/gui/
│   - 状態表示 / 設定 / サムネイル表示          │
├──────────────────────────────────────────────┤
│ Tray (pystray)                                │  media_presence/gui/tray.py
├──────────────────────────────────────────────┤
│ App Orchestrator                              │  media_presence/app.py
│   (GUIスレッド ↔ asyncioスレッド橋渡し)       │
├───────────────────────┬──────────────────────┤
│ MediaWatcher (asyncio)│ DiscordPresence      │  media/ + discord/
│  GSMTC + Artwork      │  Raw IPC client      │
├───────────────────────┴──────────────────────┤
│ Config / i18n / Logging / Windows integration │  config.py, i18n.py,
│                                               │  logging_setup.py, windows/
└──────────────────────────────────────────────┘
```

### スレッドモデル
- GUI スレッド: customtkinter メインループ（シングルスレッド厳守）。
- asyncio スレッド: 専用 `threading.Thread` で `asyncio` イベントループを常駐。
  Windows では `WindowsProactorEventLoopPolicy`（名前付きパイプ非同期に必要）。
  `AsyncRuntime.submit()` / `call_soon_threadsafe()` で橋渡し。
- トレイスレッド: pystray が内部で起動。コールバックは GUI スレッドへ
  `root.after(0, ...)` でマーシャリング。
- GUI 更新はキュー経由。asyncio スレッドから直接 GUI を触らない。

### 非同期方針
- GSMTC は `await`（`request_async` / `try_get_media_properties_async` 等）。
- メディア監視は 変化検知 + フォールバックポーリング（`MediaWatcher`）。
- Discord IPC は完全非同期。`SET_ACTIVITY` は nonce で応答マッチング。
- Discord 未起動時は 指数バックオフで再接続。アプリはクラッシュしない。

---

## 3. モジュール分割

```
media_presence/
├── __init__.py            # __version__
├── __main__.py            # `python -m media_presence`
├── app.py                 # MediaPresenceApp: オーケストレーション, AsyncRuntime
├── config.py              # AppConfig + JSON永続化 (%APPDATA%/MediaPresence)
├── i18n.py                # 翻訳 (ja/en), シンプル辞書
├── logging_setup.py       # 安全ログ: 機密・個人情報のスクラブ, ローテーション
├── media/
│   ├── __init__.py
│   ├── models.py          # PlaybackStatus, PlaybackType, MediaInfo, is_music_playback()
│   ├── gsmtc.py           # GsmtcMediaSource (WinRT), セッション優先度, 動画減点, 例外安全
│   └── artwork.py         # サムネイル抽出, 形式検出, サイズ上限, ローカルキャッシュ
├── discord/
│   ├── __init__.py
│   ├── ipc.py             # DiscordIPC (raw named-pipe RPC, opcodes, reconnect)
│   ├── activity.py        # build_activity(): MediaInfo → Discord Activity (純粋関数)
│   └── presence.py        # PresenceController: 接続, 再送, 変更検知, クリア
├── updater.py             # GitHub Releases 確認, ZIP/SHA-256 検証, EXE 置換ヘルパー (既定OFF)
├── windows/
│   ├── __init__.py
│   └── autostart.py       # HKCU Run キー 読み書き
└── gui/
    ├── __init__.py
    ├── app_window.py      # customtkinter メインウィンドウ
    └── tray.py            # pystray トレイ
tests/ ...                 # GSMTC / Artwork / IPC(偽Discordサーバ) / Activity / Config / Autostart / i18n
packaging/mediapresence.spec, build_exe.ps1
docs/DESIGN.md
README.md
requirements.txt
```

---

## 4. メディア情報モデル（`media/models.py`）

```python
class PlaybackStatus(str, Enum):
    PLAYING; PAUSED; STOPPED; CLOSED; OPENED; CHANGING
```
GSMTC `GlobalSystemMediaTransportControlsSessionPlaybackStatus` へ対応
（CLOSED=0, OPENED=1, CHANGING=2, STOPPED=3, PLAYING=4, PAUSED=5）。

`MediaInfo`（dataclass, 全フィールド任意/デフォルト、クラッシュしない）:
`status, title, artist, album, album_artist, track_number, total_tracks,
duration_s, position_s, position_updated_at(epoch s), captured_at, playback_rate,
source_app, playback_type, artwork, has_media`.

- `effective_position_s(now)`: 再生中は `position + (now - position_updated_at)rate`、
  `[0, duration]` にクランプ。データ欠損時は安全に 0。
- `estimated_start_epoch_ms(now_ms)`: 再生開始時刻(ms) = `position_updated_at_ms - position_ms`、
  `last_updated_time` 欠損時は `now - position`。
- `fingerprint`: Discord 送信要否判定用キー（曲/アルバム/状態/アート/時間）。

`Artwork`: `data(bytes), mime, extension, cache_key(sha256), path|None`。

---

## 5. GSMTC 取得（`media/gsmtc.py`）

- `GlobalSystemMediaTransportControlsSessionManager.request_async()` を1度取得し保持。
  `get_current_session_changed` / `get_sessions_changed` で失効時に再取得。
- Windows 標準メディア プレーヤー優先: `source_app_user_model_id` を
  `PREFERRED_PLAYER_SUBSTRINGS` と照合してスコアリング。
  実機確認済み `Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic`（Win11 Media Player）、
  レガシー `Microsoft.WindowsMediaPlayer`、その他 `mediaplayer|zunemusic|...`。
  優先アプリが無ければ `get_current_session()`、さらに全セッションから
  再生/音楽セッションを選ぶ。何も無ければ `None`。
- 取得項目: `title, artist, album_title, album_artist, track_number,
  album_track_count, subtitle, genres, playback_type, thumbnail`。
- `get_playback_info()`: `playback_status, playback_type, controls, playback_rate`。
- `get_timeline_properties()`: `position, start_time, end_time, min_seek_time,
  max_seek_time, last_updated_time`。
  WinRT `timedelta`→秒、`datetime`(UTC)→epoch秒へ変換。`end-start` を duration。
- すべての WinRT 呼び出しを `try/except`。情報欠損（空文字・None・負値・
  `CHANGING` 等）でも `MediaInfo` のデフォルトで返し、アプリは落とさない。

### 5.1 音楽のみ共有（v1.2）
- `PlaybackType` (`MUSIC/VIDEO/IMAGE/UNKNOWN`) を `models.is_music_playback()` で判定。
  `music_only=True`（既定）では `VIDEO`/`IMAGE` を除外し、`UNKNOWN` は音楽の取りこぼしを
  防ぐため許可するが、ブラウザ（Chrome/Edge/Firefox 等）由来は動画とみなして除外。
  **GSMTC がブラウザの動画を `MUSIC` と報告するケース**にも対応するため、ブラウザ由来は
  種別に関わらず除外し、タイトルに動画サイト名（YouTube 等）がある場合も除外する。
  Edge は AUMID に `msedge` を含まないため `microsoftedge` / `emmx` / `edge` も検出する。
- 三箇所でゲートを二重化する:
  1. `gsmtc._select_session()` で動画/ブラウザセッションを大きく減点（制御対象も音楽へ寄せる）。
  2. `app._watcher_loop()` で下流すべて（Discord / GUI / 履歴 / 外部連携 / 通知 / コピー）を止め、
     音楽から動画へ切り替わった時は `presence.clear()` で Discord 表示を消す。
  3. `discord.activity.build_activity()` が `music_only` を見て `None` を返す保険。
- `app._track_playback()` / `_finish_play()` でも履歴・Scrobble を止める。
- 設定 `music_only`（既定ON）は `set_music_only()` でライブ反映（ソースと Presence にも伝播）。

---

## 6. アルバムジャケット（`media/artwork.py`）

- `thumbnail`（`RandomAccessStreamReference`）→ `open_read_async()` →
  `DataReader.load_async(size)` → バイト列。`size==0`/例外は `None`。
- 形式は マジックバイトで判定（PNG/JPEG/BMP/GIF/WEBP/ICO/TIFF…）。
  上限サイズ（既定 8 MiB）超過は破棄。内容は検証しても例外を外へ出さない。
- `cache_key = sha256(data)`。`%APPDATA%/MediaPresence/cache/artwork/<key>.<ext>`
  にアトミック書き込み（一時ファイル+rename）。GUI 表示・デバッグ用。
  このキャッシュは端末内のみ。外部送信しない。
- 自前 GUI には PIL でサムネイル表示。

### Discord でジャケットを出す限界（重要）
Discord の公式仕様（RPC `SET_ACTIVITY` → `assets.large_image`）:

- `large_image` は 「アプリ登録済みアセットのキー」 または
  「Discord メディアプロキシで取得可能な _公開_ URL」。
- ローカルの画像バイト列を IPC で送る手段は無い。
- 公開URLの 外部画像は Discord サーバが取得するため、GSMTC が返す
  ローカル埋め込み/ローカルファイルのジャケットは Discord 側に到達しない。

セキュリティ要件「個人情報を外部サーバーへ送信しない」「不要な通信を行わない」と、
Discord の仕様上「無理に実装せず実現可能な方法を採用する」に従い、方針は:

1. ジャケット抽出は完全実装（取得・保持・自前GUI表示・`large_text`=アルバム名）。
2. Discord `large_image` は以下の優先順位。いずれも無ければ `large_image` を省略:
   a. `Artwork.url` が `https://`（外部アートを提供するプレイヤー向け。GSMTC は通常ストリーム）。
   b. `config.artwork_asset_key`（Discord Dev Portal に登録した汎用アセット名。既定空=省略）。
3. ローカルのジャケットを第三者画像ホスティングへアップロードしない。
   ローカル HTTP サーバも立てない（Discord が到達できない + 余計な通信）。
4. 完全な連携アプリ（例: Discord Social SDK 承認済み / 自前の認証済み Bot アップロード）
   を追加する場合も、既定は上記。Discord 認証トークンは保存しない。

---

## 7. Discord Rich Presence（`discord/`）

### IPC プロトコル（実機 docs 確認済み）
- Windows パイプ `\\.\pipe\discord-ipc-{0..9}`（兼 `\\?\pipe\...`）。
  Discord が `discord-ipc-N` を順次バインドするため 0..9 を走査。
- フレーム: `<uint32_le opcode><uint32_le length><json utf-8>`。
- opcodes: `0 HANDSHAKE`, `1 FRAME`, `2 CLOSE`, `3 PING`, `4 PONG`。
- HANDSHAKE `{"v":1,"client_id":"..."}` → `READY` dispatch。→ 以降 FRAME。
- `PING`→`PONG`。受信 `PING`→`PONG` 返信。
- コマンド `{"cmd","args","nonce"}` → `nonce` 一致で応答。`evt=ERROR` → `DiscordRPCError`。
- client_id のみ使用。OAuth トークン/シークレットは 不要・保存しない。
  Rich Presence (`SET_ACTIVITY`) には `client_id` のみで送れる（実Discordの挙動）。
  `client_id` は公開ID。`%APPDATA%` の config または env
  `MEDIAPRESENCE_DISCORD_CLIENT_ID`。未設定なら Discord 連携を無効化（クラッシュしない）。

### Activity 生成（純粋関数 `build_activity`）
`type=2 (Listening)`。Discord 表示:
- `name`: `MediaPresence`
- `details`: 曲名（1–128文字・空なら省略・トリム）
- `state`: アーティスト名。一時停止時は `一時停止` ラベルを付与（アーティストは保持）。
  アルバムは `assets.large_text`。
- `timestamps`: Unix epoch ミリ秒。再生中のみ。
  `start = position_updated_at_ms - position_ms`, `end = start + duration_ms`。
  停止/一時停止/不明/`duration<=0` では 省略（一時停止は進行を止める）。
  `start` の推定ドリフトで 進捗ズレ検知 → しきい値超過時のみ再送。
- `assets.large_image`（§6）, `assets.large_text`=アルバム or 曲名。
- `created_at`, `instance=false`。`application_id` は Discord が付与。
- 空文字を送らない（Discord は空を弾く）。長さは 128 でクランプ。
- `name/details/state` は日本語可（UTF-8 JSON）。

### 状態マッピング
| GSMTC | Discord |
|-------|---------|
| PLAYING | type Listening + timestamps（進捗）+ 通常表示 |
| PAUSED | type Listening, timestamps 省略, `一時停止` 表示 |
| STOPPED / CLOSED / セッション無し | presence をクリア（`activity:null`）。`presence_when_stopped` 設定で最小表示も可 |
| OPENED / CHANGING | 直前状態維持 / 再取得。安全に無視 |

### 再送ポリシー（CPU/ネット負荷低減）
`PresenceController` は `fingerprint` + `start_ms` を保持。変化時のみ SET_ACTIVITY。
`min_position_delta_ms`（既定1500ms）超のシーク/ドリフトのみ再送。クリアは1回。

### 接続状態
`DiscordStatus`: `DISCONNECTED / CONNECTING / CONNECTED / ERROR / NOT_CONFIGURED`。
GUI/トレイに表示。Discord 未起動・パイプ不在・切断は バックオフ再接続
（2s→4s→…→30s）。再接続後は現在の presence を再送。

---

## 8. デスクトップアプリ

### GUI（customtkinter, Windows 11 風, 日本語）
- `ctk.set_appearance_mode("System")`（Win11 のライト/ダーク追従）、角丸カード、
  シンプルな余白。タイトル `MediaPresence`。
- 表示: 現在の曲 / アーティスト / アルバム / ジャケット、再生状態
  （再生中/一時停止/停止）、再生位置 / 総時間 + プログレス、
  Discord 接続状態、メディアプレーヤー検出状態（検出アプリ名/未検出）。
- 設定: 自動更新 ON/OFF、Windows 起動時の自動起動 ON/OFF、
  Discord Application ID（client_id）入力・保存、優先プレイヤー、
  アートワークアセットキー、言語。終了ボタン。
- ウィンドウを閉じても終了しない → トレイに格納。`--minimized` で起動時トレイ。

### タスクトレイ（pystray）
メニュー（日本語）: 表示/非表示, 自動更新（チェック）,
再接続, Windows起動時に自動起動（チェック）, バージョン情報, 終了。
アイコンは `assets/icon.png`（無ければ PIL で生成）。

### Windows 起動時の自動起動（`windows/autostart.py`）
`HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 値 `MediaPresence`。
- frozen(EXE): `"<MediaPresence.exe>"`（+ `--minimized`）。
- 開発時: `"<pythonw.exe>" -m media_presence --minimized`（venv 対応）。
`is_enabled()`/`set_enabled()`。管理者権限不要（HKCU）。

---

## 9. 設定（`config.py`）
- 保存先 `%APPDATA%\MediaPresence\config.json`（`APPDATA` 不在時は `~/.mediapresence`）。
- `AppConfig` dataclass + `load()/save()`（アトミック書込・壊れたJSONでもデフォルト）。
- フィールド: `discord_client_id`, `artwork_asset_key`, `auto_update`, `autostart`,
  `preferred_player_substrings`, `language`, `update_interval_ms`,
  `paused_interval_ms`, `idle_interval_ms`, `min_position_delta_ms`,
  `presence_when_stopped`, `artwork_enabled`, `show_paused`, `log_level`。
- v1.2 追加: `music_only`（既定ON）, `app_update_enabled`（既定OFF）,
  `update_auto_install`（既定OFF）, `update_repo`, `update_check_interval_h`,
  `update_last_check_at`, `update_seen_version`。
  `auto_update` は「Discord 反映」でアプリ更新ではないことに注意。
- 認証情報は保存しない。 `client_id` は公開ID。

---

## 10. セキュリティ・安定性

- Discord トークン/シークレットを 保存しない・送信しない。client_id のみ。
- 個人情報を外部サーバーへ送らない。既定の通信は ローカル Discord IPC のみ。
  曲情報はユーザ自身の Discord プレゼンスとしてのみ本人の Discord へ。
  **音楽のみ共有し、動画タイトルは送らない。** アルバムジャケットは外部ホスティングしない。テレメトリ無し。
- 外部通信はオプトイン機能（§3.1 の Webhook/Last.fm、§16 のアプリ更新）に限る。
  更新は GitHub Releases API への GET と ZIP/SHA-256 の HTTPS ダウンロードのみで、
  曲情報・履歴・設定内容は送らない。SHA-256 不一致・Zip Slip 検出時は適用しない。
- ログに 曲名・アーティスト・アルバム・アートワーク・トークンを記録しない。
  `ScrubFilter` で既知キーを ``。構造化イベントのみ。
- 全 WinRT / IPC / GUI / トレイ / ファイルIO を `try/except`。取得不能・
  Discord未起動・破損データでもクラッシュしない。例外はログ（安全側）+状態表示。
- ログは `%APPDATA%\MediaPresence\logs` ローテーション。CPU/メモリ抑制:
  変化検知+低頻度ポーリング、アートは1枚キャッシュ、再送抑制、非同期。

---

## 11. i18n（日本語対応）
- `i18n.py` 辞書。既定 `ja`、`en` フォールバック。GUI/トレイ/状態文字列をキー化。
- 文字列は UTF-8。WinRT の Unicode タイトルをそのまま扱う。
- Discord 送信も UTF-8 JSON。日本語の曲名・アーティスト・アルバムに対応。

---

## 12. EXE 化（PyInstaller）
`packaging/mediapresence.spec` + `packaging/build_exe.ps1`:
- `onefile`, `windowed`（`MediaPresence.exe`、コンソール無し）。
- `collect_all('winsdk')`, `collect_all('customtkinter')`, pystray, PIL, pywin32 hooks。
- バンドル `assets/`。ランタイムは設定/キャッシュを `%APPDATA%` に出す（EXE 隣に書かない）。
- `sys.frozen` 対応で `sys._MEIPASS` / `sys.executable` を解決。pip 不要で単体動作。

---

## 13. テスト戦略（段階ごとに個別検証）
開発指示書の順序で各段階を実装→実際に動作確認。GSMTC と Discord RPC は個別テスト。

1. `tests/media/test_gsmtc.py`: ステータス対応, 時間変換, 欠損安全, セッション優先度,
   偽セッション(monkeypatch)。実機 live テスト `test_gsmtc_live.py`（`-m live`, 自動skip）。
   本設計策定時に本環境 Win11 + ZuneMusic で `request_async`/取得/timeline を実測済み。
2. `tests/media/test_artwork.py`: PNG/JPEG/破損/空/上限, マジック判定, キャッシュ。
3. `tests/discord/test_activity.py`: PLAYING/PAUSED/STOPPED, timestamps ms, トリム, 空省略,
   artwork フォールバック, 日本語, `fingerprint`/シーク検知。
4. `tests/discord/test_ipc.py`: フレーム encode/decode, handshake, READY, nonce,
   ERROR, PING/PONG, 偽 Discord サーバ(Windows名前付きパイプ, pywin32), 未起動, 再接続。
5. `tests/discord/test_presence.py`: 変化検知/再送抑制/クリア/再接続再送(偽IPC)。
6. `tests/test_config.py`, `tests/windows/test_autostart.py`(winreg mock), `tests/test_i18n.py`.
7. `python -m media_presence` 起動スモーク（GUI/トレイは `SKIP_GUI` 等で安全確認）。

実機で確認できていない項目は README に 未検証 と明記する。

---

## 14. 開発段階（開発指示書 6 章の順序）
1. Windowsメディア情報取得 → `media/gsmtc.py` + `test_gsmtc` + 実機スモーク
2. 曲名・アーティスト・アルバム取得確認 → smoke + assert
3. アルバムジャケット取得 → `media/artwork.py` + test
4. Discord Rich Presence連携 → `discord/ipc.py`+`activity.py`+`presence.py` + test(偽サーバ)
5. 再生時間表示 → timestamps + `effective_position` + test
6. GUI → customtkinter
7. タスクトレイ → pystray
8. Windows自動起動 → winreg
9. EXE化 → PyInstaller spec

---

## 15. 依存（`requirements.txt`）
`winsdk`(WinRT GSMTC), `pystray`, `customtkinter`, `pillow`, `pywin32`,
PyInstaller(開発), pytest/pytest-asyncio(開発)。Python 3.10+。
**自動更新は標準ライブラリのみ**（`urllib.request` / `zipfile` / `hashlib` / `hmac`）。
`requests` は追加しない。`spec` の `hiddenimports` に `media_presence.updater` を追加済み。

---

## 16. アプリ自動更新（`updater.py`, v1.2）
- **既定OFF**。有効化条件: `app_update_enabled=True` かつ `update_repo` が `owner/repo` 形式。
- `fetch_latest()`: `GET https://api.github.com/repos/{repo}/releases/latest`
  （User-Agent にアプリバージョン、Accept に GitHub JSON）。`draft`/`prerelease` は除外し、
  `tag_name` を比較用に正規化。`*-win64.zip` と `*.zip.sha256` の asset URL を取得。
- `is_newer()`: `vX.Y.Z` を数値タプル比較。`__version__` より新しい場合のみ更新候補。
- ループは asyncio 専用スレッドで起動10秒後・24時間ごと（設定で変更可）。
  HTTP は `asyncio.to_thread()` で実行しイベントループを塞がない。
- `download_file()`: HTTPS のみ、200MB 上限、`mkstemp` + アトミック書き込み。
- `verify_sha256()`: `hashlib.sha256` と `hmac.compare_digest` で検証。
  チェックサムが無い/不正なら**適用しない**。
- `safe_exe_from_zip()`: `extractall()` を使わず `MediaPresence.exe` だけを読み出し。
  絶対パス / `..` / ドライブ文字 / 巨大ファイルを拒否（Zip Slip 対策）。
- `spawn_applier()`: 一時 `.ps1`（UTF-8 BOM）を DETACHED_PROCESS で起動。
  親 PID の終了を待ち、リトライ付きで EXE を置換し、
  `autostart` がONなら `--minimized` を付けて再起動する。
- 失敗しても例外を外へ出さず、設定タブに状態を表示。トレイ/GUI から手動確認・適用も可能。
- 配布側: `.github/workflows/release.yml` がタグと `__version__` の一致を検証し、
  `Get-FileHash -Algorithm SHA256` で `.sha256` を Release へ添付する。
