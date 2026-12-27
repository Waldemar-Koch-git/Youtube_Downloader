"""The three ways to download: quick modes, chosen streams, playlist selection."""
import os

from . import engine, playlist, profiles, tracks, urls
from .jobs import PlaylistCancelMixin, UrlJob, mode_name
from .protocol import T, dialog, emit, pl_status, status


class DownloadJob(UrlJob):
    """Base class: run batches and report the result.

    Subclasses change what happens after a failed download by overriding on_error();
    the default is to skip the URL.
    """
    lane = 'download'
    wish = None                      # tracks.Wish; None: original audio only

    def resolve_url(self, url: str) -> str:
        """Last chance to change a URL before it is downloaded."""
        return url

    def on_error(self, url: str, exc: Exception) -> bool:
        """React to a failed download; False stops the batch."""
        status('status_skipped', u=url[:60])
        return True

    def download(self, url_list: list, profile, prefix, folder: str = None,
                 summary=None) -> bool:
        """Download a batch and report it; return True if cancelled.

        'summary' is an extra line of the success dialog. Without it a single
        download is named.
        """
        folder = folder or profile.folder
        result = engine.Batch(self, profile, folder, prefix, self.wish).run(url_list)
        if summary is None and len(result.titles) == 1:
            summary = T('msg_download_success_single', title=result.titles[0])
        self.report(result, folder, summary)
        return result.cancelled

    def download_mode(self, url_list: list, mode: str, bitrate: str, prefix) -> bool:
        """Announce and run a batch in a quick mode; return True if cancelled."""
        status('status_download_starting', reset=True, n=len(url_list))
        return self.download(url_list, profiles.for_mode(mode, bitrate, self.cfg), prefix)

    def report(self, result: engine.BatchResult, folder: str, summary=None) -> None:
        """Show the final status and, if anything was loaded, a summary dialog."""
        status('status_download_cancelled' if result.cancelled else
               'status_download_done' if result.titles else 'status_download_none')
        emit('progress', percent=0, label='')
        if not result.titles:
            return
        body = [T('msg_download_success', n=len(result.titles),
                  extra=T('msg_download_cancelled_hint') if result.cancelled else '')]
        if result.skipped:
            body.append(T('msg_download_skipped_hint', n=len(result.skipped)))
        if summary:
            body.append(summary)
        body += note_texts(result.notes)
        show = self.cfg['open_folder']
        files = [os.path.abspath(p) for p in result.files if os.path.isfile(p)] if show else []
        dialog('title_success', *body, folder=os.path.abspath(folder) if show else None,
               files=files)


def _language_list(codes) -> list:
    """Language names, rendered by the GUI."""
    result = []
    for code in sorted(codes):
        result += [', ', T('lang_original') if code == tracks.ORIGINAL else {'lang': code}]
    return result[1:]


def note_texts(notes: dict) -> list:
    """The hints of a batch for the success dialog."""
    texts = []
    for hint in ('missing_audio', 'missing_subs', 'failed_subs'):
        if hint in notes:
            texts.append(T(f'note_{hint}', langs=_language_list(notes[hint])))
    if 'audio_no_subs' in notes:
        texts.append(T('note_audio_no_subs'))
    if 'compat' in notes:
        texts.append(T('note_compat', codec=', '.join(sorted(notes['compat']))))
    # one paragraph per hint
    return [['\n', text] for text in texts]


class CustomJob(DownloadJob):
    """Download with the video/audio streams chosen by the user."""
    command = 'custom'
    needs_url = True

    def process(self, url_list: list) -> None:
        video_id, audio_id = self.message.get('video_id'), self.message.get('audio_id')
        if not video_id and not audio_id:
            dialog('title_error', T('msg_need_single_url_stream'))
            return
        profile = profiles.for_streams(video_id, audio_id, self.cfg)
        choice = self.message.get('languages')
        if choice:
            self.wish = tracks.Wish.from_message(choice, self.cfg)
            if not audio_id:
                self.wish.audio = []             # "ignore audio"
        status('status_download_running', reset=True)
        self.download(url_list, profile, T('hook_loading_generic'))

    def resolve_url(self, url: str) -> str:
        parsed = urls.parse(url)
        return self.resolve_video(url, parsed) if parsed['is_video_in_playlist'] else url

    def on_error(self, url: str, exc: Exception) -> bool:
        """Show the reason."""
        emit('dialog', title=T('title_error'), body=[T('msg_error_generic', e=str(exc))])
        return True


class PlaylistDownloadJob(PlaylistCancelMixin, DownloadJob):
    """Download the selected entries of the loaded playlist."""
    command = 'playlist_download'

    def process(self, url_list: list) -> None:
        current = self.loaded_playlist(url_list[0] if url_list else None)
        if not current:
            dialog('title_no_playlist', T('msg_need_playlist_analyze'))
            return
        choice = current.selection or self.ask_selection(current)
        if choice is None:
            status('status_cancelled')
            return
        chosen = [playlist.entry_url(current.entries[i]) for i in choice['indices']]
        if not chosen:
            dialog('title_empty', T('msg_no_urls_to_download'))
            return
        self.state.playlist = None
        if choice.get('languages'):
            self.wish = tracks.Wish.from_message(choice['languages'], self.cfg)
        pl_status('pl_status_downloading')
        try:
            self.download_mode(chosen, choice['mode'], choice['bitrate'],
                               mode_name(choice['mode']))
        finally:
            pl_status('pl_status_none')

    def on_error(self, url: str, exc: Exception) -> bool:
        """Ask whether to continue."""
        return bool(self.ask('continue', url=url, error=str(exc)))


