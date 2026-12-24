#!/usr/bin/env bash
# Builds QuickJS (qjs) into vendor/quickjs/<target>/.
#   bash scripts/build_quickjs.sh linux-x64|macos-arm64|macos-x64|windows-x64
# windows-x64 is cross-compiled on Linux (mingw-w64); the others are built natively.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
. "$root/versions.env"
target="${1:?target missing}"
exe=''; strip=strip; args=(); tools=(curl make)
case "$target" in
    linux-x64)   tools+=(gcc) ;;
    macos-*)     tools+=(clang) ;;
    windows-x64)
        exe=.exe; strip=x86_64-w64-mingw32-strip; tools+=(gcc x86_64-w64-mingw32-gcc)
        args=(CONFIG_WIN32=y LDFLAGS=-static) ;;
    *) echo "[ERROR] Unknown target: $target"; exit 1 ;;
esac
for t in "${tools[@]}"; do
    command -v "$t" >/dev/null || { echo "[ERROR] Missing build tool: $t (see README_linux.md / README_macos.md)"; exit 1; }
done

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
curl -fL --retry 3 -o "$work/quickjs.tar.gz" "https://codeload.github.com/bellard/quickjs/tar.gz/$QUICKJS_COMMIT"
if command -v sha256sum >/dev/null; then sum=$(sha256sum "$work/quickjs.tar.gz"); else sum=$(shasum -a 256 "$work/quickjs.tar.gz"); fi
[ "${sum%% *}" = "$SHA_quickjs" ] || { echo "[ERROR] Checksum mismatch for QuickJS."; exit 1; }
tar -xzf "$work/quickjs.tar.gz" -C "$work"
src="$work/quickjs-$QUICKJS_COMMIT"
make -C "$src" -j4 ${args[@]+"${args[@]}"} "qjs$exe"

out="$root/vendor/quickjs/$target"
mkdir -p "$out"
"$strip" -o "$out/qjs$exe" "$src/qjs$exe"
cp "$src/LICENSE" "$out/LICENSE-quickjs.txt"
echo "$QUICKJS_COMMIT" > "$out/BUILD"
echo "[DONE] $out/qjs$exe"
