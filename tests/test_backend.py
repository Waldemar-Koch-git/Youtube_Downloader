"""End-to-end tests of the backend. Run with the bundled Python:
    python/bin/python3 -I tests/test_backend.py      (Windows: python\\python.exe)
A local HTTP server replaces YouTube; needs tools/ (run setup first).
"""
import functools
import http.server
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
FFMPEG = str(ROOT / 'tools' / ('ffmpeg.exe' if os.name == 'nt' else 'ffmpeg'))


class Quiet(http.server.SimpleHTTPRequestHandler):
    """Test web server without log; paths containing 'slow' are throttled."""
    slow = False

    def log_message(self, *a):
        pass

    def handle(self):
        try:
            super().handle()
        except OSError:        # the client cancelled the download
            pass

    def copyfile(self, source, out):
        if 'slow' not in self.path:
            return super().copyfile(source, out)
        import time
        try:
            while chunk := source.read(2048):
                out.write(chunk)
                out.flush()
                time.sleep(0.1)
        except OSError:
            pass


class Backend:
    """Runs worker.py as a subprocess and collects its events."""
    def __init__(self, data):
        env = {**os.environ, 'YTD_DATA_DIR': str(data), 'YTD_APP_ROOT': str(ROOT)}
        self.proc = subprocess.Popen(
            [sys.executable, '-I', '-B', '-u', '-X', 'utf8', str(ROOT / 'backend' / 'worker.py')],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=env, text=True, encoding='utf-8')
        self.events = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            self.events.put(json.loads(line))     # any non-JSON output fails the test

    def send(self, cmd, **data):
        self.proc.stdin.write(json.dumps({'cmd': cmd, **data}) + '\n')
        self.proc.stdin.flush()

    def until(self, match, timeout=60):
        """Wait for a matching event; return it and all events seen."""
        seen = []
        while True:
            try:
                event = self.events.get(timeout=timeout)
            except queue.Empty:
                raise AssertionError(f'timeout; last events: {seen[-8:]}')
            seen.append(event)
            if match(event):
                return event, seen

    def finished(self, lane='download'):
        """Wait until a job of the lane has started and ended."""
        _, before = self.until(lambda e: e['event'] == 'busy' and e[lane])
        return before + self.until(lambda e: e['event'] == 'busy' and not e[lane])[1]

    def close(self):
        self.send('shutdown')
        self.proc.wait(20)
        self.proc.stdin.close()
        self.proc.stdout.close()


