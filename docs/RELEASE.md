# 配布方法（GitHub Releases / GitHub Pages）

## 1. リリース手順（公開者）
1. `media_presence/__init__.py` の `__version__` を更新（例 `1.2.1`）。**タグと一致させること**
2. `CHANGELOG.md` に変更を追記
3. コミットして **タグを付けて push**:
   ```powershell
   git add -A
   git commit -m "Release v1.2.1"
   git tag v1.2.1
   git push origin main --tags
   ```
4. `.github/workflows/release.yml` が **Windows 上で pytest → タグ/バージョン一致検証 →
   PyInstaller(EXE) → ZIP + SHA-256** を作成し、
   **GitHub Release に `MediaPresence-v1.2.1-win64.zip` と
   `MediaPresence-v1.2.0-win64.zip.sha256` を添付**します（`generate_release_notes: true`）。
   - 手動実行も可: Actions → `Release (EXE + ZIP)` → **Run workflow**

### ZIPの中身
- `MediaPresence.exe`（単一・windowed・アイコン埋め込み）
- `README.md` / `CHANGELOG.md` / `LICENSE` / `docs/*.md`（使い方・設計・検証・利用規約・プライバシー）
- Release には上記 ZIP に加えて **`*.zip.sha256`** も添付（自動更新の検証に必须使用）

### 秘密情報
- **リポジトリ/Release に Discord の公開キー・secret/token は置かない**
  - Application ID は公開IDなので開発者のものを `config.py` に既定値として含める（問題なし）
- `config.json` はユーザの `%APPDATA%` にのみ生成
- GitHub Secrets は不要（Actions は `GITHUB_TOKEN` のみ）

## 2. ユーザーの導入方法
1. GitHub Releases から `MediaPresence-vX.Y.Z-win64.zip` をダウンロード
2. 任意のフォルダへ展開 → **`MediaPresence.exe` を実行**
3. Discord デスクトップを起動
4. Application ID は**開発者の公開IDが既定で内蔵**されているので入力不要。
   独自アプリで表示したい場合のみ「設定」タブに各自の ID を入力 → 保存 → 再起動
   （Developer Portal でアプリ作成。secret/token は不要）
5. Windows 11 メディアプレーヤーで曲を再生 → Discord に反映
   （**動画/YouTube は既定で共有されません**）

- **pip / Python 不要**。設定・キャッシュ・ログは `%APPDATA%\MediaPresence` に保存。
- **アプリ自動更新を使う場合（任意・既定OFF）**: 設定タブで「最新版を自動確認」をON。
  更新先リポジトリは公式 `MediaPresence/MediaPresence.github.io` が既定で入っているので入力不要です。
  必要なら「見つかったら自動更新して再起動」もONにします。
  GitHub: https://github.com/MediaPresence/MediaPresence.github.io
- **アンインストール**: EXE と展開フォルダを削除。必要なら `%APPDATA%\MediaPresence` と
  `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\MediaPresence` を削除。

## 3. 紹介ページ（GitHub Pages）
- `site/index.html` を `.github/workflows/pages.yml` が `main` push ごとにデプロイ
- リポジトリ設定 → **Pages → Source: GitHub Actions**
- ページURL: `https://<ユーザー>.github.io/<リポジトリ>/`
- `site/terms.html`, `site/privacy.html` を **Discord Developer Portal の利用規約URL / プライバシーポリシーURL** に設定

## 4. ローカルでEXEを作る
```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m PyInstaller packaging\mediapresence.spec --noconfirm
.\dist\MediaPresence.exe --no-gui   # ExitCode=0 を確認
```

## 5. 配布前チェック
- [ ] `python -m pytest -q` が全パス
- [ ] `--check` / `--no-gui` がエラーなし
- [ ] 公開キー / secret / token がリポジトリに無い（検索: `a802`, `secret`, `token`）
      （Application ID は公開IDなので内蔵してよい）
- [ ] 利用規約 / プライバシーポリシーのURLがページを指す
- [ ] README のダウンロード導線が Releases を指す
- [ ] `__version__` とタグ名が一致する
- [ ] `.sha256` が Release に添付されている（自動更新の検証に必要）
- [ ] 「音楽のみ共有」が既定ONで、プライバシーポリシーに動画除外が記載されている
- [ ] Issues が有効で `.github/ISSUE_TEMPLATE/` にバグ・要望・質問テンプレがある


## 6. 最終確認（公開前）
```powershell
pwsh -File tools\verify_release.ps1
```
- 全32項目 OK（pytest 128 / GSMTC / Discord / GUI / **常に最前面** / トレイ / 自動起動 /
  音楽のみ共有 / 自動更新モジュール / SHA-256 添付 /
  EXE / Release・CI・Pages / 紹介ページ / 規約・プライバシー / **IDスキャン0** / 起動スモーク / アイコン）
- **常に最前面**は既定OFF。設定タブ / トレイから切替可能（`config.json` の `always_on_top`）。

## 7. サイトの書き換え箇所
`site/index.html` と `site/README.md` の `OWNER/MediaPresence` → `ユーザー/リポジトリ` に置換。
Discord Developer Portal の **利用規約URL / プライバシーポリシーURL** に Pages の `terms.html` / `privacy.html` を指定。
