"""Base classes of the user actions. Each command of the GUI is one Job subclass.

    Job                       lane, error handling
      UpdateJob
      UrlJob                  URL list, yt-dlp metadata, playlist access
        AnalyzeJob            info_jobs.py
        PlaylistEditJob       info_jobs.py
        DownloadJob           download_jobs.py
          QuickJob, CustomJob, PlaylistDownloadJob
"""
import logging

from . import config, engine, languages, naming, playlist, profiles, updater, urls
from .protocol import T, emit, pl_status, status

log = logging.getLogger(__name__)


def mode_name(mode: str) -> dict:
    """Translatable name of a quick download mode."""
    return T('mode_' + mode)


class Job:
    """One command running in its own thread."""
    command = None                   # name of the GUI command
    lane = None                      # only one job per lane runs at a time
    error_status = 'status_download_error'
    error_text = 'msg_error_generic'

    def __init__(self, state, control, ask, message: dict):
        self.state, self.control, self.ask, self.message = state, control, ask, message
        self.cfg = state.cfg

    def run(self) -> None:
        """The work of the job."""
        raise NotImplementedError

    def execute(self) -> None:
        """run() with the common handling of errors and cancellation."""
        try:
            self.run()
        except Exception as exc:
            if self.control.cancelled.is_set():
                self.on_cancelled()
            else:
                log.exception('%s failed', self.command)
                status(self.error_status)
                emit('dialog', title=T('title_error'),
                     body=[T(self.error_text, m=str(exc), e=str(exc))])
            emit('progress', percent=0, label='')

    def on_cancelled(self) -> None:
        """Tell the GUI that the job was cancelled."""
        status('status_cancelled')


class UpdateJob(Job):
    """Update the Python packages."""
    command = lane = 'update'

    def run(self) -> None:
        status('status_updating', reset=True)
        if updater.update(self.control, lambda line: emit('log', line=line)):
            status('status_update_done')
            emit('restart_required', msg=T('msg_update_done'))
        else:
            status('status_up_to_date')
            emit('dialog', title=T('title_note'), body=[T('status_up_to_date')])


class UrlJob(Job):
    """A job working on the URLs typed by the user."""
    needs_url = False

    @property
    def urls(self) -> list:
        """The web addresses sent with the command."""
        return [u.strip() for u in self.message.get('urls', []) if u.strip().startswith('http')]

    def run(self) -> None:
        url_list = self.urls
        if self.needs_url and not url_list:
            emit('dialog', title=T('title_error'), body=[T('msg_no_valid_url')])
            return
        self.process(url_list)

    def process(self, url_list: list) -> None:
        """The work of the job, with the filtered URLs."""
        raise NotImplementedError

    # ---- yt-dlp ----------------------------------------------------------
    def extract(self, url: str, **extra) -> dict:
        """Metadata of a URL with the base options."""
        return engine.extract(url, profiles.base_options(self.cfg), self.control, **extra)

    # ---- playlists -------------------------------------------------------
    def fetch_playlist(self, list_id: str) -> tuple:
        """Return (entries, title); ([], "") if the playlist cannot be loaded."""
        try:
            info = self.extract(urls.playlist_url(list_id), extract_flat=True, noplaylist=False)
            return playlist.entries_of(info), info.get('title', '')
        except Exception as exc:
            self.control.check()
            log.warning('Cannot load playlist %s: %s', list_id, exc)
            return [], ''

    def resolve_video(self, url: str, parsed: dict) -> str:
        """Video URL for a 'video in playlist' link."""
        current, list_id = self.state.playlist, parsed['list_id']
        if current and current.entries and urls.parse(current.url)['list_id'] == list_id:
            entries = current.entries
        else:
            cache = self.state.playlist_cache
            if list_id not in cache:
                cache[list_id] = self.fetch_playlist(list_id)[0]
            entries = cache[list_id]
        return playlist.resolve_entry(entries, parsed) or url

    def loaded_playlist(self, url: str = None):
        """The current playlist if it has entries and fits the URL (if one is given)."""
        current = self.state.playlist
        if current and current.entries and (not url or current.contains(url)):
            return current
        return None

    def ask_selection(self, current: playlist.Playlist):
        """Open the selection dialog; return the choice, or None if aborted."""
        stems = {kind: naming.scan_stems(self.cfg[kind + '_path']) for kind in ('audio', 'video')}

        def downloaded(title):
            """Folder kinds ('audio', 'video') that already contain this title."""
            if not title:
                return []
            safe = naming.safe_name(title.strip())
            return [kind for kind, names in stems.items()
                    if any(n == safe or n.startswith(safe + ' (')
                           # one audio file per language: 'Title [de]'
                           or any(n.startswith(f'{safe} [{code}]') for code in languages.LANGUAGES)
                           for n in names)]

        rows = [{'title': e.get('title'), 'duration': e.get('duration'),
                 'unavailable': playlist.is_unavailable(e), 'done': downloaded(e.get('title'))}
                for e in current.entries]
        answer = self.ask('playlist', title=current.title, entries=rows,
                          mode=self.cfg['playlist_mode'], bitrate=self.cfg['playlist_bitrate'],
                          checked=current.checked,
                          languages=(current.selection or {}).get('languages'))
        if not answer:
            return None
        current.checked = answer.get('checked')
        if not answer.get('ok'):
            return None
        return {k: answer.get(k) for k in ('indices', 'mode', 'bitrate', 'languages')}

    def save_playlist_choice(self, mode: str, bitrate: str) -> None:
        """Remember mode and bitrate for the next playlist."""
        self.cfg.update(playlist_mode=mode, playlist_bitrate=bitrate)
        config.save(self.cfg)


class PlaylistCancelMixin:
    """Jobs of the playlist section also reset its status line."""

    def on_cancelled(self) -> None:
        super().on_cancelled()
        pl_status('pl_status_none')