class BackendTest(unittest.TestCase):
    """Tests against the real backend process; the numbers fix the order."""
    @classmethod
    def setUpClass(cls):
        """Create test media, start the web server and the backend."""
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        cls.web = base / 'web'
        cls.web.mkdir()
        run = functools.partial(subprocess.run, check=True, capture_output=True)
        run([FFMPEG, '-y', '-f', 'lavfi', '-i', 'testsrc=size=320x240:rate=25', '-f', 'lavfi',
             '-i', 'sine', '-t', '3', '-c:v', 'mpeg4', '-c:a', 'aac', str(cls.web / 'clip.mp4')])
        run([FFMPEG, '-y', '-f', 'lavfi', '-i', 'sine', '-t', '120', str(cls.web / 'slow.wav')])
        run([FFMPEG, '-y', '-f', 'lavfi', '-i', 'color=red:size=640x360', '-frames:v', '1',
             str(cls.web / 'thumb.jpg')])
        cls.server = http.server.ThreadingHTTPServer(
            ('127.0.0.1', 0), functools.partial(Quiet, directory=str(cls.web)))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}/'
        (cls.web / 'page.html').write_text(
            f'<html><head><title>100% $HOME: Test</title><meta property="og:image" content="{cls.base}thumb.jpg">'
            f'</head><body><video src="{cls.base}clip.mp4" type="video/mp4"></video></body></html>')
        cls.out = base / 'out'
        cls.b = Backend(base / 'data')
        cls.b.send('init')
        cls.b.send('config', values={'audio_path': str(cls.out / 'a'), 'video_path': str(cls.out / 'v'),
                                     'write_tags': True, 'write_thumbnail': True})

    @classmethod
    def tearDownClass(cls):
        cls.b.close()
        cls.server.shutdown()
        cls.tmp.cleanup()

    def probe(self, path):
        """Stream and format information from ffprobe."""
        probe = FFMPEG.replace('ffmpeg', 'ffprobe')
        out = subprocess.run([probe, '-v', 'error', '-show_streams', '-show_format', '-of', 'json',
                              str(path)], capture_output=True, text=True, check=True).stdout
        return json.loads(out)

    def quick(self, mode, url):
        """Run a quick download and return its events."""
        self.b.send('quick', mode=mode, urls=[url])
        return self.b.finished()

    def test_1_analyze(self):
        """Analyzing a URL delivers an analysis event."""
        self.b.send('analyze', urls=[self.base + 'clip.mp4'])
        events = self.b.finished('info')
        self.assertTrue(any(e['event'] == 'analysis' for e in events), events)

    def test_2_quick_modes_covers_and_unique_names(self):
        """All tested modes succeed; names are unique, MP3 has a cover."""
        url = self.base + 'page.html'
        for mode in ('audio_mp3', 'audio_opus', 'audio_mp3', 'video_best', 'video_mp4'):
            events = self.quick(mode, url)
            self.assertTrue(any(e['event'] == 'dialog' and e['title']['key'] == 'title_success'
                                for e in events), events)
        audio = sorted(p.name for p in (self.out / 'a').iterdir())
        self.assertEqual(len(audio), 3, audio)
        # yt-dlp names the page video "... (1)". Numbers are shared by all files in a
        # folder, so MP3, Opus and the second MP3 get three different stems.
        self.assertEqual(len({Path(n).stem for n in audio}), 3, audio)
        self.assertTrue(all('100%' in n for n in audio), audio)
        video = list((self.out / 'v').iterdir())
        self.assertEqual(len(video), 2, video)
        mp3 = next(p for p in (self.out / 'a').iterdir() if p.suffix == '.mp3')
        info = self.probe(mp3)
        self.assertIn('video', {s['codec_type'] for s in info['streams']}, 'cover missing')
        self.assertIn('page.html', info['format']['tags'].get('comment', ''))

    def test_3_pause_cancel_and_update_lock(self):
        """Updates are refused during a download; a paused job can be cancelled."""
        self.b.send('quick', mode='audio_mp3', urls=[self.base + 'slow.wav'])
        self.b.until(lambda e: e['event'] == 'progress' and e.get('status'))
        self.b.send('update')
        self.b.until(lambda e: e['event'] == 'status' and e['msg']['key'] == 'status_download_busy')
        self.b.send('pause')
        self.b.send('cancel')
        events = self.b.until(lambda e: e['event'] == 'busy' and not e['download'])[1]
        self.assertTrue(any(e['event'] == 'status' and isinstance(e['msg'], dict)
                            and 'cancelled' in e['msg']['key'] for e in events), events)

    def test_4_multi_url_dialog_and_error_question(self):
        """Several URLs open the dialog; a broken URL does not hang the job."""
        urls = [self.base + 'missing.mp4', self.base + 'clip.mp4']
        self.b.send('quick', mode='audio_mp3', urls=urls)
        ask, _ = self.b.until(lambda e: e['event'] == 'ask')
        self.assertEqual(ask['kind'], 'multiurl')
        self.b.send('reply', ask_id=ask['ask_id'],
                    result={'urls': urls, 'mode': 'audio_mp3', 'bitrate': '128'})
        events = self.b.until(lambda e: e['event'] == 'busy' and not e['download'])[1]
        self.assertTrue(any(e['event'] == 'status' and isinstance(e['msg'], dict)
                            and e['msg']['key'] == 'status_load_error' for e in events)
                        or any(e['event'] == 'dialog' for e in events), events)

    def test_5_settings_are_saved(self):
        """A changed setting is returned on the next init."""
        self.b.send('config', values={'language': 'de'})
        self.b.send('init')
        ready, _ = self.b.until(lambda e: e['event'] == 'ready')
        self.assertEqual(ready['config']['language'], 'de')


