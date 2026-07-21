@echo off
REM ============================================================================
REM AgentsStore Development Server Startup Script (Batch)
REM Starts both Backend (FastAPI) and Frontend (HTTP) servers
REM ============================================================================

setlocal enabledelayedexpansion
set "BASE_DIR=%~dp0"
if "%BASE_DIR:~-1%"=="\" set "BASE_DIR=%BASE_DIR:~0,-1%"

echo.
echo === AgentsStore Development Servers ===
echo.

echo Updating AgentsStore repository (git pull)...
pushd "!BASE_DIR!"
git pull
if errorlevel 1 (
	echo WARNING: git pull failed. Continuing with existing code.
)
popd
echo.

set "PYTHON_CMD=%BASE_DIR%\.venv\Scripts\python.exe"

if exist "!PYTHON_CMD!" (
	"!PYTHON_CMD!" --version >nul 2>&1
	if errorlevel 1 set "PYTHON_CMD="
) else (
	set "PYTHON_CMD="
)

if "!PYTHON_CMD!"=="" (
	set "PYTHON_CMD=python"
	!PYTHON_CMD! --version >nul 2>&1
	if errorlevel 1 set "PYTHON_CMD="
)

if "!PYTHON_CMD!"=="" (
	set "PYTHON_CMD=py -3"
	!PYTHON_CMD! --version >nul 2>&1
	if errorlevel 1 (
		echo ERROR: No working Python interpreter found.
		exit /b 1
	)
)

echo Using Python: !PYTHON_CMD!

REM Kill existing Python processes
echo Stopping any existing Python processes...
taskkill /F /IM python.exe >nul 2>&1
timeout /t 1 /nobreak >nul

REM Start Backend (FastAPI on port 8001)
echo.
echo Starting Backend (FastAPI on port 8001)...
start "AgentsStore Backend" cmd /c "cd /d ""!BASE_DIR!"" && if not defined OPENAI_API_KEY set OPENAI_API_KEY=local-dev-key && !PYTHON_CMD! -m uvicorn backend.src.main:app --host 0.0.0.0 --port 8001"
timeout /t 2 /nobreak >nul

REM Start Frontend (HTTP Server on port 3000)
echo Starting Frontend (HTTP Server on port 3000)...
start "AgentsStore Frontend" cmd /c "cd /d ""!BASE_DIR!\frontend"" && !PYTHON_CMD! serve.py 3000"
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
