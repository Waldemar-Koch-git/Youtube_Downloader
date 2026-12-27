"""End-to-end tests of the backend. Run with the bundled Python:
    python/bin/python3 -I tests/test_backend.py      (Windows: python\\python.exe)
A local HTTP server replaces YouTube; needs tools/ (run setup first).
The bundled ffmpeg cannot generate media, so the samples are in tests/media/.
"""
import functools
import http.server
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import wave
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
        for sample in (ROOT / 'tests' / 'media').iterdir():
            shutil.copy(sample, cls.web)
        with wave.open(str(cls.web / 'slow.wav'), 'wb') as audio:      # 120 s of silence
            audio.setparams((1, 2, 44100, 0, 'NONE', 'not compressed'))
            audio.writeframes(bytes(2 * 44100 * 120))
        cls.server = http.server.ThreadingHTTPServer(
            ('127.0.0.1', 0), functools.partial(Quiet, directory=str(cls.web)))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}/'
        (cls.web / 'page.html').write_text(
            f'<html><head><title>100% $HOME: Test</title><meta property="og:image" content="{cls.base}cover.webp">'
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
        """Stream types and metadata as printed by 'ffmpeg -i'."""
        text = subprocess.run([FFMPEG, '-hide_banner', '-i', str(path)], capture_output=True,
                              text=True, encoding='utf-8', errors='replace').stderr
        return set(re.findall(r'Stream #.*?: (Video|Audio):', text)), text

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
        streams, text = self.probe(mp3)
        self.assertIn('Video', streams, 'cover missing')
        self.assertRegex(text, r'comment +: .*page\.html')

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

    def test_6_separate_streams_are_merged(self):
        """A video-only and an audio-only stream end up in one file."""
        run = functools.partial(subprocess.run, check=True, capture_output=True)
        run([FFMPEG, '-y', '-i', str(self.web / 'clip.mp4'), '-an', '-c', 'copy', str(self.web / 'video.mp4')])
        run([FFMPEG, '-y', '-i', str(self.web / 'clip.mp4'), '-vn', '-c', 'copy', str(self.web / 'audio.m4a')])
        run([FFMPEG, '-y', '-i', str(self.web / 'clip.webm'), '-an', '-c', 'copy', str(self.web / 'video.webm')])
        run([FFMPEG, '-y', '-i', str(self.web / 'clip.webm'), '-vn', '-c', 'copy', str(self.web / 'audio.webm')])

        def manifest(name, *streams):
            sets = ''.join(
                f'<AdaptationSet mimeType="{mime}"><Representation id="{file}" codecs="{codec}" '
                f'bandwidth="100000" {extra}><BaseURL>{file}</BaseURL></Representation></AdaptationSet>'
                for file, mime, codec, extra in streams)
            (self.web / name).write_text(
                '<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" mediaPresentationDuration="PT2S" '
                f'profiles="urn:mpeg:dash:profile:isoff-on-demand:2011"><Period>{sets}</Period></MPD>')

        size = 'width="320" height="240"'
        rate = 'audioSamplingRate="48000"'
        manifest('mp4.mpd', ('video.mp4', 'video/mp4', 'mp4v.20.9', size),
                 ('audio.m4a', 'audio/mp4', 'mp4a.40.2', rate))
        manifest('webm.mpd', ('video.webm', 'video/webm', 'vp9', size),
                 ('audio.webm', 'audio/webm', 'opus', rate))
        folder = self.out / 'v'
        for mode, source, ext in (('video_best', 'mp4.mpd', '.mkv'), ('video_mp4_m4a', 'mp4.mpd', '.mp4'),
                                  ('video_best', 'webm.mpd', '.mkv')):
            before = set(folder.glob('*'))
            events = self.quick(mode, self.base + source)
            new = set(folder.glob('*')) - before
            self.assertEqual([p.suffix for p in new], [ext], events)
            self.assertEqual(self.probe(new.pop())[0], {'Video', 'Audio'})

    def test_7_webm_audio_to_opus_and_mp3(self):
        """YouTube's usual audio format (Opus in WebM) converts to both targets."""
        folder = self.out / 'a'
        for mode, ext in (('audio_opus', '.opus'), ('audio_mp3', '.mp3')):
            before = set(folder.glob('*'))
            events = self.quick(mode, self.base + 'clip.webm')
            new = set(folder.glob('*')) - before
            self.assertEqual([p.suffix for p in new], [ext], events)

    def language_source(self):
        """A DASH manifest with one video, German and English audio and subtitles."""
        run = functools.partial(subprocess.run, check=True, capture_output=True)
        clip = str(self.web / 'clip.mp4')
        run([FFMPEG, '-y', '-i', clip, '-an', '-c', 'copy', str(self.web / 'ml_video.mp4')])
        sets = ['<AdaptationSet mimeType="video/mp4"><Representation id="v" codecs="mp4v.20.9" '
                'bandwidth="100000" width="320" height="240"><BaseURL>ml_video.mp4</BaseURL>'
                '</Representation></AdaptationSet>']
        for code in ('en', 'de'):
            run([FFMPEG, '-y', '-i', clip, '-vn', '-c', 'copy', str(self.web / f'ml_{code}.m4a')])
            (self.web / f'ml_{code}.vtt').write_text(
                f'WEBVTT\n\n00:00:00.000 --> 00:00:01.000\ntext-{code}\n', encoding='utf-8')
            sets.append(f'<AdaptationSet mimeType="audio/mp4" lang="{code}"><Representation id="a-{code}" '
                        'codecs="mp4a.40.2" bandwidth="100000" audioSamplingRate="48000">'
                        f'<BaseURL>ml_{code}.m4a</BaseURL></Representation></AdaptationSet>')
            sets.append(f'<AdaptationSet mimeType="text/vtt" lang="{code}"><Representation id="s-{code}" '
                        f'bandwidth="100"><BaseURL>ml_{code}.vtt</BaseURL></Representation></AdaptationSet>')
        (self.web / 'ml.mpd').write_text(
            '<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" mediaPresentationDuration="PT2S" '
            f'profiles="urn:mpeg:dash:profile:isoff-on-demand:2011"><Period>{"".join(sets)}</Period></MPD>')
        return self.base + 'ml.mpd'

    def language_download(self, mode, **settings):
        """Quick download with the given template; returns new files and the dialog text."""
        source = self.language_source()
        out = Path(self.tmp.name) / 'ml' / str(len(list(Path(self.tmp.name).glob('ml/*'))))
        values = {'audio_path': str(out), 'video_path': str(out), 'quick_use_prefs': True,
                  'pref_audio': 'de,en', 'pref_audio_force': True, 'pref_audio_original': False,
                  'pref_subs': '', 'pref_subs_force': False, 'pref_subs_original': False,
                  'pref_subs_mode': 'embed', 'audio_format': 'original', 'video_format': 'original'}
        self.b.send('config', values={**values, **settings})
        events = self.quick(mode, source)
        done = [e for e in events if e['event'] == 'dialog' and e['title']['key'] == 'title_success']
        self.assertTrue(done, events)
        return sorted(out.iterdir()), json.dumps(done[0]['body'])

    def test_8_1_template_off_takes_one_track(self):
        """Without the checkbox the template is ignored."""
        files, _ = self.language_download('video_best', quick_use_prefs=False, pref_subs='de')
        self.assertEqual(len(files), 1, files)
        _, text = self.probe(files[0])
        self.assertEqual(text.count('Audio:'), 1, text)
        self.assertNotIn('Subtitle:', text)

    def test_8_2_tracks_and_subtitles_are_embedded(self):
        """Both languages end up tagged in one MKV; the first preference is the default."""
        files, _ = self.language_download('video_best', pref_subs='de,en', pref_subs_force=True)
        self.assertEqual([f.suffix for f in files], ['.mkv'])
        _, text = self.probe(files[0])
        self.assertRegex(text, r'\(ger\): Audio:.*\(default\)')
        self.assertIn('(eng): Audio:', text)
        self.assertRegex(text, r'\(ger\): Subtitle:.*\(default\)')
        self.assertIn('(eng): Subtitle:', text)

    def test_8_3_mp4_with_opus_gives_a_hint(self):
        """All tracks are converted to Opus; the chosen container stays."""
        files, body = self.language_download('video_mp4_m4a', audio_format='opus', pref_subs='de')
        self.assertEqual([f.suffix for f in files], ['.mp4'])
        _, text = self.probe(files[0])
        self.assertEqual(text.count('Audio: opus'), 2, text)
        self.assertIn('Subtitle: mov_text', text)
        self.assertIn('note_compat', body)

    def test_8_4_srt_files(self):
        """Subtitles as files next to the video; no temporary files remain."""
        files, _ = self.language_download('video_best', pref_subs='de,en', pref_subs_mode='srt')
        names = [f.name for f in files]
        self.assertEqual(sorted(f.suffix for f in files), ['.mkv', '.srt', '.srt'], names)
        german = next(f for f in files if f.name.endswith('.de.srt'))
        self.assertIn('text-de', german.read_text(encoding='utf-8'))

    def test_8_5_one_audio_file_per_language(self):
        """MP3 downloads with two languages give two tagged files."""
        files, _ = self.language_download('audio_mp3')
        self.assertEqual([f.name[-8:] for f in files], ['[de].mp3', '[en].mp3'], files)
        from mutagen.id3 import ID3
        self.assertEqual([str(ID3(f)['TLAN']) for f in files], ['ger', 'eng'])

    def test_8_7_opus_keeps_its_title(self):
        """The language tag of an Opus file does not replace the video's title."""
        files, _ = self.language_download('audio_opus', pref_audio='de')
        self.assertEqual([f.suffix for f in files], ['.opus'])
        text = self.probe(files[0])[1]
        self.assertRegex(text, r'\((ger|deu)\): Audio: opus')
        self.assertRegex(text, r'title\s*: ml\b')

    def test_8_6_missing_language_falls_back(self):
        """A missing audio language gives the original, missing subtitles are left out."""
        files, body = self.language_download('video_best', pref_audio='fr', pref_subs='fr')
        _, text = self.probe(files[0])
        self.assertEqual(text.count('Audio:'), 1, text)
        self.assertNotIn('Subtitle:', text)
        self.assertIn('note_missing_audio', body)
        self.assertIn('note_missing_subs', body)

    def test_8_8_choice_after_analysis(self):
        """Analysis lists the tracks; an own choice is used for the chosen streams."""
        source = self.language_source()
        out = Path(self.tmp.name) / 'own'
        self.b.send('config', values={'audio_path': str(out), 'video_path': str(out),
                                     'audio_format': 'original', 'video_format': 'mkv',
                                     'pref_audio': 'de', 'pref_subs': ''})
        self.b.send('analyze', urls=[source])
        analysis = next(e for e in self.b.finished('info') if e['event'] == 'analysis')
        self.assertEqual({t['code'] for t in analysis['tracks']['audio']}, {'de', 'en'})
        self.assertEqual(analysis['preset']['audio'], ['de'])
        german = next(t['id'] for t in analysis['tracks']['subs'] if t['code'] == 'de')
        video = analysis['video'][0]['id']
        audio = next(s['id'] for s in analysis['audio'] if s['lang'] == 'en')
        self.b.send('custom', urls=[source], video_id=video, audio_id=audio,
                    languages={'audio': ['en', 'de'], 'subs': [german], 'sub_mode': 'embed'})
        events = self.b.finished()
        files = list(out.iterdir())
        self.assertEqual([f.suffix for f in files], ['.mkv'], events)
        text = self.probe(files[0])[1]
        self.assertEqual((text.count('Audio:'), text.count('Subtitle:')), (2, 1), text)

    def own_choice(self, folder, audio, novideo=False, subs=False):
        """Analyse the language source and download it with an own track choice."""
        source = self.language_source()
        out = Path(self.tmp.name) / folder
        self.b.send('config', values={'audio_path': str(out), 'video_path': str(out),
                                     'audio_format': 'original', 'video_format': 'original'})
        self.b.send('analyze', urls=[source])
        analysis = next(e for e in self.b.finished('info') if e['event'] == 'analysis')
        stream = next(s['id'] for s in analysis['audio'] if s['lang'] == 'de')
        picked = [t['id'] for t in analysis['tracks']['subs'] if t['code'] == 'de'] if subs else []
        self.b.send('custom', urls=[source], audio_id=stream,
                    video_id=None if novideo else analysis['video'][0]['id'],
                    languages={'audio': audio, 'subs': picked, 'sub_mode': 'embed'})
        events = self.b.finished()
        return sorted(out.iterdir()), events

    def test_8_9_audio_only_choice_gives_one_file_per_language(self):
        """"Ignore video" with two ticked tracks."""
        files, events = self.own_choice('audio_only', ['de', 'en'], novideo=True)
        self.assertEqual([f.name[-8:] for f in files], ['[de].m4a', '[en].m4a'], events)

    def test_8_10_nothing_ticked_keeps_the_chosen_stream(self):
        """Without any ticked track the stream of the dropdown is downloaded."""
        files, events = self.own_choice('none_ticked', [])
        self.assertEqual(len(files), 1, events)
        text = self.probe(files[0])[1]
        self.assertEqual(text.count('Audio:'), 1, text)
        self.assertRegex(text, r'\((ger|deu)\): Audio:')

    def test_8_11_subtitles_alone_do_not_remove_the_audio(self):
        """Embedding subtitles without a ticked track keeps the sound."""
        files, events = self.own_choice('subs_only', [], subs=True)
        text = self.probe(files[0])[1]
        self.assertEqual((text.count('Audio:'), text.count('Subtitle:')), (1, 1), f'{text} {events}')

class HelperTest(unittest.TestCase):
    """Tests of single helper functions."""
    def test_bundled_quickjs_runs_the_solver_libraries(self):
        """yt-dlp accepts the bundled QuickJS, and it can run the challenge solver's parser."""
        from yt_dlp.utils._jsruntime import QuickJsRuntime
        from yt_dlp_ejs.yt import solver
        from ytd import tools
        info = QuickJsRuntime(path=tools.tool('qjs')).info
        self.assertTrue(info and info.supported, info)
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / 'check.js'
            script.write_text(solver.lib() + '\nconst {meriyah, astring} = lib.lib ?? lib;\n'
                              'console.log(astring.generate(meriyah.parse("a = b ?? 1")));\n',
                              encoding='utf-8')
            result = subprocess.run([info.path, '--script', str(script)], capture_output=True,
                                    text=True, timeout=120)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, 'a = b ?? 1;'), result.stderr)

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

    def test_bundled_ffmpeg_has_required_parts(self):
        """The minimal build can encode MP3/Opus and download over HTTPS."""
        from ytd import tools
        self.assertEqual(tools.ffmpeg_path(), FFMPEG)
        for option, names in (('-encoders', ('libmp3lame', 'libopus', 'mjpeg')), ('-protocols', ('https',))):
            listed = subprocess.run([FFMPEG, '-hide_banner', option], capture_output=True, text=True,
                                    check=True).stdout.split()
            for name in names:
                self.assertIn(name, listed)


