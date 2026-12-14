@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\activate.bat (
  py -3 -m venv .venv
  if errorlevel 1 goto error
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
if exist vasl-lib\pyproject.toml (
  pip install -e "vasl-lib[realtime]"
) else if exist vasl-lib-main\pyproject.toml (
  pip install -e "vasl-lib-main[realtime]"
) else (
  echo [!] Warning: vasl-lib folder not found. Clone https://github.com/TahaPsycho/vasl-lib into vasl-lib and re-run setup.bat
)
if not exist .env copy .env.example .env
echo.
echo Setup complete! Edit .env with icleft token/credentials and your LOG_CHANNEL link, then run start.bat
pause
exit /b 0
:error
echo Python 3 could not be found. Install Python 3.10+ and enable "Add Python to PATH".
pause
exit /b 1
