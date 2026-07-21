@echo off
REM ============================================================================
REM Helper script launched hidden (via VBScript) by start-servers.bat.
REM Expects BASE_DIR and PYTHON_CMD environment variables to be set by the
REM caller before this script is invoked.
REM ============================================================================
cd /d "%BASE_DIR%\frontend"
%PYTHON_CMD% serve.py 3000
