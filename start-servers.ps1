# ============================================================================
# AgentsStore Development Server Startup Script
# Starts both Backend (FastAPI) and Frontend (HTTP) servers
# ============================================================================

param(
    [switch]$KillExisting = $true
)

Write-Host "[*] Starting AgentsStore Development Servers" -ForegroundColor Cyan
Write-Host "==========================================" -ForegroundColor Cyan
Write-Host ""

# Resolve the repo root from this script's own location so it works no
# matter where the repo is cloned (previously hardcoded to C:\Projects\AgentsStore,
# which silently failed - backend never started - on any other machine/path).
$repoRoot = $PSScriptRoot
if (-not (Test-Path (Join-Path $repoRoot '.venv\Scripts\python.exe'))) {
    Write-Host "[!] .venv not found at $repoRoot\.venv - create it first: python -m venv .venv; .venv\Scripts\pip install -r backend\requirements.txt" -ForegroundColor Red
    exit 1
}

# Kill existing Python processes if requested
if ($KillExisting) {
    Write-Host "[X] Stopping any existing Python processes..." -ForegroundColor Yellow
    Get-Process -Name python -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 500
    Write-Host "[+] Done" -ForegroundColor Green
    Write-Host ""
}

# Start Backend (FastAPI on port 8001)
Write-Host "[>>] Starting Backend (FastAPI on port 8001)..." -ForegroundColor Cyan
$backendScript = @"
cd '$repoRoot'
.\.venv\Scripts\python -m uvicorn backend.src.main:app --host 0.0.0.0 --port 8001
"@
$backendProcess = Start-Process -FilePath "powershell" -ArgumentList "-NoExit", "-Command", $backendScript -PassThru -WindowStyle Normal
Write-Host "[+] Backend started (PID: $($backendProcess.Id))" -ForegroundColor Green

# Start Frontend (HTTP Server on port 3000)
Write-Host "[>>] Starting Frontend (HTTP Server on port 3000)..." -ForegroundColor Cyan
$frontendScript = @"
cd '$repoRoot\frontend'
python serve.py 3000
"@
$frontendProcess = Start-Process -FilePath "powershell" -ArgumentList "-NoExit", "-Command", $frontendScript -PassThru -WindowStyle Normal
Write-Host "[+] Frontend started (PID: $($frontendProcess.Id))" -ForegroundColor Green

Write-Host ""
Write-Host "[OK] Servers Started!" -ForegroundColor Green
Write-Host "==========================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "[>>] Frontend:  http://localhost:3000" -ForegroundColor Green
Write-Host "[>>] Backend:   http://localhost:8001" -ForegroundColor Green
Write-Host "[>>] API Docs:  http://localhost:8001/docs" -ForegroundColor Green
Write-Host ""
Write-Host "Two PowerShell windows have opened with the servers running." -ForegroundColor Cyan
Write-Host "Close either window to stop the respective server." -ForegroundColor Cyan
Write-Host ""
