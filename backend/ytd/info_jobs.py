"""Jobs that only read information: analysis and playlist editor."""
from . import engine, formats, playlist, profiles, tracks, urls
from .jobs import PlaylistCancelMixin, UrlJob, mode_name
from .protocol import T, dialog, emit, pl_status, status


def preset_of(cfg: dict, info: dict) -> dict:
    """What the template would pick for this video."""
    selection = tracks.resolve(tracks.Wish.from_config(cfg), info)
    return {'audio': selection.audio, 'default_audio': selection.default_audio,
            'subs': [t['id'] for t in selection.subs], 'default_sub': selection.default_sub,
            'missing_audio': selection.missing_audio, 'missing_subs': selection.missing_subs}


class AnalyzeJob(UrlJob):
    """Show the streams or the playlist information of the first URL."""
    command, lane = 'analyze', 'info'
    needs_url = True
    error_status = 'status_analysis_error'
    error_text = 'msg_analysis_error'

    def extract(self, url: str, **extra) -> dict:
        """Also list dubbed audio tracks and translated subtitles."""
        options = profiles.base_options(self.cfg)
        options.update(writesubtitles=True, writeautomaticsub=True,
                       extractor_args=profiles.MULTILANG_ARGS)
        return engine.extract(url, options, self.control, **extra)

    def language_data(self, info: dict) -> dict:
        """Tracks of the video for the GUI; kept to redo the preset after a settings change."""
        self.state.analyzed = info
        return {'tracks': {'audio': tracks.audio_tracks(info), 'subs': tracks.subtitle_tracks(info)},
                'preset': preset_of(self.cfg, info)}

    def process(self, url_list: list) -> None:
        url = url_list[0]
        parsed = urls.parse(url)
        status('status_analyzing', reset=True)
        if parsed['is_video_in_playlist']:
            self._video_in_playlist(url, parsed)
            return
        info = self.extract(url, extract_flat=True)
        if info.get('_type') == 'playlist':
            self._playlist(url, info)
        else:
            self._video(url, info)

    def _video_in_playlist(self, url: str, parsed: dict) -> None:
        """Streams of the video plus the playlist it belongs to."""
        entries, title = self.fetch_playlist(parsed['list_id'])
        info = self.extract(playlist.resolve_entry(entries, parsed) or url, noplaylist=True)
        video, audio = formats.split(info)
        loaded = playlist.Playlist(entries, title, url)
        if entries:
            self.state.playlist = loaded
        done, total = loaded.usable_count, len(entries)
        header = [T('video_title_bar', t=info.get('title', '')),
                  T('video_title_index_hint', idx=parsed['index']) if parsed['index'] else '',
                  T('video_title_with_playlist', t=title) if title else '']
        emit('analysis', title=header, video=video, audio=audio, open=['adv', 'pl'],
             **self.language_data(info))
        if total:
            pl_status('pl_status_loaded', t=title, done=done, total=total)
        else:
            pl_status('pl_status_load_failed')
        status('status_analysis_done_pl', vc=len(video), ac=len(audio),
               pl=T('status_analysis_done_pl_suffix', done=done, total=total) if total else '')

    def _playlist(self, url: str, info: dict) -> None:
        """Summary of a playlist."""
        loaded = playlist.Playlist(playlist.entries_of(info), info.get('title', ''), url)
        self.state.playlist = loaded
        counts = {'done': loaded.usable_count, 'total': len(loaded.entries)}
        emit('analysis', title=[T('pl_title_bar', t=loaded.title, **counts)],
             playlist=True, open=['pl'])
        pl_status('pl_status_loaded', t=loaded.title, **counts)
        status('status_playlist_detected', **counts)

    def _video(self, url: str, info: dict) -> None:
        """Streams of a single video."""
        # A single video is already complete here. Asking again would cost a second
        # round of YouTube requests and JavaScript challenges.
        if not info.get('formats'):
            info = self.extract(url, noplaylist=True)
        video, audio = formats.split(info)
        emit('analysis', title=[T('video_title_bar', t=info.get('title', ''))],
             video=video, audio=audio, open=['adv'], **self.language_data(info))
        status('status_analysis_done_vfa', vc=len(video), ac=len(audio))


class PlaylistEditJob(PlaylistCancelMixin, UrlJob):
    """Load the playlist if necessary and let the user select entries."""
    command, lane = 'playlist_edit', 'info'

    def process(self, url_list: list) -> None:
        pl_status('pl_status_preparing')
        url = url_list[0] if url_list else None
        current = self.loaded_playlist(url)
        if current:
            status('status_playlist_cached', t=current.title or T('pl_title_unknown'),
                   n=len(current.entries))
        else:
            current = self._load(url)
            if not current:
                return
        title, total = current.title or T('pl_title_unknown'), len(current.entries)
        pl_status('pl_status_choose', t=title, n=total)
        status('status_playlist_with_n', t=title, n=total)
        choice = self.ask_selection(current)
        if choice is None:
            pl_status('pl_status_edit_cancelled', n=total)
            status('status_cancelled')
            return
        self.save_playlist_choice(choice['mode'], choice['bitrate'])
        current.selection = choice
        count = len(choice['indices'])
        pl_status('pl_status_ready', t=title, n=count, total=total, mode=mode_name(choice['mode']))
        status('status_playlist_ready_n', n=count)

    def _load(self, url: str):
        """Fetch the playlist of the URL; on failure report why and return None."""
        self.state.playlist = None
        if not url:
            pl_status('pl_status_none')
            dialog('title_no_url', T('msg_no_playlist_url'))
            return None
        parsed = urls.parse(url)
        target = urls.playlist_url(parsed['list_id']) if parsed['is_video_in_playlist'] else url
        status('status_playlist_loading', reset=True)
        pl_status('pl_status_loading_info')
        try:
            info = self.extract(target, extract_flat=True, noplaylist=False)
        except Exception as exc:
            self.control.check()
            pl_status('pl_status_error')
            status('status_load_error')
            dialog('title_error', T('msg_playlist_unavailable', m=str(exc)))
            return None
        if info.get('_type') != 'playlist':
            pl_status('pl_status_none_detected')
            status('status_playlist_none_detected')
            dialog('title_no_playlist', T('msg_not_a_playlist'))
            return None
        entries = playlist.entries_of(info)
        if not entries:
            pl_status('pl_status_empty')
            dialog('title_empty', T('msg_playlist_empty'))
            return None
        self.state.playlist = playlist.Playlist(entries, info.get('title', ''), url)
        return self.state.playlist
