@echo off
title Remote PC: Wake Sender
cd /d "%~dp0"
python send_wake.py --wait-for-pc
echo.
pause
