"""Transport-independent JSON request validation (protocol version 1.0)."""
import copy
import json
import time
import uuid

class JobError(Exception): pass
class Cancelled(Exception): pass


def json_copy(value):
    try:
        return json.loads(json.dumps(value, allow_nan=False))
    except (TypeError, ValueError, OverflowError):
        raise JobError('JSON互換データで指定してください') from None


def request_copy(request):
    r = json_copy(request)
    if not isinstance(r, dict) or set(r) - {'executor', 'arguments', 'options', 'context'}:
        raise JobError('ジョブ形式が不正です')
    name = r.get('executor')
    if not isinstance(name, str) or not name or not all(isinstance(r.get(k, {}), dict) for k in ('arguments', 'options', 'context')):
        raise JobError('ジョブ形式が不正です')
    r = {k: r.get(k, {}) for k in ('executor', 'arguments', 'options', 'context')}
    opts = r['options']
    timeout = opts.get('timeout', 900)
    group = opts.get('group')
    policy = opts.get('policy', 'parallel')
    if set(opts) - {'timeout', 'group', 'policy'} or type(timeout) not in (int, float) or not 1 <= timeout <= 7200 or policy not in ('parallel', 'replace') or (group is not None and not isinstance(group, str)) or (policy == 'replace' and not group):
        raise JobError('実行条件が不正です')
    r['options'] = {'timeout': timeout, 'group': group, 'policy': policy}
    return r


def make_event(row, executor, previous):
    """Serialize a lifecycle transition without exposing internal job state."""
    state = row['state']
    event_type = ('started' if state == 'running' and previous == 'queued'
                  else {'running': 'progress', 'converting': 'progress'}.get(state, state))
    return {
        'version': '1.0',
        'event_id': uuid.uuid4().hex,
        'job_id': row['id'],
        'type': 'job.' + event_type,
        'executor': executor,
        'status': state,
        'timestamp': time.time(),
        'stage': row['stage'],
        'progress': row.get('progress'),
        'result': copy.deepcopy(row.get('job_result')) if state == 'completed' else None,
        'error': row['stage'] if state == 'failed' else None,
        'context': copy.deepcopy(row['job_context']),
    }
