@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\activate.bat (
  echo Run setup.bat first.
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
set /p GAME_ID=Enter the chess invite message ID: 
python inspect_game.py "%GAME_ID%"
pause
