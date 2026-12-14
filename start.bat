@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto novenv
".venv\Scripts\python.exe" bot_main.py
echo.
echo Bot stopped.
pause
exit /b 0

:novenv
echo .venv not found! Put start.bat next to .venv and bot_main.py, or run setup.bat first.
pause
exit /b 1
