"""Brings a downloaded file into its final shape with one FFmpeg call.

Audio tracks are copied unless they have to be converted, subtitles are added,
language tags and default flags are set.
"""
import os
import re
import subprocess

from . import languages

_ENCODERS = {'mp3': 'libmp3lame', 'opus': 'libopus'}
_SUB_CODECS = {'.mkv': 'srt', '.mp4': 'mov_text', '.webm': 'webvtt'}
_MP4_UNSUPPORTED = ('opus', 'vorbis', 'flac')       # many players cannot play these in MP4


def audio_codecs(media: str, ffmpeg: str, control) -> list:
    """Codec name of every audio stream, read from the output of 'ffmpeg -i'."""
    proc = control.popen([ffmpeg, '-hide_banner', '-i', media], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    text = proc.communicate()[1].decode('utf-8', 'replace')
    control.check()
    return re.findall(r'Stream #\d+:\d+.*?: Audio: (\w+)', text)


def incompatible_codec(media: str, ffmpeg: str, control):
    """Name of an audio codec that many players cannot play in this container, or None."""
    if not media.lower().endswith('.mp4'):
        return None
    return next((c for c in audio_codecs(media, ffmpeg, control) if c in _MP4_UNSUPPORTED), None)


def target_extension(current: str, container, codec, several: bool) -> str:
    """Extension of the final video file."""
    if container:
        return '.' + container
    if several or (current == '.webm' and codec == 'mp3'):
        return '.mkv'
    return current


def srt_name(media: str, code: str, used: set) -> str:
    """'Title.de.srt' next to the media file; a second German one is 'Title.de-2.srt'."""
    stem, label, number = os.path.splitext(media)[0], code, 1
    while label in used:
        number += 1
        label = f'{code}-{number}'
    used.add(label)
    return f'{stem}.{label}.srt'


def to_srt(source: str, target: str, ffmpeg: str, control) -> None:
    """Write a subtitle file as SubRip."""
    if source.lower().endswith('.srt'):
        os.replace(source, target)
        return
    control.run([ffmpeg, '-y', '-i', source, '-c:s', 'srt', target])


def _disposition(is_default: bool) -> str:
    return 'default' if is_default else '0'


def _boxes(fh, start: int, end: int):
    """(type, body start, box end) of the MP4 boxes between two offsets."""
    while start + 8 <= end:
        fh.seek(start)
        header = fh.read(16)
        size, kind, body = int.from_bytes(header[:4], 'big'), header[4:8], start + 8
        if size == 1:                                # 64-bit size
            size, body = int.from_bytes(header[8:16], 'big'), start + 16
        elif size == 0:
            size = end - start
        if size < body - start:
            return
        yield kind, body, min(start + size, end)
        start += size


def disable_mp4_subtitles(media: str) -> None:
    """FFmpeg's MP4 muxer always switches the first subtitle track on: undo that."""
    with open(media, 'r+b') as fh:
        size = fh.seek(0, os.SEEK_END)
        for kind, body, end in _boxes(fh, 0, size):
            if kind != b'moov':
                continue
            for trak in [b for b in _boxes(fh, body, end) if b[0] == b'trak']:
                parts = {b[0]: b for b in _boxes(fh, trak[1], trak[2])}
                mdia = parts.get(b'mdia')
                hdlr = mdia and next((b for b in _boxes(fh, mdia[1], mdia[2])
                                      if b[0] == b'hdlr'), None)
                if not hdlr or b'tkhd' not in parts:
                    continue
                fh.seek(hdlr[1] + 8)                 # version/flags, pre_defined
                if fh.read(4) not in (b'sbtl', b'subt', b'text'):
                    continue
                flags_at = parts[b'tkhd'][1] + 3     # lowest flag byte, bit 0 = enabled
                fh.seek(flags_at)
                flags = fh.read(1)[0]
                fh.seek(flags_at)
                fh.write(bytes([flags & ~1]))


def finalize(media: str, ffmpeg: str, control, *, audio: list, default_audio: str, ext: str,
             codec=None, bitrate: str = '0', subs=(), default_sub: str = '') -> str:
    """Rewrite 'media' as 'ext' and return the new path.

    'audio' lists the language keys of the audio streams in their order, 'subs'
    holds (file, track) pairs to embed, 'codec' is 'mp3', 'opus' or None (keep).
    """
    stem, current = os.path.splitext(media)
    target = stem + ext
    temporary = f'{stem}_muxtmp{ext}'
    sources = audio_codecs(media, ffmpeg, control) if codec else []
    command = [ffmpeg, '-y', '-i', media]
    for path, _ in subs:
        command += ['-i', path]
    video = ext in _SUB_CODECS
    if video:
        command += ['-map', '0:V?', '-map', '0:a?']   # whatever sound was downloaded
    else:
        command += ['-map', '0:a']
    for index in range(len(subs)):
        command += ['-map', f'{index + 1}:0']
    command += ['-map_metadata', '0', '-c', 'copy']
    for index, code in enumerate(audio):
        if codec and index < len(sources) and sources[index] != codec:
            command += [f'-c:a:{index}', _ENCODERS[codec]]
            if codec == 'opus':
                command += [f'-b:a:{index}', '160k']
            elif bitrate == '0':                     # best quality, variable bitrate
                command += [f'-q:a:{index}', '0']
            else:
                command += [f'-b:a:{index}', f'{bitrate}k']
        if code:
            # MP3 has no tags per stream, the language (TLAN) belongs to the file.
            scope = '-metadata' if ext == '.mp3' else f'-metadata:s:a:{index}'
            command += [scope, f'language={languages.tag(code)}']
            if video:                                # in Ogg it would replace the song title
                command += [f'-metadata:s:a:{index}', f'title={languages.name(code)}']
        if len(audio) > 1:
            command += [f'-disposition:a:{index}', _disposition(code == default_audio)]
    for index, (_, track) in enumerate(subs):
        label = languages.name(track['code']) + ('' if track['kind'] == 'manual' else ' (auto)')
        command += [f'-c:s:{index}', _SUB_CODECS[ext],
                    f'-metadata:s:s:{index}', f"language={languages.tag(track['code'])}",
                    f'-metadata:s:s:{index}', f'title={label}',
                    f'-metadata:s:s:{index}', f'handler_name={label}',
                    f'-disposition:s:{index}', _disposition(track['id'] == default_sub)]
    if ext == '.mkv':                                # do not let FFmpeg pick a default itself
        command += ['-default_mode', 'passthrough']
    if ext == '.mp4':
        command += ['-movflags', '+faststart', '-strict', 'experimental']
    if ext == '.mp3':
        command += ['-id3v2_version', '3']
    try:
        control.run([*command, temporary])
        if ext == '.mp4' and subs and not default_sub:
            disable_mp4_subtitles(temporary)
        os.replace(temporary, target)
    finally:
        if os.path.isfile(temporary):
            os.remove(temporary)
    if target != media and current != ext:
        os.remove(media)
    return target
