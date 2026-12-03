# Changelog

## 1.2.2 (2026-12-03)
- **動画がまだ共有される問題を修正**: ブラウザが GSMTC に `MUSIC` と報告するケースと
  Edge の AUMID（`Microsoft.MicrosoftEdge` / `com.microsoft.emmx`）を除外。
  タイトルに YouTube 等の動画サイト名がある場合も除外。
- Discord 再接続時に古い曲のプリゼンスが復活する経路を修正（動画切替時は空情報を保持）

## 1.2.1 (2026-12-03)
- 開発者の公開 Discord Application ID を既定で内蔵（利用者の設定不要・任意で上書き可）
- GitHub Pages を「GitHub Actions」ソースに切り替え、紹介ページを `https://mediapresence.github.io/` に公開
- Issue テンプレート（バグ報告・機能要望・質問）を追加、`main` ブランチを保護
- CI の依存インストールを安定化（requirements.txt を ASCII 化・pip をアップグレード）

## 1.2.0 (2026-12-03)
- **音楽のみ共有（既定ON）**: GSMTC が動画（`VIDEO`/`IMAGE`）と報告したセッション、およびブラウザで再生中の種別不明セッションのタイトルを Discord・履歴・Webhook/Last.fm・トレイ通知・コピー・GUI へ送らない。YouTube 視聴時のタイトル共有を防止。設定/トレイからライブ切替
- **アプリ本体の自動更新（既定OFF・オプトイン）**: `owner/repo` を指定して GitHub Releases API を確認 → ZIP + `.sha256` をダウンロード → SHA-256 検証 → Zip Slip 対策で EXE 抽出 → 別プロセスのヘルパーが終了后置換して再起動。自動確認間隔（既定24h）・自動適用ON/OFF・手動確認/適用ボタンを追加
- **開発者の公開 Discord Application ID を既定で内蔵**（利用者の設定不要。secret/token は不要・非保存。任意で上書き可）
- バージョンを `__version__ = "1.2.0"` に統一。Release workflow がタグとの一致を検証し `.sha256` を添付
- プライバシーポリシー / 利用規約 / 紹介ページ / README / 使い方 / 設計 / 配布手順を更新
- テスト: 116 → 128 件（音楽のみ判定・更新ロジック・設定）

## 1.1.0 (2026-12-01)
- **再生履歴・統計**: 端末内 `history.json` に再生セッションを記録。再生回数/視聴時間/一意の曲・アーティスト/人気ランキング/日別件数、CSV 書き出し、クリア。短すぎる再生は除外（既定 30 秒または 50%）
- **グローバルホットキー**: 再生/一時停止・次/前・停止・曲情報コピー・ミュート・ミニプレイヤー。Windows `RegisterHotKey`（既定 OFF、衝突時は安全にスキップ）
- **Discord 表示の更なる拡張**: テンプレート変数追加（`genre`/`repeat`/`shuffle`/`rate`/`remaining`/`album_artist`/`position_s` 等）、`large_text`/`small_text`/ボタンのテンプレート、開始時刻オフセット、end タイムスタンプの ON/OFF、activity type 指定
- **歌詞 / ミニプレイヤー**: ローカル `.lrc`（UTF-8/cp932、複数タイムスタンプ対応）の同期表示。コンパクトな常時表示ウィンドウ（ジャケット・進捗・再生制御・歌詞）
- **外部連携（既定 OFF・オプトイン）**: 汎用 Webhook（http(s)・任意ヘッダ・イベント選択・接続テスト）と Last.fm Scrobble（`track.updateNowPlaying` / `track.scrobble`、MD5 署名）。有効化した場合のみ外部通信が発生
- GUI に「履歴・統計」「外部連携」タブ、追加機能（ホットキー/歌詞/履歴）設定、詳細設定の Discord 拡張項目を追加。トレイにミニプレイヤー/コピー/ホットキーを追加
- テスト: 87 → 116 件（履歴・ホットキー・歌詞・外部連携・Discord 拡張・アプリ連携）

## 1.0.0 (2026-11-30)
- GSMTC (Windows.Media.Control) による曲名/アーティスト/アルバム/アルバムアーティスト/ジャケット/再生状態/位置/時間の取得
- Windows 標準メディアプレーヤー優先のセッション選択
- Discord Rich Presence (raw IPC): Listening, details/state, timestamps(Unix ms), large/small image, buttons, party(n/N), status_display_type, url, カスタムテンプレート, 送信統計
- 再生中/一時停止/停止の反映（停止はクリア）
- Windows 11 風 GUI（メニュータブ: 再生・状態 / 設定 / 機能一覧 / 使い方 / 詳細設定）
- タスクトレイ常駐、Windows 起動時自動起動、自動更新 ON/OFF
- 言語 ja(初期)/en、テーマ、曲変化通知、設定の書き出し/読み込み、キャッシュ消去、単一インスタンス
- セキュリティ: client_id(公開ID) のみ、secret/token 非保存、個人情報外部送信なし、ログに曲情報を記録しない
- PyInstaller 単一 EXE、EXE アイコン = Discord アプリアイコン同一デザイン
- GitHub Actions: CI / Release(ZIP添付) / Pages(紹介ページ)
- 利用規約 / プライバシーポリシー / 配布手順 / 機能表 / 使い方ドキュメント
