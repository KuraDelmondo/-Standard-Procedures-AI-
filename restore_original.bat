@echo off
setlocal
cd /d "%~dp0"
call "%~dp0install_zh_patch.bat" --restore %*
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
