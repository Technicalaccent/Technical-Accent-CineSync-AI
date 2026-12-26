@echo off
setlocal
cd /d "%~dp0" || exit /b 1
title Technical Accent - CineSync AI Setup
for %%T in (ffmpeg ffprobe) do (
    "%SystemRoot%\System32\where.exe" %%T >nul 2>&1 || (
        echo Missing %%T. Install FFmpeg with FFprobe and add its bin folder to PATH.
        exit /b 1
    )
)
if not exist ".venv\Scripts\python.exe" (
    python -I -c "import sys;sys.exit(sys.version_info[:2] != (3,11))" >nul 2>&1
    if errorlevel 1 (
        py -3.11 -m venv .venv || exit /b 1
    ) else (
        python -I -m venv .venv || exit /b 1
    )
)
".venv\Scripts\python.exe" -I -c "import sys,platform;sys.exit(sys.version_info[:2] != (3,11) or sys.maxsize <= 2**32 or platform.machine().lower() not in ('amd64','x86_64'))" || (
    echo Install Python 3.11 x64 and use a fresh project folder.
    exit /b 1
)
".venv\Scripts\python.exe" -I -m pip install --disable-pip-version-check --only-binary=:all: --require-hashes -r requirements-win311.lock || exit /b 1
".venv\Scripts\python.exe" -I -m pip check || exit /b 1
echo Core setup complete. Run launch.bat.
