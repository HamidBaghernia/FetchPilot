@echo off
setlocal
cd /d "%~dp0"
if not exist "dist\FetchPilot\FetchPilot.exe" (
  echo Run build_windows.bat first.
  pause
  exit /b 1
)
start "" "dist\FetchPilot\FetchPilot.exe"
