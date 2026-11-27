@echo off
setlocal
cd /d "%~dp0.."
title NexWake: Restore Native Display Mode

echo =====================================================================
echo  NexWake: Restore Native Display Mode
echo =====================================================================
echo.

set "PY_EXE="
if exist "%~dp0..\.venv\Scripts\python.exe" set "PY_EXE=%~dp0..\.venv\Scripts\python.exe"
if exist "C:\ProgramData\NexWake\runtime\python.exe" set "PY_EXE=C:\ProgramData\NexWake\runtime\python.exe"
if exist "C:\ProgramData\RemotePC\runtime\python.exe" set "PY_EXE=C:\ProgramData\RemotePC\runtime\python.exe"
if not defined PY_EXE set "PY_EXE=python"

"%PY_EXE%" -c "from remotepc.core.display_manager import restore_native_display, query_active_display_mode; ok, msg, m = restore_native_display(persistent=False); cur = query_active_display_mode(); print('Status: ' + msg); print('Current: ' + str(cur.get('width')) + 'x' + str(cur.get('height')) + ' @ ' + str(cur.get('refresh_rate_hz')) + 'Hz')"

echo.
pause
