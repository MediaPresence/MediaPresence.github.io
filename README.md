# MediaPresence

Windows 11 標準の「メディア プレーヤー」（および GSMTC 対応アプリ）で再生している音楽の情報を、
Windows の **GSMTC（Global System Media Transport Controls）** から取得し、
**Discord Rich Presence** としてあなたの Discord プロフィールに表示するデスクトップアプリケーションです。

- 開発言語: **Python 3.10+**
- 対象OS: **Windows 11**
- UI: **シンプルで現代的な Windows 11 風**（customtkinter、ライト/ダークは OS 設定に追従、日本語UI）
- 常駐: **タスクトレイ**、**Windows 起動時の自動起動**、**自動更新（Discord反映）ON/OFF**、**アプリ本体の自動更新（既定OFF）**、**終了**
- プライバシー: **音楽のみ共有（動画/YouTube のタイトルは送らない。既定ON）**
- 配布: **PyInstaller 単一 EXE（`MediaPresence.exe`）**

---

## 1. 機能

### メディア情報取得（GSMTC）
Windows GSMTC から取得（欠損でもクラッシュしない）:

- 曲名 / アーティスト名 / アルバム名 / アルバムアーティスト
- **アルバムジャケット**（`thumbnail` から抽出。自前GUI表示 + 端末内キャッシュ。形式自動判定）
- 再生状態（再生中 / 一時停止 / 停止 / 切替中 / 開いた / 閉じた）
- **再生位置 / 曲の総再生時間**（`timeline`、`last_updated_time` で補間）
- トラック番号 / 総トラック数 / 再生種別(music/video/image) / ソースアプリ
- **Windows 標準メディア プレーヤーを優先**（`Microsoft.ZuneMusic...Microsoft.ZuneMusic`、
  レガシー `Microsoft.WindowsMediaPlayer`、その他から自動選択）

### Discord 連携（Rich Presence）
- Discord RPC over IPC（**自前の軽量 asyncio クライアント**。`\\.\pipe\discord-ipc-N`、
  opcode HANDSHAKE/FRAME/CLOSE/PING/PONG、nonce マッチ、`READY`）
- **種別 Listening(2)**、曲名=`details`、アーティスト=`state`、アルバム=`assets.large_text`、
  ジャケット=`assets.large_image`（下記の限界を参照）
- **再生時間**: `timestamps.start/end` を **Unix epoch ミリ秒** で送信。
  再生中は Discord がプログレスを進める。`last_updated_time`+`position` から再生開始を推定。
- **再生中/一時停止/停止の判別**:
  - 再生中 → timestamps 付き
  - **一時停止 → timestamps を外し `一時停止` を表示**（進行を止める。アーティストは保持）
  - **停止/セッション無し → presence をクリア**（`activity:null`。`presence_when_stopped` で最小表示可）
- **変化検知で再送**（曲/状態/アート/時間の指紋 + シーク検知 `min_position_delta_ms`）→ 低負荷
- **Discord 未起動でも正常動作**。未接続は **指数バックオフで再接続**。再接続後は再送。
- 接続状態を GUI/トレイに表示（未設定/未接続/接続中/接続済み/エラー）

### 追加機能（軽量を維持したまま）
- **GSMTC 再生制御**: 再生/一時停止トグル・停止・次へ・前へ・シーク・シャッフル・リピート・速度
  （`try_*_async`、`controls.is_*` 確認、未対応は no-op、例外安全）。GUI/トレイから操作。**追加通信/スレッドなし。**
- **Discord 表示拡張**: `buttons`(最大2・http(s)・label≤32)、`small_image`/`small_text`(一時停止バッジ)、
  `status_display_type`(名前/アーティスト/曲をメンバーリストに)、`show_artist`/`show_album`/`show_track_number`(トラック n/N)、
  カスタム `app_name`/`paused_label`/`stopped_label`、`presence_when_stopped`。
- **軽量は維持**: asyncio専用スレッド・変化検知・再送抑制・低頻度(適応)・依存最小・ローカルIPCのみ・
  **追加の通信/テレメトリなし**。キャッシュは端末内。
- **単一インスタンス**（Windows名前付きMutex。`single_instance`）。
- **曲の変化をトレイ通知**（`notify_on_track_change`、デバウンス）。
- **今の曲をクリップボードにコピー**、**ジャケットキャッシュ消去**。
- **言語ライブ切替**（ja/en）、**テーマ**（system/light/dark、Windows11追従）。
- 設定ライブ変更: `set_language/set_theme/set_artwork_asset_key/set_discord_client_id/set_autostart/set_auto_update`...

