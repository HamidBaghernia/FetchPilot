@echo off
title FetchPilot
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Existing virtual environment not found. Run setup_windows.bat instead.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install "requests[socks]>=2.32.5,<3"
if errorlevel 1 (
  echo Installation failed. Check your network or pip proxy settings.
  pause
  exit /b 1
)
echo File download support installed. Run start_windows.bat.
pause
