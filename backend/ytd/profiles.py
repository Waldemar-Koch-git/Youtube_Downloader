"""What to download and how: one profile class per kind of download.

    Profile                  options every download needs (tags, cover, file names)
      AudioProfile           audio folder, optional conversion with FFmpeg
        Mp3Profile, OpusProfile       quick modes
        SelectedAudio                 audio stream picked by the user
      VideoProfile           video folder, stream selector and container
        Mp4M4aProfile, Mp4Profile, BestProfile      quick modes
        SelectedStreams               video (and audio) stream picked by the user
"""
from . import naming, tools


def base_options(cfg: dict) -> dict:
    """Options every yt-dlp call needs (FFmpeg, QuickJS, browser cookies)."""
    opts = {'ffmpeg_location': tools.ffmpeg_path(), 'quiet': False,
            'no_warnings': False, 'socket_timeout': 20, 'color': 'never'}
    qjs = tools.tool('qjs')
    opts['js_runtimes'] = {'quickjs': {'path': qjs}} if qjs else {}
    browser = cfg.get('cookies_browser', '').strip()
    if browser:
        opts['cookiesfrombrowser'] = (browser, None, None, None)
    return opts


class Profile:
    """Base class. Subclasses say where the files go and which streams to take."""
    folder_setting = None            # config key of the target folder
    format = None                    # yt-dlp format selector
    codec = None                     # target audio codec if the audio is converted
    wants_cover = True               # can this kind of file get a cover at all?

    def __init__(self, cfg: dict):
        self.cfg = dict(cfg)         # settings changed during a download apply to the next one

    @property
    def folder(self) -> str:
        """Target folder."""
        return self.cfg[self.folder_setting]

    @property
    def cover(self) -> bool:
        """Embed the thumbnail after the download (see covers.py)?"""
        return self.wants_cover and self.cfg['write_thumbnail']

    def postprocessors(self) -> list:
        """yt-dlp post-processors in the order they run."""
        if not self.cfg['write_tags']:
            return []
        return [{'key': 'FFmpegMetadata', 'add_metadata': True, 'add_chapters': False}]

    def options(self, folder: str = None) -> dict:
        """Complete yt-dlp options; 'folder' overrides the target folder."""
        opts = base_options(self.cfg)
        opts['format'] = self.format
        opts['outtmpl'] = naming.template_for(folder or self.folder)
        if self.cover:
            opts['writethumbnail'] = True
        postprocessors = self.postprocessors()
        if postprocessors:
            opts['postprocessors'] = postprocessors
        return opts


class AudioProfile(Profile):
    """Audio files; converted if a codec is set."""
    folder_setting = 'audio_path'
    quality = '0'                    # '0' is the best quality FFmpeg offers

    def postprocessors(self) -> list:
        """Conversion first, so the tags are written to the converted file."""
        steps = super().postprocessors()
        if self.codec:
            steps.insert(0, {'key': 'FFmpegExtractAudio', 'preferredcodec': self.codec,
                             'preferredquality': self.quality})
        return steps


class Mp3Profile(AudioProfile):
    """Quick mode 'MP3'."""
    format = 'bestaudio/best'
    codec = 'mp3'

    def __init__(self, cfg: dict, bitrate: str = '0'):
        super().__init__(cfg)
        self.quality = bitrate


class OpusProfile(AudioProfile):
    """Quick mode 'Opus'; the source is taken as is if it already is Opus."""
    format = ('bestaudio[ext=webm][acodec=opus]/bestaudio[acodec=opus]'
              '/bestaudio/best')
    codec = 'opus'

    def __init__(self, cfg: dict, bitrate: str = '0'):
        super().__init__(cfg)        # always best quality, the bitrate is ignored


class SelectedAudio(AudioProfile):
    """One audio stream chosen by the user, kept as is or converted."""

    def __init__(self, cfg: dict, audio_id: str):
        super().__init__(cfg)
        self.format = audio_id
        if cfg['audio_format'] in ('mp3', 'opus'):
            self.codec = cfg['audio_format']
            self.quality = cfg['mp3_bitrate'] if self.codec == 'mp3' else '0'
        else:                        # keep the original stream untouched
            self.wants_cover = False


class VideoProfile(Profile):
    """Video files."""
    folder_setting = 'video_path'
    container = None                 # None: yt-dlp decides

    def __init__(self, cfg: dict, bitrate: str = '0'):
        super().__init__(cfg)        # videos have no bitrate setting

    def options(self, folder: str = None) -> dict:
        """Adds the container the streams are merged into."""
        opts = super().options(folder)
        if self.container:
            opts['merge_output_format'] = self.container
        return opts


class Mp4M4aProfile(VideoProfile):
    """Quick mode 'MP4 + M4A' (H.264 preferred)."""
    format = ('bestvideo[ext=mp4][vcodec^=avc]+bestaudio[ext=m4a]'
              '/bestvideo[ext=mp4]+bestaudio[ext=m4a]'
              '/bestvideo[ext=mp4]+bestaudio/best')
    container = 'mp4'


class Mp4Profile(VideoProfile):
    """Quick mode 'MP4'; the video format setting can force a container."""
    format = ('bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo[ext=mp4]+bestaudio'
              '/bestvideo+bestaudio/best')

    def __init__(self, cfg: dict, bitrate: str = '0'):
        super().__init__(cfg)
        if cfg['video_format'] != 'original':
            self.container = 'mkv' if cfg['video_format'] == 'mkv' else 'mp4'


class BestProfile(VideoProfile):
    """Quick mode 'best quality'."""
    format = 'bestvideo+bestaudio/best'
    container = 'mkv'


class SelectedStreams(VideoProfile):
    """A video stream chosen by the user, optionally with an audio stream."""

    def __init__(self, cfg: dict, video_id: str, audio_id: str = None):
        super().__init__(cfg)
        self.format = f'{video_id}+{audio_id}' if audio_id else video_id
        if cfg['video_format'] in ('mkv', 'mp4'):
            self.container = cfg['video_format']


# The quick download modes offered by the GUI.
MODES = {'audio_mp3': Mp3Profile, 'audio_opus': OpusProfile,
         'video_mp4_m4a': Mp4M4aProfile, 'video_mp4': Mp4Profile, 'video_best': BestProfile}


def for_mode(mode: str, bitrate: str, cfg: dict) -> Profile:
    """Profile of a quick download mode."""
    return MODES[mode](cfg, bitrate)


def for_streams(video_id, audio_id, cfg: dict) -> Profile:
    """Profile for manually chosen stream IDs (at least one is given)."""
    if video_id:
        return SelectedStreams(cfg, video_id, audio_id)
    return SelectedAudio(cfg, audio_id)
