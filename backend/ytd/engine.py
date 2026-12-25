"""Runs a list of URLs through yt-dlp."""
import logging
import os
import threading
import time
from dataclasses import dataclass, field

import yt_dlp

from . import covers, naming, urls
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


class UniqueName(yt_dlp.postprocessor.PostProcessor):
    """Fixes a collision-free output name once yt-dlp knows title and format.

    Runs as yt-dlp's 'video' step, right before the file name is built, so the
    metadata has to be requested only once per download.
    """

    def __init__(self, folder: str, codec: str, known: set):
        super().__init__()
        self.folder, self.codec, self.known = folder, codec, known
        self.templates = {}          # video ID -> template, kept for a second attempt

    def run(self, info: dict) -> tuple:
        """Set the output template (and the source comment) for this video."""
        title = info.get('title') or info.get('id')
        if not title:
            return [], info
        key = info.get('id') or title
        if key not in self.templates:
            ext = self.codec or info.get('ext', 'mp3')
            path = naming.unique_path(
                os.path.join(self.folder, f'{naming.safe_name(title)}.{ext}'), self.known)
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
        # UniqueName runs before the download, all other steps after it.
        if d.get('status') == 'started' and d.get('postprocessor') != 'UniqueName':
            self.downloaded()
        path = (d.get('info_dict') or {}).get('filepath')
        if d.get('status') == 'finished' and path:
            self.path = path


class Batch:
    """Downloads URLs with one profile into one folder.

    The job that owns the batch decides how a URL is resolved and what happens after
    a failed download (job.resolve_url, job.on_error).
    """

    def __init__(self, job, profile, folder: str, prefix):
        self.job, self.control = job, job.control
        self.profile, self.folder, self.prefix = profile, folder, prefix
        self.options = profile.options(folder)
        self.known = set()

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
        result = BatchResult(cancelled=stop.is_set() or self.control.cancelled.is_set())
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
        naming_step = UniqueName(self.folder, self.profile.codec, self.known)
        info = self._download(url, opts, naming_step)
        self.control.check()
        if item.path:
            self.known.add(os.path.splitext(os.path.basename(item.path))[0])
            if self.profile.cover:
                covers.embed_cover(item.path, opts['ffmpeg_location'], self.control)
        return (info or {}).get('title', url)

    def _download(self, url: str, opts: dict, naming_step: UniqueName) -> dict:
        """Download one URL; transient errors get a second attempt."""
        for attempt in (1, 2):
            try:
                with yt_dlp.YoutubeDL(dict(opts)) as ydl:
                    ydl.add_post_processor(naming_step, when='video')
                    return ydl.extract_info(url)
            except Exception as exc:
                self.control.check()
                if attempt == 2 or not any(text in str(exc) for text in _TRANSIENT):
                    raise
                log.warning('Retrying %s after: %s', url, exc)
                time.sleep(2)
