@echo off
cd /d "%~dp0"
python -m universal_watchdog
if errorlevel 1 pause
