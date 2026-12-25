# YouTube Downloader 6.2.0

A desktop app for downloading audio and video from YouTube, with playlist and channel support,
cover-art embedding and free stream selection. Rust/Tauri user interface, Python download logic
([yt-dlp](https://github.com/yt-dlp/yt-dlp)).

Python, QuickJS and FFmpeg are bundled with the built app. Nothing has to be installed separately
to use it (except the system components listed under [Requirements](#requirements)).

> Only download content you are allowed to download. Respect copyright and YouTube's Terms of Service.

<p align="center">
  <img src="docs/images/en/01_main.png" alt="Main window" width="60%">
</p>

<p align="center">
  <img src="docs/images/en/02_advanced.png" alt="Advanced options" width="45%">
  <img src="docs/images/en/03_playlist.png" alt="Playlist editor" width="45%">
</p>

## Features

- **Quick download** – MP3, Opus, MP4+M4A, MP4 or best quality (MKV), without analysing first
- **Multiple links** – one per line, with a selection dialog
- **Playlists and channels** – search and select entries; already downloaded ones are marked
- **Stream analysis** – freely combine any video and audio stream
- **Metadata and thumbnails** – written and embedded on request
- **Browser cookies** – use your YouTube login (helps with error 429 and age restrictions)
- **Pause and cancel** for running downloads
- **Package update inside the app**, with reset to the shipped versions
- **Five languages** – English, German, Farsi/Persian, Chinese, Russian
- **Light, dark or automatic theme**

## Requirements

| System | Requirements |
|---|---|
| Windows 10/11, 64-bit | Microsoft Edge WebView2 Runtime (usually already installed) |
| Linux x86_64 | glibc 2.35+; portable folder needs WebKitGTK 4.1, AppImage needs FUSE 2 |
| macOS 13.5+ | Apple Silicon or Intel |

Details: [Windows](README_windows.md) · [Linux](README_linux.md) · [macOS](README_macos.md)

## Build from source

Building requires [Rust](https://rustup.rs) and an internet connection, plus platform build tools
(see the platform notes above).

**Windows**

    setup.bat
    build.bat

**Linux / macOS**

    ./setup.sh
    ./build.sh

`setup` downloads the portable Python and Python packages. FFmpeg (own minimal build,
`scripts/build_ffmpeg.sh`) and QuickJS (`scripts/build_quickjs.sh`) are compiled during setup on
Linux and macOS. Windows takes them from `vendor/ffmpeg/windows-x64/` and `vendor/quickjs/windows-x64/`
(CI artifacts `ffmpeg-windows-x64` and `quickjs-windows-x64`, or cross-compiled on Linux/WSL).
The finished package is written to `dist/`.

If the scripts are not executable on Linux/macOS: `chmod +x setup.sh build.sh update.sh`

## Start

| System | Start |
|---|---|
| Windows | extract the ZIP into its own folder and run `yt-downloader.exe` |
| Linux | extract the `.tar.gz` and run `yt-downloader` |
| macOS | drag “YT Downloader” to Applications |

The builds are not signed with a publisher certificate. On first start:

- **Windows** (SmartScreen): “More info” → “Run anyway”
- **macOS**: System Settings → Privacy & Security → “Open Anyway”

## User manuals

| Language | Manual |
|---|---|
| English | [Manual_en.html](https://waldemar-koch-git.github.io/Youtube_Downloader/docs/Manual_en.html) |
| Deutsch | [Handbuch_de.html](https://waldemar-koch-git.github.io/Youtube_Downloader/docs/Handbuch_de.html) |
| فارسی | [Rahnama_fa.html](https://waldemar-koch-git.github.io/Youtube_Downloader/docs/Rahnama_fa.html) |
| 中文 | [Shouce_zh.html](https://waldemar-koch-git.github.io/Youtube_Downloader/docs/Shouce_zh.html) |
| Русский | [Rukovodstvo_ru.html](https://waldemar-koch-git.github.io/Youtube_Downloader/docs/Rukovodstvo_ru.html) |

## Troubleshooting

| Problem | Solution |
|---|---|
| Downloads fail or formats are missing | Use “Update packages” in the app and try again |
| Error 429 or sign-in required | Select a cookies browser (on Windows, Firefox is usually the most reliable) |
| The app does not start on Windows | Install the Microsoft Edge WebView2 Runtime |
| Folders do not open on Linux | `sudo apt install xdg-utils` |

## Development

    backend/worker.py   backend entry point
    backend/ytd/        download logic (see below), updater, configuration
    ui/                 HTML/CSS/JavaScript: main.js, dialogs.js, texts in i18n.js
    src-tauri/          Rust shell
    scripts/, tests/    helper scripts and backend tests
    docs/images/        screenshots, one folder per language

### Backend structure

| Module | Base class → specialisations | Purpose |
|---|---|---|
| `jobs.py`, `info_jobs.py`, `download_jobs.py` | `Job` → `UrlJob` → `AnalyzeJob`, `PlaylistEditJob`, `DownloadJob` → `QuickJob`, `CustomJob`, `PlaylistDownloadJob`; `UpdateJob` | one class per GUI command |
| `profiles.py` | `Profile` → `AudioProfile`, `VideoProfile` → one class per download kind | format, folder, conversion, container |
| `covers.py` | `CoverWriter` → `Mp3Cover`, `OpusCover`, `Mp4Cover`, `MkvCover` | cover art per file type |
| `engine.py` | `Batch` | downloads a list of URLs with one profile |
| `playlist.py`, `formats.py`, `urls.py`, `naming.py` | | playlist data, stream lists, URL and file name helpers |

- **New quick mode:** add a profile class to `MODES` in `profiles.py`, the key to `MODES` in
  `ui/dialogs.js`, and the texts `mode_…`, `qd_btn_…`, `qd_loading_…` in `ui/i18n.js`.
- **New cover format:** add a `CoverWriter` subclass to `WRITERS` in `covers.py`.
- **New command:** subclass `Job`, set `command` and `lane`, and add it to `JOBS` in `service.py`.

Python, QuickJS and FFmpeg versions are set in `versions.env`.

Run the tests (after `setup`):

    python\python.exe -I -B tests\test_backend.py       (Windows)
    python/bin/python3 -I -B tests/test_backend.py      (Linux/macOS)

The app and its backend exchange one JSON message per line:

- **GUI → backend** (`cmd`): `init, config, analyze, quick, custom, playlist_edit,
  playlist_download, reply, pause, resume, cancel, clear, update, reset_packages, shutdown`
- **Backend → GUI** (`event`): `ready, versions, busy, status, progress, analysis, pl_status, ask,
  dialog, log, restart_required, fatal`

## Test status (December 2026)

Backend tests and basic GUI checks were run on Linux (Ubuntu 24.04) and Windows (11). MacOS version is untested.
Feedback via [Issues](https://github.com/Waldemar-Koch-git/Youtube_Downloader/issues) is welcome.

## License

Custom non-commercial license, see [LICENSE](LICENSE). Non-commercial use, copying and
modification are permitted; commercial use requires prior written permission from the author.

The built packages contain third-party software under its own licences, see
[THIRD_PARTY.md](THIRD_PARTY.md).

**Disclaimer:** This software is provided "as is", without warranty. Use at your own risk.
