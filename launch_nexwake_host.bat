@echo off
setlocal
cd /d "%~dp0"
title NexWake Host - PC Setup and Management

set "PYTHONPATH=%~dp0;%PYTHONPATH%"

:: Ensure user has direct access to live ProgramData secrets directory if present
if exist "C:\ProgramData\NexWake\secrets" (
    icacls "C:\ProgramData\NexWake\secrets" /grant "%USERNAME%:(OI)(CI)(F)" >nul 2>&1
) else if exist "C:\ProgramData\RemotePC\secrets" (
    icacls "C:\ProgramData\RemotePC\secrets" /grant "%USERNAME%:(OI)(CI)(F)" >nul 2>&1
)

:: Terminate any stale instances running from the system tray so the latest UI build loads fresh
powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -Command "Get-CimInstance Win32_Process -Filter \"Name LIKE 'python%'\" | Where-Object { $_.CommandLine -like '*pc_app*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1

:: Debug mode (attached terminal)
if "%1"=="--debug" (
    if exist ".venv\Scripts\python.exe" (
        ".venv\Scripts\python.exe" pc_app\main.py %*
    ) else (
        python pc_app\main.py %*
    )
    if %errorlevel% neq 0 pause
    exit /b %errorlevel%
)

:: Launch detached without holding a terminal console window open.
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" pc_app\main.py %*
    exit /b 0
) else if exist ".venv\Scripts\python.exe" (
    start "" ".venv\Scripts\python.exe" pc_app\main.py %*
    exit /b 0
) else (
    start "" pythonw pc_app\main.py %*
    exit /b 0
)
