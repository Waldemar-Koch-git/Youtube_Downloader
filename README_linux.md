# Linux

User manual: [English](https://waldemar-koch-git.github.io/Youtube_Downloader/docs/Manual_en.html) · [Deutsch](https://waldemar-koch-git.github.io/Youtube_Downloader/docs/Handbuch_de.html) · [فارسی](https://waldemar-koch-git.github.io/Youtube_Downloader/docs/Rahnama_fa.html) · [中文](https://waldemar-koch-git.github.io/Youtube_Downloader/docs/Shouce_zh.html) · [Русский](https://waldemar-koch-git.github.io/Youtube_Downloader/docs/Rukovodstvo_ru.html)

Offline: the folder `docs/` of the `.tar.gz` package.

## Requirements
- x86_64, glibc 2.35 or newer (e.g. Ubuntu 22.04+, Debian 12+, Fedora 36+)
- Portable folder: WebKitGTK 4.1 (`sudo apt install libwebkit2gtk-4.1-0`,
  Fedora: `webkit2gtk4.1`, Arch: `webkit2gtk-4.1`)
- AppImage: includes WebKitGTK, needs FUSE 2 (`libfuse2`) or start with `--appimage-extract-and-run`
- To open folders: `xdg-utils`

## Use
    tar -xzf YTDownloader-6.2.5-linux-x64.tar.gz
    ./YTDownloader-6.2.5-linux-x64/yt-downloader
The folder build stores data in `data/` and `Downloads/` next to the app. The AppImage uses
`~/.local/share/yt-downloader` and `~/Downloads/YTDownloader`.

## Build
    sudo apt install build-essential curl file patchelf pkg-config libwebkit2gtk-4.1-dev \
        libssl-dev librsvg2-dev libgtk-3-dev desktop-file-utils \
        nasm cmake zlib1g-dev     # for FFmpeg
    # install Rust via rustup.rs
    ./setup.sh     # compiles the minimal FFmpeg once (several minutes)
    ./build.sh
    # optional AppImage, needs appimagetool and the Tauri CLI:
    cargo install tauri-cli --version "^2" --locked
    APPIMAGETOOL=/path/appimagetool-x86_64.AppImage ./build.sh appimage

The build machine’s glibc is the minimum version of the result, so the workflow builds on Ubuntu 22.04.
