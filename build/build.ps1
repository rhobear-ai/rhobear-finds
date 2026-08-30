# Build the RHOBEAR Finds Windows EXE.
#   powershell -ExecutionPolicy Bypass -File build\build.ps1
$ErrorActionPreference = "Stop"
Set-Location -Path (Split-Path $PSScriptRoot -Parent)   # repo root

python -m pip install --quiet --upgrade pip pyinstaller
python -m pip install --quiet -e .

pyinstaller build\finds.spec --noconfirm --clean

Write-Host ""
Write-Host "Built: dist\RHOBEAR-Finds.exe"
Write-Host "Double-click it to launch the board. State lives in %LOCALAPPDATA%\RHOBEAR Finds."
