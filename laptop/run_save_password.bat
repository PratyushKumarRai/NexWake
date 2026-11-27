@echo off
title Remote PC: Store RustDesk Password
cd /d "%~dp0"
python save_password.py
if %ERRORLEVEL% neq 0 (
    echo.
    echo If Python or keyring is missing, run:
    echo   pip install keyring
    echo.
)
pause
