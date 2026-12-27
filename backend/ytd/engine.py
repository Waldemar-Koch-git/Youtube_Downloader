"""Runs a list of URLs through yt-dlp."""
import logging
import os
import threading
import time
from dataclasses import dataclass, field

import yt_dlp

from . import covers, mux, naming, profiles, tracks, urls
from .protocol import emit, status

log = logging.getLogger(__name__)

# YouTube sometimes returns an incomplete format list, and on Windows the cleanup of
# yt-dlp's temporary cookie folder can fail. Both usually work on a second attempt.
_TRANSIENT = ('Requested format is not available', 'WinError 145')


def extract(url: str, opts: dict, control, **extra) -> dict:
    """Fetch the metadata of a URL without downloading it."""
    control.check()
    with yt_dlp.YoutubeDL({**opts, **extra}) as ydl:
        info = ydl.extract_info(url, download=False)
    control.check()
    return info or {}


@dataclass
class BatchResult:
    """Outcome of a batch."""
    titles: list = field(default_factory=list)     # successfully downloaded
    skipped: list = field(default_factory=list)    # failed URLs
    files: list = field(default_factory=list)      # to select them in the file manager
    cancelled: bool = False
    notes: dict = field(default_factory=dict)      # hint -> set of language codes / codecs


class TrackStep(yt_dlp.postprocessor.PostProcessor):
    """Applies the language wish to the video's metadata before the formats are chosen."""

    def __init__(self, profile, wish: tracks.Wish):
        super().__init__()
        self.profile, self.wish = profile, wish
        self.selection, self.info = None, {}

    def run(self, info: dict) -> tuple:
        """Decide on the tracks; subtitles are fetched later, so a failure is harmless."""
        self.selection = tracks.resolve(self.wish, info)
        self.info = {k: info.get(k) for k in ('subtitles', 'automatic_captions', 'http_headers')}
        info['requested_subtitles'] = None
        if self.profile.is_video and len(self.selection.audio) > 1:
            self._downloader.params['merge_output_format'] = 'mkv'
        return [], info

    def select(self, ctx: dict):
        """The 'format' option of yt-dlp."""
        codes = self.selection.audio if self.selection else ['']
        return self.profile.select(self._downloader, ctx, codes)

    @property
    def one_file_per_language(self) -> bool:
        """Audio download with several tracks?"""
        return bool(not self.profile.is_video and self.selection and len(self.selection.audio) > 1)


class UniqueName(yt_dlp.postprocessor.PostProcessor):
    """Fixes a collision-free output name once yt-dlp knows title and format.

    Runs as yt-dlp's 'video' step, right before the file name is built, so the
    metadata has to be requested only once per download.
    """

    def __init__(self, folder: str, codec: str, known: set, track_step: TrackStep = None):
        super().__init__()
        self.folder, self.codec, self.known = folder, codec, known
        self.track_step = track_step
        self.templates = {}          # video ID (+ language) -> template, for a second attempt

    def run(self, info: dict) -> tuple:
        """Set the output template (and the source comment) for this video."""
        title = info.get('title') or info.get('id')
        if not title:
            return [], info
        key, suffix = info.get('id') or title, ''
        if self.track_step and self.track_step.one_file_per_language:
            suffix = f" [{tracks.language_of(info)}]"
            key += suffix
        if key not in self.templates:
            ext = self.codec or info.get('ext', 'mp3')
            path = naming.unique_path(
                os.path.join(self.folder, f'{naming.safe_name(title)}{suffix}.{ext}'), self.known)
            self.templates[key] = (naming.escape_template(os.path.splitext(path)[0])
                                   + '.%(ext)s')
        params = self._downloader.params
        params['outtmpl']['default'] = self.templates[key]
        source = info.get('webpage_url') or info.get('url')
        if self.codec and source:
            params['postprocessor_args'] = {'ExtractAudio': ['-metadata', f'comment={source}']}
        return [], info


