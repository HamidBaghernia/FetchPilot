@echo off
setlocal
cd /d "%~dp0"
title FetchPilot - Desktop shortcut
if not exist ".venv\Scripts\pythonw.exe" (
  echo Run setup_windows.bat first.
  pause
  exit /b 1
)
if not exist "assets\fetchpilot.ico" (
  echo Missing assets\fetchpilot.ico. Extract the complete project.
  pause
  exit /b 1
)
set "FETCHPILOT_DIR=%CD%"
powershell.exe -NoProfile -Command "$p=$env:FETCHPILOT_DIR; $w=New-Object -ComObject WScript.Shell; $s=$w.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'FetchPilot.lnk')); $s.TargetPath=Join-Path $p '.venv\Scripts\pythonw.exe'; $s.Arguments='app.py'; $s.WorkingDirectory=$p; $s.IconLocation=(Join-Path $p 'assets\fetchpilot.ico')+',0'; $s.Description='FetchPilot - Universal Download Manager'; $s.Save()"
if errorlevel 1 (
  echo Could not create the shortcut.
  pause
  exit /b 1
)
echo FetchPilot shortcut created on your desktop.
pause
