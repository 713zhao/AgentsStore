# ============================================================================
# AgentsStore Development Server Startup Script
# Starts both Backend (FastAPI) and Frontend (HTTP) servers
# ============================================================================

param(
    [switch]$KillExisting = $true
)

Write-Host "🚀 Starting AgentsStore Development Servers" -ForegroundColor Cyan
Write-Host "==========================================" -ForegroundColor Cyan
Write-Host ""

# Kill existing Python processes if requested
if ($KillExisting) {
    Write-Host "🛑 Stopping any existing Python processes..." -ForegroundColor Yellow
    Get-Process -Name python -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 500
    Write-Host "✓ Done" -ForegroundColor Green
    Write-Host ""
}

# Start Backend (FastAPI on port 8001)
Write-Host "📡 Starting Backend (FastAPI on port 8001)..." -ForegroundColor Cyan
$backendJob = Start-Job -ScriptBlock {
    cd c:\Projects\AgentsStore
    $env:PYTHONIOENCODING = "utf-8"
    & .\.venv\Scripts\python -m uvicorn backend.src.main:app --host 0.0.0.0 --port 8001
} -Name "AgentStore-Backend"

# Start Frontend (HTTP Server on port 3000)
Write-Host "🌐 Starting Frontend (HTTP Server on port 3000)..." -ForegroundColor Cyan
$frontendJob = Start-Job -ScriptBlock {
    cd c:\Projects\AgentsStore\frontend
    & C:\Projects\AgentsStore\.venv\Scripts\python serve.py 3000
} -Name "AgentStore-Frontend"

# Wait for servers to start
Start-Sleep -Seconds 2

Write-Host ""
Write-Host "✅ Servers Started!" -ForegroundColor Green
Write-Host "==========================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "📍 Frontend:  http://localhost:3000" -ForegroundColor Green
Write-Host "📍 Backend:   http://localhost:8001" -ForegroundColor Green
Write-Host "📍 API Docs:  http://localhost:8001/docs" -ForegroundColor Green
Write-Host ""
Write-Host "Type 'exit' to stop all servers" -ForegroundColor Yellow
Write-Host ""

# Keep the script running and monitor the jobs
$running = $true
while ($running) {
    $backendStatus = Get-Job -Name "AgentStore-Backend" -ErrorAction SilentlyContinue
    $frontendStatus = Get-Job -Name "AgentStore-Frontend" -ErrorAction SilentlyContinue
    
    if ($backendStatus.State -ne "Running" -or $frontendStatus.State -ne "Running") {
        Write-Host "⚠️  One or more servers has stopped" -ForegroundColor Red
        $running = $false
    }
    
    Start-Sleep -Seconds 1
}

Write-Host ""
Write-Host "🛑 Shutting down servers..." -ForegroundColor Yellow
Get-Job -Name "AgentStore-*" -ErrorAction SilentlyContinue | Stop-Job
Get-Job -Name "AgentStore-*" -ErrorAction SilentlyContinue | Remove-Job
Write-Host "✓ Servers stopped" -ForegroundColor Green
