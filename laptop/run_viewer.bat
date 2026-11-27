@echo off
title Remote PC: Status Monitor
cd /d "%~dp0"
python view_status.py
if %ERRORLEVEL% neq 0 (
    echo.
    echo If Python is missing or dependencies are needed, run:
    echo   pip install -r requirements.txt
    echo.
    pause
)
