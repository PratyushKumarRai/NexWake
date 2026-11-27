@echo off
setlocal
cd /d "%~dp0"

echo ======================================================================
echo  NexWake: Complete System Reset
echo ======================================================================
echo.

:: Check for Administrative privileges
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo [UAC Elevation Required] Elevating to Administrator to remove SYSTEM tasks and files...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process cmd -Verb RunAs -ArgumentList '/k cd /d \""%~dp0\"" && Reset_NexWake.bat'"
    exit /b
)

echo [1/4] Stopping background scheduled tasks and services...
schtasks /End /TN "NexWake_Agent" >nul 2>&1
schtasks /Delete /TN "NexWake_Agent" /F >nul 2>&1
schtasks /End /TN "RemotePC_Agent" >nul 2>&1
schtasks /Delete /TN "RemotePC_Agent" /F >nul 2>&1
schtasks /End /TN "NexWake_DisplayHelper" >nul 2>&1
schtasks /Delete /TN "NexWake_DisplayHelper" /F >nul 2>&1
schtasks /End /TN "RemotePC_DisplayHelper" >nul 2>&1
schtasks /Delete /TN "RemotePC_DisplayHelper" /F >nul 2>&1

echo [2/4] Terminating all background python processes...
taskkill /F /IM pythonw.exe >nul 2>&1

echo [3/4] Removing protected ProgramData directories...
if exist "C:\ProgramData\NexWake" rd /s /q "C:\ProgramData\NexWake" >nul 2>&1
if exist "C:\ProgramData\RemotePC" rd /s /q "C:\ProgramData\RemotePC" >nul 2>&1

echo [4/4] Running user data, credentials and keyring wipe...
if exist .venv\Scripts\python.exe (
    .\.venv\Scripts\python.exe tools/reset_environment.py --elevated
) else (
    python tools/reset_environment.py --elevated
)

echo.
echo ======================================================================
echo  Reset Complete! The machine is now in a brand-new, fresh state.
echo ======================================================================
echo.
pause
