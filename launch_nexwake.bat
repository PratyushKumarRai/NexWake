@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"
title NexWake - Laptop Client

set "PYTHONPATH=%~dp0;%~dp0laptop;%PYTHONPATH%"

:: Detect Python interpreter
set "PY_CMD="
if exist "%~dp0.venv\Scripts\python.exe" set "PY_CMD=%~dp0.venv\Scripts\python.exe"
if not defined PY_CMD set "PY_CMD=python"

:: Dependency check with SHA-256 marker file caching
set "REQ_FILE="
if exist "%~dp0laptop\requirements.txt" set "REQ_FILE=%~dp0laptop\requirements.txt"
if not defined REQ_FILE if exist "%~dp0requirements.txt" set "REQ_FILE=%~dp0requirements.txt"

set "MARKER_DIR=%LOCALAPPDATA%\NexWake"
if not exist "%MARKER_DIR%" mkdir "%MARKER_DIR%" >nul 2>nul
set "MARKER_FILE=%MARKER_DIR%\deps_installed.txt"

set "NEED_INSTALL=1"
if defined REQ_FILE if exist "%MARKER_FILE%" (
    for /f "usebackq delims=" %%H in (`powershell -NoProfile -Command "(Get-FileHash -Algorithm SHA256 '%REQ_FILE%').Hash" 2^>nul`) do (
        set "CURR_HASH=%%H"
    )
    if defined CURR_HASH (
        set /p SAVED_HASH=<"%MARKER_FILE%"
        if "!CURR_HASH!"=="!SAVED_HASH!" (
            set "NEED_INSTALL=0"
        )
    )
)

if "!NEED_INSTALL!"=="1" (
    if defined REQ_FILE (
        "%PY_CMD%" -m pip install -r "%REQ_FILE%" --quiet --no-warn-script-location >nul 2>nul
        if !ERRORLEVEL! equ 0 (
            for /f "usebackq delims=" %%H in (`powershell -NoProfile -Command "(Get-FileHash -Algorithm SHA256 '%REQ_FILE%').Hash" 2^>nul`) do (
                echo %%H>"%MARKER_FILE%"
            )
        ) else (
            set "DEP_INSTALL_FAILED=1"
        )
    )
)

"%PY_CMD%" laptop\app.py %*

if %ERRORLEVEL% neq 0 (
    echo.
    echo NexWake failed to start (exit code %ERRORLEVEL%).
    pause
)
