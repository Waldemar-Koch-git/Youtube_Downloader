"""Settings file, same 'key = value' format as version 5."""
import logging
import os
import shutil
import tempfile

from . import paths

log = logging.getLogger(__name__)

SCHEMA = {
    'audio_path': ('str', ''), 'video_path': ('str', ''),
    'audio_to_mp3': ('bool', True), 'audio_format': ('str', 'original'),
    'video_to_mp4': ('bool', True), 'video_format': ('str', 'original'),
    'mp3_bitrate': ('str', '320'), 'open_folder': ('bool', False),
    'write_tags': ('bool', True), 'write_thumbnail': ('bool', True),
    'cookies_browser': ('str', ''), 'playlist_mode': ('str', 'audio_mp3'),
    'playlist_bitrate': ('str', '0'), 'language': ('str', 'en'),
    'theme': ('str', 'auto'),
}


def config_file():
    """Path of the settings file in the data folder."""
    return paths.data_dir() / 'yt_d_config.txt'


def _read(file) -> dict:
    """Parse a settings file; unknown keys and invalid booleans are skipped."""
    result = {}
    try:
        with open(file, 'r', encoding='utf-8-sig') as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                key, _, raw = line.partition('=')
                key, raw = key.strip(), raw.strip()
                if key not in SCHEMA:
                    continue
                if SCHEMA[key][0] == 'bool':
                    if raw.lower() in ('1', 'true', 'yes', 'ja'):
                        result[key] = True
                    elif raw.lower() in ('0', 'false', 'no', 'nein'):
                        result[key] = False
                else:
                    result[key] = raw
    except (OSError, UnicodeError) as exc:
        log.warning('Cannot read configuration %s: %s', file, exc)
    return result


def _with_defaults(values: dict) -> dict:
    """Complete the values with defaults and migrate old entries."""
    cfg = {key: default for key, (_, default) in SCHEMA.items()}
    cfg.update(values)
    cfg['audio_path'] = cfg['audio_path'] or paths.default_download_dir('audio')
    cfg['video_path'] = cfg['video_path'] or paths.default_download_dir('video')
    if cfg['audio_format'] in ('m4a', 'webm'):   # migration from old versions
        cfg['audio_format'] = 'original'
    return cfg


def load() -> dict:
    """Load the settings, importing a file next to the app on first start."""
    file = config_file()
    legacy = paths.app_root() / 'yt_d_config.txt'
    if not file.exists() and legacy.is_file():
        try:
            shutil.copyfile(legacy, file)
        except OSError as exc:
            log.warning('Cannot import %s: %s', legacy, exc)
    return _with_defaults(_read(file) if file.exists() else {})


def import_file(source: str) -> dict:
    """Take over the settings from another file and save them."""
    values = _read(source)
    if not values:
        raise ValueError(f'No settings found in {source}')
    cfg = _with_defaults(values)
    save(cfg)
    return cfg


def save(cfg: dict) -> None:
    """Write the settings atomically; errors are only logged."""
    lines = ['# YouTube Downloader - configuration file',
             '# Format:  key = value     Boolean values: true / false', '']
    for key, (typ, default) in SCHEMA.items():
        value = cfg.get(key, default)
        # Default folders are stored empty so a portable folder can be moved.
        if key in ('audio_path', 'video_path') and value == paths.default_download_dir(key[:5]):
            value = ''
        if typ == 'bool':
            value = 'true' if value else 'false'
        value = str(value).replace('\r', ' ').replace('\n', ' ')
        lines.append(f'{key} = {value}')
    target, temporary = config_file(), None
    try:
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', newline='\n', delete=False,
                                         dir=target.parent, suffix='.tmp') as fh:
            temporary = fh.name
            fh.write('\n'.join(lines) + '\n')
        os.replace(temporary, target)
    except OSError as exc:
        log.warning('Cannot save configuration %s: %s', target, exc)
        if temporary and os.path.exists(temporary):
            os.remove(temporary)
