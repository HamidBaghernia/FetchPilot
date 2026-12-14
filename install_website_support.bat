@echo off
title FetchPilot
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run setup_windows.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install "beautifulsoup4>=4.12,<5" "tinycss2>=1.3,<2" "requests[socks]>=2.32.5,<3"
if errorlevel 1 (echo Installation failed. & pause & exit /b 1)
echo Website dependencies installed.
pause
