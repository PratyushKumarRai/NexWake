@echo off
setlocal
title Remote PC: Display Fix

echo =====================================================================
echo  Remote PC: Display Resolution and Scale Adaptation Fix
echo =====================================================================
echo.

set "PY_EXE="
if exist "%~dp0..\.venv\Scripts\python.exe" set "PY_EXE=%~dp0..\.venv\Scripts\python.exe"
if exist "%~dp0.venv\Scripts\python.exe" set "PY_EXE=%~dp0.venv\Scripts\python.exe"
if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set "PY_EXE=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not defined PY_EXE set "PY_EXE=python"

"%PY_EXE%" "%~dp0fix_display.py"
if errorlevel 1 (
    if exist "%~dp0tools\fix_display.py" (
        "%PY_EXE%" "%~dp0tools\fix_display.py"
    )
)

echo.
pause
