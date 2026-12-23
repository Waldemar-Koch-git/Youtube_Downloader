"""YouTube URL and playlist entry helpers (no network access)."""
from urllib.parse import parse_qs, urlparse

from .naming import safe_name

_UNAVAILABLE = {'[deleted video]', '[private video]', '[unavailable]',
                '[privates video]', '[gelöschtes video]'}
_CHANNEL_MARKERS = ('/@', '/channel/', '/c/', '/user/')


def video_id_of(text: str) -> str:
    if 'watch?v=' in text:
        return text.split('watch?v=')[1].split('&')[0]
    if 'youtu.be/' in text:
        return text.split('youtu.be/')[1].split('?')[0].split('&')[0]
    return text


def is_single_video(url: str) -> bool:
    return 'watch?v=' in url or 'youtu.be/' in url


def parse(url: str) -> dict:
    query = parse_qs(urlparse(url).query)
    video_id = video_id_of(url) if is_single_video(url) else None
    list_id = (query.get('list') or [None])[0]
    index = (query.get('index') or [''])[0]
    return {
        'video_id': video_id,
        'list_id': list_id,
        'index': int(index) if index.isdigit() else None,
        'is_playlist': list_id is not None and video_id is None,
        'is_video': video_id is not None,
        'is_video_in_playlist': video_id is not None and list_id is not None,
    }


def is_channel(url: str) -> bool:
    p = parse(url)
    return not (p['video_id'] or p['list_id']) and any(m in url.lower() for m in _CHANNEL_MARKERS)


def channel_name(url: str) -> str:
    for marker in _CHANNEL_MARKERS:
        if marker in url:
            part = url.split(marker, 1)[1]
            part = part.split('?')[0].split('#')[0].split('/')[0].strip(' .')
            return safe_name(part) if part else 'channel'
    return 'channel'


def entry_url(entry: dict) -> str:
    url = entry.get('webpage_url') or entry.get('url') or ''
    if url.startswith('http'):
        return url
    if entry.get('id'):
        return f"https://www.youtube.com/watch?v={entry['id']}"
    return url


def deduplicate(entries: list) -> list:
    seen, unique = set(), []
    for entry in entries:
        if not entry:
            continue
        key = video_id_of((entry.get('id') or entry.get('url')
                           or entry.get('webpage_url') or '').strip())
        if key and key not in seen:
            seen.add(key)
            unique.append(entry)
    return unique


def flatten_channel(info: dict) -> list:
    result = []
    for entry in info.get('entries') or []:
        if entry is None:
            continue
        if entry.get('entries') is not None:
            result.extend(flatten_channel(entry))
        else:
            result.append(entry)
    return result


def resolve_entry(entries: list, parsed: dict):
    """Video URL inside a playlist: by index= first, then by v=."""
    if not entries:
        return None
    if parsed['index'] is not None and 0 < parsed['index'] <= len(entries):
        return entry_url(entries[parsed['index'] - 1])
    if parsed['video_id']:
        for entry in entries:
            if video_id_of((entry.get('id') or entry.get('url') or '').strip()) == parsed['video_id']:
                return entry_url(entry)
    return None


def is_unavailable(entry: dict) -> bool:
    title = (entry.get('title') or '').lower().strip()
    return (title in _UNAVAILABLE or not entry.get('id')
            or title.startswith(('[deleted', '[private', '[unavailable')))
