"""Command line version of the GUI's update button (same code, same target folder)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from ytd import updater  # noqa: E402

# Activate first, so the list shows the versions actually in use.
updater.activate()
from importlib import metadata  # noqa: E402
from ytd.control import Control  # noqa: E402

print('[INFO] Installed packages:')
for package in updater.PACKAGES:
    name = package.split('[')[0]
    try:
        print(f'[FOUND] {package} (version: {metadata.version(name)})')
    except metadata.PackageNotFoundError:
        print(f'[MISSING] {package}')
print('[ACTION] Checking for updates...')
try:
    changed = updater.update(Control(), print)
except Exception as exc:
    print(f'[ERROR] Installation or update failed: {exc}')
    sys.exit(1)
print('[SUCCESS] Update installed.' if changed else '[OK] All packages are present and up to date!')
