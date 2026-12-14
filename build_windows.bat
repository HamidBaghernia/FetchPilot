@echo off
setlocal
cd /d "%~dp0"
title FetchPilot - Build Windows executable
if not exist ".venv\Scripts\python.exe" (
  echo Run setup_windows.bat first.
  pause
  exit /b 1
)
echo Close all running FetchPilot instances before rebuilding.
".venv\Scripts\python.exe" -m pip install -r requirements-build.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" build_windows.py %*
if errorlevel 1 goto failed
echo Build finished. Run run_compiled.bat to launch it.
pause
exit /b 0
:failed
echo Build failed. See docs\BUILD_WINDOWS.md for help.
pause
exit /b 1