### v1.1 で追加した機能
- **再生履歴・統計**（既定ON・端末内のみ）: 曲が変わった/停止した時点で再生セッションを `%APPDATA%\MediaPresence\history.json` に記録。
  再生回数・視聴時間・一意の曲/アーティスト・人気曲/アーティスト・日別件数を「履歴・統計」タブで表示。CSV 書き出し・クリア対応。
  短すぎる再生（既定 30 秒未満かつ 50% 未満）はノイズとして除外。
- **グローバルホットキー**（既定OFF・Windows）: `Ctrl+Alt+P`（再生/一時停止）、`Ctrl+Alt+Right/Left`（次/前）、
  `Ctrl+Alt+S`（停止）、`Ctrl+Alt+C`（曲情報をクリップボードへ）、`Ctrl+Alt+M`（ミュート）、
  `Ctrl+Alt+N`（ミニプレイヤー）。`user32.RegisterHotKey` を専用スレッドで使用し、衝突時は安全にスキップ。
- **歌詞 / ミニプレイヤー**: ローカルの `.lrc` を探索（曲名/アーティスト名、再生ファイルと同じディレクトリ、明示指定）。
  UTF-8/cp932・複数タイムスタンプ対応。メイン画面とミニプレイヤーで現在行を同期表示。
- **Discord 表示の更なる拡張**: テンプレート変数に `genre`/`repeat`/`shuffle`/`rate`/`remaining`/`album_artist`/
  `position_s`/`duration_s`/`source` を追加。`large_text`/`small_text`/ボタンにもテンプレートを適用可能。
  `show_end_timestamp`（進捗バーの end 送信）、`timestamp_offset_s`、`activity_type`（0/2/3/5）を設定可能。
- **外部連携（既定OFF・オプトイン）**: 汎用 Webhook と Last.fm Scrobble に対応。
  **有効化すると曲情報が外部へ送信されます。** 詳細は §11。

### v1.2 で追加した機能
- **音楽のみ共有（既定ON）**: GSMTC が `VIDEO`/`IMAGE` と報告したセッション、および
  ブラウザ（Chrome/Edge/Firefox 等）で再生中の種別不明セッションは、**タイトルを一切共有しません**。
  YouTube を見ているときに曲名が Discord に出る問題を防ぎます。Discord 表示のクリア、再生履歴、
  外部連携（Webhook/Last.fm）、トレイ通知、クリップボード、GUI 表示のすべてに適用されます。
  設定タブ／トレイの「音楽のみ共有（動画を除外）」で切替可能（ライブ反映）。
- **アプリ本体の自動更新（既定OFF・オプトイン）**: 更新先リポジトリは公式
  `MediaPresence/MediaPresence.github.io` が既定で入っています。「最新版を自動確認」をONにすると、
  GitHub Releases API で最新版を確認し、
  ZIP と `.sha256` をダウンロード → SHA-256 検証 → 別プロセスが EXE を置換して再起動します。
  「見つかったら自動更新して再起動」も既定OFF。リポジトリ未設定／OFFなら外部通信は一切ありません。
  設定タブとトレイに「更新を確認」「更新を適用して再起動」を追加。
- バージョンを `__version__ = "1.2.2"` に統一（CHANGELOG との不整合を解消）。
  Release workflow がタグとバージョンの一致を検証し、`.sha256` を添付します。

### デスクトップアプリ
- GUI（Windows 11 風）、現在再生（曲/アーティスト/アルバム/ジャケット/再生状態/再生位置/進捗）
- **Discord 接続状態**、**メディアプレーヤー検出状態**（検出アプリ名）
- **自動更新 ON/OFF**（OFF でメディア監視・presence 更新を停止）
- **Windows 起動時の自動起動**（`HKCU\...\Run`、管理者権限不要）
- **Discord Application ID** 設定（保存）、ジャケット用アセット名、更新/再接続/隠す/終了
- **タスクトレイ常駐**（閉じても終了しない）。トレイメニューから各種操作、終了
- `--minimized`（自動起動から起動）/ `--no-gui` / `--check`

---

## 2. セットアップ

### 2.1 必要環境
- Windows 11（Windows 10 もほぼ動作）
- **Discord デスクトップアプリ**が起動していること（未起動でもアプリは動作し、後から自動接続）
- Python を使う場合: **Python 3.10+**（開発は 3.10.11 で確認）

### 2.2 EXE 単体で使う（推奨・ビルド済み）
`packaging/build_exe.ps1` または下記で `dist\MediaPresence.exe` を作成し、それ単体で実行します
（pip 不要。設定/キャッシュ/ログは `%APPDATA%\MediaPresence` に出力）。

```powershell
.\dist\MediaPresence.exe
```

### 2.3 ソースから（venv）
```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m media_presence
```

