"""Embeds the downloaded thumbnail as a small JPEG cover, one writer class per file type."""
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


class CoverWriter:
    """Base class: puts a JPEG picture into one media file."""

    def __init__(self, media: str, ffmpeg: str, control):
        self.media, self.ffmpeg, self.control = media, ffmpeg, control

    def write(self, jpg: str) -> None:
        """Embed the picture; raises if that fails."""
        raise NotImplementedError


class TagCover(CoverWriter):
    """Files whose tags mutagen can edit in place."""

    def write(self, jpg: str) -> None:
        """Read the picture and store it in the tags."""
        with open(jpg, 'rb') as fh:
            self.store(fh.read())

    def store(self, data: bytes) -> None:
        """Save the JPEG data in the tags."""
        raise NotImplementedError


class Mp3Cover(TagCover):
    """ID3 'APIC' frame."""

    def store(self, data: bytes) -> None:
        """ID3 v2.3, which Windows Explorer understands."""
        from mutagen.id3 import APIC, ID3, error as ID3Error
        try:
            tags = ID3(self.media)
        except ID3Error:
            tags = ID3()
        tags.delall('APIC')
        tags.add(APIC(encoding=3, mime='image/jpeg', type=3, desc='Cover', data=data))
        tags.save(self.media, v2_version=3)


class OpusCover(TagCover):
    """Vorbis comment 'metadata_block_picture'."""

    def store(self, data: bytes) -> None:
        """The picture is a base64 coded FLAC picture block."""
        from mutagen.flac import Picture
        from mutagen.oggopus import OggOpus
        picture = Picture()
        picture.type, picture.mime = 3, 'image/jpeg'
        picture.desc, picture.data = 'Cover', data
        audio = OggOpus(self.media)
        audio['metadata_block_picture'] = [base64.b64encode(picture.write()).decode('ascii')]
        audio.save()


class Mp4Cover(TagCover):
    """MP4 'covr' tag, written in place without copying the streams."""

    def store(self, data: bytes) -> None:
        """Keep the other tags, replace the picture."""
        from mutagen.mp4 import MP4, MP4Cover
        video = MP4(self.media)
        if video.tags is None:
            video.add_tags()
        video['covr'] = [MP4Cover(data, imageformat=MP4Cover.FORMAT_JPEG)]
        video.save()


class RemuxCover(CoverWriter):
    """Containers that FFmpeg has to write again (streams are copied)."""

    def write(self, jpg: str) -> None:
        """Remux into a temporary file, then replace the original."""
        stem, ext = os.path.splitext(self.media)
        temporary = stem + '_covtmp' + ext.lower()
        try:
            self.control.run([self.ffmpeg, '-y', *self.arguments(jpg), temporary])
            os.replace(temporary, self.media)
        finally:
            _remove(temporary)

    def arguments(self, jpg: str) -> list:
        """FFmpeg inputs and options, without the output file."""
        raise NotImplementedError


class MkvCover(RemuxCover):
    """The picture becomes an attachment."""

    def arguments(self, jpg: str) -> list:
        return ['-i', self.media, '-map', '0', '-c', 'copy', '-attach', jpg,
                '-metadata:s:t', 'mimetype=image/jpeg',
                '-metadata:s:t', 'filename=cover.jpg']


WRITERS = {'.mp3': Mp3Cover, '.opus': OpusCover, '.mp4': Mp4Cover, '.mkv': MkvCover}


def embed_cover(media: str, ffmpeg: str, control) -> None:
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
    jpg = stem + '_cover.jpg'
    writer = WRITERS.get(ext)
    embedded = False
    try:
        control.run([ffmpeg, '-y', '-i', source, '-vf', 'scale=500:-1', '-q:v', '4', jpg])
        if writer:
            writer(media, ffmpeg, control).write(jpg)
            embedded = True
    except Exception as exc:
        log.warning('Cannot embed thumbnail in %s: %s', media, exc)
    finally:
        _remove(jpg)
        if embedded:
            _remove(source)
