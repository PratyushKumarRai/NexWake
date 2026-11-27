@echo off
setlocal
cd /d "%~dp0.."

echo ======================================================================
echo  NexWake: One-Click System Service ^& Hardware Setup
echo ======================================================================
echo.

if exist .venv\Scripts\python.exe (
    .\.venv\Scripts\python.exe installer\setup_pc.py --install %*
) else (
    python installer\setup_pc.py --install %*
)

echo.
pause
