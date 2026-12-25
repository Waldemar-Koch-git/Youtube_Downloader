"""Entry point of the Python backend. Speaks JSON lines on stdin/stdout.

Started by the GUI as:  python -I -B -u -X utf8 backend/worker.py
"""
import os
import sys

# -I removes the script folder from sys.path, so add it explicitly.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ytd import protocol  # noqa: E402  (must run before anything prints)


def main() -> None:
    """Set up stdio and user packages, then run the command loop."""
    protocol.take_over_stdio()
    from ytd import config, paths, updater
    updater.activate()               # user-updated packages before "import yt_dlp"
    try:
        # Sent before the slow yt-dlp import, so the GUI can show the settings at once.
        protocol.emit('ready', config=config.load(), platform=sys.platform)
        from ytd.service import Service
        Service().run()
    except Exception as exc:         # e.g. broken update overlay
        import traceback
        traceback.print_exc()
        protocol.emit('fatal', error=str(exc), data_dir=str(paths.data_dir()))
        updater.reset()              # next start uses the bundled packages
        sys.exit(1)


if __name__ == '__main__':
    main()
