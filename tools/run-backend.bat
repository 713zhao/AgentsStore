@echo off
REM ============================================================================
REM Helper script launched hidden (via VBScript) by start-servers.bat.
REM Expects BASE_DIR and PYTHON_CMD environment variables to be set by the
REM caller before this script is invoked.
REM ============================================================================
cd /d "%BASE_DIR%"
if not defined OPENAI_API_KEY set OPENAI_API_KEY=local-dev-key
%PYTHON_CMD% -m uvicorn backend.src.main:app --host 0.0.0.0 --port 8001
