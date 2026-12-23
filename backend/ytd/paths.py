"""Where things live. Nothing here depends on the working directory or PATH."""
import os
import sys
import tempfile
from functools import lru_cache
from pathlib import Path


def app_root() -> Path:
    env = os.environ.get('YTD_APP_ROOT')
    return Path(env) if env else Path(__file__).resolve().parents[2]


def _writable(folder: Path) -> bool:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=folder):
            return True
    except OSError:
        return False


def _os_data_dir() -> Path:
    home = Path.home()
    if sys.platform == 'win32':
        return Path(os.environ.get('LOCALAPPDATA') or home / 'AppData' / 'Local') / 'YTDownloader'
    if sys.platform == 'darwin':
        return home / 'Library' / 'Application Support' / 'YTDownloader'
    return Path(os.environ.get('XDG_DATA_HOME') or home / '.local' / 'share') / 'yt-downloader'


@lru_cache(maxsize=None)
def _layout() -> tuple:
    """(data_dir, portable). App bundles and AppImages are never written to."""
    override = os.environ.get('YTD_DATA_DIR')
    if override:
        return Path(override), False
    root = app_root()
    sealed = bool(os.environ.get('APPIMAGE')) or '.app/Contents' in root.as_posix()
    if not sealed and _writable(root / 'data'):
        return root / 'data', True
    return _os_data_dir(), False


def data_dir() -> Path:
    folder = _layout()[0]
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def default_download_dir(kind: str) -> str:
    base = app_root() if _layout()[1] else Path.home()
    sub = Path('Downloads') if _layout()[1] else Path('Downloads') / 'YTDownloader'
    return str(base / sub / kind)


def tools_dir() -> Path:
    return app_root() / 'tools'
