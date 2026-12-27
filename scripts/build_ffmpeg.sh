#!/usr/bin/env bash
# Builds the minimal static LGPL ffmpeg into vendor/ffmpeg/<target>/.
#   bash scripts/build_ffmpeg.sh linux-x64|macos-arm64|macos-x64|windows-x64
# windows-x64 is cross-compiled on Linux (mingw-w64); the others are built natively.
# Set FFMPEG_WORK to keep the build folder (resumes an interrupted build).
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
. "$root/versions.env"
target="${1:?target missing}"
exe=''; host=(); cm=(); cross=(); tools=(curl make cmake pkg-config)
case "$target" in
    linux-x64)
        tools+=(gcc nasm)
        cross=(--enable-openssl --enable-version3 "--extra-libs=-lpthread -ldl") ;;
    macos-arm64)
        tools+=(clang)
        host=(--build=aarch64-apple-darwin)
        cross=(--enable-securetransport) ;;
    macos-x64)
        tools+=(clang nasm)
        cross=(--enable-securetransport) ;;
    windows-x64)
        exe=.exe; tools+=(x86_64-w64-mingw32-gcc nasm)
        host=(--host=x86_64-w64-mingw32)
        cm=(-DCMAKE_SYSTEM_NAME=Windows -DCMAKE_SYSTEM_PROCESSOR=x86_64 -DCMAKE_C_COMPILER=x86_64-w64-mingw32-gcc)
        cross=(--arch=x86_64 --target-os=mingw32 --cross-prefix=x86_64-w64-mingw32- --pkg-config=pkg-config
               --enable-schannel --extra-ldflags=-static) ;;
    *) echo "[ERROR] Unknown target: $target"; exit 1 ;;
esac
for t in "${tools[@]}"; do
    command -v "$t" >/dev/null || { echo "[ERROR] Missing build tool: $t (see README_linux.md / README_macos.md)"; exit 1; }
done

sha256() { if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1; }

# Pinned sources, kept for licence compliance.
src="$root/build-ffmpeg/sources"; mkdir -p "$src"
fetch() {  # name url checksum
    [ -f "$src/$1" ] && [ "$(sha256 "$src/$1")" = "$3" ] && return
    curl -fL --retry 3 -o "$src/$1" "$2"
    [ "$(sha256 "$src/$1")" = "$3" ] || { echo "[ERROR] Checksum mismatch for $1"; exit 1; }
}
fetch ffmpeg.tar.gz "https://github.com/FFmpeg/FFmpeg/archive/refs/tags/n$FFMPEG_VERSION.tar.gz" "$SHA_ffmpeg"
fetch lame.tar.gz "https://archive.ubuntu.com/ubuntu/pool/main/l/lame/lame_$LAME_VERSION.orig.tar.gz" "$SHA_lame"
fetch opus.tar.gz "https://github.com/xiph/opus/archive/refs/tags/v$OPUS_VERSION.tar.gz" "$SHA_opus"

# Build outside the project: FFmpeg cannot handle spaces in paths.
if [ -n "${FFMPEG_WORK:-}" ]; then
    work="$FFMPEG_WORK"
else
    work="$(mktemp -d /tmp/ytd-ffmpeg.XXXXXX)"
    trap 'rm -rf "$work"' EXIT
fi
pre="$work/prefix"; jobs="$(getconf _NPROCESSORS_ONLN)"
mkdir -p "$pre/lib"; cd "$work"
for a in ffmpeg lame opus; do
    [ -d $a ] || { mkdir $a; tar -xzf "$src/$a.tar.gz" -C $a --strip-components=1; }
done
# The GitHub archive has no version file; CMake needs one.
echo "PACKAGE_VERSION=\"$OPUS_VERSION\"" > opus/package_version

if [ "$target" = linux-x64 ]; then
    # Only the .a files are on the search path, so OpenSSL and zlib are linked statically.
    for lib in libssl.a libcrypto.a libz.a; do
        file="$(gcc -print-file-name=$lib)"
        [ -f "$file" ] || { echo "[ERROR] Missing $lib (install libssl-dev and zlib1g-dev)"; exit 1; }
        cp "$file" "$pre/lib/"
    done
