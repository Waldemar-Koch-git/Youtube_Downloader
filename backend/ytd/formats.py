"""The stream lists of the manual selection."""
from . import languages, tracks


class Stream:
    """One entry of a stream dropdown."""

    def __init__(self, data: dict):
        self.data = data
        size = data.get('filesize') or data.get('filesize_approx') or 0
        self.mb = round(size / 1048576, 1) if size else 0

    @property
    def rank(self) -> float:
        """Quality figure used if the size is unknown."""
        raise NotImplementedError

    def details(self) -> list:
        """The type specific parts of the label."""
        raise NotImplementedError

    def sort_key(self) -> tuple:
        """Largest first."""
        return (-self.mb if self.mb else -self.rank, -self.rank)

    def row(self) -> dict:
        """Dropdown entry for the GUI."""
        fid = self.data.get('format_id', '?')
        label = '  •  '.join(map(str, [self.data.get('ext', '?'), *self.details()]))
        if self.mb:
            label += f'  •  {self.mb}MB'
        return {'id': fid, 'label': f'{label}  [id:{fid}]',
                'lang': tracks.language_of(self.data)}


class VideoStream(Stream):
    """Video without audio."""

    @property
    def rank(self) -> float:
        return self.data.get('height') or 0

    def details(self) -> list:
        data = self.data
        resolution = data.get('resolution') or f"{data.get('height', '?')}p"
        fps = [f"{data['fps']}fps"] if data.get('fps') else []
        return [resolution, *fps, data.get('vcodec', 'none')]


class AudioStream(Stream):
    """Audio without video."""

    @property
    def rank(self) -> float:
        return self.data.get('abr') or 0

    def details(self) -> list:
        code = tracks.language_of(self.data)
        original = (self.data.get('language_preference') or -1) >= 10
        language = [languages.name(code) + (' ★' if original else '')] if code else []
        if tracks.is_descriptive(self.data):
            language.append('AD')              # audio description
        return [*language, f'{self.rank or "?"}kbps', self.data.get('acodec', 'none')]


def split(info: dict) -> tuple:
    """(video rows, audio rows) of the video-only and audio-only formats."""
    video, audio = [], []
    for data in info.get('formats', []):
        vcodec, acodec = data.get('vcodec', 'none'), data.get('acodec', 'none')
        if vcodec != 'none' and acodec == 'none':
            video.append(VideoStream(data))
        elif acodec != 'none' and vcodec == 'none':
            audio.append(AudioStream(data))
    return tuple([s.row() for s in sorted(streams, key=Stream.sort_key)]
                 for streams in (video, audio))
