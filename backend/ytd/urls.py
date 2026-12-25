"""YouTube URL helpers (no network access)."""
from urllib.parse import parse_qs, urlparse

from .naming import safe_name

_CHANNEL_MARKERS = ('/@', '/channel/', '/c/', '/user/')


def video_id_of(text: str) -> str:
    """Video ID of a YouTube URL; other text is returned unchanged."""
    if 'watch?v=' in text:
        return text.split('watch?v=')[1].split('&')[0]
    if 'youtu.be/' in text:
        return text.split('youtu.be/')[1].split('?')[0].split('&')[0]
    return text


def is_single_video(url: str) -> bool:
    """Is this the URL of one video?"""
    return 'watch?v=' in url or 'youtu.be/' in url


def parse(url: str) -> dict:
    """Split a URL into video ID, list ID, index and type flags."""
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
    """Is this a channel URL?"""
    p = parse(url)
    return not (p['video_id'] or p['list_id']) and any(m in url.lower() for m in _CHANNEL_MARKERS)


def channel_name(url: str) -> str:
    """Channel name from the URL, usable as a folder name."""
    for marker in _CHANNEL_MARKERS:
        if marker in url:
            part = url.split(marker, 1)[1]
            part = part.split('?')[0].split('#')[0].split('/')[0].strip(' .')
            return safe_name(part) if part else 'channel'
    return 'channel'


def playlist_url(list_id: str) -> str:
    """URL of a playlist."""
    return f'https://www.youtube.com/playlist?list={list_id}'