### 2.4 Discord Application ID（利用者自身のIDが必要）
Discord Rich Presence には **アプリケーション ID（client_id。公開ID・シークレット不要）** が要ります。
**MediaPresence は開発者の Application ID を既定で内蔵せず、利用者自身の Discord Application ID を設定する必要があります。
空や開発者の ID（`1576895177153449995`）のままは保存できず、開発者の状態には戻せません。**

- 「設定 → Discord Application ID」に**各自の ID**を貼り付けて保存
  （または環境変数 `MEDIAPRESENCE_DISCORD_CLIENT_ID` / `%APPDATA%\MediaPresence\config.json` の `discord_client_id`）。
- 表示名は `Listening to <アプリ名>`。アプリ名は Developer Portal 側で決まります。
- Developer Portal でアプリを作る場合は https://discord.com/developers/applications → **New Application** →
  **General Information** の **Application ID** をコピーしてください。
- （任意）**Rich Presence → Art Assets** に画像をアップロードし、その **キー名**を
  「ジャケット用アセット名」に設定すると、ジャケット未取得時/Discord 表示用にその画像を使う。

> **`client_id` は公開IDです。Discord の `token`/`client_secret`/OAuth トークンは不要で、保存もしません。**

---

## 3. 開発・テスト（段階的。各段階で動作確認）

開発指示書 6 章の順序に従い、**GSMTC 取得と Discord RPC 連携を個別にテスト**しています。
設計は [`docs/DESIGN.md`](docs/DESIGN.md)。

### 自動テスト
```powershell
.\.venv\Scripts\python -m pytest            # 全テスト（偽WinRT/偽Discordパイプ含む）
.\.venv\Scripts\python -m pytest -m live    # 実機 Win11 + GSMTC のスモーク
```

**個別テスト**
- GSMTC: `tests/media/test_gsmtc.py`, `tests/media/test_models.py`, `tests/media/test_gsmtc_live.py`
- ジャケット: `tests/media/test_artwork.py`
- **Discord RPC**: `tests/discord/test_ipc.py`（**Windows名前付きパイプに立てた偽Discordサーバ**で
  handshake→READY→SET_ACTIVITY→nonce、ERROR、未起動を検証）, `tests/discord/test_activity.py`,
  `tests/discord/test_presence.py`
- 設定/自動起動/i18n: `tests/test_config.py`, `tests/windows/test_autostart.py`, `tests/test_i18n.py`

### 手動の動作確認（推奨順＝開発順）
1. **Windowsのメディア情報取得** / 2. **曲名・アーティスト・アルバム確認**:
   ```powershell
   .\.venv\Scripts\python -m media_presence --check    # 個人情報は出力しない安全な自己診断
   ```
   メディア プレーヤーで曲を再生して `GSMTC read ok: playing has_media: True` 等を確認。
3. **アルバムジャケット**: 自前GUIにサムネイル表示。`%APPDATA%\MediaPresence\cache\artwork` に保存。
4. **Discord Rich Presence連携**: Discord 起動 + Application ID 設定 → 曲再生 → プロフィール確認。
   `tests/discord/test_ipc.py` は Discord 非依存の偽サーバでも RPC 連携を検証。
5. **再生時間**: Discord の `Listening` の `start/end`(ms)、一時停止で進行停止。
6. **GUI**: `python -m media_presence`
7. **タスクトレイ**: 閉じてトレイ→表示/非表示/自動更新/再接続/終了
8. **Windows自動起動**: 設定の「Windows 起動時に自動起動」。`HKCU\...\Run\MediaPresence`。
   `pytest tests/windows/test_autostart.py` でモック検証。`--minimized` 付与。
9. **EXE化**: 下記。

### EXE 化（PyInstaller）
```powershell
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m PyInstaller packaging\mediapresence.spec
# もしくは pwsh -File packaging\build_exe.ps1
# → dist\MediaPresence.exe （onefile + windowed、EXE単体。pip 不要）
.\dist\MediaPresence.exe --no-gui   # 起動スモーク（ExitCode=0）
```
- `winsdk`, `customtkinter`, `pystray`, `PIL`, `pywin32` を同梱。`assets\icon.ico`/`icon.png`。
- ランタイム設定/キャッシュ/ログは `%APPDATA%\MediaPresence`（EXE隣に書かない）。
- `sys.frozen` / `sys._MEIPASS` 対応。

---

## 4. アーキテクチャ（保守性）

