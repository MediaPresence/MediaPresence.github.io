# Discord Developer Portal — General Information 入力用（完成形）

https://discord.com/developers/applications → アプリ `MediaPresence` → **General Information**

---

## 名前
```
MediaPresence
```
（末尾の `）` 等を消す）

## アプリアイコン
ファイル選択 → **`E:\MediaPresence\assets\icon_1024.png`**
- 1024x1024 / 1:1 / PNG / <10MB（生成済み）。独自ロゴに差し替え可。
- 他: `assets/icon.png`(256), `assets/icon.ico`

## 概要（最大400文字）— どちらか
### 日本語
```
Windows 11 のメディア プレーヤーで再生中の音楽を GSMTC から取得し、Discord Rich Presence に表示する常駐アプリ。曲名・アーティスト・アルバム・ジャケット・再生時間・再生/一時停止/停止を反映。**動画（YouTube 等）のタイトルは共有しません**。Windows 11風GUI、タスクトレイ、自動起動、Discord反映の自動更新ON/OFF、アプリ自動更新（任意・既定OFF）、日本語対応。個人情報は外部送信せず、既定の通信はローカルDiscord IPCのみ。Discord認証情報は保存しない。EXE単体。
```
### English
```
A Windows 11 tray app that reads now-playing music via GSMTC and shows it as Discord Rich Presence. Displays title, artist, album, artwork (where possible), playback time, and playing/paused/stopped. Video titles (e.g. YouTube) are never shared. Windows 11 style GUI, tray, start-with-Windows, auto-update toggles, Japanese/English. No personal data sent by default; only local Discord IPC; opt-in app updates; no Discord credentials stored. Single-file EXE.
```

## タグ（最大5）
```
音楽, Windows, Discord, Rich Presence, ユーティリティ
```
（または `music, Windows, Discord, Rich Presence, utility`）

---

## 触らなくてよい / 入れない
- **アプリID（`<あなたの Discord Application ID>`）**: MediaPresence には**開発者の公開IDが既定で内蔵**されているため、ポータルのアプリIDを利用者が入力する必要はありません。独自アプリに差し替えたい場合のみ設定してください（公開ID。秘密ではない）。
- **公開キー ``<あなたの公開キー>`（Rich Presenceでは不要）`**: Rich Presenceでは不要。**貼らない・保存しない・送らない**（HTTPインタラクション署名用の公開鍵）。
- **`client_secret` / `token` / OAuth**: 不要・保存しない。
- **インタラクション・エンドポイントURL / 連携ロール認証URL**: 空。
- **利用規約URL / プライバシーポリシーURL**: `docs/RELEASE.md` §3 の Pages URL
  (`terms.html` / `privacy.html`) を設定（空にしないでください）。
- **Bot**: 作成しない。インストール数/認可数は変化しない。

## （任意）Rich Presence → Art Assets
汎用画像を1枚アップロード → **キー名**を控える → MediaPresence `artwork_asset_key` に設定。
ローカルジャケットはDiscordへ直接表示できない（README §6）。アプリ内GUIでは必ず表示。

---

### Discord側に残る手動1手
**上記「アイコンのファイル選択」→名前→概要→タグ→（任意）Art Assets→保存**を、あなたのDiscordアカウントで1回実行。
私はこれ以外（設定・アイコン生成・検証・EXE化・起動）をすべて実行済み。
