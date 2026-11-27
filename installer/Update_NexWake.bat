@echo off
setlocal
cd /d "%~dp0.."

echo ======================================================================
echo  NexWake: Update Display Helper ^& Background Agent
echo ======================================================================
echo.

if exist .venv\Scripts\python.exe (
    .\.venv\Scripts\python.exe installer\setup_pc.py --repair %*
) else (
    python installer\setup_pc.py --repair %*
)

echo.
pause
