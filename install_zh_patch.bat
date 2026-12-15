@echo off
setlocal
cd /d "%~dp0"
set "PY="
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  where python >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo [ERROR] Python 3 was not found.
  echo         Please install Python 3.8+ ^(https://www.python.org/downloads/^) and retry,
  echo         or run:  python install_zh_patch.py --game-dir "PATH_TO_GAME"
  if "%~1"=="" pause
  exit /b 1
)
%PY% "%~dp0install_zh_patch.py" %*
set "RC=%ERRORLEVEL%"
echo.
if "%~1"=="" pause
exit /b %RC%
