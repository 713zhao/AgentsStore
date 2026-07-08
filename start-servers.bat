@echo off
REM ============================================================================
REM AgentsStore Development Server Startup Script (Batch)
REM Starts both Backend (FastAPI) and Frontend (HTTP) servers
REM ============================================================================

setlocal enabledelayedexpansion

set PYTHON_EXE=C:\Projects\AgentsStore\.venv\Scripts\python.exe
if not exist "%PYTHON_EXE%" set PYTHON_EXE=python
"%PYTHON_EXE%" --version >nul 2>&1
if errorlevel 1 set PYTHON_EXE=python

echo.
echo === AgentsStore Development Servers ===
echo.
echo Using Python: %PYTHON_EXE%

REM Kill existing Python processes
echo Stopping any existing Python processes...
taskkill /F /IM python.exe >nul 2>&1
timeout /t 1 /nobreak >nul

REM Start Backend (FastAPI on port 8001)
echo.
echo Starting Backend (FastAPI on port 8001)...
start "AgentsStore Backend" cmd /c "cd c:\Projects\AgentsStore && %PYTHON_EXE% -m uvicorn backend.src.main:app --host 0.0.0.0 --port 8001 --log-level warning"
timeout /t 2 /nobreak >nul

REM Start Frontend (HTTP Server on port 3000)
echo Starting Frontend (HTTP Server on port 3000)...
start "AgentsStore Frontend" cmd /c "cd c:\Projects\AgentsStore\frontend && %PYTHON_EXE% serve.py 3000"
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
