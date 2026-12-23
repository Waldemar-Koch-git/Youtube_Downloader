#!/usr/bin/env bash
# Updates the Python packages (command line version of the update button).
set -eu
cd "$(dirname "${BASH_SOURCE[0]}")"
if [ ! -x python/bin/python3 ]; then echo "[ERROR] Bundled Python missing. Run ./setup.sh first."; exit 1; fi
exec python/bin/python3 -I -B scripts/update.py