```
media_presence/
├── app.py            MediaPresenceApp + AsyncRuntime(専用asyncioスレッド, Win Proactor)
│                     GUIスレッド↔asyncioスレッド橋渡し / MediaWatcher / 状態通知
├── __main__.py       CLI (--minimized/--no-gui/--check)
├── config.py         AppConfig + JSON(%APPDATA%) アトミック保存 / 壊れても既定
├── i18n.py           日本語/英語
├── logging_setup.py  安全ログ(機密スクラブ,ローテーション)
├── media/
│   ├── models.py     PlaybackStatus/PlaybackType/MediaInfo/Artwork + 位置推定 + 音楽判定 + fingerprint
│   ├── gsmtc.py      WinRT GSMTC, メディアプレーヤー優先, 動画セッション減点, 例外安全
│   └── artwork.py    サムネイル抽出/形式判定/サイズ上限/sha256キャッシュ
├── discord/
│   ├── ipc.py        raw Discord IPC (opcodes, frames, handshake, nonce, PING/PONG, reconnect)
│   ├── activity.py   build_activity() 純粋関数 (Listening, timestamps ms, 空省略, トリム, アート)
│   └── presence.py   PresenceController(変化検知/再送抑制/クリア/バックオフ再接続/状態)
├── updater.py        GitHub Releases 確認 / SHA-256 検証 / EXE 置換ヘルパー（既定OFF）
├── windows/autostart.py  HKCU Run キー
└── gui/ app_window.py(customtkinter) + tray.py(pystray)
tests/ ...
packaging/ entry.py + mediapresence.spec + build_exe.ps1
docs/DESIGN.md
```

### スレッド/非同期
- GUI スレッドは customtkinter のみ。状態更新は `root.after(0, ...)`。
- **asyncio 専用スレッド**（Windows `WindowsProactorEventLoopPolicy`。名前付きパイプ非同期に必要）。
- `runtime.submit(coro)` / `call_soon_threadsafe`。pystray は自前スレッド→GUI へマーシャリング。
- **非同期処理を適切に利用**。**CPU/メモリ抑制**: 変化検知+低頻度ポーリング、再送抑制、
  アート1枚キャッシュ、非同期、不要通信なし。

---

## 5. セキュリティ・安定性

- **Discord 認証情報を不適切に保存しない。** `client_id`（公開ID）のみ。**token/secret は保存しない。**
  開発者の Application ID は既定で内蔵せず、利用者自身の Discord Application ID を設定します（開発者のままには戻せない）。
  （OAuth 認可 `AUTHORIZE`/`AUTHENTICATE` は本アプリでは使用しない。Rich Presence は client_id で送信可能。）
- **個人情報を外部サーバーへ送信しない（既定）。** 通信は **ローカル Discord IPC のみ**。
  曲情報は **ユーザ自身の Discord プレゼンスとしてのみ** 本人の Discord へ。
  さらに **音楽のみを共有**し、動画（YouTube 等）のタイトルは送りません（既定ON）。
  **アルバムジャケットを外部画像ホスティングへアップロードしない。ローカルHTTPサーバも立てない。**
  テレメトリ・解析・外部送信なし。
  **例外: v1.1 の外部連携（§10）と v1.2 のアプリ自動更新（§11）は、ユーザーが明示的に有効化した場合のみ動作します。**
- **不要な通信を行わない。** 変化検知で再送抑制。未設定/未起動時は送信しない。
  更新チェックも既定OFF・24時間1回まで。
- **ログに個人情報を記録しない。** 曲名/アーティスト/アルバム/ジャケット/トークンを記録しない。
  `ScrubFilter` で機密らしき `key: value` を伏せる。`%APPDATA%\MediaPresence\logs` ローテーション。
- **例外処理を適切に実装。** すべての WinRT/IPC/GUI/トレイ/ファイルIO を try/except。
  **取得できない情報があってもアプリはクラッシュしない。**
- **Discord が起動していない場合も正常に動作。** パイプ不在→バックオフ再接続。presence は no-op。
- 設定は `%APPDATA%\MediaPresence\config.json`。認証情報を含めない。
- **日本語に対応。** WinRT の Unicode + UTF-8 JSON。日本語の曲名/アーティスト/アルバム、日本語UI。

---

## 6. Discord 仕様上「表示できる範囲」の明記（重要）

- `SET_ACTIVITY` の `type` は 0/2/3/5 のみ。音楽には **Listening(2)**。
- **文字列は 1–128 文字、空は省略。** timestamps は **Unix ms**。
- **ジャケット画像の限界**: Discord の `assets.large_image` は
  **「アプリ登録済みアセットのキー」** または **「Discord メディアプロキシで取得可能な _公開_ URL」**。
  **ローカルの画像バイトを IPC で送る手段は無い**し、公開URLの外部画像は Discord サーバが取得する。
  したがって **Windows メディア プレーヤーのローカル埋め込み/ローカルファイルのジャケットは、
  そのまま Discord 側には到達しない。** セキュリティ要件（外部サーバーへ個人情報を送らない/不要な通信なし）と
  Discord 仕様のため、次の **実現可能な方法**を採る:
  1. ジャケットは **確実に取得・保持・自前GUI表示**、アルバム名は `large_text`。
  2. Discord では `large_image` を **公開URL（稀）→ 登録アセットキー（設定）→ 省略** の順。
  3. **ローカル画像の第三者ホスティングはしない。**（**無理に実装しない**）
