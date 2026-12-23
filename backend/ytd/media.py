"""Embeds the downloaded thumbnail as a small JPEG cover."""
import base64
import logging
import os

log = logging.getLogger(__name__)
_SOURCES = ('.webp', '.jpg', '.jpeg', '.png')


def _remove(path: str) -> None:
    """Delete a file if it exists; failures are only logged."""
    try:
        if os.path.isfile(path):
            os.remove(path)
    except OSError:
        log.warning('Cannot remove %s', path)


def embed_thumbnail(media: str, ffmpeg: str, control) -> None:
    """Embed the thumbnail lying next to a media file, then delete it."""
    if not media or not os.path.isfile(media):
        return
    stem, ext = os.path.splitext(media)
    ext = ext.lower()
    source = next((stem + e for e in _SOURCES if os.path.isfile(stem + e)), None)
    if not source:
        return
    if ext == '.webm':        # WebM cannot hold a cover picture
        _remove(source)
        return
    jpg, tmp = stem + '_cover.jpg', stem + '_covtmp' + ext
    embedded = False
    try:
        control.run([ffmpeg, '-y', '-i', source, '-vf', 'scale=500:-1', '-q:v', '4', jpg])
        with open(jpg, 'rb') as fh:
            data = fh.read()
        if ext == '.opus':
            from mutagen.flac import Picture
            from mutagen.oggopus import OggOpus
            picture = Picture()
            picture.type, picture.mime = 3, 'image/jpeg'
            picture.desc, picture.data = 'Cover', data
            audio = OggOpus(media)
            audio['metadata_block_picture'] = [base64.b64encode(picture.write()).decode('ascii')]
            audio.save()
            embedded = True
        elif ext == '.mp3':
            from mutagen.id3 import APIC, ID3, error as ID3Error
            try:
                tags = ID3(media)
            except ID3Error:
                tags = ID3()
            tags.delall('APIC')
            tags.add(APIC(encoding=3, mime='image/jpeg', type=3, desc='Cover', data=data))
            tags.save(media, v2_version=3)
            embedded = True
        elif ext in ('.mp4', '.mkv'):
            if ext == '.mkv':
                cmd = [ffmpeg, '-y', '-i', media, '-map', '0', '-c', 'copy', '-attach', jpg,
                       '-metadata:s:t', 'mimetype=image/jpeg',
                       '-metadata:s:t', 'filename=cover.jpg', tmp]
            else:
                cmd = [ffmpeg, '-y', '-i', media, '-i', jpg, '-map', '0', '-map', '1',
                       '-c', 'copy', '-disposition:v:1', 'attached_pic', tmp]
            control.run(cmd)
            os.replace(tmp, media)
            embedded = True
    except Exception as exc:
        log.warning('Cannot embed thumbnail in %s: %s', media, exc)
    finally:
        _remove(jpg)
        _remove(tmp)
        if embedded:
            _remove(source)
