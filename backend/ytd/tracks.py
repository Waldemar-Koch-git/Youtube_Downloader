"""Which audio tracks and subtitles a video has, and which of them to take.

A language is given as its key (see languages.key). '' stands for "the only /
default audio track" of a video without language information, ORIGINAL for
"whatever the original language of the video is".
"""
from dataclasses import dataclass, field
from urllib.parse import parse_qs, unquote, urlparse

from . import languages

ORIGINAL = 'orig'
_AUDIO_KINDS = {'original': 'original', 'dubbed': 'dubbed', 'dubbed-auto': 'auto_dubbed'}
_SUB_RANK = {'manual': 0, 'auto': 1, 'translated': 2}
SUB_FORMATS = ('srt', 'vtt', 'ass')


def has_audio(data: dict) -> bool:
    """Does the format carry audio? (Unknown codecs count as audio.)"""
    return data.get('acodec') != 'none'


def has_video(data: dict) -> bool:
    """Does the format carry video?"""
    return data.get('vcodec') != 'none'


def _content_type(data: dict) -> str:
    """YouTube's 'acont' tag of an audio format (original, dubbed, ...), '' if unknown."""
    url = unquote(unquote(data.get('manifest_url') or '') + unquote(data.get('url') or ''))
    marker = url.find('acont=')
    if marker < 0:
        return ''
    value = url[marker + 6:]
    for separator in (':', '&', '/', ';'):
        value = value.split(separator)[0]
    return value


def is_descriptive(data: dict) -> bool:
    """Audio description for blind people; never chosen automatically."""
    return str(data.get('language') or '').endswith('-desc') or _content_type(data) == 'descriptive'


def language_of(data: dict) -> str:
    """Language key of a format."""
    return languages.key(data.get('language') or '')


def audio_tracks(info: dict) -> list:
    """One entry {'code', 'kind'} per audio language; the original comes first."""
    found, scores = {}, {}
    for data in info.get('formats') or [info]:
        if not has_audio(data) or is_descriptive(data):
            continue
        code = language_of(data)
        if not code:
            continue
        preference = data.get('language_preference') or -1
        kind = _AUDIO_KINDS.get(_content_type(data), '')
        if preference >= 10:
            kind = 'original'
        if code not in found or kind == 'original' or not found[code]:
            found[code] = kind
        scores[code] = max(preference, scores.get(code, -100))
    if not found:
        return [{'code': '', 'kind': 'original'}]
    if 'original' not in found.values():
        declared = languages.key(info.get('language') or '')
        if declared in found:
            found[declared] = 'original'
        elif len(found) == 1:
            found[next(iter(found))] = 'original'
    ordered = sorted(found, key=lambda c: (found[c] != 'original', -scores[c], c))
    return [{'code': c, 'kind': found[c] or ('dubbed' if 'original' in found.values() else '')}
            for c in ordered]


def original_audio(audio: list) -> str:
    """Code of the original track; the preferred one if YouTube does not say."""
    return next((t['code'] for t in audio if t['kind'] == 'original'), audio[0]['code'])


def subtitle_tracks(info: dict) -> list:
    """Entries {'id', 'code', 'kind'}: manual, recognised ('auto') and translated ones."""
    found = {}

    def add(code, kind, source, name):
        if code:
            found.setdefault((code, kind), {'id': f'{source}:{name}', 'code': code, 'kind': kind})

    for name, entries in (info.get('subtitles') or {}).items():
        if name != 'live_chat' and entries:
            add(languages.key(name), 'manual', 's', name)
    automatic = info.get('automatic_captions') or {}
    # The '-orig' entries first: they are the real speech recognition.
    for name, entries in sorted(automatic.items(), key=lambda item: not item[0].endswith('-orig')):
        if not entries:
            continue
        translated = parse_qs(urlparse(entries[0].get('url') or '').query).get('tlang')
        if translated:
            add(languages.key(translated[0]), 'translated', 'a', name)
        else:
            base = name[:-5] if name.endswith('-orig') else name.split('-')[0]
            add(languages.key(base if name.endswith('-orig') else name), 'auto', 'a', name)
    return sorted(found.values(), key=lambda t: (_SUB_RANK[t['kind']], t['code']))


