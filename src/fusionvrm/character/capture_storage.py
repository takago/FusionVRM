"""Save local user assets without overwriting existing files."""
import base64
import json
from pathlib import Path
from datetime import datetime
from uuid import uuid4
from fusionvrm.core.paths import create_private

MAX_VRMA = 64 * 1024 * 1024
MAX_PHOTO = 64 * 1024 * 1024


def import_motion(root, source):
    from fusionvrm.motion.text_motion import validate_vrma
    source = Path(source)
    if source.suffix.lower() != '.vrma' or not source.is_file() or source.stat().st_size > MAX_VRMA:
        raise ValueError('VRMAファイルが不正か大きすぎます')
    with source.open('rb') as f:
        data = f.read(MAX_VRMA + 1)
    if len(data) > MAX_VRMA:
        raise ValueError('VRMAファイルが大きすぎます')
    validate_vrma(data)
    directory = Path(root) / 'motions'
    for i in range(10000):
        name = source.name if not i else f'{source.stem}-{i}{source.suffix}'
        target = directory / name
        if create_private(target, data):
            return target
        if not target.is_symlink() and target.is_file() and target.stat().st_size == len(data) and target.read_bytes() == data:
            return target
    raise ValueError('同名のVRMAファイルが多すぎます')


def save_photo_pair(root, value):
    if len(value) > 2 * (MAX_PHOTO * 4 // 3 + 32) + 100:
        raise ValueError('撮影データが大きすぎます')
    pair = json.loads(value)
    if not isinstance(pair, dict) or set(pair) != {'background', 'transparent'}:
        raise ValueError('撮影データが不正です')
    decoded = {}
    for kind, url in pair.items():
        if not isinstance(url, str) or not url.startswith('data:image/png;base64,'):
            raise ValueError('PNG形式ではありません')
        data = base64.b64decode(url.split(',', 1)[1], validate=True)
        if len(data) > MAX_PHOTO or not data.startswith(b'\x89PNG\r\n\x1a\n'):
            raise ValueError('PNG形式ではないか大きすぎます')
        decoded[kind] = data
    directory = Path(root) / 'photos'
    stem = datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + uuid4().hex[:8]
    written = []
    try:
        for kind in ('background', 'transparent'):
            path = directory / (stem + '-' + kind + '.png')
            if not create_private(path, decoded[kind]):
                raise FileExistsError(path)
            written.append(path)
    except BaseException:
        for path in written:
            path.unlink(missing_ok=True)
        raise
    return written
