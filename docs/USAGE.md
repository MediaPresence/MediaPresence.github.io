# MediaPresence — 使い方

---


> **旧デザイン（連携専用）**: 音量・再生・停止は**Windowsメディアプレーヤー本体**で行います。MediaPresence は GSMTC 監視と Discord 表示の連携のみ行い、再生操作や音量変更はしません。


> **言語を変更した場合は、アプリの再起動が必要です。** 設定を保存した後、トレイの「終了」で MediaPresence を終了し、再度起動してください（GUIの文言・ボタン・トレイメニューが切り替わります）。

## 起動
```powershell
.\dist\MediaPresence.exe            # 単一EXE。pip不要。初期言語=日本語
# または .\.venv\Scripts\python -m media_presence
```
1. **Discord デスクトップ**を起動
2. **MediaPresence** を起動（閉じるとトレイ常駐。**終了**はトレイ/GUI）
3. **Windows 11 メディア プレーヤー**で曲再生 → Discord プロフィール確認

### 毎回
**Discord起動 → MediaPresence起動(または自動起動) → 曲を再生。** 設定・AppID・言語・続き位置は永続。

---

## 主な操作（GUI）
- **設定**: 自動更新（Discord反映）/ **音楽のみ共有** / **最新版を自動確認・自動更新** /
  Windows自動起動 / Discord Application ID / ジャケット用アセット名 /
  曲の変化を通知 / 言語(ja・en) / テーマ(system・light・dark) / 保存
- **表示**: 曲名・アーティスト・アルバム・ジャケット・状態・`mm:ss/mm:ss`・進捗・
  トラックn/N・アルバムアーティスト・ジャンル・シャッフル・リピート・速度・ソース・
  Discord接続状態・メディアプレーヤー検出状態

## タスクトレイ
表示/非表示・自動更新（Discord反映）・**音楽のみ共有**・**更新を確認/適用**・Windows自動起動・
今すぐ更新・Discord再接続・**続きから**（`resume_last`）・終了 等。

---

## 続きから再生（Resume）
- 現在位置を保存（終了時 + 定期）。`resume_on_start`/`resume_position`。
- **外部プレイヤー**: `try_change_playback_position_async(pos)` + `try_play_async`。
- **内蔵プレイヤー**: 保存URIを再オープン + `position` シーク + `play`。
- ローカル `%APPDATA%\MediaPresence\resume.json`。**個人情報は外部送信しない・ログに記録しない。**

---

## アイコン（EXE = Discord と同じ）
1つのマスタ `assets/icon_master.png`(1024) から生成。**EXEアイコン・タスクバー・トレイ・Discordアプリアイコンが同一画像**:
- `assets/icon.ico`（multi-size, EXE組込 `icon=`。再ビルド済み、`ExtractIcon`確認）
- `assets/icon.png`(256) トレイ
- `assets/icon_1024.png` / **`assets/discord_icon_1024.png`**（Discord用。**マスタと画素一致**）
- Discordポータル→General Information→**アプリアイコン**→**`assets/discord_icon_1024.png`**→保存（**あなたが1回**。私はDiscordにアクセス不可・トークン非保存）
- Windowsアイコンキャッシュが残る場合: 終了→再起動 / `ie4uinit -show` / ショートカットで `assets\icon.ico` 指定

---

## Discord 設定
Application ID は**開発者の公開IDが既定で内蔵**されているため設定不要（**公開ID・シークレット不要**）。
独自アプリで表示したい場合のみ設定タブまたは env `MEDIAPRESENCE_DISCORD_CLIENT_ID` で上書き。
Rich Presence→Art Assets→`artwork_asset_key`。**ローカルジャケットはDiscord直接表示不可**（アプリ内は必ず表示）。

## Windows 自動起動
「Windows 起動時に自動起動」ON → `HKCU\...\Run\MediaPresence`（`--minimized`、管理者不要）。

## データ
`%APPDATA%\MediaPresence\config.json`, `resume.json`, `cache\artwork`, `logs`. **個人情報外部送信なし・認証情報非保存・ログ非記録。**

## テスト / ビルド
```powershell
.\.venv\Scripts\python -m pytest -q            # 116 passed
.\.venv\Scripts\python -m media_presence --check
.\.venv\Scripts\python -m PyInstaller packaging\mediapresence.spec
pwsh -File tools\verify_stages.ps1
```


## 追加機能（連携・表示。旧デザイン：音量/再生は本体）
- **表示テンプレート**: 設定の `details` / `state` に `{title}` `{artist}` `{album}` `{album_artist}`
  `{n}` `{total}` `{status}` `{position}` `{duration}` `{source}` が使える。
  例 `details = {title} - {artist} [{n}/{total}]`、`state = {album} {position}/{duration}`。
  不正プレースホルダも安全に無視。**保存后は「今すぐ更新」か再起動で反映**。
- **送信統計**: 状態カードに 送信 / クリア / エラー 回数を表示（500msごと、軽量）。
- **設定の書き出し / 読み込み**: JSONファイルにバックアップ/復元（認証情報なし・公開IDのみ）。
- **言語を変更した場合はアプリの再起動が必要です**（GUIの文言/ボタン/トレイが切り替わる）。

