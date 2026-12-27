# macOS

User manual: [English](https://waldemar-koch-git.github.io/Youtube_Downloader/docs/Manual_en.html) · [Deutsch](https://waldemar-koch-git.github.io/Youtube_Downloader/docs/Handbuch_de.html) · [فارسی](https://waldemar-koch-git.github.io/Youtube_Downloader/docs/Rahnama_fa.html) · [中文](https://waldemar-koch-git.github.io/Youtube_Downloader/docs/Shouce_zh.html) · [Русский](https://waldemar-koch-git.github.io/Youtube_Downloader/docs/Rukovodstvo_ru.html)

Offline: the folder `docs/` next to the app in the ZIP.

## Requirements
- macOS 13.5 or newer
- Apple Silicon: `arm64` package; Intel: `x64` package
- To build: Xcode Command Line Tools (`xcode-select --install`), Rust (rustup.rs), internet.
- For FFmpeg: `brew install nasm cmake pkg-config` (`setup.sh` compiles it once, several minutes).
  The build always targets the Mac’s own architecture.

## Use
Unzip and drag “YT Downloader” to Applications. The app is only ad-hoc signed and not notarized.
macOS blocks the first start: then choose “Open Anyway” under System Settings → Privacy & Security,
or run in Terminal:

    xattr -dr com.apple.quarantine "/Applications/YT Downloader.app"

Settings and updates: `~/Library/Application Support/YTDownloader`.
Downloads: `~/Downloads/YTDownloader`. The app never writes into its own bundle.

## Build
    ./setup.sh
    ./build.sh
Result: `dist/YT Downloader.app` and `dist/YTDownloader-6.2.5-macos-<arch>.zip`

## Notes
- Safari cookies need “Full Disk Access” for the app.
- Distribution without warnings would require an Apple Developer ID and notarization.
