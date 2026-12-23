# Windows

User manual: [English](https://waldemar-koch-git.github.io/Youtube_Downloader/docs/Manual_en.html) · [Deutsch](https://waldemar-koch-git.github.io/Youtube_Downloader/docs/Handbuch_de.html) · [فارسی](https://waldemar-koch-git.github.io/Youtube_Downloader/docs/Rahnama_fa.html) · [中文](https://waldemar-koch-git.github.io/Youtube_Downloader/docs/Shouce_zh.html) · [Русский](https://waldemar-koch-git.github.io/Youtube_Downloader/docs/Rukovodstvo_ru.html)

## Requirements
- Windows 10 or 11, 64-bit (x64)
- Microsoft Edge WebView2 Runtime (included in Windows 11, usually in Windows 10 too;
  otherwise install from microsoft.com). The app does not start without it.
- Additionally to build: Rust (rustup, MSVC toolchain), Visual Studio “C++ Build Tools”, internet

## Use
Extract the whole ZIP into its own folder (not into `C:\Program Files`) and start
`yt-downloader.exe`. Settings and updates are in `data\`, downloads in `Downloads\`.
If the folder is read-only, `%LOCALAPPDATA%\YTDownloader` and
`%USERPROFILE%\Downloads\YTDownloader` are used.

The EXE is not signed. On the SmartScreen message: “More info”, “Run anyway”.

## Build
    setup.bat
    build.bat
Result: `dist\YTDownloader-6.0.0-windows-x64.zip`

## Notes
- Old settings: put `yt_d_config.txt` next to the EXE (before the first start) or use
  “Import old settings file” in the app.
- Cookies from Chrome or Edge often cannot be read on Windows; Firefox is usually more reliable.