class NamingStepTest(unittest.TestCase):
    """The yt-dlp step that chooses the output file name."""

    def test_second_attempt_keeps_the_name(self):
        """A retried download reuses its name; another video gets a numbered one."""
        import yt_dlp
        from ytd import engine
        with tempfile.TemporaryDirectory() as folder:
            step = engine.UniqueName(folder, 'mp3', set())

            def name(video_id):
                with yt_dlp.YoutubeDL({'quiet': True}) as ydl:
                    ydl.add_post_processor(step, when='video')
                    step.run({'id': video_id, 'title': 'Song', 'ext': 'webm'})
                    return Path(ydl.params['outtmpl']['default']).name

            self.assertEqual([name('a'), name('a'), name('b')],
                             ['Song.%(ext)s', 'Song.%(ext)s', 'Song (1).%(ext)s'])


class LanguageTest(unittest.TestCase):
    """Language codes, track detection, template and settings."""

    def test_codes(self):
        """Codes are normalised; unknown entries of a list are dropped."""
        from ytd import languages
        self.assertEqual([languages.key(c) for c in ('de-DE', 'zh-TW', 'zh-CN', 'iw', '')],
                         ['de', 'zh-Hant', 'zh-Hans', 'he', ''])
        self.assertEqual(languages.parse_list('de, en,xx,de'), ['de', 'en'])
        self.assertEqual((languages.tag('de'), languages.tag('')), ('ger', 'und'))

    def test_ui_has_the_same_languages(self):
        """ui/languages.js and the backend list agree."""
        from ytd import languages
        script = (ROOT / 'ui' / 'languages.js').read_text(encoding='utf-8')
        listed = re.findall(r"^\s*'([\w-]+)': '([^']+)',", script, re.M)
        self.assertEqual(listed, [(c, v[1]) for c, v in languages.LANGUAGES.items()])

    def test_all_languages_have_the_same_texts(self):
        """Every interface language has the same keys."""
        script = (ROOT / 'ui' / 'i18n.js').read_text(encoding='utf-8')
        parts = re.split(r'^ "(en|de|fa|zh|ru)": \{', script, flags=re.M)
        keys = {name: set(re.findall(r'^  "(\w+)":', body, re.M))
                for name, body in zip(parts[1::2], parts[2::2])}
        self.assertEqual(sorted(keys), ['de', 'en', 'fa', 'ru', 'zh'])
        self.assertGreater(len(keys['en']), 200)
        for name in keys:
            self.assertEqual(keys[name] ^ keys['en'], set(), name)

    info = {
        'formats': [
            {'language': 'en-US', 'acodec': 'opus', 'vcodec': 'none', 'language_preference': 10},
            {'language': 'de-DE', 'acodec': 'opus', 'vcodec': 'none',
             'url': 'https://x/?xtags=acont%3Ddubbed-auto%3Alang%3Dde'},
            {'language': 'en-desc', 'acodec': 'opus', 'vcodec': 'none'}],
        'subtitles': {'fr': [{'ext': 'vtt', 'url': 'https://x/fr'}], 'live_chat': [{}]},
        'automatic_captions': {
            'en-orig': [{'ext': 'vtt', 'url': 'https://x/?lang=en'}],
            'de': [{'ext': 'vtt', 'url': 'https://x/?lang=en&tlang=de'}]},
    }

    def test_tracks_of_a_video(self):
        """Original, dubbed, recognised and translated tracks are told apart."""
        from ytd import tracks
        self.assertEqual(tracks.audio_tracks(self.info),
                         [{'code': 'en', 'kind': 'original'}, {'code': 'de', 'kind': 'auto_dubbed'}])
        self.assertEqual([(t['code'], t['kind']) for t in tracks.subtitle_tracks(self.info)],
                         [('fr', 'manual'), ('en', 'auto'), ('de', 'translated')])

    def test_template(self):
        """Default tracks, the original and missing languages."""
        from ytd import tracks

        def resolve(**values):
            return tracks.resolve(tracks.Wish.from_config(values), self.info)

        plain = resolve()
        self.assertEqual((plain.audio, plain.default_audio, plain.subs), (['en'], 'en', []))
        kept = resolve(pref_audio='de', pref_audio_original=True)
        self.assertEqual((kept.audio, kept.default_audio), (['de', 'en'], 'en'))
        forced = resolve(pref_audio='de', pref_audio_original=True, pref_audio_force=True)
        self.assertEqual(forced.default_audio, 'de')
        missing = resolve(pref_audio='ja', pref_subs='ja,de', pref_subs_force=True,
                          pref_subs_original=True)
        self.assertEqual((missing.audio, missing.missing_audio, missing.missing_subs),
                         (['en'], ['ja'], ['ja']))
        self.assertEqual([t['code'] for t in missing.subs], ['de', 'en'])
        self.assertEqual(missing.default_sub, '')     # the first preference is the missing one

    def test_old_settings_file(self):
        """A config without the language entries gets the defaults."""
        from ytd import config
        cfg = config._with_defaults({'language': 'de'})
        self.assertEqual((cfg['language'], cfg['pref_audio'], cfg['pref_subs_mode'],
                          cfg['quick_use_prefs']), ('de', '', 'embed', False))


