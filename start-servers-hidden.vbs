' ============================================================================
' Launches start-servers.bat completely hidden: no console window, no taskbar
' icon. Double-click this file to start (and keep auto-refreshing) the
' AgentsStore dev servers silently in the background.
' To stop everything, run stop-servers.bat.
' ============================================================================
Set objShell = CreateObject("WScript.Shell")
strPath = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
objShell.Run """" & strPath & "\start-servers.bat""", 0, False
