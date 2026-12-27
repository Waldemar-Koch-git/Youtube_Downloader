@echo off
setlocal EnableExtensions DisableDelayedExpansion
rem Builds the portable Windows package and zips it into dist\.
cd /d "%~dp0"
for /f "usebackq eol=# tokens=1,* delims==" %%A in ("versions.env") do set "%%A=%%B"

rem Setup must have run before.
if not exist "python\python.exe" goto :NeedSetup
if not exist "tools\ffmpeg.exe" goto :NeedSetup
if not exist "tools\qjs.exe" goto :NeedSetup

rem Compile the Tauri shell.
cargo build --release --locked --manifest-path src-tauri\Cargo.toml
if errorlevel 1 goto :Failed

rem Assemble the portable folder.
set "NAME=YTDownloader-%APP_VERSION%-windows-x64"
set "OUT=dist\%NAME%"
if exist "%OUT%" rmdir /s /q "%OUT%"
mkdir "%OUT%\backend\ytd" "%OUT%\scripts"
xcopy /e /i /q /y python "%OUT%\python" >nul || goto :Failed
xcopy /e /i /q /y tools "%OUT%\tools" >nul || goto :Failed
python\python.exe -I -B scripts\slim.py "%OUT%\python" || goto :Failed
copy /y backend\worker.py "%OUT%\backend\" >nul || goto :Failed
copy /y backend\ytd\*.py "%OUT%\backend\ytd\" >nul || goto :Failed
copy /y src-tauri\target\release\yt-downloader.exe "%OUT%\" >nul || goto :Failed
copy /y update.bat "%OUT%\" >nul
copy /y scripts\update.py "%OUT%\scripts\" >nul
copy /y README_windows.md "%OUT%\" >nul
copy /y THIRD_PARTY.md "%OUT%\" >nul
xcopy /e /i /q /y docs "%OUT%\docs" >nul || goto :Failed
"%SystemRoot%\System32\tar.exe" -a -c -f "dist\%NAME%.zip" -C dist "%NAME%"
if errorlevel 1 goto :Failed
echo [DONE] dist\%NAME%.zip
if not defined CI pause
exit /b 0

:NeedSetup
echo [ERROR] Run setup.bat first.
:Failed
echo [ERROR] Build failed.
if not defined CI pause
exit /b 1
