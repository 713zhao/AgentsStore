@echo off
REM ============================================================================
REM AgentsStore Development Server Startup Script (Batch)
REM Starts both Backend (FastAPI) and Frontend (HTTP) servers
REM ============================================================================

setlocal enabledelayedexpansion
set "BASE_DIR=%~dp0"
if "%BASE_DIR:~-1%"=="\" set "BASE_DIR=%BASE_DIR:~0,-1%"

REM Auto-refresh interval in seconds (10 minutes)
set "REFRESH_SECONDS=600"

echo.
echo === AgentsStore Development Servers ===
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

:refresh_loop

REM Update AgentsStore repository
echo.
echo Updating AgentsStore repository (git pull)...
pushd "!BASE_DIR!"
git pull
if errorlevel 1 (
	echo WARNING: git pull failed. Continuing with existing code.
)
popd

REM Kill existing Python processes (previous iteration's servers, if any)
echo Stopping any existing Python processes...
taskkill /F /IM python.exe >nul 2>&1
timeout /t 1 /nobreak >nul

REM Backend and frontend are launched hidden (no console window, no taskbar
REM icon) via a throwaway VBScript, so nothing appears on the desktop.
REM Both processes inherit BASE_DIR and PYTHON_CMD from this script's environment.

REM Start Backend (FastAPI on port 8001)
echo.
echo Starting Backend (FastAPI on port 8001) hidden in the background...
set "VBS_TMP=%TEMP%\agentsstore_launch_%RANDOM%.vbs"
> "!VBS_TMP!" echo Set objShell = CreateObject("WScript.Shell")
>> "!VBS_TMP!" echo objShell.Run """!BASE_DIR!\tools\run-backend.bat""", 0, False
cscript //nologo "!VBS_TMP!"
del "!VBS_TMP!" >nul 2>&1
timeout /t 2 /nobreak >nul

REM Start Frontend (HTTP Server on port 3000)
echo Starting Frontend (HTTP Server on port 3000) hidden in the background...
set "VBS_TMP=%TEMP%\agentsstore_launch_%RANDOM%.vbs"
> "!VBS_TMP!" echo Set objShell = CreateObject("WScript.Shell")
>> "!VBS_TMP!" echo objShell.Run """!BASE_DIR!\tools\run-frontend.bat""", 0, False
cscript //nologo "!VBS_TMP!"
del "!VBS_TMP!" >nul 2>&1
timeout /t 2 /nobreak >nul

echo.
echo ========================================
echo Servers Started ^(hidden, no visible windows^)!
echo.
echo Frontend:  http://localhost:3000
echo Backend:   http://localhost:8001
echo API Docs:  http://localhost:8001/docs
echo.
echo Auto-refresh enabled: servers will pull latest code and restart every 10 minutes.
echo Run stop-servers.bat to stop everything.
echo ========================================
echo.

echo Next refresh in !REFRESH_SECONDS! seconds ^(press Ctrl+C to stop^)...
timeout /t !REFRESH_SECONDS! /nobreak
goto refresh_loop

