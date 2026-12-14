@echo off
title FetchPilot
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Install Python 3.11 or newer from https://www.python.org/downloads/windows/ first.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install --upgrade -r requirements.txt
if errorlevel 1 goto failed
echo.
echo Python setup complete. Install FFmpeg and Deno separately if needed.
echo See README.md for commands. Then run start_windows.bat.
pause
exit /b 0
:failed
echo Setup failed. Check the network, proxy and Python installation.
pause
exit /b 1
