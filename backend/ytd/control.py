"""Pause/cancel state of one running job, including its child processes."""
import subprocess
import sys
import threading
import weakref

import yt_dlp.utils

_current = threading.local()
_NO_WINDOW = {'creationflags': subprocess.CREATE_NO_WINDOW} if sys.platform == 'win32' else {}


class Cancelled(yt_dlp.utils.DownloadCancelled):
    msg = 'Download cancelled'


class Control:
    def __init__(self):
        self.cancelled = threading.Event()
        self.resumed = threading.Event()
        self.resumed.set()
        self._procs = weakref.WeakSet()

    def bind(self) -> None:
        _current.control = self

    def cancel(self) -> None:
        self.cancelled.set()
        self.resumed.set()
        for proc in list(self._procs):
            if proc.poll() is None:
                try:
                    proc.kill()
                except OSError:
                    pass

    def check(self) -> None:
        """Blocks while paused; raises once cancelled."""
        self.resumed.wait()
        if self.cancelled.is_set():
            raise Cancelled()

    def track(self, proc) -> None:
        self._procs.add(proc)
        if self.cancelled.is_set():
            proc.kill()

    def popen(self, cmd, **kwargs):
        proc = subprocess.Popen(cmd, **_NO_WINDOW, **kwargs)
        self.track(proc)
        return proc

    def run(self, cmd) -> None:
        proc = self.popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL)
        if proc.wait() != 0:
            self.check()
            raise subprocess.CalledProcessError(proc.returncode, cmd)


def _track_ytdlp_processes() -> None:
    """Let cancel() reach the FFmpeg/Node processes started by yt-dlp."""
    original = yt_dlp.utils.Popen.__init__

    def init(self, *args, **kwargs):
        original(self, *args, **kwargs)
        control = getattr(_current, 'control', None)
        if control:
            control.track(self)

    yt_dlp.utils.Popen.__init__ = init


_track_ytdlp_processes()
