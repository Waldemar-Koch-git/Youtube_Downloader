"""Playlist entries and the playlist the user is currently working with."""
from dataclasses import dataclass

from . import urls

_UNAVAILABLE = {'[deleted video]', '[private video]', '[unavailable]',
                '[privates video]', '[gelöschtes video]'}


def entry_url(entry: dict) -> str:
    """Video URL of a playlist entry."""
    url = entry.get('webpage_url') or entry.get('url') or ''
    if url.startswith('http'):
        return url
    if entry.get('id'):
        return f"https://www.youtube.com/watch?v={entry['id']}"
    return url


def is_unavailable(entry: dict) -> bool:
    """Is the entry deleted, private or otherwise unusable?"""
    title = (entry.get('title') or '').lower().strip()
    return (title in _UNAVAILABLE or not entry.get('id')
            or title.startswith(('[deleted', '[private', '[unavailable')))


def usable_urls(entries: list) -> list:
    """Video URLs of all entries that can be downloaded."""
    return [entry_url(e) for e in entries if not is_unavailable(e)]


def deduplicate(entries: list) -> list:
    """Remove empty and duplicate entries, keeping the order."""
    seen, unique = set(), []
    for entry in entries:
        if not entry:
            continue
        key = urls.video_id_of((entry.get('id') or entry.get('url')
                                or entry.get('webpage_url') or '').strip())
        if key and key not in seen:
            seen.add(key)
            unique.append(entry)
    return unique


def entries_of(info: dict) -> list:
    """Unique entries of a playlist as returned by yt-dlp."""
    return deduplicate(list(info.get('entries') or []))


def flatten_channel(info: dict) -> list:
    """Flatten the nested entry lists of a channel."""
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
            key = (entry.get('id') or entry.get('url') or '').strip()
            if urls.video_id_of(key) == parsed['video_id']:
                return entry_url(entry)
    return None


@dataclass
class Playlist:
    """A loaded playlist and what the user selected in it."""
    entries: list
    title: str
    url: str
    checked: list = None             # ticked rows of the dialog, None: not opened yet
    selection: dict = None           # confirmed choice: indices, mode, bitrate

    @property
    def usable_count(self) -> int:
        """Number of entries that can be downloaded."""
        return sum(not is_unavailable(e) for e in self.entries)

    def contains(self, url: str) -> bool:
        """Does the URL belong to this playlist?"""
        if not self.entries:
            return False
        list_id = urls.parse(url)['list_id']
        own_id = urls.parse(self.url)['list_id']
        return bool(list_id and own_id == list_id) or self.url == url
