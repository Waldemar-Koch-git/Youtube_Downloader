"""The user actions: analyze, playlist editor and the three ways to download."""
import logging
import os

from . import config, engine, naming, options, urls
from .protocol import T, emit

log = logging.getLogger(__name__)
MODES = {m: T('mode_' + m) for m in
         ('audio_mp3', 'audio_opus', 'video_mp4_m4a', 'video_mp4', 'video_best')}


def _message(title: str, *body, folder=None, files=()) -> None:
    """Show a dialog with translatable title and body in the GUI."""
    emit('dialog', title=T(title), body=list(body), open_folder=folder, files=list(files))


class Flows:
    """One job. `state` (pending playlist etc.) outlives the job."""

    def __init__(self, state, control, ask):
        self.state, self.control, self.ask = state, control, ask
        self.cfg = state.cfg

    # ---- playlists -------------------------------------------------------
    def _extract(self, url, **extra):
        """engine.extract() with the base options."""
        return engine.extract(url, options.base(self.cfg), self.control, **extra)

    def fetch_playlist(self, list_id):
        """Return (entries, title); ([], "") if the playlist cannot be loaded."""
        try:
            info = self._extract(f'https://www.youtube.com/playlist?list={list_id}',
                                 extract_flat=True, noplaylist=False)
            return urls.deduplicate(list(info.get('entries') or [])), info.get('title', '')
        except Exception as exc:
            self.control.check()
            log.warning('Cannot load playlist %s: %s', list_id, exc)
            return [], ''

    def playlist_entries(self, list_id):
        """Entries of a playlist, from the pending one or the cache if possible."""
        pending = self.state.pending
        if pending and pending.get('list_id') == list_id and pending['entries']:
            return pending['entries']
        cache = self.state.playlist_cache
        if list_id not in cache:
            cache[list_id] = self.fetch_playlist(list_id)[0]
        return cache[list_id]

    def _belongs(self, url) -> bool:
        """Does the URL belong to the currently loaded playlist?"""
        pending = self.state.pending
        if not pending or not pending['entries']:
            return False
        list_id = urls.parse(url)['list_id']
        return bool(list_id and pending.get('list_id') == list_id) or pending.get('url') == url

    def _set_pending(self, entries, title, url):
        """Store a playlist as the currently loaded one, without a selection."""
        self.state.pending = {'entries': entries, 'title': title, 'url': url,
                              'list_id': urls.parse(url)['list_id'] if url else None,
                              'checked': None, 'result': None}

    def _ask_playlist(self, mode, bitrate):
        """Open the selection dialog; return the choice, or None if aborted."""
        pending = self.state.pending
        stems = [(k, naming.scan_stems(self.cfg[k + '_path'])) for k in ('audio', 'video')]

        def downloaded(title):
            """Folder kinds ('audio', 'video') that already contain this title."""
            safe = naming.safe_name((title or '').strip())
            return [kind for kind, names in stems
                    if any(n == safe or n.startswith(safe + ' (') for n in names)] if title else []

        rows = [{'title': e.get('title'), 'duration': e.get('duration'),
                 'unavailable': urls.is_unavailable(e), 'done': downloaded(e.get('title'))}
                for e in pending['entries']]
        answer = self.ask('playlist', title=pending['title'], entries=rows, mode=mode,
                          bitrate=bitrate, checked=pending['checked'])
        if not answer:
            return None
        pending['checked'] = answer.get('checked')
        if not answer.get('ok'):
            return None
        return {k: answer[k] for k in ('indices', 'mode', 'bitrate')}

    # ---- analyze ---------------------------------------------------------
    def analyze(self, url_list):
        """Show streams or playlist information for the first URL."""
        url, p = url_list[0], urls.parse(url_list[0])
        emit('status', msg=T('status_analyzing'), reset=True)
        if p['is_video_in_playlist']:
            entries, pl_title = self.fetch_playlist(p['list_id'])
            full = self._extract(urls.resolve_entry(entries, p) or url, noplaylist=True)
            video, audio = _formats(full)
            count = len(entries)
            usable = sum(not urls.is_unavailable(e) for e in entries)
            if entries:
                self._set_pending(entries, pl_title, url)
            title = [T('video_title_bar', t=full.get('title', '')),
                     T('video_title_index_hint', idx=p['index']) if p['index'] else '',
                     T('video_title_with_playlist', t=pl_title) if pl_title else '']
            emit('analysis', title=title, video=video, audio=audio, open=['adv', 'pl'])
            emit('pl_status', msg=T('pl_status_loaded', t=pl_title, done=usable, total=count)
                 if count else T('pl_status_load_failed'))
            emit('status', msg=T('status_analysis_done_pl', vc=len(video), ac=len(audio),
                                 pl=T('status_analysis_done_pl_suffix', done=usable, total=count)
                                 if count else ''))
            return
        info = self._extract(url, extract_flat=True)
        if info.get('_type') == 'playlist':
            entries = urls.deduplicate(list(info.get('entries') or []))
            count, pl_title = len(entries), info.get('title', '')
            usable = sum(not urls.is_unavailable(e) for e in entries)
            self._set_pending(entries, pl_title, url)
            emit('analysis', title=[T('pl_title_bar', t=pl_title, done=usable, total=count)],
                 playlist=True, open=['pl'])
            emit('pl_status', msg=T('pl_status_loaded', t=pl_title, done=usable, total=count))
            emit('status', msg=T('status_playlist_detected', done=usable, total=count))
            return
        # A single video is already complete here. Asking again would cost a second
        # round of YouTube requests and JavaScript challenges.
        full = info if info.get('formats') else self._extract(url, noplaylist=True)
        video, audio = _formats(full)
        emit('analysis', title=[T('video_title_bar', t=full.get('title', ''))],
             video=video, audio=audio, open=['adv'])
        emit('status', msg=T('status_analysis_done_vfa', vc=len(video), ac=len(audio)))

    # ---- playlist editor -------------------------------------------------
    def playlist_edit(self, url_list):
        """Load the playlist if necessary and let the user select entries."""
        emit('pl_status', msg=T('pl_status_preparing'))
        url = url_list[0] if url_list else None
        pending = self.state.pending
        if pending and pending['entries'] and (not url or self._belongs(url)):
            emit('status', msg=T('status_playlist_cached', t=pending['title'] or T('pl_title_unknown'),
                                 n=len(pending['entries'])))
        else:
            self.state.pending = None
            if not url:
                emit('pl_status', msg=T('pl_status_none'))
                return _message('title_no_url', T('msg_no_playlist_url'))
            p = urls.parse(url)
            target = (f"https://www.youtube.com/playlist?list={p['list_id']}"
                      if p['is_video_in_playlist'] else url)
            emit('status', msg=T('status_playlist_loading'), reset=True)
            emit('pl_status', msg=T('pl_status_loading_info'))
            try:
                info = self._extract(target, extract_flat=True, noplaylist=False)
            except Exception as exc:
                self.control.check()
                emit('pl_status', msg=T('pl_status_error'))
                emit('status', msg=T('status_load_error'))
                return _message('title_error', T('msg_playlist_unavailable', m=str(exc)))
            if info.get('_type') != 'playlist':
                emit('pl_status', msg=T('pl_status_none_detected'))
                emit('status', msg=T('status_playlist_none_detected'))
                return _message('title_no_playlist', T('msg_not_a_playlist'))
            entries = urls.deduplicate(list(info.get('entries') or []))
            if not entries:
                emit('pl_status', msg=T('pl_status_empty'))
                return _message('title_empty', T('msg_playlist_empty'))
            self._set_pending(entries, info.get('title', ''), url)
        pending = self.state.pending
        title, total = pending['title'] or T('pl_title_unknown'), len(pending['entries'])
        emit('pl_status', msg=T('pl_status_choose', t=title, n=total))
        emit('status', msg=T('status_playlist_with_n', t=title, n=total))
        result = self._ask_playlist(self.cfg['playlist_mode'], self.cfg['playlist_bitrate'])
        if result is None:
            emit('pl_status', msg=T('pl_status_edit_cancelled', n=total))
            emit('status', msg=T('status_cancelled'))
            return
        self.cfg.update(playlist_mode=result['mode'], playlist_bitrate=result['bitrate'])
        config.save(self.cfg)
        pending['result'] = result
        count = len(result['indices'])
        emit('pl_status', msg=T('pl_status_ready', t=title, n=count, total=total,
                                mode=MODES[result['mode']]))
        emit('status', msg=T('status_playlist_ready_n', n=count))

    # ---- downloads -------------------------------------------------------
    def playlist_download(self, url_list):
        """Download the selected entries of the loaded playlist."""
        pending = self.state.pending
        if not pending or not pending['entries'] or (url_list and not self._belongs(url_list[0])):
            return _message('title_no_playlist', T('msg_need_playlist_analyze'))
        result = pending['result'] or self._ask_playlist(
            self.cfg['playlist_mode'], self.cfg['playlist_bitrate'])
        if result is None:
            return emit('status', msg=T('status_cancelled'))
        chosen = [urls.entry_url(pending['entries'][i]) for i in result['indices']]
        if not chosen:
            return _message('title_empty', T('msg_no_urls_to_download'))
        self.state.pending = None
        emit('pl_status', msg=T('pl_status_downloading'))
        try:
            self._run(chosen, result['mode'], result['bitrate'], MODES[result['mode']], 'ask')
        finally:
            emit('pl_status', msg=T('pl_status_none'))

    def _downloaded_files(self):
        """Absolute paths of the files of the last batch that still exist."""
        return [os.path.abspath(p) for p in getattr(self, 'files', ()) if os.path.isfile(p)]

    def _report(self, done, skipped, cancelled, dest, *tail):
        """Show the final status and, if anything was loaded, a summary dialog."""
        emit('status', msg=T('status_download_cancelled' if cancelled else
                             'status_download_done' if done else 'status_download_none'))
        emit('progress', percent=0, label='')
        if not done:
            return
        body = [T('msg_download_success', n=len(done),
                  extra=T('msg_download_cancelled_hint') if cancelled else '')]
        if skipped:
            body.append(T('msg_download_skipped_hint', n=len(skipped)))
        _message('title_success', *body, *tail,
                 folder=os.path.abspath(dest) if self.cfg['open_folder'] else None,
                 files=self._downloaded_files() if self.cfg['open_folder'] else ())

    def _run(self, url_list, mode, bitrate, prefix, policy='skip') -> bool:
        """Download URLs in a quick mode; return True if cancelled."""
        emit('status', msg=T('status_download_starting', n=len(url_list)), reset=True)
        opts, dest = options.for_mode(mode, bitrate, self.cfg)
        done, skipped, cancelled = engine.batch(self, url_list, opts, dest, prefix, policy)
        tail = [T('msg_download_success_single', title=done[0])] if len(done) == 1 else []
        self._report(done, skipped, cancelled, dest, *tail)
        return cancelled

    def quick(self, url_list, mode):
        """Quick download of single videos, playlists and channels."""
        bitrate, prefix = '0', T('qd_loading_' + mode)
        emit('status', msg=T('status_urls_checking'), reset=True)
        if len(url_list) > 1:
            answer = self.ask('multiurl', urls=url_list, mode=mode, bitrate=bitrate)
            if not answer:
                return emit('status', msg=T('status_cancelled'))
            url_list, mode, bitrate = answer['urls'], answer['mode'], answer['bitrate']
            prefix = MODES[mode]

        if len(url_list) == 1 and self._belongs(url_list[0]):
            pending, p = self.state.pending, urls.parse(url_list[0])
            entries = pending['entries']
            if p['index'] is not None:
                emit('status', msg=T('status_video_from_playlist', idx=p['index']), reset=True)
                self._run([urls.resolve_entry(entries, p) or url_list[0]], mode, bitrate, prefix)
                return
            usable = [urls.entry_url(e) for e in entries if not urls.is_unavailable(e)]
            if not usable:
                return emit('status', msg=T('status_playlist_none_downloadable'))
            emit('status', msg=T('status_playlist_loading_n', t=pending['title'] or url_list[0],
                                 n=len(usable), tot=len(entries)), reset=True)
            self._run(usable, mode, bitrate, prefix)
            return

        resolved, handled_channel, had_error = [], False, False
        for url in url_list:
            self.control.check()
            p = urls.parse(url)
            if p['is_video_in_playlist']:
                entries = self.playlist_entries(p['list_id'])
                resolved.append(urls.resolve_entry(entries, p) or url)
                continue
            if urls.is_channel(url):
                if resolved:
                    if self._run(resolved, mode, bitrate, prefix):
                        return
                    resolved = []
                name = urls.channel_name(url)
                emit('status', msg=T('status_channel_analyzing', n=name), reset=True)
                try:
                    info = self._extract(url, extract_flat=True, noplaylist=False)
                except Exception as exc:
                    self.control.check()
                    _message('title_error', T('msg_channel_unavailable', u=url, e=str(exc)))
                    had_error = True
                    continue
                handled_channel = True
                videos = [urls.entry_url(e) for e in urls.deduplicate(urls.flatten_channel(info))
                          if not urls.is_unavailable(e)]
                if not videos:
                    emit('status', msg=T('status_channel_none', n=name))
                    continue
                emit('status', msg=T('status_channel_loading', nm=name, n=len(videos)), reset=True)
                opts, base_dest = options.for_mode(mode, bitrate, self.cfg)
                dest = os.path.join(base_dest, name)
                opts['outtmpl'] = naming.template_for(dest)
                done, skipped, cancelled = engine.batch(self, videos, opts, dest, prefix, 'skip')
                self._report(done, skipped, cancelled, dest,
                             T('msg_download_success_folder', folder=dest))
                if cancelled:
                    return
                continue
            try:
                info = self._extract(url, extract_flat=True, noplaylist=urls.is_single_video(url))
            except Exception as exc:
                self.control.check()
                _message('title_error', T('msg_url_unavailable', u=url, e=str(exc)))
                had_error = True
                continue
            if info.get('_type') == 'playlist':
                entries = urls.deduplicate(list(info.get('entries') or []))
                if not entries:
                    continue
                usable = [urls.entry_url(e) for e in entries if not urls.is_unavailable(e)]
                emit('status', msg=T('status_playlist_loading_dl', t=info.get('title', url),
                                     n=len(usable)), reset=True)
                resolved.extend(usable)
            else:
                resolved.append(url)
        if resolved:
            self._run(resolved, mode, bitrate, prefix)
        elif had_error:
            emit('status', msg=T('status_load_error'))
        elif not handled_channel:
            emit('status', msg=T('msg_no_urls_to_download'))

    def custom(self, url_list, video_id=None, audio_id=None):
        """Download with the video/audio streams chosen by the user."""
        if not video_id and not audio_id:
            return _message('title_error', T('msg_need_single_url_stream'))
        opts, dest = options.custom(video_id, audio_id, self.cfg)
        emit('status', msg=T('status_download_running'), reset=True)
        done, skipped, cancelled = engine.batch(
            self, url_list, opts, dest, T('hook_loading_generic'), 'show', resolve_indices=True)
        tail = [T('msg_download_success_single', title=done[0])] if len(done) == 1 else []
        self._report(done, skipped, cancelled, dest, *tail)


