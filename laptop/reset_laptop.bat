@echo off
title Remote PC - Reset Laptop Configuration
cd /d "%~dp0"

echo =================================================================
echo  Remote PC: Reset Laptop State
echo =================================================================
echo  This will remove all stored credentials and pairing keys from
echo  this laptop so you can pair it freshly from scratch.
echo =================================================================
echo.
set /p CONFIRM="Are you sure you want to reset this laptop? (y/N): "
if /i not "%CONFIRM%"=="y" (
    echo Reset cancelled.
    pause
    exit /b 0
)

REM Detect Python
set "PY_CMD=python"
if exist "%~dp0.venv\Scripts\python.exe" (
    set "PY_CMD=%~dp0.venv\Scripts\python.exe"
) else if exist "%~dp0..\.venv\Scripts\python.exe" (
    set "PY_CMD=%~dp0..\.venv\Scripts\python.exe"
)

"%PY_CMD%" reset_laptop.py 2>nul || "%PY_CMD%" -c "import os, shutil, keyring; from pathlib import Path; [keyring.delete_password(s, u) for s, u in [('NexWake_Broker', 'laptop'), ('NexWake_Pairing', 'pairing_key'), ('RemotePC_Broker', 'laptop'), ('RemotePC_Pairing', 'pairing_key')]]; shutil.rmtree(Path(os.environ.get('LOCALAPPDATA', '')) / 'NexWake', ignore_errors=True); shutil.rmtree(Path(os.environ.get('LOCALAPPDATA', '')) / 'RemotePC', ignore_errors=True)" 2>nul
echo.
echo Laptop state reset! You can now run launch_nexwake.bat to pair from scratch.
echo.
pause
