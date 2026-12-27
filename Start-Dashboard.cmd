@echo off
setlocal
cd /d "%~dp0" || exit /b 1
title INDUS Facebook Dashboard
".venv\Scripts\python.exe" -X utf8 -u dashboard_local.py %*
if errorlevel 1 pause
