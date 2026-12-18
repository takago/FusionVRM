"""FusionVRM history schema, retention and privacy policy (not engine state)."""
from asyncjob import ACTIVE, JsonHistory

MAX_HISTORY_ROWS = 300
HISTORY_KINDS = frozenset(('image', 'edit', 'video', 'music', 'music_download', 'music_mcp', 'motion'))
STATUS_FIELDS = ('id', 'kind', 'title', 'state', 'stage', 'created', 'started', 'ended', 'progress', 'media_id', 'song_title')


def _modified(path):
    try:
        return path.stat().st_mtime
    except OSError:
        return 0


def _validated_row(row):
    if not isinstance(row, dict) or row.get('kind') not in HISTORY_KINDS:
        return None
    if not all(isinstance(row.get(k), str) for k in ('id', 'title', 'state', 'stage')):
        return None
    if not isinstance(row.get('created'), (int, float)):
        return None
    if any(row.get(k) is not None and not isinstance(row[k], (int, float)) for k in ('started', 'ended')):
        return None
    row = dict(row)
    if row['state'] in ACTIVE:
        row.update(state='unknown', stage='以前のセッション（実行状態不明）')
    return row


def load_history(directory):
    rows = []
    paths = sorted(directory.glob('history-*.json'), key=_modified, reverse=True)
    budget = 16 * 1024**2
    for path in paths[:30]:
        try:
            if path.is_symlink() or path.stat().st_size > 8 * 1024**2:
                continue
            budget -= path.stat().st_size
            if budget < 0:
                break
            records = JsonHistory(path, max_bytes=8 * 1024**2).load()
            for record in records:
                row = _validated_row(record)
                if row is not None:
                    rows.append(row)
        except (OSError, ValueError, TypeError):
            continue
    rows.sort(key=lambda row: row['created'])
    return list(reversed(rows[-MAX_HISTORY_ROWS:]))


def history_projection(row):
    if row['kind'].startswith('import_'):
        return None
    omitted = {'job_result', 'job_context', 'remote_id'}
    if row['kind'] in ('music', 'music_download', 'music_mcp'):
        omitted.remove('job_result')
    if row['kind'] == 'video':
        omitted.remove('remote_id')
    return {key: value for key, value in row.items() if key not in omitted}


def public_status(row):
    return {key: row[key] for key in STATUS_FIELDS if key in row}
