"""File names: sanitising, duplicate detection, yt-dlp output templates."""
import os
import re

_RESERVED = re.compile(r'^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?$', re.I)


def safe_name(title: str, max_bytes: int = 180) -> str:
    """Turn a title into a file name that is valid on all platforms."""
    name = re.sub(r'[\\/*?:"<>|\x00-\x1f]', '_', title).strip()
    # yt-dlp expands $VAR inside templates; keep such titles literal.
    name = re.sub(r'\$(?=[A-Za-z_{])', '\uff04', name)
    name = name.encode('utf-8')[:max_bytes].decode('utf-8', 'ignore').rstrip(' .')
    if _RESERVED.match(name):
        name = '_' + name
    return name or 'video'


def escape_template(text: str) -> str:
    """Escape '%' so yt-dlp takes the text literally."""
    return text.replace('%', '%%')


def template_for(folder: str) -> str:
    """yt-dlp output template for files in the given folder."""
    return os.path.join(escape_template(folder), '%(title)s.%(ext)s')


def scan_stems(folder: str) -> set:
    """Names (without extension) of all files in a folder."""
    try:
        with os.scandir(folder) as entries:
            return {os.path.splitext(e.name)[0] for e in entries if e.is_file()}
    except OSError:
        return set()


def unique_path(filepath: str, known: set) -> str:
    """Song.mp3 -> Song (1).mp3 ... ; checks the disk and names used this session."""
    base, ext = os.path.splitext(filepath)
    stem = os.path.basename(base)
    candidate, candidate_stem, i = filepath, stem, 0
    while os.path.exists(candidate) or candidate_stem in known:
        i += 1
        candidate, candidate_stem = f'{base} ({i}){ext}', f'{stem} ({i})'
    known.add(candidate_stem)
    return candidate
