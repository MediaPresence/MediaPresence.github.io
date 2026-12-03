# MediaPresence 段階別動作確認（開発指示書 6 章の順序）。
# 各段階で実際に動作確認する。詳細は docs/VERIFY.md。
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "python" }

function Step($n, $msg) { Write-Host "" ; Write-Host "=== Stage $n: $msg ===" -ForegroundColor Cyan }

Step 0 "ユニットテスト（GSMTC / Discord RPC 個別含む）"
& $py -m pytest -q

Step 1 "Windowsのメディア情報取得 (+2 曲名/アーティスト/アルバム確認 +3 ジャケット)"
Write-Host "メディア プレーヤーで曲を再生してから実行してください。個人情報は出力しません。"
& $py -m media_presence --check

Step 3 "アルバムジャケット抽出テスト"
& $py -m pytest -q tests/media/test_artwork.py

Step 4 "Discord Rich Presence連携（偽Discordパイプ + 実Discord疎通）テスト"
& $py -m pytest -q tests/discord

Step 5 "再生時間表示テスト"
& $py -m pytest -q tests/discord/test_activity.py tests/media/test_models.py

Step 6 "GUI作成スモーク"
Write-Host "GUI を5秒起動します..."
$p = Start-Process -FilePath $py -ArgumentList '-m','media_presence' -PassThru
Start-Sleep -Seconds 5
if (-not $p.HasExited) { $p.Kill() }
Write-Host "GUI 起動スモーク完了（視覚確認してください）"

Step 7 "タスクトレイ対応テスト"
Write-Host "Stage 6 の GUI で閉じ→トレイ→表示/自動更新/再接続/終了を確認してください。"

Step 8 "Windows自動起動テスト"
& $py -m pytest -q tests/windows/test_autostart.py

Step 9 "EXE化"
if (Test-Path (Join-Path $root "dist\MediaPresence.exe")) {
    Write-Host "dist\MediaPresence.exe が存在します。"
    $exe = Join-Path $root "dist\MediaPresence.exe"
    $proc = Start-Process -FilePath $exe -ArgumentList '--no-gui' -Wait -PassThru -WindowStyle Hidden
    Write-Host "EXE --no-gui ExitCode=$($proc.ExitCode)"
} else {
    Write-Host "先にビルドしてください: `$py -m PyInstaller packaging\mediapresence.spec"
}

Write-Host "" ; Write-Host "段階別確認 完了。実Discordプロフィール描画は有効な Application ID + Discord 起動でご確認ください。" -ForegroundColor Green
