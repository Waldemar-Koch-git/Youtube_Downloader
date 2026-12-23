@echo off
setlocal EnableExtensions DisableDelayedExpansion
rem Updates the Python packages (command line version of the update button).
cd /d "%~dp0"
echo.
echo ========================================
echo    yt-dlp Package Manager - Update ^& Check
echo ========================================
echo.
if not exist "python\python.exe" (
    echo [ERROR] Bundled Python missing. Run setup.bat first.
    pause
    exit /b 1
)
python\python.exe -I -B scripts\update.py
set "RESULT=%ERRORLEVEL%"
echo.
pause
exit /b %RESULT%
