# Bundled components

The packages contain third-party software. Its licences apply independently of this app’s licence.

| Component | Licence | Source |
|---|---|---|
| Python (python-build-standalone) | PSF and others, texts in `python/` | github.com/astral-sh/python-build-standalone |
| QuickJS | MIT, `tools/LICENSE-quickjs.txt` | bellard.org/quickjs |
| FFmpeg (own minimal build, `scripts/build_ffmpeg.sh`) | LGPL-2.1+ (Linux: LGPL-3.0+), `tools/LICENSE-ffmpeg.txt` | ffmpeg.org |
| LAME (in ffmpeg) | LGPL, `tools/LICENSE-lame.txt` | lame.sourceforge.io |
| Opus (in ffmpeg) | BSD, `tools/LICENSE-opus.txt` | opus-codec.org |
| zlib (in ffmpeg) | zlib | zlib.net |
| OpenSSL (in the Linux ffmpeg) | Apache-2.0 | openssl.org |
| yt-dlp, yt-dlp-ejs | Unlicense (ejs contains MIT/ISC parts) | github.com/yt-dlp |
| mutagen | GPL-2.0-or-later | github.com/quodlibet/mutagen |
| Tauri | MIT or Apache-2.0 | tauri.app |

Anyone redistributing the packages must also make the source code of GPL and LGPL components available.
The FFmpeg, LAME and Opus sources are pinned in `versions.env` and downloaded to `build-ffmpeg/sources/`.
