# macOS

User manual: [English](Manual_en.html) · [Deutsch](Handbuch_de.html) · [فارسی](Rahnama_fa.html) · [中文](Shouce_zh.html) · [Русский](Rukovodstvo_ru.html)

## Requirements
- macOS 13.5 or newer (because of Node 24)
- Apple Silicon: `arm64` package; Intel: `x64` package
- To build: Xcode Command Line Tools (`xcode-select --install`), Rust (rustup.rs), internet.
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
Result: `dist/YT Downloader.app` and `dist/YTDownloader-6.0.0-macos-<arch>.zip`

## Notes
- Safari cookies need “Full Disk Access” for the app.
- Distribution without warnings would require an Apple Developer ID and notarization.
