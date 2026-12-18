"""Provider-independent audio validation and atomic publication for local playback."""
import asyncio
import json
import shutil
import tempfile
from pathlib import Path
from asyncjob import JobError


def audio_type(path):
    with path.open('rb') as f:
        head = f.read(12)
    if head.startswith(b'fLaC'):
        return 'flac', 'audio/flac'
    if len(head) >= 12 and head[:4] in (b'RIFF', b'RF64') and head[8:12] == b'WAVE':
        return 'wav', 'audio/wav'
    if (len(head) >= 10 and head.startswith(b'ID3')) or (len(head) >= 4 and head[0] == 255 and head[1] & 0xe0 == 0xe0 and head[1] & 0x06 != 0 and head[2] & 0xf0 not in (0, 0xf0)):
        return 'mp3', 'audio/mpeg'
    raise JobError('取得したファイルはMP3・FLAC・WAVではありません')


def publish_download(manager,j,cfg,fetch, *, default_title="外部楽曲", style=None):
    """Single atomic local publication path for all music sources."""
    args=j.arguments
    root = manager.output_root(cfg) / 'music'; root.mkdir(parents=True, exist_ok=True, mode=0o700)
    stage = Path(tempfile.mkdtemp(prefix='.music-', dir=root)); final = root / j.id; published = False
    try:
        dest = stage / 'audio.download'
        truncated = asyncio.run(fetch(dest)); j.check()
        ext, mime = audio_type(dest)
        name = 'song.' + ext; dest.rename(stage / name)
        metadata = {'title': args.get('title') or default_title, 'lyrics': args['lyrics'], 'truncated': bool(truncated)}
        if style is not None:
            metadata['style'] = style
        (stage / 'song.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding='utf-8')
        from fusionvrm.media.music_display import display_options
        display=display_options(j.private.get('display',{}))
        if display.get('display_css') or 'visual_html' in display:
            (stage/'display.json').write_text(json.dumps({k:v for k,v in display.items() if k!='board_id'},ensure_ascii=False),encoding='utf-8')
        artifacts = [{'role': 'music' , 'path': str(final / name), 'mime_type': mime},
                     {'role': 'metadata', 'path': str(final / 'song.json'), 'mime_type': 'application/json'}]
        result = {'artifacts': artifacts, **metadata}
        def commit():
            nonlocal published
            stage.rename(final); published = True
        j.complete(result, summary=artifacts[0]['path'], commit=commit)
        return result
    finally:
        if not published: shutil.rmtree(stage, ignore_errors=True)
