@echo off
setlocal EnableExtensions DisableDelayedExpansion

echo.
echo ========================================
echo    yt-dlp Package Manager - Update ^& Check
echo ========================================
echo.
echo [INFO] Checking Python environment...
echo.

python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python is not on PATH or not installed!
    echo Please install Python from https://www.python.org/ and select "Add Python to PATH".
    pause
    exit /b 1
)
for /f "delims=" %%V in ('python --version 2^>^&1') do set "PYTHON_VER=%%V"
echo [OK] %PYTHON_VER% found
echo.

python -m pip --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] pip is not available. Try: python -m ensurepip --upgrade
    pause
    exit /b 1
)
echo [OK] pip is available
echo.

set "TO_INSTALL="
echo [INFO] Checking installed packages...
echo.
call :CheckInstalled "yt-dlp[default]" "yt-dlp" YTDLP
call :CheckInstalled "static-ffmpeg" "static-ffmpeg" FFMPEG
call :CheckInstalled "mutagen" "mutagen" MUTAGEN
echo.

echo [INFO] Checking for available updates...
echo.
set "OUTDATED_FILE=%TEMP%\ytdlp_outdated_%RANDOM%_%RANDOM%.txt"
python -m pip list --outdated --format=columns > "%OUTDATED_FILE%" 2>&1
if errorlevel 1 (
    echo [ERROR] The update check failed:
    type "%OUTDATED_FILE%"
    del /q "%OUTDATED_FILE%" >nul 2>&1
    pause
    exit /b 1
)

if defined FOUND_YTDLP call :CheckUpdate "yt-dlp[default]" "yt-dlp"
if defined FOUND_FFMPEG call :CheckUpdate "static-ffmpeg" "static-ffmpeg"
if defined FOUND_MUTAGEN call :CheckUpdate "mutagen" "mutagen"
del /q "%OUTDATED_FILE%" >nul 2>&1
echo.

if defined TO_INSTALL (
    echo [ACTION] Installing missing packages and available updates...
    echo.
    python -m pip install --upgrade %TO_INSTALL%
    if errorlevel 1 goto :InstallFailed
    echo [SUCCESS] Package installation completed.
) else (
    echo [OK] All packages are present and up to date!
)
echo.

echo ========================================
echo   Current installation:
echo ========================================
echo.
python -c "import importlib.metadata as m; print('yt-dlp: version ' + m.version('yt-dlp'))" 2>nul
if errorlevel 1 echo yt-dlp: not available
python -c "import importlib.metadata as m; print('static-ffmpeg: version ' + m.version('static-ffmpeg'))" 2>nul
if errorlevel 1 echo static-ffmpeg: not available
python -c "import importlib.metadata as m; print('mutagen: version ' + m.version('mutagen'))" 2>nul
if errorlevel 1 echo mutagen: not available
echo.
echo [DONE] All checks completed!
echo.
pause
exit /b 0

:CheckInstalled
set "PACKAGE=%~1"
set "BASE=%~2"
set "VERSION="
for /f "delims=" %%V in ('python -c "import importlib.metadata as m; print(m.version('%BASE%'))" 2^>nul') do set "VERSION=%%V"
if defined VERSION (
    echo [FOUND] %PACKAGE% ^(version: %VERSION%^)
    set "FOUND_%~3=1"
) else (
    echo [MISSING] %PACKAGE%
    set "TO_INSTALL=%TO_INSTALL% %PACKAGE%"
)
exit /b 0

:CheckUpdate
set "PACKAGE=%~1"
set "BASE=%~2"
findstr /b /i /c:"%BASE% " "%OUTDATED_FILE%" >nul 2>&1
if errorlevel 1 (
    echo [CURRENT] %PACKAGE% is up to date
) else (
    echo [UPDATE] Update available for %PACKAGE%
    set "TO_INSTALL=%TO_INSTALL% %PACKAGE%"
)
exit /b 0

:InstallFailed
echo [ERROR] Installation or update failed!
pause
exit /b 1