class QuickJob(DownloadJob):
    """Quick download of single videos, playlists and channels."""
    command = 'quick'
    needs_url = True

    def process(self, url_list: list) -> None:
        mode, bitrate = self.message['mode'], '0'
        prefix = T('qd_loading_' + mode)
        status('status_urls_checking', reset=True)
        if len(url_list) > 1:
            answer = self.ask('multiurl', urls=url_list, mode=mode, bitrate=bitrate)
            if not answer:
                status('status_cancelled')
                return
            url_list, mode, bitrate = answer['urls'], answer['mode'], answer['bitrate']
            prefix = mode_name(mode)
        self.settings = (mode, bitrate, prefix)     # used by every batch of this job
        if self.cfg.get('quick_use_prefs'):
            self.wish = tracks.Wish.from_config(self.cfg)

        if len(url_list) == 1 and self.loaded_playlist(url_list[0]):
            self._from_loaded_playlist(url_list[0])
        else:
            self._from_links(url_list)

    def on_error(self, url: str, exc: Exception) -> bool:
        """Single videos are not checked beforehand, so report the reason here."""
        if urls.is_single_video(url):
            dialog('title_error', T('msg_url_unavailable', u=url, e=str(exc)))
        return super().on_error(url, exc)

    def _batch(self, url_list: list) -> bool:
        """Download with the chosen mode; return True if cancelled."""
        return self.download_mode(url_list, *self.settings)

    def _from_loaded_playlist(self, url: str) -> None:
        """The link belongs to the loaded playlist: no need to read it again."""
        current, parsed = self.state.playlist, urls.parse(url)
        if parsed['index'] is not None:
            status('status_video_from_playlist', reset=True, idx=parsed['index'])
            self._batch([playlist.resolve_entry(current.entries, parsed) or url])
            return
        usable = playlist.usable_urls(current.entries)
        if not usable:
            status('status_playlist_none_downloadable')
            return
        status('status_playlist_loading_n', reset=True, t=current.title or url,
               n=len(usable), tot=len(current.entries))
        self._batch(usable)

    def _from_links(self, url_list: list) -> None:
        """Collect video URLs; each channel is downloaded on its own, in order."""
        pending, handled_channel, had_error = [], False, False
        for url in url_list:
            self.control.check()
            parsed = urls.parse(url)
            if parsed['is_video_in_playlist']:
                pending.append(self.resolve_video(url, parsed))
            elif urls.is_channel(url):
                if pending:
                    if self._batch(pending):
                        return
                    pending = []
                name = urls.channel_name(url)
                status('status_channel_analyzing', reset=True, n=name)
                info = self._read_link(url, 'msg_channel_unavailable', noplaylist=False)
                if info is None:
                    had_error = True
                    continue
                handled_channel = True
                if self._download_channel(name, info):
                    return
            elif urls.is_single_video(url):
                pending.append(url)     # the download reads the metadata itself
            else:
                info = self._read_link(url, 'msg_url_unavailable', noplaylist=False)
                if info is None:
                    had_error = True
                elif info.get('_type') == 'playlist':
                    pending.extend(self._playlist_urls(url, info))
                else:
                    pending.append(url)
        if pending:
            self._batch(pending)
        elif had_error:
            status('status_load_error')
        elif not handled_channel:
            status('msg_no_urls_to_download')

    def _read_link(self, url: str, error_key: str, **extra):
        """Flat metadata of a link, or None after reporting why it is unavailable."""
        try:
            return self.extract(url, extract_flat=True, **extra)
        except Exception as exc:
            self.control.check()
            dialog('title_error', T(error_key, u=url, e=str(exc)))
            return None

    def _playlist_urls(self, url: str, info: dict) -> list:
        """Downloadable videos of a playlist link."""
        entries = playlist.entries_of(info)
        usable = playlist.usable_urls(entries)
        if entries:
            status('status_playlist_loading_dl', reset=True, t=info.get('title', url),
                   n=len(usable))
        return usable

    def _download_channel(self, name: str, info: dict) -> bool:
        """Download all videos of a channel into its own folder; True if cancelled."""
        videos = playlist.usable_urls(playlist.deduplicate(playlist.flatten_channel(info)))
        if not videos:
            status('status_channel_none', n=name)
            return False
        status('status_channel_loading', reset=True, nm=name, n=len(videos))
        mode, bitrate, prefix = self.settings
        profile = profiles.for_mode(mode, bitrate, self.cfg)
        folder = os.path.join(profile.folder, name)
        return self.download(videos, profile, prefix, folder=folder,
                             summary=T('msg_download_success_folder', folder=folder))