class Item:
    """One URL of a batch; its yt-dlp hooks report progress and find the output file."""

    def __init__(self, control, prefix, index: int, total: int, downloaded=lambda: None):
        self.control, self.prefix = control, prefix
        self.downloaded = downloaded     # called once the network part is over
        self.index, self.total = index, total
        self.path = None
        self.files = {}                  # final path -> language key of the file
        self._last = 0.0

    def progress(self, d: dict) -> None:
        """Report progress, at most every 0.15 s while downloading."""
        self.control.check()
        if d['status'] == 'finished':
            self.path = self.path or d.get('filename') or d.get('tmpfilename')
            percent = (self.index + 1) / self.total * 100
            emit('progress', percent=percent, label=f'{percent:.0f} %')
            return
        if d['status'] != 'downloading' or time.monotonic() - self._last < 0.15:
            return
        self._last = time.monotonic()
        number = f'{self.index + 1}/{self.total}'
        size = d.get('total_bytes') or d.get('total_bytes_estimate') or 0
        speed = d.get('speed') or 0
        text = [self.prefix, f' ({number})' if self.total > 1 else '',
                f'  •  {speed / 1048576:.1f} MB/s' if speed else '']
        if not size:
            emit('progress', percent=None, status=text)
            return
        item = min(100.0, d.get('downloaded_bytes', 0) / size * 100)
        emit('progress', percent=(self.index * 100 + item) / self.total, status=text,
             label=number if self.total > 1 else f'{item:.0f} %')

    def postprocessed(self, d: dict) -> None:
        """Remember the file path after each post-processing step."""
        self.control.check()
        # TrackStep and UniqueName run before the download, all other steps after it.
        if d.get('status') == 'started' and d.get('postprocessor') not in ('UniqueName', 'Track'):
            self.downloaded()
        info = d.get('info_dict') or {}
        path = info.get('filepath')
        if d.get('status') == 'finished' and path:
            self.path = path
            if d.get('postprocessor') == 'MoveFiles':
                self.files[path] = tracks.language_of(info)


