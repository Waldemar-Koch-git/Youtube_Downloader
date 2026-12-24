"""yt-dlp option sets for analysis and for every download mode."""
from . import naming, player_cache, tools


def base(cfg: dict) -> dict:
    """Options every yt-dlp call needs (FFmpeg, QuickJS, browser cookies)."""
    opts = {'ffmpeg_location': tools.ffmpeg_path(), 'quiet': False,
            'no_warnings': False, 'socket_timeout': 20, 'color': 'never'}
    qjs = tools.tool('qjs')
    opts['js_runtimes'] = {'quickjs': {'path': qjs}} if qjs else {}
    player_cache.enable(opts)
    browser = cfg.get('cookies_browser', '').strip()
    if browser:
        opts['cookiesfrombrowser'] = (browser, None, None, None)
    return opts


def download(mode: str, cfg: dict) -> dict:
    """base() plus metadata and thumbnail handling ('_..._ffmpeg' marks our own embedding)."""
    opts = base(cfg)
    pps = []
    if cfg['write_tags']:
        pps.append({'key': 'FFmpegMetadata', 'add_metadata': True, 'add_chapters': False})
    if cfg['write_thumbnail']:
        opts['writethumbnail'] = True
        kind = 'video' if mode.startswith('video') else {'audio_mp3': 'mp3', 'audio_opus': 'opus'}.get(mode)
        if kind:
            opts[f'_{kind}_embed_ffmpeg'] = opts['ffmpeg_location']
        else:
            pps.append({'key': 'EmbedThumbnail'})
    if pps:
        opts['postprocessors'] = pps
    return opts


def audio_extract(opts: dict, codec: str, quality: str) -> dict:
    """Add audio extraction to opts (codec, quality) as the first post-processor."""
    drop = {'FFmpegExtractAudio'} | ({'EmbedThumbnail'} if codec == 'opus' else set())
    opts['postprocessors'] = [{
        'key': 'FFmpegExtractAudio', 'preferredcodec': codec, 'preferredquality': quality,
    }] + [p for p in opts.get('postprocessors', []) if p['key'] not in drop]
    if codec == 'opus' and opts.get('writethumbnail'):
        opts['_opus_embed_ffmpeg'] = opts['ffmpeg_location']
    return opts


_VIDEO_FORMATS = {
    'video_mp4_m4a': ('bestvideo[ext=mp4][vcodec^=avc]+bestaudio[ext=m4a]'
                      '/bestvideo[ext=mp4]+bestaudio[ext=m4a]'
                      '/bestvideo[ext=mp4]+bestaudio/best'),
    'video_mp4': ('bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo[ext=mp4]+bestaudio'
                  '/bestvideo+bestaudio/best'),
    'video_best': 'bestvideo+bestaudio/best',
}


def for_mode(mode: str, bitrate: str, cfg: dict) -> tuple:
    """Return (options, target folder) for one of the quick download modes."""
    opts = download(mode, cfg)
    if mode.startswith('audio'):
        dest = cfg['audio_path']
        if mode == 'audio_mp3':
            opts['format'] = 'bestaudio/best'
            audio_extract(opts, 'mp3', bitrate)
        else:
            opts['format'] = ('bestaudio[ext=webm][acodec=opus]/bestaudio[acodec=opus]'
                              '/bestaudio/best')
            audio_extract(opts, 'opus', '0')
    else:
        dest = cfg['video_path']
        opts['format'] = _VIDEO_FORMATS.get(mode, _VIDEO_FORMATS['video_best'])
        merge = {'video_mp4_m4a': 'mp4', 'video_best': 'mkv'}.get(mode)
        if mode == 'video_mp4' and cfg['video_format'] != 'original':
            merge = 'mkv' if cfg['video_format'] == 'mkv' else 'mp4'
        if merge:
            opts['merge_output_format'] = merge
    opts['outtmpl'] = naming.template_for(dest)
    return opts, dest


def custom(video_id, audio_id, cfg: dict) -> tuple:
    """Return (options, target folder) for manually chosen stream IDs."""
    opts = download('video_mp4' if video_id else 'audio_mp3', cfg)
    opts['format'] = f'{video_id}+{audio_id}' if video_id and audio_id else video_id or audio_id
    dest = cfg['video_path'] if video_id else cfg['audio_path']
    opts['outtmpl'] = naming.template_for(dest)
    if video_id:
        if cfg['video_format'] in ('mkv', 'mp4'):
            opts['merge_output_format'] = cfg['video_format']
    elif cfg['audio_format'] in ('mp3', 'opus'):
        audio_extract(opts, cfg['audio_format'],
                      cfg['mp3_bitrate'] if cfg['audio_format'] == 'mp3' else '0')
    else:                                   # keep the original audio stream untouched
        opts['postprocessors'] = [p for p in opts.get('postprocessors', [])
                                  if p['key'] not in ('FFmpegExtractAudio', 'EmbedThumbnail')]
        for key in ('writethumbnail', '_mp3_embed_ffmpeg', '_opus_embed_ffmpeg'):
            opts.pop(key, None)
    return opts, dest
