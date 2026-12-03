# MediaPresence EXE ビルド (PyInstaller)
# 使い方 (プロジェクトルートで):
#   python -m venv .venv
#   .\.venv\Scripts\pip install -r requirements.txt
#   .\.venv\Scripts\python -m PyInstaller packaging\mediapresence.spec
# もしくは: pwsh -File packaging\build_exe.ps1

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { $python = "python" }

& $python -m pip install -r requirements.txt
& $python -m PyInstaller packaging\mediapresence.spec --noconfirm

Write-Host "Built: dist\MediaPresence.exe"
