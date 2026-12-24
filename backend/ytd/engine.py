"""Runs a list of URLs through yt-dlp."""
import logging
import os
import time

import yt_dlp

from . import media, naming, urls
from .protocol import T, emit

log = logging.getLogger(__name__)


def extract(url: str, opts: dict, control, **extra) -> dict:
    """Fetch the metadata of a URL without downloading it."""
    control.check()
    with yt_dlp.YoutubeDL({**opts, **extra}) as ydl:
        info = ydl.extract_info(url, download=False)
    control.check()
    return info or {}


def _with_unique_name(url: str, opts: dict, dest: str, known: set, control) -> dict:
    """Reads the title first and fixes a collision-free output name."""
    probe = {k: v for k, v in opts.items()
             if k not in ('postprocessors', 'postprocessor_hooks', 'progress_hooks')}
    try:
        info = extract(url, probe, control, extract_flat=False, skip_download=True,
                       quiet=True, no_warnings=True)
    except yt_dlp.utils.DownloadCancelled:
        raise
    except Exception as exc:
        log.warning('Cannot read video metadata for %s: %s', url, exc)
        return opts
    title = info.get('title') or info.get('id')
    if not title:
        return opts
    ext = info.get('ext', 'mp3')
    converts = next((p for p in opts.get('postprocessors', [])
                     if p['key'] == 'FFmpegExtractAudio'), None)
    if converts:
        ext = converts.get('preferredcodec') or ext
    path = naming.unique_path(os.path.join(dest, f'{naming.safe_name(title)}.{ext}'), known)
    new = dict(opts)
    new['outtmpl'] = naming.escape_template(os.path.splitext(path)[0]) + '.%(ext)s'
    source = info.get('webpage_url') or info.get('url')
    if converts and source:
        new['postprocessor_args'] = {'ExtractAudio': ['-metadata', f'comment={source}']}
    return new


def _hooks(control, result: list, prefix, index: int, total: int):
    """Create the yt-dlp hooks; result[0] receives the path of the output file."""
    last = [0.0]

    def progress(d):
        """Report progress, at most every 0.15 s while downloading."""
        control.check()
        if d['status'] == 'finished':
            result[0] = result[0] or d.get('filename') or d.get('tmpfilename')
            emit('progress', percent=(index + 1) / total * 100,
                 label=f'{(index + 1) / total * 100:.0f} %')
            return
        if d['status'] != 'downloading' or time.monotonic() - last[0] < 0.15:
            return
        last[0] = time.monotonic()
        size = d.get('total_bytes') or d.get('total_bytes_estimate') or 0
        speed = d.get('speed') or 0
        status = [prefix, f' ({index + 1}/{total})' if total > 1 else '',
                  f'  •  {speed / 1048576:.1f} MB/s' if speed else '']
        if size:
            item = min(100.0, d.get('downloaded_bytes', 0) / size * 100)
            emit('progress', percent=(index * 100 + item) / total, status=status,
                 label=f'{index + 1}/{total}' if total > 1 else f'{item:.0f} %')
        else:
            emit('progress', percent=None, status=status)

    def post(d):
        """Remember the file path after each post-processing step."""
        control.check()
        path = (d.get('info_dict') or {}).get('filepath')
        if d.get('status') == 'finished' and path:
            result[0] = path

    return progress, post


def _embed(opts: dict, path: str, control) -> None:
    """Embed the cover ourselves if options.py marked this file type."""
    ext = os.path.splitext(path)[1].lower()
    key = {'.opus': '_opus_embed_ffmpeg', '.mp3': '_mp3_embed_ffmpeg'}.get(ext, '_video_embed_ffmpeg')
    if opts.get(key):
        media.embed_thumbnail(path, opts[key], control)


# YouTube sometimes returns an incomplete format list, and on Windows the cleanup of
# yt-dlp's temporary cookie folder can fail. Both usually work on a second attempt.
_TRANSIENT = ('Requested format is not available', 'WinError 145')


def _download(url: str, opts: dict, control) -> dict:
    """Download one URL; transient errors get a second attempt."""
    for attempt in (1, 2):
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                return ydl.extract_info(url)
        except Exception as exc:
            control.check()
            if attempt == 2 or not any(text in str(exc) for text in _TRANSIENT):
                raise
            log.warning('Retrying %s after: %s', url, exc)
            time.sleep(2)


def batch(job, url_list, base_opts, dest, prefix, error_policy='ask', resolve_indices=False):
    """error_policy: 'skip' | 'show' | 'ask'. Returns (titles, skipped, cancelled)."""
    control, done, skipped = job.control, [], []
    total = len(url_list)
    os.makedirs(dest, exist_ok=True)
    known = naming.scan_stems(dest)
    job.files = []   # every file of this batch, to select them in the file manager
    for i, url in enumerate(url_list):
        try:
            control.check()
            if resolve_indices:
                parsed = urls.parse(url)
                if parsed['is_video_in_playlist']:
                    url = urls.resolve_entry(job.playlist_entries(parsed['list_id']), parsed) or url
            opts = dict(base_opts)
            if urls.is_single_video(url):
                opts['noplaylist'] = True
            emit('status', msg=T('status_download_n_of_t', i=i + 1, t=total) if total > 1
                 else T('status_download_running'))
            opts = _with_unique_name(url, opts, dest, known, control)
            result = [None]
            progress, post = _hooks(control, result, prefix, i, total)
            opts.update(progress_hooks=[progress], postprocessor_hooks=[post], no_overwrites=False)
            info = _download(url, opts, control)
            control.check()
            path = result[0]
            if path:
                known.add(os.path.splitext(os.path.basename(path))[0])
                _embed(opts, path, control)
                job.files.append(path)
            done.append((info or {}).get('title', url))
        except Exception as exc:
            if control.cancelled.is_set():
                break
            skipped.append(url)
            log.warning('Download failed for %s: %s', url, exc)
            if error_policy == 'skip':
                emit('status', msg=T('status_skipped', u=url[:60]))
            elif error_policy == 'show':
                emit('dialog', title=T('title_error'), body=[T('msg_error_generic', e=str(exc))])
            elif not job.ask('continue', url=url, error=str(exc)):
                control.cancel()
                break
    return done, skipped, control.cancelled.is_set()
