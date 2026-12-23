#!/usr/bin/env bash
# Downloads the portable Python, Node.js, FFmpeg and Python packages (Linux/macOS).
# Compatible with the Bash 3.2 shipped with macOS. No system Python is used.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
. ./versions.env

# Pick the Python build and checksum for this platform.
case "$(uname -s)-$(uname -m)" in
    Linux-x86_64)  platform=linux_x64;   triple=x86_64-unknown-linux-gnu ;;
    Darwin-arm64)  platform=macos_arm64; triple=aarch64-apple-darwin ;;
    Darwin-x86_64) platform=macos_x64;   triple=x86_64-apple-darwin ;;
    *) echo "[ERROR] Unsupported platform: $(uname -s) $(uname -m)"; exit 1 ;;
esac

# Download Python only if missing or of a different version.
if [ ! -x python/bin/python3 ] || [ "$(python/bin/python3 -I -c 'import platform;print(platform.python_version())')" != "$PYTHON_VERSION" ]; then
    echo "[ACTION] Downloading Python $PYTHON_VERSION ($triple)..."
    archive="$(mktemp)"
    trap 'rm -f "$archive"' EXIT
    curl -fL --retry 3 -o "$archive" "https://github.com/astral-sh/python-build-standalone/releases/download/$PBS_TAG/cpython-$PYTHON_VERSION+$PBS_TAG-$triple-install_only_stripped.tar.gz"
    var="SHA_$platform"
    if command -v sha256sum >/dev/null 2>&1; then actual=$(sha256sum "$archive"); else actual=$(shasum -a 256 "$archive"); fi
    if [ "${actual%% *}" != "${!var}" ]; then echo "[ERROR] Checksum mismatch for Python."; exit 1; fi
    rm -rf python
    tar -xzf "$archive"
fi
echo "[OK] Portable Python ready"

# Second stage: packages, FFmpeg, Node.js.
exec python/bin/python3 -I -B scripts/setup_tools.py
