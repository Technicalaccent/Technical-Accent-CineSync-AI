@echo off
setlocal
title Technical Accent - CineSync AI v2.0
cd /d "%~dp0" || exit /b 1
set "NUMBA_CACHE_DIR=%CD%\.cache\numba"
set "PYTHONUTF8=1"
set "RUNTIME=%CD%\.venv\Scripts"
if not exist "%RUNTIME%\python.exe" if defined VIRTUAL_ENV set "RUNTIME=%VIRTUAL_ENV%\Scripts"
if not exist "%RUNTIME%\python.exe" (
    echo Run setup.bat first.
    exit /b 1
)
for %%T in (ffmpeg ffprobe) do (
    "%SystemRoot%\System32\where.exe" %%T >nul 2>&1
    if errorlevel 1 (
        echo Missing %%T on PATH.
        exit /b 1
    )
)
if /i "%~1"=="--smoke-test" (
    "%RUNTIME%\python.exe" -I "%~dp0main.py" --smoke-test
) else (
    "%RUNTIME%\python.exe" -I "%~dp0main.py"
)
exit /b %errorlevel%
