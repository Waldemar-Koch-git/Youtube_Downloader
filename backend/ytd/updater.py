"""Package updates go to <data>/packages/<new folder>; the bundled Python stays untouched."""
import os
import re
import shutil
import subprocess
import sys
import time
from importlib import metadata

from . import paths

PACKAGES = ('yt-dlp[default]', 'mutagen', 'static-ffmpeg')
_TAG = f'py{sys.version_info.major}{sys.version_info.minor}-'


def _root():
    """Folder holding the updated package sets."""
    return paths.data_dir() / 'packages'


def current():
    """Active package folder for this Python version, or None."""
    try:
        name = (_root() / 'current.txt').read_text(encoding='utf-8').strip()
    except OSError:
        return None
    folder = _root() / name
    return folder if name.startswith(_TAG) and folder.is_dir() else None


def _version_in(search_path, name='yt-dlp') -> tuple:
    """Version of a package on the search path as a tuple, () if absent."""
    for dist in metadata.distributions(name=name, path=search_path):
        return tuple(int(n) for n in re.findall(r'\d+', dist.version))
    return ()


def activate() -> None:
    """Put the user's packages first, unless a newer app release bundles a newer yt-dlp."""
    folder = current()
    if folder and _version_in([str(folder)]) >= _version_in(sys.path):
        sys.path.insert(0, str(folder))


def reset() -> None:
    """Go back to the bundled packages."""
    try:
        (_root() / 'current.txt').unlink()
    except OSError:
        pass
    cleanup()


def cleanup() -> None:
    """Delete all package folders except the active one."""
    keep = current()
    if _root().is_dir():
        for folder in _root().iterdir():
            # A folder in use (Windows) is simply removed at a later start.
            if folder.is_dir() and folder != keep:
                shutil.rmtree(folder, ignore_errors=True)


def _python(*args):
    """Command line for the current interpreter in isolated mode."""
    return [sys.executable, '-I', '-B', '-X', 'utf8', *args]


def _installed(search_path) -> dict:
    """Versions of the relevant packages on the search path."""
    found = {}
    for package in PACKAGES + ('yt-dlp-ejs',):
        name = package.split('[')[0]
        found[name] = _version_in(search_path, name)
    return found


def update(control, log) -> bool:
    """Returns True if newer packages were activated."""
    target = _root() / f'{_TAG}{time.strftime("%Y%m%d-%H%M%S")}'
    target.mkdir(parents=True)
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith('PIP_')}
    env['PIP_CONFIG_FILE'] = os.devnull
    keep = False
    try:
        pip = control.popen(
            _python('-m', 'pip', 'install', '--target', str(target), '--only-binary=:all:',
                    '--disable-pip-version-check', '--no-input', '--progress-bar', 'off',
                    *PACKAGES),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding='utf-8', errors='replace', env=env)
        for line in pip.stdout:
            log(line.rstrip())
        code = pip.wait()
        control.check()
        if code != 0:
            raise RuntimeError(f'pip failed with exit code {code} (see log)')
        control.run(_python('-c', 'import sys; sys.path.insert(0, sys.argv[1]); '
                                  'import yt_dlp, yt_dlp_ejs, mutagen, static_ffmpeg', str(target)))
        if _installed([str(target)]) == _installed(sys.path):
            return False
        temporary = _root() / 'current.tmp'
        temporary.write_text(target.name, encoding='utf-8')
        os.replace(temporary, _root() / 'current.txt')
        keep = True
        return True
    finally:
        if not keep:
            shutil.rmtree(target, ignore_errors=True)
