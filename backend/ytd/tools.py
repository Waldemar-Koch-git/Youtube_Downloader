"""Bundled QuickJS / FFmpeg and version information. PATH is never searched."""
import platform
import subprocess
import sys
from importlib import metadata

from . import VERSION, paths

_EXE = '.exe' if sys.platform == 'win32' else ''
# Keyword arguments for subprocess, so that no console window pops up on Windows.
NO_WINDOW = {'creationflags': subprocess.CREATE_NO_WINDOW} if sys.platform == 'win32' else {}


def tool(name: str):
    """Path of a bundled tool, or None if it is missing."""
    file = paths.tools_dir() / (name + _EXE)
    return str(file) if file.is_file() else None


def ffmpeg_path() -> str:
    """Bundled ffmpeg. A missing file still yields its path, so yt-dlp never uses PATH."""
    return str(paths.tools_dir() / ('ffmpeg' + _EXE))


def _dist(name: str) -> str:
    """Version of an installed package, or '-'."""
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return '-'


def _first_line(cmd) -> str:
    """First output line of a command, or '-' if it fails."""
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=15,
                             stdin=subprocess.DEVNULL, **NO_WINDOW).stdout
        return out.splitlines()[0].strip()
    except (OSError, subprocess.SubprocessError, IndexError):
        return '-'


def versions() -> dict:
    """Versions of the app and its components for the GUI."""
    qjs, ffmpeg = tool('qjs'), ffmpeg_path()
    return {
        'app': VERSION,
        'python': platform.python_version(),
        'yt-dlp': _dist('yt-dlp'),
        'yt-dlp-ejs': _dist('yt-dlp-ejs'),
        'mutagen': _dist('mutagen'),
        # qjs has no --version; the first line of --help is "QuickJS version <date>".
        'quickjs': _first_line([qjs, '--help']).rpartition(' ')[2] if qjs else '-',
        'ffmpeg': (_first_line([ffmpeg, '-version']).split() + ['-'] * 3)[2],
    }
