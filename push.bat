@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

set /p MSG="Commit message (Enter for default): "
if "%MSG%"=="" set "MSG=Update IcyBot v5.0: API-Only AI & Oracle, Remove LogChannel & Bug Fixes"

git status
git add -A
git commit -m "%MSG%"
git push -u origin main

echo.
echo Done! Railway will auto-deploy in ~30 seconds.
pause
