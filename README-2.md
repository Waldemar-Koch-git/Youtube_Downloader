# YouTube Downloader 6.0.0

Rust/Tauri user interface, Python download logic (yt-dlp). Python, Node.js and FFmpeg are bundled
with the app; an installed Python is never used.

## User manuals

| Language | Manual | Screenshots |
|---|---|---|
| English | [Manual_en.html](Manual_en.html) | [docs/images/en/](docs/images/en/) |
| Deutsch | [Handbuch_de.html](Handbuch_de.html) | [docs/images/de/](docs/images/de/) |
| فارسی | [Rahnama_fa.html](Rahnama_fa.html) | [docs/images/fa/](docs/images/fa/) |
| 中文 | [Shouce_zh.html](Shouce_zh.html) | [docs/images/zh/](docs/images/zh/) |
| Русский | [Rukovodstvo_ru.html](Rukovodstvo_ru.html) | [docs/images/ru/](docs/images/ru/) |

The manuals are HTML files: download or clone the repository and open them in a browser
(GitHub only shows their source). Keep the `docs/` folder next to them.

Platform notes: [Windows](README_windows.md) · [Linux](README_linux.md) · [macOS](README_macos.md) ·
[Licences](THIRD_PARTY.md)

## Layout

    backend/worker.py   backend entry point
    backend/ytd/        flows, engine (download), options, updater, config, paths ...
    ui/                 HTML/CSS/JavaScript, texts in ui/i18n.js (en, de, fa, zh, ru)
    src-tauri/          Rust shell
    scripts/, tests/
    docs/images/        manual screenshots, one folder per language
    python/, tools/     created by setup (not in the repository)

## Commands

| | Windows | Linux/macOS |
|---|---|---|
| Fetch runtime | `setup.bat` | `./setup.sh` |
| Build package into `dist/` | `build.bat` | `./build.sh` |
| Update packages | `update.bat` | `./update.sh` |
| Tests | `python\python.exe -I -B tests\test_backend.py` | `python/bin/python3 -I -B tests/test_backend.py` |

`update` and the button in the app write to `data/packages/` or the data directory.
`python/` stays unchanged, so `update` in the source folder changes neither an installed app nor the
next build. To build with new packages, running `setup` is enough.

For a different logo, replace `src-tauri/icons/` and `ui/icon_*.png`
(`npx @tauri-apps/cli icon new.png` creates the icons from a square PNG).

Python and Node versions are set in `versions.env`. Node 26 is by now the active LTS line;
24 LTS is bundled (security updates until April 2028).

## Protocol (one JSON line per message)

GUI to backend (`cmd`): `init, config, import_config, analyze, quick, custom, playlist_edit,
playlist_download, reply, pause, resume, cancel, clear, update, reset_packages, shutdown`

Backend to GUI (`event`): `ready, versions, busy, status, progress, analysis, pl_status, ask,
dialog, log, restart_required, fatal`

Example: `{"cmd":"quick","mode":"audio_mp3","urls":["https://..."]}`.
Texts are sent as `{"key":...,"params":...}` and translated only in the GUI.

## Cancelling

“Cancel” also ends running FFmpeg and Node processes. If the backend hangs in a network request,
“Force stop” appears: a second click restarts the backend. A loaded playlist selection is then lost.

## Test status (December 2026)

| | Linux x64 (Ubuntu 24.04) | Windows | macOS |
|---|---|---|---|
| Backend tests (10) | passed | not tested | not tested |
| GUI: start, multi-download, Farsi/dark | checked | not tested | not tested |
| Package update and reset (`update.sh`) | checked | not tested | not tested |
| `setup` | Python and packages checked; FFmpeg/Node download not | not tested | not tested |
| Portable folder and AppImage: build and start | checked | not tested | not tested |

The tests used the system’s FFmpeg and Node in `tools/`. Playlists and channels were only tested with
simulated responses. **Real YouTube downloads have not been tested on any platform.**
The GitHub workflow has never been run.
