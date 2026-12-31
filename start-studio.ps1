# AudioMaster Studio Launcher (Windows PowerShell)
param(
    [switch]$Dev,
    [int]$Port = 8765
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$env:AUDIOMASTER_HOST = "127.0.0.1"
$env:AUDIOMASTER_PORT = "$Port"

if ($Dev) {
    Write-Host "Starting AudioMaster Backend (:$Port) and Vite Dev Server (:5173)..." -ForegroundColor Cyan
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root'; `$env:AUDIOMASTER_PORT='$Port'; uv run audiomaster-server"
    Start-Sleep -Seconds 2
    Start-Process "http://127.0.0.1:5173"
    Set-Location "$Root\frontend"
    npm run dev
} else {
    if (-not (Test-Path "$Root\frontend\dist\index.html")) {
        Write-Host "Building React Studio UI..." -ForegroundColor Yellow
        Push-Location "$Root\frontend"
        npm run build
        Pop-Location
    }
    Write-Host "Starting AudioMaster Studio on http://127.0.0.1:$Port ..." -ForegroundColor Cyan
    Write-Host "Connect Claude / Antigravity MCP via 'uv run --directory $Root audiomaster-mcp' for live sync!" -ForegroundColor Green
    Start-Job -ScriptBlock { param($p) Start-Sleep -Seconds 2; Start-Process "http://127.0.0.1:$p" } -ArgumentList $Port | Out-Null
    uv run audiomaster-server
}