def _formats(full: dict) -> tuple:
    """Split the formats into video-only and audio-only lists, sorted by size."""
    video, audio = [], []
    for f in full.get('formats', []):
        vcodec, acodec = f.get('vcodec', 'none'), f.get('acodec', 'none')
        fid, ext = f.get('format_id', '?'), f.get('ext', '?')
        size = f.get('filesize') or f.get('filesize_approx') or 0
        mb = round(size / 1048576, 1) if size else 0
        tail = (f'  •  {mb}MB' if mb else '') + f'  [id:{fid}]'
        if vcodec != 'none' and acodec == 'none':
            res = f.get('resolution') or f"{f.get('height', '?')}p"
            fps = f"  •  {f['fps']}fps" if f.get('fps') else ''
            video.append((mb, f.get('height') or 0, {'id': fid, 'label': f'{ext}  •  {res}{fps}  •  {vcodec}{tail}'}))
        elif acodec != 'none' and vcodec == 'none':
            abr = f.get('abr') or 0
            audio.append((mb, abr, {'id': fid, 'label': f'{ext}  •  {abr or "?"}kbps  •  {acodec}{tail}'}))
    for rows in (video, audio):
        rows.sort(key=lambda r: (-r[0] if r[0] else -r[1], -r[1]))
    return [r[2] for r in video], [r[2] for r in audio]
