# RHOBEAR Finds - one-command launcher (Windows).
# Right-click > Run with PowerShell, or:  powershell -ExecutionPolicy Bypass -File run.ps1
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$py = (Get-Command py -ErrorAction SilentlyContinue) ? "py" : "python"

if (-not (Test-Path ".venv")) {
    Write-Host "- creating environment (.venv)..."
    & $py -m venv .venv
}
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

Write-Host "- installing RHOBEAR Finds..."
& $python -m pip install --quiet --upgrade pip
& $python -m pip install --quiet -e .

$port = if ($env:FINDS_PORT) { $env:FINDS_PORT } else { "8797" }
$url  = "http://127.0.0.1:$port/"
Write-Host "- starting the board on $url"

# open the browser once the server answers
Start-Job -ScriptBlock {
    param($u, $p)
    for ($i = 0; $i -lt 30; $i++) {
        try { Invoke-WebRequest "http://127.0.0.1:$p/healthz" -UseBasicParsing -TimeoutSec 2 | Out-Null; Start-Process $u; break }
        catch { Start-Sleep -Milliseconds 500 }
    }
} -ArgumentList $url, $port | Out-Null

& $python -m jobhunt.server
