@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0"
rem Downloads the portable Python, Node.js, FFmpeg and packages. No system Python is used.

for /f "usebackq eol=# tokens=1,* delims==" %%A in ("versions.env") do set "%%A=%%B"
set "TRIPLE=x86_64-pc-windows-msvc"
set "ARCHIVE=%TEMP%\ytd_python_%RANDOM%.tar.gz"

rem Skip the download if the right Python version is already present.
set "HAVE="
if exist "python\python.exe" for /f "delims=" %%V in ('python\python.exe -I -c "import platform;print(platform.python_version())"') do set "HAVE=%%V"
if "%HAVE%"=="%PYTHON_VERSION%" goto :Tools

rem Download, verify the SHA-256 checksum and unpack.
echo [ACTION] Downloading Python %PYTHON_VERSION%...
"%SystemRoot%\System32\curl.exe" -fL --retry 3 -o "%ARCHIVE%" "https://github.com/astral-sh/python-build-standalone/releases/download/%PBS_TAG%/cpython-%PYTHON_VERSION%+%PBS_TAG%-%TRIPLE%-install_only_stripped.tar.gz"
if errorlevel 1 goto :Failed
"%SystemRoot%\System32\certutil.exe" -hashfile "%ARCHIVE%" SHA256 | "%SystemRoot%\System32\findstr.exe" /i /x "%SHA_windows_x64%" >nul
if errorlevel 1 (
    echo [ERROR] Checksum mismatch for Python.
    goto :Failed
)
if exist "python" rmdir /s /q "python"
"%SystemRoot%\System32\tar.exe" -xzf "%ARCHIVE%"
if errorlevel 1 goto :Failed
del /q "%ARCHIVE%" >nul 2>&1

:Tools
echo [OK] Portable Python ready
rem Second stage: packages, FFmpeg, Node.js.
python\python.exe -I -B scripts\setup_tools.py
if errorlevel 1 goto :Failed
if not defined CI pause
exit /b 0

:Failed
echo [ERROR] Setup failed.
del /q "%ARCHIVE%" >nul 2>&1
if not defined CI pause
exit /b 1