---

## v1.1 の追加機能

### 再生履歴・統計（既定ON・端末内のみ）
「履歴・統計」タブを開くと自動更新されます。再生回数 / 視聴時間 / 一意の曲・アーティスト /
人気曲・アーティストを表示。CSV書き出しとクリアも同タブから。
記録は `%APPDATA%\MediaPresence\history.json`。短すぎる再生（既定30秒未満かつ50%未満）は除外。

### グローバルホットキー（既定OFF・Windows）
「設定」→「追加機能」でスイッチをONにし、各操作のキー組み合わせを入力して「ホットキーを保存」。
例: `Ctrl+Alt+P`（再生/一時停止）、`Ctrl+Alt+Right`（次へ）、`Ctrl+Alt+Left`（前へ）、
`Ctrl+Alt+S`（停止）、`Ctrl+Alt+C`（曲情報をコピー）、`Ctrl+Alt+M`（ミュート）、
`Ctrl+Alt+N`（ミニプレイヤー）。`Ctrl`/`Alt`/`Shift`/`Win` + 文字・数字・Fキー・矢印・メディアキーが使えます。

### 歌詞 / ミニプレイヤー
- ローカルの `.lrc` を「設定」の歌詞ファイルで明示指定するか、
  `%APPDATA%\MediaPresence\lyrics\` に `アーティスト - 曲名.lrc` / `曲名.lrc` を置く。
  内蔵プレイヤーで開いた音楽ファイルと同じ場所の `.lrc` も自動検出。
- 「ミニプレイヤー」ボタンまたはトレイから開閉。ジャケット・進捗・再生操作・現在の歌詞行を表示。

### 外部連携（既定OFF・オプトイン）
「外部連携」タブでマスタースイッチと個別スイッチをONにして保存します。
- **Webhook**: URL（http(s)）、イベント（`both`/`nowplaying`/`scrobble`）、追加ヘッダ（JSON）。「接続テスト」で疎通確認。
- **Last.fm**: API key / API secret / session key を設定すると `track.updateNowPlaying` / `track.scrobble` を送信。
- **有効化すると曲情報が外部へ送信されます。** 無効化すれば送信は停止します（§プライバシー参照）。

### Discord 表示の拡張
「詳細設定」に `large_text` / `small_text` テンプレート、開始時刻オフセット、
endタイムスタンプ、activity type、ボタンのテンプレート展開を追加。
テンプレート変数: `{title}` `{artist}` `{album}` `{album_artist}` `{n}` `{total}` `{status}`
`{position}` `{duration}` `{remaining}` `{position_s}` `{duration_s}` `{genre}` `{repeat}`
`{shuffle}` `{rate}` `{source}`。

---

## v1.2 の追加機能

### 音楽のみ共有（既定ON）
YouTube などの動画を見ているときにタイトルが Discord へ共有されるのを防ぎます。
GSMTC の再生種別が `VIDEO` / `IMAGE` のセッション、およびブラウザ（Chrome / Edge / Firefox 等）で
再生されている種別不明のセッションは、**Discord・再生履歴・Webhook/Last.fm・トレイ通知・
クリップボード・GUI 表示のすべてで扱いません**。動画に切り替わると Discord 表示をクリアします。

- 設定タブ／トレイの **「音楽のみ共有（動画を除外）」** で即時切替（既定ON）。
- OFF にすると従来どおり全種別を共有します（プライバシー上はONを推奨）。

### アプリ本体の自動更新（既定OFF・オプトイン）
> **外部通信は利用者が有効化した場合のみです。** 曲情報は送信しません。

1. 設定タブで **「最新版を自動確認」** をON、**更新先リポジトリ** に `owner/MediaPresence` を入力して保存。
2. 起動10秒後以降、24時間ごとに GitHub Releases API で最新版を確認（「今すぐ確認」でも可）。
3. 新しいバージョンが見つかったら、ZIP と `.sha256` をダウンロードし **SHA-256 検証**。
4. 「見つかったら自動更新して再起動」がONの場合のみ自動適用。OFFなら
   **「更新を適用して再起動」** ボタン/トレイから適用します。
5. 適用時は別プロセスがアプリ終了後に EXE を置換し、自動起動ONなら `--minimized` で再起動します。

- 更新先が空／自動確認OFFなら一切外部通信しません。検証失敗時は適用しません。
- 設定・一時ファイルは `%APPDATA%\MediaPresence\config.json` / `cache\updates\`。

---

## 機能一覧（機能表）

| カテゴリ | 機能 | 内容 |
|---|---|---|
| メディア取得 | GSMTC監視 | Windows標準メディアプレーヤー優先。曲名/アーティスト/アルバム/アルバムアーティスト |
| メディア取得 | ジャケット | thumbnail抽出・形式判定・端末内キャッシュ・GUI表示 |
| メディア取得 | 再生状態 | 再生中/一時停止/停止/切替。再生位置・総時間・トラックn/N・ジャンル・速度・シャッフル・リピート |
| Discord | Rich Presence | Listening(2)、details/state、album(large_text)、進捗(timestamps Unix ms)、一時停止/停止処理 |
| Discord | 画像/ボタン | large_image/small_image + url、buttons(最大2)、party(n/N)、status_display_type |
| Discord | カスタム表示 | details/state/large/small/ボタン テンプレート、時刻オフセット、type指定、送信統計 |
| Discord | 接続 | ローカルIPC、client_id のみ、未起動でも動作、指数バックオフ再接続、接続状態表示 |
| プライバシー | 音楽のみ共有 | 動画/ブラウザのタイトルを共有しない（既定ON・即時切替） |
| 更新 | アプリ自動更新 | GitHub Releases → SHA-256 検証 → EXE 置換→再起動（既定OFF） |
| GUI | メニュータブ | 再生・状態 / 設定 / 機能一覧 / 使い方 / 詳細設定 / **履歴・統計 / 外部連携** |
| 履歴 | 再生履歴・統計 | 端末内 history.json。回数/視聴時間/人気曲・アーティスト、CSV出力（既定ON） |
| 操作 | グローバルホットキー | 再生/停止/次前/コピー/ミュート/ミニプレイヤー（既定OFF） |
| 表示 | 歌詞 / ミニプレイヤー | ローカル .lrc の同期表示、コンパクトウィンドウ |
| 連携 | Webhook / Last.fm | ユーザー指定先へ送信（**既定OFF・オプトイン**） |
| GUI | 表示 | 曲名/アーティスト/アルバム/ジャケット/再生位置/進捗/状態/Discord接続/プレーヤー検出 |
| 常駐 | タスクトレイ | 表示/非表示・自動更新・自動起動・今すぐ更新・再接続・終了 |
| 常駐 | Windows起動時自動起動 | HKCU Run、`--minimized`、管理者不要 |
| 設定 | 自動更新 ON/OFF | メディア監視とpresence更新の停止/再開 |
| 設定 | 言語/テーマ | 日本語(ja)初期・英語(en)、system/light/dark。**言語変更は再起動が必要** |
| 設定 | バックアップ | 設定のJSON書き出し/読み込み（認証情報なし） |
| 軽量 | 非同期 | asyncio専用スレッド、変化検知、再送抑制、低頻度ポーリング、追加通信なし |
| 安定 | 例外安全 | WinRT/IPC/GUI/IO すべてtry/except。情報欠損・Discord未起動でも落ちない |
| セキュリティ | 認証情報 | secret/token 保存しない（公開IDのみ）。個人情報外部送信なし。ログに曲情報を記録しない |
| 配布 | EXE単体 | PyInstaller onefile/windowed、アイコンEXE=Discord同一 |

> **旧デザイン**: 音量・再生・停止は**本体（Windowsメディアプレーヤー）**で操作します。MediaPresence は連携・表示のみ。


---

## 機能の使い場所（GUIタブ案内）

| 機能 | どのタブ | 操作 |
|---|---|---|
| 曲名/アーティスト/アルバム/ジャケット/進捗/状態 | **再生・状態** | 表示を見るだけ（本体で再生） |
| Discord接続状態 / プレーヤー検出 / 送信統計 | **再生・状態** | 表示を見るだけ |
| 自動更新 ON/OFF（Discord反映） | **設定 / トレイ** | スイッチ（即反映） |
| 音楽のみ共有 | **設定 / トレイ** | スイッチ（即反映・既定ON） |
| 最新版を自動確認 / 自動更新 / 更新先 | **設定 / トレイ** | スイッチ＋`owner/repo`→保存（既定OFF） |
| 更新を確認 / 適用して再起動 | **設定 / トレイ** | ボタン |
| Windows起動時自動起動 | **設定** | スイッチ（即反映） |
| Discord Application ID / アセット名 | **設定** | 入力 → 保存（**再起動**で反映） |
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
| トレイ操作 | タスクトレイ（右クリック） | 表示/非表示・自動更新・自動起動・更新・再接続・コピー・ミニプレイヤー・終了 |
| 再生回数 / 視聴時間 / 人気曲 | **履歴・統計** | タブを開くと自動更新。CSV書き出し・クリア |
| ホットキー / 歌詞 / ミニプレイヤー | **設定 → 追加機能** | スイッチ・キー入力・歌詞ファイル選択 |
| Webhook / Last.fm | **外部連携** | マスター＋個別スイッチをON→保存→接続テスト（既定OFF） |
| 音量 / 再生・停止 | **本体（Windowsメディアプレーヤー）** | MediaPresenceでは操作しません（旧デザイン） |

> **Application ID は開発者の公開IDを内蔵しているので設定不要です。** 独自アプリで表示したい場合のみ、
> 「設定」タブ、環境変数 `MEDIAPRESENCE_DISCORD_CLIENT_ID`、または
> `%APPDATA%\MediaPresence\config.json` に各自の ID を設定してください。**secret/token は不要・非保存。**
