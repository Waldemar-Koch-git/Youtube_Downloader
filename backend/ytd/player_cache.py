"""Keeps the prepared YouTube player between calls, so QuickJS has to parse it only once.

yt-dlp can do this itself but has it switched off, because the files are large and nothing
removes old ones. Both is handled here: one folder per solver version, three players at most.
"""
import logging
import shutil

from . import paths

log = logging.getLogger(__name__)
KEEP = 3


def enable(opts: dict) -> None:
    """Switch the cache on and tidy it up. Without it everything still works, only slower."""
    try:
        from yt_dlp.extractor.youtube.jsc._builtin.ejs import EJSBaseJCP
        from yt_dlp_ejs import version
        if not hasattr(EJSBaseJCP, '_ENABLE_PREPROCESSED_PLAYER_CACHE'):
            return   # a newer yt-dlp works differently
        base = paths.data_dir() / 'cache'
        current = base / f'yt-dlp-ejs-{version}'
        for folder in base.glob('yt-dlp-ejs-*'):
            if folder != current:   # prepared by another solver version
                shutil.rmtree(folder, ignore_errors=True)
        players = sorted((current / 'challenge-solver').glob('player*'),
                         key=lambda file: file.stat().st_mtime, reverse=True)
        for old in players[KEEP:]:
            old.unlink(missing_ok=True)
        EJSBaseJCP._ENABLE_PREPROCESSED_PLAYER_CACHE = True
        opts['cachedir'] = str(current)
    except (ImportError, OSError) as exc:
        log.warning('Player cache not available: %s', exc)
