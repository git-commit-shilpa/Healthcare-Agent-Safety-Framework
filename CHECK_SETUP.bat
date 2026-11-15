@echo off
setlocal
title HASF - CHECK_SETUP
cd /d "%~dp0"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\check.ps1" %*
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
