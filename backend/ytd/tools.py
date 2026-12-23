"""Bundled Node.js / FFmpeg and version information. PATH is never searched."""
import os
import platform
import subprocess
import sys
from functools import lru_cache
from importlib import metadata

from . import VERSION, paths

_EXE = '.exe' if sys.platform == 'win32' else ''


def tool(name: str):
    """Path of a bundled tool, or None if it is missing."""
    file = paths.tools_dir() / (name + _EXE)
    return str(file) if file.is_file() else None


def fetch_static_ffmpeg(folder) -> tuple:
    """Downloads into <folder>/<platform>/ and returns (ffmpeg, ffprobe).

    static-ffmpeg unpacks its archive into the *parent* of download_dir, inside a
    folder named after the platform, so download_dir must end with that name.
    """
    from static_ffmpeg import run
    target = os.path.join(str(folder), run.get_platform_key())
    return tuple(run.get_or_fetch_platform_executables_else_raise(download_dir=target))


@lru_cache(maxsize=None)
def ffmpeg_pair() -> tuple:
    """(ffmpeg, ffprobe). static-ffmpeg is only a fallback if tools/ is incomplete."""
    found = tool('ffmpeg'), tool('ffprobe')
    if all(found):
        return found
    try:
        return fetch_static_ffmpeg(paths.data_dir() / 'static-ffmpeg')
    except Exception as exc:
        print(f'No FFmpeg available: {exc}', file=sys.stderr)
        # A non-existing explicit path keeps yt-dlp from falling back to PATH.
        return tuple(str(paths.tools_dir() / (n + _EXE)) for n in ('ffmpeg', 'ffprobe'))


def _dist(name: str) -> str:
    """Version of an installed package, or '-'."""
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return '-'


def _first_line(cmd) -> str:
    """First output line of a command, or '-' if it fails."""
    try:
        flags = {'creationflags': subprocess.CREATE_NO_WINDOW} if _EXE else {}
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=15,
                             stdin=subprocess.DEVNULL, **flags).stdout
        return out.splitlines()[0].strip()
    except (OSError, subprocess.SubprocessError, IndexError):
        return '-'


def versions() -> dict:
    """Versions of the app and its components for the GUI."""
    node, ffmpeg = tool('node'), ffmpeg_pair()[0]
    return {
        'app': VERSION,
        'python': platform.python_version(),
        'yt-dlp': _dist('yt-dlp'),
        'yt-dlp-ejs': _dist('yt-dlp-ejs'),
        'mutagen': _dist('mutagen'),
        'static-ffmpeg': _dist('static-ffmpeg'),
        'node': _first_line([node, '--version']).lstrip('v') if node else '-',
        'ffmpeg': (_first_line([ffmpeg, '-version']).split() + ['-'] * 3)[2],
    }
