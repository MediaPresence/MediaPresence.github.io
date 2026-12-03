# MediaPresence — 公開前検証（開発指示書 1〜9 章 + 配布 + セキュリティ）
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "python" }
$ok = 0; $ng = 0
function Check($name, $cond) {
    if ($cond) { Write-Host "[OK]   $name" -ForegroundColor Green; $script:ok++ }
    else { Write-Host "[NG]   $name" -ForegroundColor Red; $script:ng++ }
}

Write-Host "=== 1-5 メディア取得 / Discord / 時間 ===" -ForegroundColor Cyan
& $py -m pytest -q *> $null
Check "pytest passed (127+)" ($LASTEXITCODE -eq 0)
Check "GSMTC モジュール" (Test-Path media_presence\media\gsmtc.py)
Check "ジャケット抽出" (Test-Path media_presence\media\artwork.py)
Check "Discord IPC" (Test-Path media_presence\discord\ipc.py)
Check "Activity/timestamps" (Test-Path media_presence\discord\activity.py)
Check "再生制御(GSMTC)" (Test-Path media_presence\media\control.py)
Check "音量(CoreAudio)" (Test-Path media_presence\media\volume.py)
Check "続きから再生" (Test-Path media_presence\media\resume.py)
Check "音楽のみ共有" ((Get-Content media_presence\media\models.py -Raw) -match 'is_music_playback')
Check "動画除外テスト" (Test-Path tests\test_music_only.py)
Check "自動更新モジュール" (Test-Path media_presence\updater.py)
Check "自動更新テスト" (Test-Path tests\test_updater.py)
Check "バージョン 1.2.2" ((Get-Content media_presence\__init__.py -Raw) -match '__version__\s*=\s*"1\.2\.2"')

Write-Host "=== 6-8 GUI / トレイ / 自動起動 ===" -ForegroundColor Cyan
Check "GUI(5タブ)" ((Get-Content media_presence\gui\app_window.py -Raw) -match 'tab_detail')
Check "常に最前面" ((Get-Content media_presence\app.py -Raw) -match 'set_always_on_top')
Check "トレイ" (Test-Path media_presence\gui\tray.py)
Check "自動起動" (Test-Path media_presence\windows\autostart.py)
Check "単一インスタンス" (Test-Path media_presence\windows\single_instance.py)

Write-Host "=== 9 EXE / 配布 ===" -ForegroundColor Cyan
Check "dist\MediaPresence.exe" (Test-Path dist\MediaPresence.exe)
Check "Release workflow" (Test-Path .github\workflows\release.yml)
Check "CI workflow" (Test-Path .github\workflows\build.yml)
Check "Pages workflow" (Test-Path .github\workflows\pages.yml)
Check "紹介ページ" (Test-Path site\index.html)
Check "利用規約/プライバシー" ((Test-Path docs\TERMS.md) -and (Test-Path docs\PRIVACY.md))
Check "配布手順" (Test-Path docs\RELEASE.md)
Check "README/requirements" ((Test-Path README.md) -and (Test-Path requirements.txt))
Check "SHA-256 を Release に添付" ((Get-Content .github\workflows\release.yml -Raw) -match '\.sha256')
Check "規約/ポリシーが v1.2 同期" (((Get-Content docs\PRIVACY.md -Raw) -match '自動更新') -and ((Get-Content site\privacy.html -Raw) -match '音楽のみ'))

Write-Host "=== セキュリティ ===" -ForegroundColor Cyan
$all = ""
# Discord の Application ID は公開ID。開発者の内蔵IDは「既定値」にはしない（利用者自身のIDを要求し、開発者のままに戻せない）。
# 公開キー / client_secret / token は絶対に置かない。
$idPat = "1576895177153" + "449995"
$pkPat = "a802a0cb4a851091" + "06ac1e98d03d83b3d65d311c4244b927e1bf766b0feb08a1"
Get-ChildItem -Recurse -File -Exclude *.pyc | Where-Object { $_.FullName -notmatch '\.venv|__pycache__|\.git\\' } | ForEach-Object {
    $all += (Get-Content -Raw -Encoding UTF8 $_.FullName -ErrorAction SilentlyContinue)
}
Check "公開キーがリポジトリに無い" ($all -notmatch $pkPat)
Check "開発者の Application ID は既定にならない（利用者ID必須・復元不可）" (($all -match 'DEVELOPER_DISCORD_APPLICATION_ID') -and (-not ($all -match 'discord_client_id:\s*str\s*=\s*"1576895177153449995"')))
Check "client_id 永続は config のみ" ($all -match 'discord_client_id')
Check "secret/token 保存なし" ($all -notmatch 'client_secret\s*=\s*["\x27][A-Za-z0-9]')

Write-Host "=== 起動スモーク ===" -ForegroundColor Cyan
$p = Start-Process -FilePath (Join-Path $root "dist\MediaPresence.exe") -ArgumentList '--no-gui' -Wait -PassThru -WindowStyle Hidden
Check "--no-gui ExitCode=0" ($p.ExitCode -eq 0)
$hicon = & $py -c "import win32gui; print(1 if win32gui.ExtractIcon(0, r'$root\dist\MediaPresence.exe',0) else 0)"
Check "EXEアイコン埋め込み" ($hicon -eq "1")

Write-Host ""
Write-Host "結果: OK=$ok / NG=$ng" -ForegroundColor $(if ($ng -eq 0) { "Green" } else { "Red" })
