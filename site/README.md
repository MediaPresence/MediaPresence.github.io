# 紹介ページ（GitHub Pages）

`index.html` / `terms.html` / `privacy.html` は、GitHub Pages で公開する MediaPresence の紹介サイトです。

## 公開手順
1. リポジトリ設定 → **Pages → Source: GitHub Actions**
2. `main` に push すると `.github/workflows/pages.yml` が `site/` をデプロイ
3. URL: `https://<ユーザー>.github.io/<リポジトリ>/`

## 差し替える箇所
- **`app.js` の先頭 `window.MP_REPO_URL` に `https://github.com/ユーザー/リポジトリ` を1箇所設定**。
  未設定ならダウンロード/GitHub リンクは無効化され、notice が表示されます。
- 利用規約 / プライバシーポリシーの内容は `docs/TERMS.md` / `docs/PRIVACY.md` が**原本**。
  更新したら `terms.html` / `privacy.html` を手動で同期してください（v1.2 で同期済み）。
- Discord Developer Portal の **利用規約URL / プライバシーポリシーURL** に
  `https://<ユーザー>.github.io/<リポジトリ>/terms.html` と `.../privacy.html` を設定。

## 注意
- **公開キー / secret / token はサイトに載せないでください。** Application ID は公開IDのため開発者のものをアプリ既定値として内蔵しています（各自での設定は不要）。
- 外部CDN・フォントは使っていません（HTML/CSS/JS のみ・軽量）。

## スマホ対応（実装済み）
- **ハンバーガーメニュー**: 640px以下で `☰` を表示。タップでナビが開き、リンク選択で自動クローズ。
- **画像の自動調整**: アイコンを `srcset` + `sizes` + `clamp()` で画面幅に追従（`assets/icon.png` / `icon_1024.png`）。
- **スティッキーヘッダー**: スクロール中もナビにアクセス可能（blur背景）。
- **配色**: 明るいテーマ固定（OS の色反転に影響されません）。
- **トップへ戻る**: スクロール420pxで右上に`↑`ボタンが出現。
- タブの横スクロール、表の横スクロール、1列カード、reduced-motion 対応。

## 共通デザイン（ライト / ガラス調）
- **`style.css`**: 3ページ共通の明るい配色・グラデーション・ガラスカード。レスポンシブ（900px/640px/reduced-motion）もここに集約。
- **`app.js`**: ハンバーガー、タブ、進捗バー、トップ戻り、リポジトリURL解決。スクロール連動のアニメーションはありません。
- 外部 CDN / フォントなし。軽量・高速。

## GitHub URL 設定
`site/app.js` の先頭 `window.MP_REPO_URL = "";` に `https://github.com/ユーザー/リポジトリ` を入れるだけ（1箇所）。未設定ならダウンロードリンクは無効化され、404へ飛びません。
