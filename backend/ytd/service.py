"""Command loop: reads GUI commands and runs jobs in threads, one per lane."""
import itertools
import logging
import queue
import sys
import threading

from . import config, control as control_mod, protocol, tools, updater
from .download_jobs import CustomJob, PlaylistDownloadJob, QuickJob
from .info_jobs import AnalyzeJob, PlaylistEditJob, preset_of
from .jobs import UpdateJob
from .protocol import T, emit, status

log = logging.getLogger(__name__)
JOBS = {job.command: job for job in (QuickJob, CustomJob, PlaylistDownloadJob,
                                     AnalyzeJob, PlaylistEditJob, UpdateJob)}
LANES = ('download', 'info', 'update')


class State:
    """Data shared by all jobs."""
    def __init__(self):
        self.cfg = config.load()
        self.playlist = None         # loaded playlist and its selection
        self.playlist_cache = {}     # list ID -> entries
        self.analyzed = None         # metadata of the last analysed video

    def forget_playlists(self) -> None:
        """Drop the loaded and all cached playlists."""
        self.playlist = None
        self.playlist_cache.clear()
        self.analyzed = None


class Service:
    """Receives commands: cmd_<name>() handles short ones, the others start a job."""
    def __init__(self):
        logging.basicConfig(level=logging.INFO, format='%(levelname)s %(name)s: %(message)s',
                            stream=sys.stderr)
        self.state = State()
        self.jobs = {}                       # lane -> Control
        self.lock = threading.Lock()
        self.asks = {}                       # id -> queue for the answer
        self.ids = itertools.count(1)
        self.greeted = True                  # worker.py has sent 'ready' already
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
        self.cmd_cancel()

    def handle(self, message):
        """Execute a short command directly or start a job for it."""
        cmd = message.get('cmd')
        if cmd in JOBS:
            self.start(JOBS[cmd], message)
            return
        short = getattr(self, f'cmd_{cmd}', None)
        if short:
            short(message)

    # ---- short commands --------------------------------------------------
    def cmd_init(self, _message=None):
        """Send configuration, lane state and (later) the versions."""
        if not self.greeted:                 # the first one is sent by worker.py
            emit('ready', config=self.state.cfg, platform=sys.platform)
        self.greeted = False
        self.busy()
        threading.Thread(target=lambda: emit('versions', versions=tools.versions()),
                         daemon=True).start()

    def cmd_config(self, message):
        """Keep changed settings."""
        values = {k: v for k, v in message['values'].items() if k in config.SCHEMA}
        self.state.cfg.update(values)
        config.save(self.state.cfg)
        if self.state.analyzed and any(k.startswith('pref_') for k in values):
            emit('preset', preset=preset_of(self.state.cfg, self.state.analyzed))

    def cmd_clear(self, _message=None):
        """The input fields were cleared."""
        self.state.forget_playlists()

    def cmd_reply(self, message):
        """Answer of a dialog."""
        answers = self.asks.pop(message.get('ask_id'), None)
        if answers:
            answers.put(message.get('result'))

    def cmd_pause(self, _message=None):
        """Pause the running download."""
        job = self.jobs.get('download')
        if job:
            job.resumed.clear()

    def cmd_resume(self, _message=None):
        """Continue a paused download."""
        job = self.jobs.get('download')
        if job:
            job.resumed.set()

    def cmd_cancel(self, _message=None):
        """Cancel all jobs and release threads waiting for a dialog answer."""
        for job in list(self.jobs.values()):
            job.cancel()
        for ask_id in list(self.asks):
            self.cmd_reply({'ask_id': ask_id})

    def cmd_reset_packages(self, _message=None):
        """Go back to the bundled packages."""
        if self.jobs:
            status('status_download_busy')
            return
        updater.reset()
        emit('restart_required', msg=T('msg_reset_done'))

    # ---- jobs ------------------------------------------------------------
    def busy(self):
        """Tell the GUI which lanes are occupied."""
        emit('busy', **{lane: lane in self.jobs for lane in LANES})

    def start(self, job_class, message):
        """Start a job thread unless its lane is blocked."""
        lane = job_class.lane
        with self.lock:
            # An update replaces packages, so it needs the backend to itself.
            if lane in self.jobs or 'update' in self.jobs or (lane == 'update' and self.jobs):
                status('status_download_busy')
                return
            control = self.jobs[lane] = control_mod.Control()
        self.busy()
        threading.Thread(target=self.work, args=(job_class, message, control), daemon=True).start()

    def ask_for(self, control):
        """Create the ask() function of a job."""
        def ask(kind, **data):
            """Show a dialog in the GUI and block until the reply arrives."""
            control.check()
            ask_id, answers = next(self.ids), queue.Queue()
            self.asks[ask_id] = answers
            control.check()      # cancel() may have run before the entry existed
            emit('ask', ask_id=ask_id, kind=kind, **data)
            result = answers.get()
            control.check()
            return result
        return ask

    def work(self, job_class, message, control):
        """Thread body: run one job and free its lane."""
        control.bind()
        try:
            job_class(self.state, control, self.ask_for(control), message).execute()
        finally:
            with self.lock:
                self.jobs.pop(job_class.lane, None)
            self.busy()
