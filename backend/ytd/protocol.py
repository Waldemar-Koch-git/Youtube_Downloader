"""JSON-lines transport. stdout carries only protocol messages."""
import json
import os
import sys
import threading

_out = None
_in = None
_lock = threading.Lock()


def take_over_stdio() -> None:
    """Reserve the real stdin/stdout for the protocol.

    yt-dlp prints to stdout and FFmpeg inherits (and reads) the standard
    handles, so fd 1 is redirected to stderr and fd 0 to the null device.
    """
    global _out, _in
    _in = os.fdopen(os.dup(0), 'r', encoding='utf-8', errors='replace')
    _out = os.fdopen(os.dup(1), 'w', encoding='utf-8', newline='\n')
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.close(null)
    os.dup2(2, 1)
    sys.stdout = sys.stderr


def emit(event: str, **data) -> None:
    """Send one event to the GUI (thread-safe)."""
    line = json.dumps({'event': event, **data}, ensure_ascii=False, default=str)
    with _lock:
        _out.write(line + '\n')
        _out.flush()


def lines():
    """Yield the commands from the GUI, one JSON object per line."""
    for raw in _in:
        raw = raw.strip()
        if not raw:
            continue
        try:
            message = json.loads(raw)
        except json.JSONDecodeError:
            print('Invalid protocol line ignored', file=sys.stderr)
            continue
        if isinstance(message, dict):
            yield message


def T(key: str, **params) -> dict:
    """A translatable text; the GUI renders it in the active language."""
    return {'key': key, 'params': params}
