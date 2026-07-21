@echo off
REM ============================================================================
REM Stops the AgentsStore background dev servers started via
REM start-servers-hidden.vbs / start-servers.bat.
REM ============================================================================
echo Stopping AgentsStore servers...

REM Stop backend/frontend Python processes
taskkill /F /IM python.exe >nul 2>&1

REM Stop the hidden auto-refresh loop (the cmd.exe running start-servers.bat)
wmic process where "CommandLine like '%%start-servers.bat%%'" call terminate >nul 2>&1

echo Done.
