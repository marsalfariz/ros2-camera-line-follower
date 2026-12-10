@echo off
setlocal
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\Start-Windows.ps1" %*
set "STATUS=%ERRORLEVEL%"
echo.
pause
exit /b %STATUS%
