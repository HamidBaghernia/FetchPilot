@echo off
setlocal
cd /d "%~dp0"
title FetchPilot - Update media downloaders
echo Close FetchPilot before updating.
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -m pip install --upgrade "yt-dlp[default]" "gallery-dl>=1.32.22,<2"
  if errorlevel 1 goto failed
)
if exist "tools\yt-dlp.exe" (
  "tools\yt-dlp.exe" -U
  if errorlevel 1 goto failed
)
if exist "dist\FetchPilot\tools\yt-dlp.exe" (
  "dist\FetchPilot\tools\yt-dlp.exe" -U
  if errorlevel 1 goto failed
)
if exist "tools\gallery-dl.exe" (
  "tools\gallery-dl.exe" -U
  if errorlevel 1 goto failed
)
if exist "dist\FetchPilot\tools\gallery-dl.exe" (
  "dist\FetchPilot\tools\gallery-dl.exe" -U
  if errorlevel 1 goto failed
)
echo Update finished for any installed copies. PATH-only tools are not modified.
pause
exit /b 0
:failed
echo Update failed. See docs\BUILD_WINDOWS.md.
pause
exit /b 1