class ProfileTest(unittest.TestCase):
    """The download profiles without any download."""
    cfg = {'audio_path': 'a', 'video_path': 'v', 'write_tags': True, 'write_thumbnail': True,
           'audio_format': 'original', 'video_format': 'original', 'mp3_bitrate': '192'}

    def test_modes_and_selected_streams(self):
        """Folder, conversion, container and cover of every kind of profile."""
        from ytd import profiles

        def summary(profile):
            opts = profile.options()
            return (profile.folder, profile.codec, opts.get('merge_output_format'), profile.cover)

        expected = {'audio_mp3': ('a', 'mp3', None, True), 'audio_opus': ('a', 'opus', None, True),
                    'video_mp4_m4a': ('v', None, 'mp4', True), 'video_mp4': ('v', None, None, True),
                    'video_best': ('v', None, 'mkv', True)}
        self.assertEqual({m: summary(profiles.for_mode(m, '0', self.cfg)) for m in profiles.MODES},
                         expected)
        original = profiles.for_streams(None, '251', self.cfg)
        self.assertEqual(summary(original), ('a', None, None, False))
        self.assertNotIn('writethumbnail', original.options())
        mp3 = profiles.for_streams(None, '251', {**self.cfg, 'audio_format': 'mp3'})
        self.assertEqual(mp3.options()['postprocessors'][0]['preferredquality'], '192')
        self.assertEqual(profiles.for_streams('137', '140', self.cfg).options()['format'], '137+140')

    def test_ui_offers_exactly_the_known_modes(self):
        """The mode list of the GUI matches the profiles."""
        from ytd import profiles
        script = (ROOT / 'ui' / 'dialogs.js').read_text(encoding='utf-8')
        listed = re.search(r'const MODES = \[(.*?)\]', script).group(1)
        self.assertEqual(re.findall(r"'(\w+)'", listed), list(profiles.MODES))