- 一時停止は Discord に専用フラグが無いため **timestamps を外し `一時停止` を表示**で反映。
  停止は **presence クリア**。（「Discordの仕様上表示できない情報は無理に実装しない」）

---

## 7. 動作確認チェックリスト（完成条件）

- [ ] Win11 メディア プレーヤーで曲を再生 → Discord に反映
- [ ] 曲を変更 → Discord 表示も更新
- [ ] アーティスト名が正しく表示
- [ ] アルバム情報を取得
- [ ] ジャケット画像を表示できる範囲で対応（自前GUI必ず / Discordは上記限界内）
- [ ] 再生時間が正しく反映
- [ ] 一時停止・停止を適切に処理
- [ ] タスクトレイから操作
- [ ] Windows 起動時に自動起動
- [ ] EXE 単体で動作

---

## 8. 未検証（実機で確認できていない点）

開発指示書「実機で確認できていない機能は未検証と明記する」に従う。

**検証済み（この環境 = Windows 11 + Discord 起動で実測）:**
- `winsdk` で `request_async`/`get_sessions`/`get_current_session`/`try_get_media_properties_async`/
  `get_playback_info`/`get_timeline_properties` が動作。実機 **`Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic`**
  （Win11 メディア プレーヤー）を検出し `PLAYING`、曲名・`MUSIC`、`position`(timedelta)、`end_time`、
  `last_updated_time`(UTC) を取得。日本語タイトル対応。**テスト128件 + live スモーク 全パス。**
- **raw Discord IPC が実 Discord に接続**。ダミー client_id に対し実 Discord が
  `{"code":4000,"message":"Invalid Client ID"}` を返すことを確認（**トランスポートは動作**）。
  `SET_ACTIVITY` の非破壊検証は **偽Discord名前付きパイプサーバ**で確認。
- **内蔵の公開 Application ID + 実 Discord で `SET_ACTIVITY` が受理**。
  `evt:null`(エラー無し)・`application_id` エコー・`Listening`/`details`/`state`/`assets.large_text`/
  `timestamps` を受理、`activity:null` でクリア可能。`--no-gui` で ExitCode=0。
- **PyInstaller で `dist\MediaPresence.exe`(onefile, windowed) ビルド成功、`--no-gui` で ExitCode=0。**

**未検証 / 環境依存（本番でご確認ください）:**
- **Discord プロフィールへの実描画**（Listening 表示・進捗バー・`large_image` 表示）は、
  Discord が `SET_ACTIVITY` を受理することは確認したが、**プロフィール画面の最終的な見た目**は
  ご自身の Discord でご確認ください（Discord 側のプライバシー設定・approved testers 制限の影響もあるため）。
- **ジャケットの Discord 表示**は上記§6の限界。ローカルジャケットは自前GUIで確実に表示するが、
  Discord 側は登録アセット/公開URLに限る。**埋め込み/ローカルのジャケットのDiscord描画は不可（未検証=不可）。**
- **Windows 起動時の自動起動**の registry 登録は **winreg をモックしたテスト**で検証。実際の Windows 再起動での
  起動は本番でご確認ください。（frozen/開発両対応。HKCU。）
- **実機での artist/album/thumbnail 取得**はプレイヤー/ファイル依存。提供されない場合は空で安全動作
  （テストで欠損安全を確認）。本サンプルのテストファイルは artist/album/thumbnail が空だった。
- **GUI/トレイの見た目**（Windows 11 ダーク/ライト）は環境依存。ロジックはテスト済みだが、
  本番 Windows 11 での視覚確認を推奨。
- **単一インスタンス制御は Windows 名前付き Mutex で実装済み**（`single_instance`、既定ON）。
  2つ目の起動は終了します。実 Windows での多重起動の目視確認は未検証です。
- `CHANGING`/`OPENED` 等は安全に無視/維持。**PID は `os.getpid()`。**

---

## 9. 設定キー（`%APPDATA%\MediaPresence\config.json`）

