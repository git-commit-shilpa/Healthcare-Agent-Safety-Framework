@echo off
setlocal
title HASF - UPDATE_HASF
cd /d "%~dp0"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\update.ps1" %*
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
