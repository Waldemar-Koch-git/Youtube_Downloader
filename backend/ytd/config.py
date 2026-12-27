"""Settings file in 'key = value' format."""
import logging
import os
import tempfile

from . import paths

log = logging.getLogger(__name__)

# All settings with their default values; the type of the default is the type of the setting.
SCHEMA = {
    'audio_path': '', 'video_path': '',
    'audio_to_mp3': True, 'audio_format': 'original',
    'video_to_mp4': True, 'video_format': 'original',
    'mp3_bitrate': '320', 'open_folder': False,
    'write_tags': True, 'write_thumbnail': True,
    'cookies_browser': '', 'playlist_mode': 'audio_mp3',
    'playlist_bitrate': '0', 'language': 'en',
    'theme': 'auto',
    # Preferred languages (the "template"); lists are comma separated codes, first = preferred.
    'pref_audio': '', 'pref_audio_force': False, 'pref_audio_original': False,
    'pref_subs': '', 'pref_subs_force': False, 'pref_subs_original': False,
    'pref_subs_mode': 'embed',       # or 'srt'
    'quick_use_prefs': False,        # apply the template to the quick download buttons
}
_PATHS = {'audio_path': 'audio', 'video_path': 'video'}
_BOOLS = {'1': True, 'true': True, 'yes': True, 'ja': True,
          '0': False, 'false': False, 'no': False, 'nein': False}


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
                if not isinstance(SCHEMA[key], bool):
                    result[key] = raw
                elif raw.lower() in _BOOLS:
                    result[key] = _BOOLS[raw.lower()]
    except (OSError, UnicodeError) as exc:
        log.warning('Cannot read configuration %s: %s', file, exc)
    return result


def _with_defaults(values: dict) -> dict:
    """Complete the values with defaults."""
    cfg = {**SCHEMA, **values}
    for key, kind in _PATHS.items():
        cfg[key] = cfg[key] or paths.default_download_dir(kind)
    return cfg


def load() -> dict:
    """Load the settings; missing values get their defaults."""
    file = config_file()
    return _with_defaults(_read(file) if file.exists() else {})


def save(cfg: dict) -> None:
    """Write the settings atomically; errors are only logged."""
    lines = ['# YouTube Downloader - configuration file',
             '# Format:  key = value     Boolean values: true / false', '']
    for key, default in SCHEMA.items():
        value = cfg.get(key, default)
        # Default folders are stored empty so a portable folder can be moved.
        if key in _PATHS and value == paths.default_download_dir(_PATHS[key]):
            value = ''
        if isinstance(default, bool):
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
