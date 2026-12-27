#!/usr/bin/env bash
# Builds the distributable package for the current platform into dist/.
#   ./build.sh            portable folder (Linux) or .app (macOS)
#   ./build.sh appimage   Linux only: AppImage (needs tauri-cli and appimagetool, see README_linux.md)
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
. ./versions.env
[ -x python/bin/python3 ] && [ -x tools/ffmpeg ] && [ -x tools/qjs ] || { echo "[ERROR] Run ./setup.sh first."; exit 1; }
cargo build --release --locked --manifest-path src-tauri/Cargo.toml
# Compiled Tauri shell
bin=src-tauri/target/release/yt-downloader
mkdir -p dist

copy_runtime() {  # $1 = destination folder
    mkdir -p "$1"
    cp -R python tools "$1/"
    python/bin/python3 -I -B scripts/slim.py "$1/python"
    mkdir -p "$1/backend/ytd"
    cp backend/worker.py "$1/backend/"
    cp backend/ytd/*.py "$1/backend/ytd/"
}

case "$(uname -s)" in
# macOS: assemble, sign and zip the .app
Darwin)
    arch=$(uname -m); [ "$arch" = x86_64 ] && arch=x64
    app="dist/YT Downloader.app"
    rm -rf "$app"
    mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
    cp "$bin" "$app/Contents/MacOS/"
    cp src-tauri/icons/icon.icns "$app/Contents/Resources/"
    copy_runtime "$app/Contents/Resources"
    cp THIRD_PARTY.md "$app/Contents/Resources/"
    sed "s/@VERSION@/$APP_VERSION/g" scripts/Info.plist > "$app/Contents/Info.plist"
    # Ad-hoc signature: every Mach-O file first, then the bundle.
    find "$app/Contents/Resources" -type f \( -name '*.so' -o -name '*.dylib' -o -perm -u+x \) -print0 |
        while IFS= read -r -d '' f; do
            if file -b "$f" | grep -q Mach-O; then codesign --force --sign - "$f"; fi
        done
    codesign --force --sign - "$app"
    codesign --verify --strict "$app"
    # The ZIP holds the app and, next to it, the manuals.
    stage="dist/macos-$arch"
    rm -rf "$stage"
    mkdir -p "$stage"
    ditto "$app" "$stage/YT Downloader.app"
    cp -R docs "$stage/"
    ditto -c -k "$stage" "dist/YTDownloader-$APP_VERSION-macos-$arch.zip"
    rm -rf "$stage"
    ;;
# Linux: AppImage or portable tar.gz
Linux)
    if [ "${1:-}" = appimage ]; then
        tool="${APPIMAGETOOL:?Set APPIMAGETOOL to the appimagetool AppImage}"
        cargo tauri --version >/dev/null 2>&1 ||
            { echo "[ERROR] Run: cargo install tauri-cli --version '^$TAURI_CLI_VERSION' --locked"; exit 1; }
        rm -rf src-tauri/target/release/bundle/appimage
        APPIMAGE_EXTRACT_AND_RUN=1 cargo tauri build --bundles appimage
        appdir=$(find src-tauri/target/release/bundle/appimage -maxdepth 1 -name '*.AppDir' | head -n1)
        copy_runtime "$appdir/usr/lib/yt-downloader"
        cp -R docs "$appdir/usr/lib/yt-downloader/"
        rm -f src-tauri/target/release/bundle/appimage/*.AppImage
        ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$tool" "$appdir" "dist/YTDownloader-$APP_VERSION-linux-x64.AppImage"
    else
        out="dist/YTDownloader-$APP_VERSION-linux-x64"
        rm -rf "$out"
        copy_runtime "$out"
        cp -R docs "$out/"
        cp "$bin" update.sh README_linux.md THIRD_PARTY.md "$out/"
        chmod +x "$out/update.sh"
        mkdir -p "$out/scripts" && cp scripts/update.py "$out/scripts/"
        tar -C dist -czf "$out.tar.gz" "$(basename "$out")"
    fi
    ;;
*) echo "[ERROR] Use build.bat on Windows."; exit 1 ;;
esac
echo "[DONE] Output is in dist/"
