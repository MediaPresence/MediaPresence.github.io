# 動作確認手順（各段階で実際に確認する）

開発指示書 6 章の順序に従う。`pwsh -File tools\verify_stages.ps1` で自動化された確認も可能。

| Stage | 内容 | 確認方法 | テスト |
|------|------|----------|--------|
| 1 | Windowsのメディア情報取得 | メディア プレーヤーで再生 → `python -m media_presence --check`（個人情報非出力） | `tests/media/test_gsmtc*.py` |
| 2 | 曲名・アーティスト・アルバム取得確認 | `--check` の `title/artist/album set`（実値は出力しない）。自前GUIに表示 | `test_gsmtc.py` |
| 3 | アルバムジャケット取得 | GUI サムネイル / `%APPDATA%\MediaPresence\cache\artwork` | `tests/media/test_artwork.py` |
| 4 | Discord Rich Presence連携 | Discord起動 + Application ID → プロフィール確認。偽Discordパイプでも RPC 検証 | `tests/discord/test_ipc.py`, `test_presence.py` |
| 5 | 再生時間の表示 | Discord `Listening` の `start/end`(ms)。一時停止で進行停止 | `test_activity.py`, `test_models.py` |
| 6 | GUI作成 | `python -m media_presence`。Win11風。状態/設定/進捗 | — |
| 7 | タスクトレイ対応 | 閉じ→トレイ。表示/自動更新/再接続/終了 | — |
| 8 | Windows自動起動 | 設定トグル。`HKCU\...\Run\MediaPresence`。`--minimized` | `tests/windows/test_autostart.py`（winreg mock）+実機再起動 |
| 9 | EXE化 | `pyinstaller packaging\mediapresence.spec` → `dist\MediaPresence.exe`。`--no-gui` ExitCode=0 | 実ビルド確認 |
| 10 | 音楽のみ共有 | 曲再生→Discord反映。YouTube 再生→Discord 表示が消え、履歴/通知/コピーに動画名が出ない | `tests/test_music_only.py` |
| 11 | アプリ自動更新 | リポジトリ未設定/OFF→外部通信なし。設定ON→確認/検証/適用ボタンが動作（SHA不一致は不適用） | `tests/test_updater.py` |

## 最小疎通（Discord）
1. Discord デスクトップ起動
2. https://discord.com/developers/applications → New Application → Application ID コピー
3. `MEDIAPRESENCE_DISCORD_CLIENT_ID=<id>` を設定、または GUI に貼り付け保存
4. Windows メディア プレーヤーで曲再生 → Discord プロフィールの `Listening to MediaPresence` を確認

## 未検証
README §8 参照。本環境では **実Discordプロフィール描画**（開発者の公開IDは内蔵済みだが目視確認が必要）と
**実Windows再起動での自動起動**、**実機の見た目** は最終目視が必要。`client_id` 無しでもアプリはクラッシュしない。