class Batch:
    """Downloads URLs with one profile into one folder.

    The job that owns the batch decides how a URL is resolved and what happens after
    a failed download (job.resolve_url, job.on_error).
    """

    def __init__(self, job, profile, folder: str, prefix, wish: tracks.Wish = None):
        self.job, self.control = job, job.control
        self.profile, self.folder, self.prefix = profile, folder, prefix
        self.wish = wish or tracks.Wish.original_only()
        self.options = profile.options(folder)
        if self.wish.beyond_original:
            self.options['extractor_args'] = profiles.MULTILANG_ARGS
        if self.wish.subs or self.wish.subs_original:
            # Makes yt-dlp list the translated subtitles; TrackStep stops its own download.
            self.options.update(writesubtitles=True, writeautomaticsub=True)
        self.known = set()
        self.notes, self.notes_lock = {}, threading.Lock()

    def run(self, url_list: list) -> BatchResult:
        """Download all URLs; a failed one does not stop the others.

        Only one URL is downloaded at a time (YouTube limits the request rate), but the
        next download starts while the previous file is still being converted.
        """
        os.makedirs(self.folder, exist_ok=True)
        self.known = naming.scan_stems(self.folder)
        outcomes = [None] * len(url_list)    # (succeeded, path or URL, title)
        network = threading.Lock()           # held while a URL is being downloaded
        workers = threading.Semaphore(2)     # one downloading, one converting
        stop, threads = threading.Event(), []
        for index, url in enumerate(url_list):
            workers.acquire()
            network.acquire()                # taken here, so the order is kept
            if stop.is_set() or self.control.cancelled.is_set():
                network.release()
                break
            thread = threading.Thread(
                target=self._work, daemon=True,
                args=(index, url, outcomes, network, workers, stop))
            threads.append(thread)
            thread.start()
        for thread in threads:
            thread.join()
        result = BatchResult(cancelled=stop.is_set() or self.control.cancelled.is_set(),
                             notes=self.notes)
        for succeeded, value, title in filter(None, outcomes):
            if not succeeded:
                result.skipped.append(value)
                continue
            if value:
                result.files.append(value)
            result.titles.append(title)
        return result

    def _work(self, index, url, outcomes, network, workers, stop) -> None:
        """Thread body for one URL."""
        self.control.bind()
        pending = [network]

        def downloaded():
            """Let the next download start (only the first call counts)."""
            if pending:
                pending.pop().release()

        try:
            self.control.check()
            url = self.job.resolve_url(url)
            item = Item(self.control, self.prefix, index, len(outcomes), downloaded)
            title = self._download_item(url, item)
            outcomes[index] = (True, item.path, title)
        except Exception as exc:
            if self.control.cancelled.is_set():
                return
            outcomes[index] = (False, url, None)
            log.warning('Download failed for %s: %s', url, exc)
            try:
                # A file that is still being converted is finished in any case.
                if not self.job.on_error(url, exc):
                    stop.set()
            except yt_dlp.utils.DownloadCancelled:
                pass
        finally:
            downloaded()
            workers.release()

    def _download_item(self, url: str, item: Item) -> str:
        """Download one URL and embed its cover; returns the title."""
        opts = dict(self.options)
        if urls.is_single_video(url):
            opts['noplaylist'] = True
        if item.total > 1:
            status('status_download_n_of_t', i=item.index + 1, t=item.total)
        else:
            status('status_download_running')
        opts.update(progress_hooks=[item.progress], postprocessor_hooks=[item.postprocessed],
                    no_overwrites=False)
        track_step = TrackStep(self.profile, self.wish)
        naming_step = UniqueName(self.folder, self.profile.codec, self.known, track_step)
        opts.update(format=track_step.select, allow_multiple_audio_streams=True)
        info, subtitles = self._download(url, opts, track_step, naming_step, item)
        self.control.check()
        files = item.files or ({item.path: ''} if item.path else {})
        try:
            for number, (path, code) in enumerate(files.items()):
                path = self._finish(path, code, track_step.selection,
                                    subtitles if not number else [], opts['ffmpeg_location'])
                item.path = path
                self.known.add(os.path.splitext(os.path.basename(path))[0])
                if self.profile.cover:
                    covers.embed_cover(path, opts['ffmpeg_location'], self.control)
        finally:
            for source, _ in subtitles:              # temporary subtitle downloads
                if os.path.isfile(source):
                    os.remove(source)
        self._note_missing(track_step.selection)
        return (info or {}).get('title', url)

    def note(self, hint: str, *values) -> None:
        """Remember something to tell the user after the batch."""
        with self.notes_lock:
            self.notes.setdefault(hint, set()).update(values)

    def _note_missing(self, selection) -> None:
        if not selection:
            return
        if selection.missing_audio:
            self.note('missing_audio', *selection.missing_audio)
        if selection.missing_subs:
            self.note('missing_subs', *selection.missing_subs)

    def _finish(self, path: str, code: str, selection, subtitles: list, ffmpeg: str) -> str:
        """Tracks, conversion, tags and subtitles of one downloaded file."""
        if not selection or not os.path.isfile(path):
            return path
        current = os.path.splitext(path)[1].lower()
        embed = []
        if subtitles:
            if self.wish.sub_mode == 'srt':
                used = set()
                for source, track in subtitles:
                    mux.to_srt(source, mux.srt_name(path, track['code'], used), ffmpeg, self.control)
            elif self.profile.is_video:
                embed = subtitles
            else:
                self.note('audio_no_subs')
        if self.profile.is_video:
            audio = selection.audio
            codec = self.profile.audio_target if audio else None
            several = len(audio) > 1 or bool(embed)
            ext = mux.target_extension(current, self.profile.container, codec, several)
            changed = codec and any(c != codec for c in mux.audio_codecs(path, ffmpeg, self.control))
            default = selection.default_audio
        else:
            audio = [code or (selection.audio or [''])[0]]
            codec, ext, changed, default = None, current, False, audio[0]
            several = len(selection.audio) > 1
        dubbed = bool(audio) and audio != [selection.original]
        if several or changed or dubbed or ext != current:
            path = mux.finalize(path, ffmpeg, self.control, audio=audio, default_audio=default,
                                ext=ext, codec=codec, bitrate=self.profile.cfg.get('mp3_bitrate', '0'),
                                subs=embed, default_sub=selection.default_sub)
        bad = mux.incompatible_codec(path, ffmpeg, self.control)
        if bad:
            self.note('compat', bad)
        return path

    def _fetch_subtitles(self, ydl, info: dict, track_step: TrackStep, item: Item) -> list:
        """Download the chosen subtitles as (file, track); failures only give a hint."""
        selection, result = track_step.selection, []
        if not selection or not selection.subs or not item.files:
            return result
        if not self.profile.is_video and self.wish.sub_mode != 'srt':
            self.note('audio_no_subs')
            return result
        stem = os.path.splitext(next(iter(item.files)))[0]
        for number, track in enumerate(selection.subs):
            self.control.check()
            source = tracks.subtitle_source(track_step.info, track['id'])
            if not source:
                self.note('failed_subs', track['code'])
                continue
            path = f"{stem}_sub{number}.{source['ext']}"
            source.setdefault('http_headers', track_step.info.get('http_headers') or {})
            try:
                ydl.dl(path, source, subtitle=True)
                result.append((path, track))
            except yt_dlp.utils.DownloadCancelled:
                raise
            except Exception as exc:          # e.g. HTTP 429 for translated subtitles
                log.warning('Cannot download subtitles %s: %s', track['id'], exc)
                self.note('failed_subs', track['code'])
        return result

    def _download(self, url: str, opts: dict, track_step: TrackStep, naming_step: UniqueName,
                  item: Item) -> tuple:
        """Download one URL and its subtitles; transient errors get a second attempt."""
        for attempt in (1, 2):
            try:
                item.files.clear()
                with yt_dlp.YoutubeDL(dict(opts)) as ydl:
                    ydl.add_post_processor(track_step, when='pre_process')
                    ydl.add_post_processor(naming_step, when='video')
                    info = ydl.extract_info(url)
                    return info, self._fetch_subtitles(ydl, info, track_step, item)
            except Exception as exc:
                self.control.check()
                if attempt == 2 or not any(text in str(exc) for text in _TRANSIENT):
                    raise
                log.warning('Retrying %s after: %s', url, exc)
                time.sleep(2)
