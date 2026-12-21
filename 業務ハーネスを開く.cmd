@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m desk %*
) else (
    where py.exe >nul 2>&1
    if errorlevel 1 (python -m desk %*) else (py -3 -m desk %*)
)
if errorlevel 1 (
    echo 起動できませんでした。上のエラーと、Python 3.10 以降が使えるかを確認してください。
    pause
    popd
    exit /b 1
)
popd
endlocal
