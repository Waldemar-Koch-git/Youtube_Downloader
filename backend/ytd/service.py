"""Command loop: reads GUI commands, runs one download job and one info job at a time."""
import itertools
import logging
import os
import queue
import sys
import threading

from . import config, control as control_mod, protocol, tools, updater
from .flows import Flows
from .protocol import T, emit

log = logging.getLogger(__name__)
_LANES = {'quick': 'download', 'custom': 'download', 'playlist_download': 'download',
          'analyze': 'info', 'playlist_edit': 'info', 'update': 'update'}


class State:
    """Data shared by all jobs."""
    def __init__(self):
        self.cfg = config.load()
        self.pending = None          # loaded playlist and its selection
        self.playlist_cache = {}


class Service:
    """Receives commands and runs the jobs in threads, one per lane."""
    def __init__(self):
        logging.basicConfig(level=logging.INFO, format='%(levelname)s %(name)s: %(message)s',
                            stream=sys.stderr)
        self.state = State()
        self.jobs = {}                       # lane -> Control
        self.lock = threading.Lock()
        self.asks = {}                       # id -> (queue, control)
        self.ids = itertools.count(1)
        updater.cleanup()

    def run(self):
        """Handle commands until shutdown or end of input, then cancel all jobs."""
        for message in protocol.lines():
            try:
                self.handle(message)
            except Exception as exc:
                log.exception('Command failed')
                emit('dialog', title=T('title_error'), body=[T('msg_error_generic', e=str(exc))])
            if message.get('cmd') == 'shutdown':
                break
        self.cancel()

    # ---- commands --------------------------------------------------------
    def handle(self, m):
        """Execute a short command directly or start a job for it."""
        cmd = m.get('cmd')
        if cmd == 'init':
            emit('ready', config=self.state.cfg, platform=sys.platform)
            self.busy()
            threading.Thread(target=lambda: emit('versions', versions=tools.versions()),
                             daemon=True).start()
        elif cmd == 'config':
            self.state.cfg.update({k: v for k, v in m['values'].items() if k in config.SCHEMA})
            config.save(self.state.cfg)
        elif cmd == 'import_config':
            self.state.cfg.update(config.import_file(m['path']))
            emit('ready', config=self.state.cfg, platform=sys.platform)
        elif cmd == 'clear':
            self.state.pending = None
            self.state.playlist_cache.clear()
        elif cmd == 'reply':
            entry = self.asks.pop(m.get('ask_id'), None)
            if entry:
                entry[0].put(m.get('result'))
        elif cmd in ('pause', 'resume'):
            job = self.jobs.get('download')
            if job:
                job.resumed.clear() if cmd == 'pause' else job.resumed.set()
        elif cmd == 'cancel':
            self.cancel()
        elif cmd == 'reset_packages':
            if self.jobs:
                return emit('status', msg=T('status_download_busy'))
            updater.reset()
            emit('restart_required', msg=T('msg_reset_done'))
        elif cmd in _LANES:
            self.start(cmd, m)

    def cancel(self):
        """Cancel all jobs and release threads waiting for a dialog answer."""
        for job in list(self.jobs.values()):
            job.cancel()
        for ask_id, (answers, _) in list(self.asks.items()):
            self.asks.pop(ask_id, None)
            answers.put(None)

    def busy(self):
        """Tell the GUI which lanes are occupied."""
        emit('busy', **{lane: lane in self.jobs for lane in ('download', 'info', 'update')})

    def start(self, cmd, m):
        """Start a job thread unless its lane is blocked."""
        lane = _LANES[cmd]
        with self.lock:
            # An update replaces packages, so it needs the backend to itself.
            if lane in self.jobs or 'update' in self.jobs or (lane == 'update' and self.jobs):
                return emit('status', msg=T('status_download_busy'))
            job = self.jobs[lane] = control_mod.Control()
        self.busy()
        threading.Thread(target=self.work, args=(cmd, lane, m, job), daemon=True).start()

    def ask_for(self, job):
        """Create the ask() function of a job."""
        def ask(kind, **data):
            """Show a dialog in the GUI and block until the reply arrives."""
            job.check()
            ask_id, answers = next(self.ids), queue.Queue()
            self.asks[ask_id] = (answers, job)
            emit('ask', ask_id=ask_id, kind=kind, **data)
            result = answers.get()
            job.check()
            return result
        return ask

    def work(self, cmd, lane, m, job):
        """Thread body: run one job and report errors or cancellation."""
        job.bind()
        try:
            if cmd == 'update':
                return self.update(job)
            url_list = [u.strip() for u in m.get('urls', []) if u.strip().startswith('http')]
            if not url_list and cmd in ('analyze', 'quick', 'custom'):
                return emit('dialog', title=T('title_error'), body=[T('msg_no_valid_url')])
            flows = Flows(self.state, job, self.ask_for(job))
            args = {k: m[k] for k in ('mode', 'video_id', 'audio_id') if k in m}
            getattr(flows, cmd)(url_list, **args)
        except Exception as exc:
            if job.cancelled.is_set():
                emit('status', msg=T('status_cancelled'))
                if cmd.startswith('playlist'):
                    emit('pl_status', msg=T('pl_status_none'))
            else:
                log.exception('%s failed', cmd)
                key = 'msg_analysis_error' if cmd == 'analyze' else 'msg_error_generic'
                emit('status', msg=T('status_analysis_error' if cmd == 'analyze'
                                     else 'status_download_error'))
                emit('dialog', title=T('title_error'), body=[T(key, m=str(exc), e=str(exc))])
            emit('progress', percent=0, label='')
        finally:
            with self.lock:
                self.jobs.pop(lane, None)
            self.busy()

    def update(self, job):
        """Update the packages and report the result."""
        emit('status', msg=T('status_updating'), reset=True)
        if updater.update(job, lambda line: emit('log', line=line)):
            emit('status', msg=T('status_update_done'))
            emit('restart_required', msg=T('msg_update_done'))
        else:
            emit('status', msg=T('status_up_to_date'))
            emit('dialog', title=T('title_note'), body=[T('status_up_to_date')])
