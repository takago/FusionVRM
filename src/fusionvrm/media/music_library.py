"""Local generated music references shared by playback and AI Director.

Only completed history entries may be resolved; model output is never a path.
"""
import json
import re
from pathlib import Path

KINDS = frozenset(('music', 'music_download', 'music_mcp'))


def valid_music_id(value):
    return isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,80}', value) is not None


def music_path(row):
    path = Path(row.get('result') or '')
    if not (valid_music_id(row.get('id')) and path.is_absolute()
            and path.name in ('song.flac', 'song.mp3', 'song.wav')
            and path.parent.name == row['id'] and path.parent.parent.name == 'music'
            and path.is_file() and not path.is_symlink() and not path.parent.is_symlink()):
        raise ValueError('楽曲ファイルがありません')
    return path


def music_metadata(path):
    try:
        meta = path.with_name('song.json')
        if meta.is_symlink() or meta.stat().st_size > 256*1024:
            return {}
        data = json.loads(meta.read_text(encoding='utf-8'))
        if not isinstance(data, dict):
            return {}
        return {k: str(data.get(k) or '')[:n] for k, n in
                (('title', 200), ('lyrics', 12000), ('style', 2000))}
    except (OSError, ValueError, TypeError):
        return {}


def music_rows(rows):
    """Keep newest playable row per ID, preserving history order."""
    result = {}
    for row in rows:
        if row.get('kind') not in KINDS or row.get('state') != 'completed':
            continue
        try:
            path = music_path(row)
        except (OSError, ValueError, TypeError):
            continue
        result.setdefault(row['id'], (row, path))
    return result


def catalog(rows, limit=60):
    """Bound LLM context; do not expose filesystem paths or service credentials."""
    result = []
    for ident, (row, path) in list(rows.items())[:limit]:
        meta = music_metadata(path)
        result.append({'id': ident, 'title': meta.get('title') or str(row.get('title') or 'オリジナル曲')[:200],
                       'style': meta.get('style', '')[:400], 'lyrics_excerpt': meta.get('lyrics', '')[:600]})
    return result
