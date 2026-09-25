#!/usr/bin/env bash

# Compatible with the Bash 3.2 shipped with macOS.
set -u

echo
echo "========================================"
echo "   yt-dlp Package Manager - Update & Check"
echo "========================================"
echo
echo "[INFO] Checking Python environment..."
echo

VENV_DIR="$HOME/.venvs/yt-downloader"
VENV_PYTHON="$VENV_DIR/bin/python"
if [ -x "$VENV_PYTHON" ]; then
    PYTHON_CMD="$VENV_PYTHON"
elif command -v python3 >/dev/null 2>&1; then
    PYTHON_CMD="$(command -v python3)"
elif command -v python >/dev/null 2>&1; then
    PYTHON_CMD="$(command -v python)"
else
    echo "[ERROR] Python is not installed or not on PATH."
    exit 1
fi

if ! PYTHON_VER=$("$PYTHON_CMD" --version 2>&1); then
    echo "[ERROR] Cannot run Python: $PYTHON_CMD"
    exit 1
fi
echo "[OK] $PYTHON_VER found ($PYTHON_CMD)"
echo

if ! "$PYTHON_CMD" -m pip --version >/dev/null 2>&1; then
    echo "[ERROR] pip is not available for $PYTHON_CMD."
    echo "Try: $PYTHON_CMD -m ensurepip --upgrade"
    exit 1
fi
echo "[OK] pip is available"
echo

# Linux and macOS use the system ffmpeg/ffprobe binaries. static-ffmpeg is
# needed only by the Windows GUI, so it is not installed here.
PACKAGES=("yt-dlp[default]" "mutagen")
TO_INSTALL=()
PRESENT_PACKAGES=()
PRESENT_BASES=()
PRESENT_VERSIONS=()

echo "[INFO] Checking installed packages..."
echo
for package in "${PACKAGES[@]}"; do
    base="${package%\[default\]}"
    if version=$("$PYTHON_CMD" -c "import importlib.metadata as m; print(m.version('$base'))" 2>/dev/null); then
        echo "[FOUND] $package (version: $version)"
        PRESENT_PACKAGES+=("$package")
        PRESENT_BASES+=("$base")
        PRESENT_VERSIONS+=("$version")
    else
        echo "[MISSING] $package"
        TO_INSTALL+=("$package")
    fi
done
echo

echo "[INFO] Checking for available updates..."
echo
if ! OUTDATED_LIST=$("$PYTHON_CMD" -m pip list --outdated --format=columns 2>&1); then
    echo "[ERROR] The update check failed:"
    echo "$OUTDATED_LIST"
    exit 1
fi

for i in "${!PRESENT_PACKAGES[@]}"; do
    package="${PRESENT_PACKAGES[$i]}"
    base="${PRESENT_BASES[$i]}"
    current="${PRESENT_VERSIONS[$i]}"
    latest=$(printf '%s\n' "$OUTDATED_LIST" |
        awk -v name="$base" 'tolower($1) == tolower(name) {print $3; exit}')
    if [ -n "$latest" ]; then
        echo "[UPDATE] $package: $current -> $latest"
        TO_INSTALL+=("$package")
    else
        echo "[CURRENT] $package is up to date ($current)"
    fi
done
echo

pip_install() {
    local output status
    output=$("$PYTHON_CMD" -m pip install --upgrade "$@" 2>&1)
    status=$?
    if [ "$status" -eq 0 ]; then
        echo "$output"
        return 0
    fi

    echo "$output"
    if [[ "$output" != *externally-managed-environment* ]] || [ "$PYTHON_CMD" = "$VENV_PYTHON" ]; then
        return "$status"
    fi

    echo "[INFO] Python is externally managed. Creating an isolated environment at $VENV_DIR"
    if ! mkdir -p "$(dirname "$VENV_DIR")"; then
        return 1
    fi
    if [ ! -x "$VENV_PYTHON" ] && ! "$PYTHON_CMD" -m venv "$VENV_DIR"; then
        echo "[ERROR] Could not create the virtual environment. Install Python's venv support."
        return 1
    fi
    PYTHON_CMD="$VENV_PYTHON"
    # A new environment needs all app packages, including those already in
    # the system Python installation.
    "$PYTHON_CMD" -m pip install --upgrade "${PACKAGES[@]}"
}

if [ "${#TO_INSTALL[@]}" -gt 0 ]; then
    echo "[ACTION] Installing missing packages and available updates..."
    echo
    if ! pip_install "${TO_INSTALL[@]}"; then
        echo "[ERROR] Installation or update failed."
        exit 1
    fi
    echo "[SUCCESS] Package installation completed."
else
    echo "[OK] All Python packages are present and up to date!"
fi
echo

echo "========================================"
echo "  Current installation:"
echo "========================================"
echo
"$PYTHON_CMD" -c "import importlib.metadata as m; print('yt-dlp: version ' + m.version('yt-dlp'))" 2>/dev/null || echo "yt-dlp: not available"
"$PYTHON_CMD" -c "import importlib.metadata as m; print('mutagen: version ' + m.version('mutagen'))" 2>/dev/null || echo "mutagen: not available"

if command -v ffmpeg >/dev/null 2>&1 && command -v ffprobe >/dev/null 2>&1; then
    echo "ffmpeg and ffprobe: available"
else
    echo "[WARNING] ffmpeg or ffprobe is missing. Install ffmpeg with Homebrew (macOS) or your package manager (Linux)."
fi

if [ "$PYTHON_CMD" = "$VENV_PYTHON" ]; then
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    echo "Run the GUI with: \"$PYTHON_CMD\" \"$SCRIPT_DIR/yt_downloader_gui.py\""
fi

echo
echo "[DONE] All checks completed!"
echo