class ProjectTest(unittest.TestCase):
    """Consistency of the project files and of running downloads."""

    def test_version_is_the_same_everywhere(self):
        """The four places that carry the app version agree."""
        from ytd import VERSION

        def find(file, pattern):
            return re.search(pattern, (ROOT / file).read_text(encoding='utf-8'), re.M).group(1)

        self.assertEqual([find('versions.env', r'^APP_VERSION=(\S+)'),
                          find('src-tauri/tauri.conf.json', r'"version":\s*"([^"]+)"'),
                          find('src-tauri/Cargo.toml', r'^version\s*=\s*"([^"]+)"')], [VERSION] * 3)

    def test_profile_keeps_its_settings(self):
        """A setting changed during a download does not affect it."""
        from ytd import profiles
        cfg = dict(ProfileTest.cfg)
        profile = profiles.for_mode('audio_mp3', '0', cfg)
        cfg['write_thumbnail'] = False
        self.assertTrue(profile.cover)


class PlaylistTest(unittest.TestCase):
    """Playlist and channel logic with faked YouTube answers."""

    def setUp(self):
        from unittest import mock
        from ytd import config, control, download_jobs, engine, info_jobs, protocol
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

        def batch(job, url_list):
            self.batches.append((url_list, job.folder, job.job.command))
            return engine.BatchResult(titles=['x'] * len(url_list))

        record = lambda name, **data: self.events.append({'event': name, **data})
        for target, name, value in ((engine, 'extract', extract), (engine.Batch, 'run', batch),
                                    (protocol, 'emit', record), (download_jobs, 'emit', record),
                                    (info_jobs, 'emit', record), (config, 'save', lambda cfg: None)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        cfg = config._with_defaults({'audio_path': self.tmp.name, 'video_path': self.tmp.name})
        self.state = type('S', (), {'cfg': cfg, 'playlist': None, 'playlist_cache': {}})()
        self.answer = {'ok': True, 'indices': [1], 'mode': 'audio_opus', 'bitrate': '0', 'checked': [1]}
        self.control = control.Control()

    def ask(self, kind, **data):
        self.asked = data
        return self.answer

    def job(self, command, url, **message):
        """Run one job in this thread, as the service would."""
        from ytd.service import JOBS
        job = JOBS[command](self.state, self.control, self.ask, {'urls': [url], **message})
        job.run()
        return job

    url = 'https://www.youtube.com/playlist?list=PL1'
    v = staticmethod(lambda i: f'https://www.youtube.com/watch?v=v{i}')

    def test_edit_then_download_selection(self):
        """Only the selected entry is downloaded."""
        (Path(self.tmp.name) / 'Song 1.mp3').touch()
        self.job('playlist_edit', self.url)
        self.assertEqual(self.asked['entries'][0]['done'], ['audio', 'video'])
        self.assertTrue(self.asked['entries'][2]['unavailable'])
        self.job('playlist_download', self.url)
        self.assertEqual(self.batches[0][0], [self.v(2)])
        self.assertIsNone(self.state.playlist)

    def test_stale_playlist_is_not_downloaded(self):
        """A selection is not used for a different playlist."""
        self.job('playlist_edit', self.url)
        self.job('playlist_download', 'https://www.youtube.com/playlist?list=OTHER')
        self.assertEqual(self.batches, [])

    def test_quick_skips_unavailable_and_channel_gets_folder(self):
        """Deleted videos are skipped; channels get a subfolder."""
        self.job('quick', self.url, mode='audio_mp3')
        self.assertEqual(self.batches[0][0], [self.v(1), self.v(2)])
        self.job('quick', 'https://www.youtube.com/@band', mode='audio_mp3')
        self.assertEqual(Path(self.batches[1][1]).name, 'band')

    def test_index_selects_one_video(self):
        """index= picks exactly that playlist entry."""
        self.job('quick', self.v(1) + '&list=PL1&index=2', mode='video_best')
        self.assertEqual(self.batches[0][0], [self.v(2)])

    def test_language_files_count_as_downloaded(self):
        """'Song 1 [de].mp3' marks the entry, 'Song 2 [Live].mp3' does not."""
        for name in ('Song 1 [de].mp3', 'Song 2 [Live].mp3'):
            (Path(self.tmp.name) / name).touch()
        self.job('playlist_edit', self.url)
        self.assertEqual([bool(e['done']) for e in self.asked['entries'][:2]], [True, False])

    def test_success_dialog_lists_all_files(self):
        """With "open folder" set, every downloaded file is passed on for selection."""
        from ytd import download_jobs, engine
        files = [Path(self.tmp.name) / name for name in ('a.mp3', 'b.mp3')]
        for file in files:
            file.touch()
        self.state.cfg['open_folder'] = True
        job = download_jobs.QuickJob(self.state, self.control, self.ask, {})
        result = engine.BatchResult(titles=['a', 'b'],
                                    files=[str(f) for f in files] + [str(files[0]) + '.gone'])
        job.report(result, self.tmp.name)
        dialog = next(e for e in self.events if e['event'] == 'dialog')
        self.assertEqual(dialog['open_folder'], os.path.abspath(self.tmp.name))
        self.assertEqual(dialog['files'], [os.path.abspath(file) for file in files])

    def test_analyze_reads_a_single_video_only_once(self):
        """The formats of the first answer are used; there is no second request."""
        from unittest import mock
        from ytd import engine
        video = {'title': 'x', 'formats': [{'format_id': '1', 'vcodec': 'avc1', 'acodec': 'none'}]}
        with mock.patch.object(engine, 'extract', return_value=video) as extract:
            self.job('analyze', self.v(1))
        self.assertEqual(extract.call_count, 1)
        analysis = next(e for e in self.events if e['event'] == 'analysis')
        self.assertEqual(len(analysis['video']), 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
