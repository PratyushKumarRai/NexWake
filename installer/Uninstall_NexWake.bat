@echo off
setlocal
cd /d "%~dp0.."

echo ======================================================================
echo  NexWake: Agent ^& Service Uninstaller
echo ======================================================================
echo.

if exist .venv\Scripts\python.exe (
    .\.venv\Scripts\python.exe installer\setup_pc.py --uninstall %*
) else (
    python installer\setup_pc.py --uninstall %*
)

echo.
pause
