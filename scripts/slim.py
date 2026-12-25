"""Prepares the bundled Python of a built package: removes unused parts and precompiles it.
Usage:  python -I slim.py <python folder inside the package>
pip stays: the in-app package update needs it.
"""
import compileall
import py_compile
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

# The app starts Python with -B, so nothing is cached at run time, and the portable
# Python ships its standard library without .pyc files: without this step it would be
# compiled again at every start. The hash mode is "unchecked" because the files never
# change and time stamps do not survive every ZIP tool. Package updates are installed
# elsewhere (data/packages) and are not affected.
library = root / ('Lib' if sys.platform == 'win32' else 'lib')
compileall.compile_dir(library, quiet=2, force=True, stripdir=root, prependdir='python',
                       invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