`discord_client_id`, `artwork_asset_key`, `artwork_enabled`, `presence_when_stopped`, `app_name`,
`auto_update`, `autostart`, `preferred_player_substrings`, `update_interval_ms`, `paused_interval_ms`,
`idle_interval_ms`, `min_position_delta_ms`, `language`, `log_level`。
v1.1 で追加: `large_text_template`, `small_text_template`, `show_end_timestamp`, `timestamp_offset_s`,
`activity_type`, `button_templates_enabled`, `history_enabled`, `history_max_records`,
`history_min_listen_s`, `history_min_percent`, `hotkeys_enabled`, `hotkeys`,
`lyrics_enabled`, `lyrics_dir`, `lyrics_file`, `mini_player_enabled`,
`integrations_enabled`, `webhook_enabled`, `webhook_url`, `webhook_events`, `webhook_headers`,
`lastfm_enabled`, `lastfm_api_key`, `lastfm_api_secret`, `lastfm_session_key`,
`scrobble_min_s`, `scrobble_min_percent`。
v1.2 で追加: `music_only`（既定ON）, `app_update_enabled`（既定OFF）, `update_auto_install`（既定OFF）,
`update_repo`, `update_check_interval_h`, `update_last_check_at`, `update_seen_version`。
※ `auto_update` は「Discord 反映の自動更新」で、アプリ本体の更新ではありません。
**Discord の token/client_secret は含まれない。** env `MEDIAPRESENCE_DISCORD_CLIENT_ID`,
`MEDIAPRESENCE_HOME` で上書き可。

---

## 10. 外部連携（既定OFF・オプトイン）

> **デフォルトでは外部通信を一切行いません。** 「外部連携」タブでマスタースイッチをONにし、
> さらに Webhook / Last.fm 個別のスイッチをONにした場合のみ送信されます。

### 汎用 Webhook
- `webhook_url` に **http(s)** URL を設定。イベントは `both` / `nowplaying` / `scrobble` から選択。
- JSON ペイロード例:
  ```json
  {"event":"scrobble","title":"曲名","artist":"アーティスト","album":"アルバム",
   "duration_s":210.0,"listened_s":180.0,"completed":true,"timestamp":1764000000}
  ```
- 任意の HTTP ヘッダを `webhook_headers`（JSON 辞書）で追加可能。「接続テスト」ボタンで疎通確認。
- 送信は asyncio スレッドから `to_thread` で実行し、タイムアウトは 5 秒。失敗してもアプリは落ちません。

### Last.fm Scrobble
- Developer Portal で取得した `api_key` / `api_secret` と、ユーザー認証で得た `session_key` を設定。
- 曲再生開始で `track.updateNowPlaying`、再生完了（または十分な視聴）で `track.scrobble` を送信。
- API 署名は MD5（パラメータをキー順に連結 + secret）。Signature 計算と送信のみに使用します。

### プライバシー上の注意
- 有効化すると、**曲名/アーティスト/アルバム/視聴時間**が指定先へ送信されます。
- 認証情報（`lastfm_api_secret` / `lastfm_session_key` / `webhook_headers`）は、
  ユーザーが明示的に保存した場合のみ `config.json` に平文で保存されます。**共有しないでください。**
- Discord への Rich Presence 送信は従来どおりローカル IPC のみです。

---

## 11. アプリ本体の自動更新（既定OFF・オプトイン）

> **既定では外部通信しません。** 利用者が「最新版を自動確認」をONにした場合のみ GitHub へ接続します。
> 更新先リポジトリは **`MediaPresence/MediaPresence.github.io`** が既定で設定済みです。

1. 設定タブ（またはトレイ）で **「最新版を自動確認」** をONにします。
   更新先を変更したい場合のみ **更新先リポジトリ**（`owner/repo`）を書き換えて「リポジトリを保存」。
   GitHub リポジトリ: https://github.com/MediaPresence/MediaPresence.github.io
2. 起動時と24時間ごとに `https://api.github.com/repos/{owner}/{repo}/releases/latest` へ
   GET し、`tag_name` を `__version__` と比較します（曲情報は送信しません）。
3. 新しいバージョンがあれば、GitHub Releases の `MediaPresence-vX.Y.Z-win64.zip` と
   `*.zip.sha256` を HTTPS でダウンロードし、**SHA-256 が一致しない場合は適用しません**。
4. ZIP から `MediaPresence.exe` だけを取り出し（Zip Slip 対策）、
   アプリ終了後に別プロセスの PowerShell ヘルパーが EXE を置換して再起動します。
   Windows 起動時自動起動がONなら `--minimized` で再起動します。

- **「見つかったら自動更新して再起動」は既定OFF**です。ONにした場合のみ自動適用します。
- OFFの間は手動で「今すぐ確認」／「更新を適用して再起動」を押すこともできます。
- 設定・ダウンロード一時ファイルは `%APPDATA%\MediaPresence`（EXE 隣には書きません）。
- 更新に失敗してもアプリは落ちません。状態は設定タブに表示されます。
- 配布側は `__version__` とタグを同じにし、Release に `.sha256` を添付してください（§配布手順参照）。