def original_subtitle_language(info: dict, audio: list) -> str:
    """Spoken language of the video, as far as it can be told."""
    code = next((t['code'] for t in audio if t['kind'] == 'original' and t['code']), '')
    if code:
        return code
    recognised = [n for n in info.get('automatic_captions') or {} if n.endswith('-orig')]
    return languages.key(recognised[0][:-5] if recognised else info.get('language') or '')


def subtitle_source(info: dict, track_id: str):
    """The downloadable yt-dlp entry of a subtitle track, or None."""
    source, _, name = track_id.partition(':')
    entries = (info.get('subtitles' if source == 's' else 'automatic_captions') or {}).get(name) or []
    by_ext = {e.get('ext'): e for e in entries}
    return next((dict(by_ext[ext]) for ext in SUB_FORMATS if ext in by_ext), None)


@dataclass
class Wish:
    """What the user wants; independent of a particular video."""
    audio: list = field(default_factory=lambda: [ORIGINAL])  # [] = no audio
    subs: list = field(default_factory=list)                 # language keys or track IDs
    audio_original: bool = False     # always add the original track
    subs_original: bool = False
    force_audio: bool = False        # first preferred language is the default track
    force_subs: bool = False         # its subtitles are switched on
    sub_mode: str = 'embed'          # or 'srt'

    @classmethod
    def original_only(cls):
        """Original audio, no subtitles."""
        return cls()

    @classmethod
    def from_config(cls, cfg: dict):
        """The template stored in the settings."""
        return cls(
            audio=languages.parse_list(cfg.get('pref_audio')) or [ORIGINAL],
            subs=languages.parse_list(cfg.get('pref_subs')),
            audio_original=bool(cfg.get('pref_audio_original')),
            subs_original=bool(cfg.get('pref_subs_original')),
            force_audio=bool(cfg.get('pref_audio_force')),
            force_subs=bool(cfg.get('pref_subs_force')),
            sub_mode='srt' if cfg.get('pref_subs_mode') == 'srt' else 'embed')

    @classmethod
    def from_message(cls, data: dict, cfg: dict):
        """A choice sent by the GUI: {'template': True} or explicit lists."""
        if data.get('template'):
            return cls.from_config(cfg)
        return cls(audio=list(dict.fromkeys(data.get('audio', [ORIGINAL]))),
                   subs=list(dict.fromkeys(data.get('subs', []))),
                   sub_mode=data.get('sub_mode') or cfg.get('pref_subs_mode') or 'embed')

    @property
    def beyond_original(self) -> bool:
        """Is more than yt-dlp's usual single track asked for?"""
        return self.audio not in ([], [ORIGINAL]) or bool(self.subs) or self.subs_original


@dataclass
class Selection:
    """The wish applied to one video."""
    audio: list                      # language keys in track order
    default_audio: str
    subs: list                       # entries of subtitle_tracks()
    default_sub: str                 # track ID or ''
    original: str
    missing_audio: list = field(default_factory=list)
    missing_subs: list = field(default_factory=list)


def resolve(wish: Wish, info: dict) -> Selection:
    """A missing audio language is replaced by the original; a missing subtitle is left out."""
    audio = audio_tracks(info)
    available = [t['code'] for t in audio]
    original = original_audio(audio)
    chosen, missing = [], []
    for code in wish.audio:
        if code == ORIGINAL:
            chosen.append(original)
        elif code in available:
            chosen.append(code)
        else:
            missing.append(code)
            chosen.append(original)
    if wish.audio_original and wish.audio:
        chosen.append(original)
    chosen = list(dict.fromkeys(chosen))
    if not chosen:
        default = ''
    elif wish.force_audio or original not in chosen:
        default = chosen[0]
    else:
        default = original

    all_subs = subtitle_tracks(info)
    spoken = original_subtitle_language(info, audio)

    def pick(item):
        if ':' in item:
            return next((t for t in all_subs if t['id'] == item), None)
        code = spoken if item == ORIGINAL else item
        return next((t for t in all_subs if t['code'] == code), None)   # sorted: best first

    subs, missing_subs, first = [], [], ''
    wanted = list(wish.subs) + ([ORIGINAL] if wish.subs_original else [])
    for position, item in enumerate(wanted):
        track = pick(item)
        if not track:
            missing_subs.append(item.split(':')[-1])
            continue
        if position == 0 and wish.force_subs:
            first = track['id']
        if track not in subs:
            subs.append(track)
    return Selection(chosen, default, subs, first, original, missing, missing_subs)
