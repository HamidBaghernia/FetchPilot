@echo off
setlocal
cd /d "%~dp0"
title FetchPilot - Update media downloaders
echo Close FetchPilot before updating.
if not exist ".venv\Scripts\python.exe" (
  echo Python environment not found. Run setup_windows.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" update_downloader.py
set "update_result=%errorlevel%"
pause
exit /b %update_result%
