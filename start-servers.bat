@echo off
REM ============================================================================
REM AgentsStore Development Server Startup Script (Batch)
REM Starts both Backend (FastAPI) and Frontend (HTTP) servers
REM ============================================================================

setlocal enabledelayedexpansion

echo.
echo === AgentsStore Development Servers ===
echo.

REM Kill existing Python processes
echo Stopping any existing Python processes...
taskkill /F /IM python.exe >nul 2>&1
timeout /t 1 /nobreak >nul

REM Start Backend (FastAPI on port 8001)
echo.
echo Starting Backend (FastAPI on port 8001)...
REM %~dp0 = this script's own folder, so it works no matter where the repo is
REM cloned (previously hardcoded to c:\Projects\AgentsStore, which silently
REM failed - backend never started - on any other machine/path).
if not exist "%~dp0.venv\Scripts\python.exe" (
    echo [!] .venv not found at %~dp0.venv - create it first: python -m venv .venv ^&^& .venv\Scripts\pip install -r backend\requirements.txt
    goto :eof
)
start "AgentsStore Backend" cmd /c "cd /d "%~dp0" && .venv\Scripts\python -m uvicorn backend.src.main:app --host 0.0.0.0 --port 8001"
timeout /t 2 /nobreak >nul

REM Start Frontend (HTTP Server on port 3000)
echo Starting Frontend (HTTP Server on port 3000)...
start "AgentsStore Frontend" cmd /c "cd /d "%~dp0frontend" && "%~dp0.venv\Scripts\python" serve.py 3000"
timeout /t 2 /nobreak >nul

echo.
echo ========================================
echo Servers Started!
echo.
echo Frontend:  http://localhost:3000
echo Backend:   http://localhost:8001
echo API Docs:  http://localhost:8001/docs
echo.
echo Close the command windows to stop the servers.
echo ========================================
echo.
