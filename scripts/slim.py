"""Removes parts of the bundled Python that the app never uses (only from a built package).
Usage:  python -I slim.py <python folder inside the package>
pip stays: the in-app package update needs it.
"""
import shutil
import sys
from pathlib import Path

# Windows ignores upper/lower case, so each layout has its own list: "lib/thread*" would also
# delete Lib\\threading.py there.
WINDOWS = (
    'tcl', 'include', 'libs', 'DLLs/_tkinter*', 'DLLs/tcl[0-9]*', 'DLLs/tk[0-9]*',
    'Lib/tkinter', 'Lib/idlelib', 'Lib/ensurepip',
)
UNIX = (   # Linux / macOS
    'include', 'lib/tcl[0-9]*', 'lib/tk[0-9]*', 'lib/itcl[0-9]*', 'lib/thread[0-9]*',
    'lib/libtcl*', 'lib/libtk*', 'lib/python3*/tkinter', 'lib/python3*/idlelib',
    'lib/python3*/ensurepip', 'lib/python3*/lib-dynload/_tkinter*',
)
PATTERNS = WINDOWS if sys.platform == 'win32' else UNIX

root = Path(sys.argv[1])
for pattern in PATTERNS:
    for path in list(root.glob(pattern)):
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink()
