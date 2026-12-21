@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || goto failed
set "runner=python"
where.exe py.exe >nul 2>&1 && set "runner=py -3"
if exist ".venv\Scripts\python.exe" set "runner=.venv\Scripts\python.exe"
%runner% -X utf8 -B -m desk %*
set "result=%errorlevel%"
popd
if "%result%"=="0" exit /b 0
:failed
echo Unable to start. Check the message above and install Python 3.10 or newer.
pause
exit /b 1
