@echo off
title Sterling server - keep this window open
cd /d "%~dp0"
set PY=
py --version >nul 2>nul && set PY=py
if not defined PY python --version >nul 2>nul && set PY=python
if not defined PY (
  echo.
  echo Python is not installed, or "Add python.exe to PATH" was not ticked.
  echo Install it from https://www.python.org/downloads/ and run this file again.
  echo.
  pause
  exit /b 1
)
echo Starting Sterling... your browser will open in a few seconds.
echo.
start "" /min cmd /c "ping -n 4 127.0.0.1 >nul & start http://127.0.0.1:8000/"
%PY% backend_server.py
pause