class HelperTest(unittest.TestCase):
    """Tests of single helper functions."""
    def test_urls_and_names(self):
        """URL parsing and file name sanitising."""
        from ytd import naming, urls
        p = urls.parse('https://www.youtube.com/watch?v=abc&list=PL1&index=2')
        self.assertEqual((p['video_id'], p['list_id'], p['index']), ('abc', 'PL1', 2))
        self.assertTrue(urls.is_channel('https://www.youtube.com/@name'))
        self.assertEqual(urls.channel_name('https://www.youtube.com/@name/videos'), 'name')
        self.assertEqual(naming.safe_name('CON'), '_CON')
        self.assertEqual(naming.safe_name('a/b?. '), 'a_b_')
        self.assertLessEqual(len(naming.safe_name('ä' * 300).encode()), 180)

    def test_static_ffmpeg_paths_exist(self):
        """Fakes only the download; unpacking and path logic are static-ffmpeg's own."""
        import zipfile
        from unittest import mock
        from static_ffmpeg import run
        from ytd import tools
        key = run.get_platform_key()
        ext = '.exe' if os.name == 'nt' else ''

        def download(url, target):
            with zipfile.ZipFile(target, 'w') as archive:
                for name in ('ffmpeg', 'ffprobe'):
                    archive.writestr(f'{key}/{name}{ext}', 'x')
            return target

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(run, 'download_file', download):
            for path in tools.fetch_static_ffmpeg(tmp):
                self.assertTrue(os.path.isfile(path), path)
                self.assertTrue(Path(path).is_relative_to(tmp), path)


class PlaylistTest(unittest.TestCase):
    """Playlist and channel logic with faked YouTube answers."""

    def setUp(self):
        from unittest import mock
        from ytd import config, control, engine, flows
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.events, self.batches = [], []
        entries = [{'id': f'v{i}', 'title': f'Song {i}'} for i in (1, 2)]
        entries.append({'id': 'v3', 'title': '[Deleted video]'})
        channel = {'entries': [{'entries': entries[:2]}]}

        def extract(url, opts, ctl, **extra):
            if '/@' in url:
                return channel
            return {'_type': 'playlist', 'title': 'Mix', 'entries': entries}

        def batch(job, urls, opts, dest, prefix, policy='ask', resolve_indices=False):
            self.batches.append((urls, dest, policy))
            return ['x'] * len(urls), [], False

        record = lambda name, **data: self.events.append({'event': name, **data})
        for target, name, value in ((engine, 'extract', extract), (engine, 'batch', batch),
                                    (flows, 'emit', record), (config, 'save', lambda cfg: None)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        cfg = config._with_defaults({'audio_path': self.tmp.name, 'video_path': self.tmp.name})
        self.state = type('S', (), {'cfg': cfg, 'pending': None, 'playlist_cache': {}})()
        self.answer = {'ok': True, 'indices': [1], 'mode': 'audio_opus', 'bitrate': '0', 'checked': [1]}
        self.flows = flows.Flows(self.state, control.Control(), self.ask)

    def ask(self, kind, **data):
        self.asked = data
        return self.answer

    url = 'https://www.youtube.com/playlist?list=PL1'
    v = staticmethod(lambda i: f'https://www.youtube.com/watch?v=v{i}')

    def test_edit_then_download_selection(self):
        """Only the selected entry is downloaded."""
        (Path(self.tmp.name) / 'Song 1.mp3').touch()
        self.flows.playlist_edit([self.url])
        self.assertEqual(self.asked['entries'][0]['done'], ['audio', 'video'])
        self.assertTrue(self.asked['entries'][2]['unavailable'])
        self.flows.playlist_download([self.url])
        self.assertEqual(self.batches[0][0], [self.v(2)])
        self.assertIsNone(self.state.pending)

    def test_stale_playlist_is_not_downloaded(self):
        """A selection is not used for a different playlist."""
        self.flows.playlist_edit([self.url])
        self.flows.playlist_download(['https://www.youtube.com/playlist?list=OTHER'])
        self.assertEqual(self.batches, [])

    def test_quick_skips_unavailable_and_channel_gets_folder(self):
        """Deleted videos are skipped; channels get a subfolder."""
        self.flows.quick([self.url], 'audio_mp3')
        self.assertEqual(self.batches[0][0], [self.v(1), self.v(2)])
        self.flows.quick(['https://www.youtube.com/@band'], 'audio_mp3')
        self.assertEqual(Path(self.batches[1][1]).name, 'band')

    def test_index_selects_one_video(self):
        """index= picks exactly that playlist entry."""
        self.flows.quick([self.v(1) + '&list=PL1&index=2'], 'video_best')
        self.assertEqual(self.batches[0][0], [self.v(2)])


if __name__ == '__main__':
    unittest.main(verbosity=2)