fi

if [ ! -f "$pre/lib/libmp3lame.a" ]; then
    echo "[ACTION] LAME..."
    # LAME's configure leaves CFLAGS empty, which would build the encoder unoptimised.
    (cd lame && CFLAGS=-O3 ./configure ${host[@]+"${host[@]}"} --prefix="$pre" --disable-shared --disable-frontend \
        --disable-decoder >/dev/null && make -j"$jobs" >/dev/null 2>&1 && make install >/dev/null)
fi
if [ ! -f "$pre/lib/libopus.a" ]; then
    echo "[ACTION] Opus..."
    cmake -S opus -B opus/b ${cm[@]+"${cm[@]}"} -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$pre" \
        -DCMAKE_INSTALL_LIBDIR=lib -DOPUS_STACK_PROTECTOR=OFF -DOPUS_FORTIFY_SOURCE=OFF >/dev/null
    cmake --build opus/b -j"$jobs" >/dev/null && cmake --install opus/b >/dev/null
fi

join() { local IFS=,; echo "$*"; }
echo "[ACTION] FFmpeg $FFMPEG_VERSION (takes several minutes)..."
cd ffmpeg
if [ ! -f ffbuild/config.mak ]; then
    PKG_CONFIG_LIBDIR="$pre/lib/pkgconfig" ./configure "${cross[@]}" --prefix="$pre" --pkg-config-flags=--static \
      --extra-cflags="-I$pre/include" --extra-ldflags="-L$pre/lib" \
      --disable-everything --disable-autodetect --disable-doc --disable-debug --disable-ffplay --disable-ffprobe \
      --enable-small --enable-zlib --enable-libmp3lame --enable-libopus \
      --enable-protocol=$(join file pipe data concat crypto http https httpproxy tcp tls udp) \
      --enable-demuxer=$(join mov matroska ogg mp3 aac wav flac ac3 eac3 mpegts hls flv concat ffmetadata webvtt srt ass image2 image_jpeg_pipe image_png_pipe image_webp_pipe) \
      --enable-muxer=$(join mp4 mov ipod matroska webm mp3 ogg opus adts flac wav mpegts image2 mjpeg ffmetadata webvtt srt ass null) \
      --enable-decoder=$(join aac aac_latm mp3float opus vorbis flac alac ac3 eac3 pcm_s16le pcm_s24le pcm_f32le pcm_u8 h264 hevc vp8 vp9 mpeg4 webp png mjpeg webvtt subrip srt ass movtext) \
      --enable-encoder=$(join libmp3lame libopus mjpeg png pcm_s16le webvtt subrip srt ass movtext) \
      --enable-parser=$(join aac aac_latm ac3 av1 h264 hevc vp8 vp9 mpeg4video opus vorbis mpegaudio flac mjpeg png webp) \
      --enable-bsf=$(join aac_adtstoasc h264_mp4toannexb hevc_mp4toannexb vp9_superframe extract_extradata) \
      --enable-filter=$(join scale aresample aformat anull null format) > configure.log ||
        { tail -20 ffbuild/config.log; exit 1; }
fi
make -j"$jobs" "ffmpeg$exe" > make.log 2>&1 || { tail -30 make.log; exit 1; }

out="$root/vendor/ffmpeg/$target"; rm -rf "$out"; mkdir -p "$out"
cp "ffmpeg$exe" "$out/"
cp COPYING.LGPLv2.1 "$out/LICENSE-ffmpeg.txt"
[ "$target" != linux-x64 ] || cat COPYING.LGPLv3 >> "$out/LICENSE-ffmpeg.txt"
cp ../lame/COPYING "$out/LICENSE-lame.txt"
cp ../opus/COPYING "$out/LICENSE-opus.txt"
echo "$FFMPEG_BUILD" > "$out/BUILD"
echo "[OK] $out/ffmpeg$exe"
