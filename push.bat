@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

set /p MSG="Commit message (Enter for default): "
if "%MSG%"=="" set "MSG=Update IcyBot v4.1: Smart AI, Factual Oracle Guard, Remove SFX"

git status
git add .
git commit -m "%MSG%"
git push -u origin main

echo.
echo Done! Railway will auto-deploy in ~30 seconds.
pause
