@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
if exist "local-2" (echo Existing dependencies found. See INSTALLATION_GUIDE.md.& exit /b 1)
set "src="
if /i "%~1"=="--offline" set "src=%~f2"
echo Technical Accent - CineSync AI v2.0
echo This installs Python, FFmpeg and 35 Python packages locally.
echo See THIRD_PARTY_NOTICES.md and downloads.json for licenses and origins.
if not defined src (
 echo Downloads from GitHub, files.pythonhosted.org and gyan.dev require Internet.
 choice /M "Download and install dependencies now"
 if errorlevel 2 exit /b 1
)
set "work=install-%RANDOM%-%RANDOM%"
mkdir "%work%" || goto error
if defined src (
 copy /b "%src%\python.tar.gz" "%work%\python.tar.gz" >nul || goto error
) else (
 "%SystemRoot%\System32\curl.exe" -q --proto "=https" --proto-redir "=https" -fL "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.11.18%%2B20261215-x86_64-pc-windows-msvc-install_only.tar.gz" -o "%work%\python.tar.gz" || goto error
)
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -Command "if ([BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([IO.File]::ReadAllBytes('%work%\python.tar.gz'))).Replace('-','') -ne '5a58e2f6b1dae96d8c6494b9d6452ef428498a6513a6097a157a6569f7aeb489'){exit 1}" || goto error
"%SystemRoot%\System32\tar.exe" -xf "%work%\python.tar.gz" -C "%work%" || goto error
del "%work%\python.tar.gz"
if defined src (
 "%work%\python\python.exe" -I -B -S dependencies.py "%src%" || goto error
) else (
 "%work%\python\python.exe" -I -B -S dependencies.py || goto error
)
"%work%\python\python.exe" -I -B -c "import desktop,main,soundfile,librosa,numba;assert 'OGG' not in soundfile.available_formats()" || goto error
ren "%work%" local-2 || goto error
echo Core dependencies installed. Start Technical Accent - CineSync AI.exe.
exit /b 0
:error
echo Installation failed. Check connectivity, hashes, free space and the installation guide.
pause
exit /b 1
