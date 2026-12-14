@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist stockfish mkdir stockfish
echo Downloading official Stockfish 19 for Windows x86-64...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $u='https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish-windows-x86-64-universal.zip'; $z=Join-Path $PWD 'stockfish.zip'; Invoke-WebRequest -Uri $u -OutFile $z; Expand-Archive -Path $z -DestinationPath (Join-Path $PWD 'stockfish') -Force; $e=Get-ChildItem -Path (Join-Path $PWD 'stockfish') -Filter '*.exe' -Recurse | Select-Object -First 1; if (-not $e) { throw 'No EXE found in archive' }; Copy-Item $e.FullName (Join-Path $PWD 'stockfish\stockfish.exe') -Force; Remove-Item $z"
if errorlevel 1 (
  echo Download or extraction failed. Check internet and try again.
  pause
  exit /b 1
)
echo.
echo Stockfish installed as stockfish\stockfish.exe
pause