---

## 12. ライセンス / 商標
本プロジェクトは自由に利用可能とする。Windows / Discord / 各メディアプレーヤーは各社の商標。
Discord の利用は [Discord Developer Terms](https://discord.com/developers/docs) に従うこと。

> **言語を変更した場合は、アプリの再起動が必要です。** 設定を保存した後、トレイの「終了」で MediaPresence を終了し、再度起動してください（GUIの文言・ボタン・トレイメニューが切り替わります）。


---

## 機能一覧（機能表）

| カテゴリ | 機能 | 内容 |
|---|---|---|
| メディア取得 | GSMTC監視 | Windows標準メディアプレーヤー優先。曲名/アーティスト/アルバム/アルバムアーティスト |
| メディア取得 | ジャケット | thumbnail抽出・形式判定・端末内キャッシュ・GUI表示 |
| メディア取得 | 再生状態 | 再生中/一時停止/停止/切替。再生位置・総時間・トラックn/N・ジャンル・速度・シャッフル・リピート |
| Discord | Rich Presence | Listening(2)、details/state、album(large_text)、進捗(timestamps Unix ms)、一時停止/停止処理 |
| Discord | 画像/ボタン | large_image/small_image + url、buttons(最大2)、party(n/N)、status_display_type |
| Discord | カスタム表示 | details/state テンプレート（{title} 等）、送信統計（送信/クリア/エラー） |
| Discord | 接続 | ローカルIPC、client_id のみ、未起動でも動作、指数バックオフ再接続、接続状態表示 |
| プライバシー | 音楽のみ共有 | 動画/ブラウザのタイトルを Discord・履歴・連携・通知・コピーへ送らない（既定ON・ライブ切替） |
| GUI | メニュータブ | **再生・状態 / 設定 / 機能一覧 / 使い方 / 詳細設定 / 履歴・統計 / 外部連携** |
| GUI | 表示 | 曲名/アーティスト/アルバム/ジャケット/再生位置/進捗/状態/Discord接続/プレーヤー検出 |
| 常駐 | タスクトレイ | 表示/非表示・自動更新・自動起動・今すぐ更新・再接続・終了 |
| 常駐 | Windows起動時自動起動 | HKCU Run、`--minimized`、管理者不要 |
| 設定 | 自動更新 ON/OFF | メディア監視とpresence更新の停止/再開 |
| 設定 | 言語/テーマ | 日本語(ja)初期・英語(en)、system/light/dark。**言語変更は再起動が必要** |
| 設定 | バックアップ | 設定のJSON書き出し/読み込み（認証情報なし） |
| 軽量 | 非同期 | asyncio専用スレッド、変化検知、再送抑制、低頻度ポーリング、追加通信なし |
| 安定 | 例外安全 | WinRT/IPC/GUI/IO すべてtry/except。情報欠損・Discord未起動でも落ちない |
| 履歴 | 再生履歴・統計 | 端末内 history.json。回数/視聴時間/人気曲・アーティスト/日別。CSV出力・クリア（既定ON） |
| 操作 | グローバルホットキー | 再生/停止/次前/コピー/ミュート/ミニプレイヤー（既定OFF） |
| 表示 | 歌詞 / ミニプレイヤー | ローカル .lrc の同期表示、コンパクトウィンドウ（既定OFF） |
| Discord | 拡張テンプレート | large/small text・ボタン・残り時間・ジャンル等の変数、時刻オフセット、type指定 |
| 連携 | Webhook / Last.fm | ユーザー指定先へ**音楽情報**を送信（**既定OFF・オプトイン**、§10） |
| 更新 | アプリ自動更新 | GitHub Releases 確認 → ZIP + SHA-256 検証 → 別プロセスで EXE 置換→再起動（**既定OFF**、§11） |
| セキュリティ | 認証情報 | Discord token/secret 保存しない（公開IDのみ）。外部連携の認証情報は有効化時のみ保存。ログに曲情報を記録しない |
| 配布 | EXE単体 | PyInstaller onefile/windowed、アイコンEXE=Discord同一 |

> **旧デザイン**: 音量・再生・停止は**本体（Windowsメディアプレーヤー）**で操作します。MediaPresence は連携・表示のみ。


---

## 機能の使い場所（GUIタブ案内）

| 機能 | どのタブ | 操作 |
|---|---|---|
| 曲名/アーティスト/アルバム/ジャケット/進捗/状態 | **再生・状態** | 表示を見るだけ（本体で再生） |
| Discord接続状態 / プレーヤー検出 / 送信統計 | **再生・状態** | 表示を見るだけ |
| 自動更新 ON/OFF（Discord反映） | **設定** | スイッチ（即反映） |
| 音楽のみ共有（動画を除外） | **設定 / トレイ** | スイッチ（即反映・既定ON） |
| 最新版を自動確認 / 自動更新 / 更新先リポジトリ | **設定 / トレイ** | スイッチ＋`owner/repo`入力→保存（既定OFF） |
| 更新を確認 / 更新を適用して再起動 | **設定 / トレイ** | ボタン |
| Windows起動時自動起動 | **設定** | スイッチ（即反映） |
| Discord Application ID / アセット名 | **設定** | 既定値が内蔵（任意で入力 → 保存 → **再起動**で反映） |
| 表示テンプレート details/state | **設定** | 入力 → 保存 → 「今すぐ更新」/再起動 |
| 曲変化トレイ通知 / 言語 / テーマ | **設定** | スイッチ/選択 → 保存（**言語は再起動**） |
| キャッシュ消去 / 更新 / 再接続 / 終了 | **設定** | ボタン |
| 設定の書き出し/読み込み | **設定** | ボタン → ファイル選択 |
| 表示名 / 一時停止・停止の文言 | **詳細設定** | 入力 → 「詳細設定を保存」→再起動 |
| アーティスト/アルバム/n・N 表示、停止時表示 | **詳細設定** | チェック → 保存→再起動 |
| メンバーリスト表示(status_display_type) | **詳細設定** | 選択 → 保存→再起動 |
| 小アイコン / small_text / party / url | **詳細設定** | 入力 → 保存→再起動 |
| Discordボタン（2つ） | **詳細設定** | label + http(s) url → 保存→再起動 |
| 更新間隔 / シーク検知 / 優先プレイヤー | **詳細設定** | 入力 → 保存→再起動 |
| トレイ操作 | タスクトレイ（右クリック） | 表示/非表示・自動更新・音楽のみ共有・更新確認/適用・自動起動・再接続・終了 |
| 音量 / 再生・停止 | **本体（Windowsメディアプレーヤー）** | MediaPresenceでは操作しません（旧デザイン） |
| 再生回数 / 視聴時間 / 人気曲 | **履歴・統計** | タブを開くと自動更新。CSV書き出し・クリアも同タブ |
| グローバルホットキー | **設定** | スイッチ＋各キーのCombo入力→「ホットキーを保存」（既定OFF） |
| 歌詞ファイル / ミニプレイヤー | **設定** | 「歌詞 (.lrc) を表示」+ファイル選択、ミニプレイヤーボタン/トレイ |
| Webhook / Last.fm | **外部連携** | マスター＋個別スイッチをON→保存→「接続テスト」（既定OFF・外部送信あり） |
| キーボードから操作 | どこでも | Ctrl+Alt+P / Right / Left / S / C / M / N（設定で変更可） |

> **Application ID は利用者自身のものが必要です（開発者の公開IDは内蔵しません）。** 
> 「設定」タブ、環境変数 `MEDIAPRESENCE_DISCORD_CLIENT_ID`、または
> `%APPDATA%\MediaPresence\config.json` に各自の ID を設定してください。**secret/token は不要・非保存。**


---

## 公開・配布 / ドキュメント

- **配布手順（GitHub Releases / GitHub Pages）**: [`docs/RELEASE.md`](docs/RELEASE.md)
- **紹介ページ**: [`site/index.html`](site/index.html)（GitHub Pages。公開URL: https://MediaPresence.github.io/ ）
- **利用規約**: [`docs/TERMS.md`](docs/TERMS.md) / [`site/terms.html`](site/terms.html)
- **プライバシーポリシー**: [`docs/PRIVACY.md`](docs/PRIVACY.md) / [`site/privacy.html`](site/privacy.html)
- **使い方（機能の使い場所つき）**: [`docs/USAGE.md`](docs/USAGE.md)
- **機能表 / 設計 / 検証 / Discordポータル**: 本README末尾 / [`docs/DESIGN.md`](docs/DESIGN.md) / [`docs/VERIFY.md`](docs/VERIFY.md) / [`docs/DISCORD_PORTAL.md`](docs/DISCORD_PORTAL.md)
- **変更履歴**: [`CHANGELOG.md`](CHANGELOG.md) / **ライセンス**: [`LICENSE`](LICENSE)
- **Issue テンプレート**: [`.github/ISSUE_TEMPLATE/`](.github/ISSUE_TEMPLATE/)（バグ報告・機能要望・質問）

> 公開用リポジトリには **Discord の公開キー / secret / token を一切置かないでください**。
> Application ID は公開IDです。開発者のIDは既定値にしません（利用者自身のIDを `config.py` / 設定で指定。`DEVELOPER_DISCORD_APPLICATION_ID` へは戻せない）。
