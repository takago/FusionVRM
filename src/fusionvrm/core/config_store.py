"""Unified JSON settings; TOML is read only for legacy import."""
import json
import os
import tempfile
import tomllib
from pathlib import Path
from urllib.parse import urlsplit
from fusionvrm.motion.text_motion import TextMotion
from fusionvrm.motion.motion_api import MOTION_API_URL, generation_url

from fusionvrm.core.paths import CONFIG_DIR, RESOURCES as ROOT
CONFIG = CONFIG_DIR / 'config.json'


def read_gui_config(path=CONFIG):
    """Load existing GUI state without altering its schema or defaults."""
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}


def write_config(path, data):
    """Atomic private local config, including when replacing an existing file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.config-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            os.fchmod(f.fileno(), 0o600)
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write('\n')
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)

REASONING_EFFORTS = ('none','low','medium','high','auto')
DEFAULTS = {
    'autonomous': dict(enabled=False, emotion_enabled=False, motion_enabled=False, analysis_interval=1.5, motion_interval=3., motion_frequency="normal", max_audio_seconds=12., silence_seconds=.45, stale_seconds=5., manual_override_seconds=8., motion_cache=False, disposable=True),
    'stt': dict(enabled=True, api_key='', base_url='http://127.0.0.1:8000/v1', model='', language='ja', timeout=30.),
    'llm': dict(enabled=True, api_key='', base_url='http://127.0.0.1:8000/v1', model='', temperature=.2, reasoning_effort='auto', timeout=30.),
    'motion_api': dict(enabled=False, api_key='', url=MOTION_API_URL, duration=3., timeout=120., pose_conditioning=True, pose_stream=True, pose_recognition=False, pose_fps=20, behavior_mode="off", behavior_policy="", server_steps=True, steps=4, low_latency=True, stream=True, continuous_chunk_duration=8., idle_return=True, idle_return_delay=7., idle_return_standing_prompt="A person is standing in a relaxed posture.", idle_return_other_prompt="A person naturally gets up.", idle_return_standing_duration=3., idle_return_other_duration=3.),
    'expression': dict(intensity=.7, fade_in=.4, fade_out=.8, duration=4.),
    'mcp': dict(enabled=False, host='127.0.0.1', port=17869),
    'websocket': dict(enabled=False),
    'debug': dict(enabled=True),
}

def remove_retired_settings(raw):
    changed = False
    motion = raw.get('motion_api', {})
    if isinstance(motion, dict) and 'music_motion' in motion:
        motion.pop('music_motion')
        changed = True
    for key in ('chrono', 'board_avatar_front'):
        if key in raw:
            raw.pop(key)
            changed = True
    rt = raw.get('realtime', {})
    for key in list(rt):
        if key.startswith('proactive'):
            rt.pop(key); changed = True
    media = raw.get('media', {})
    if isinstance(media, dict):
        # Retired credentials must never be reused or enable external downloads.
        for key in ('music_mcp_url', 'music_enabled', 'music_base_url', 'music_api_key', 'music_cot', 'music_demucs_python', 'notify'):
            if key in media:
                media.pop(key); changed = True
    return changed


def migrate_motion_settings(raw):
    if 'text_to_vrma' not in raw:
        return False
    old = raw.pop('text_to_vrma')
    if 'motion_api' not in raw:
        motion = {k: v for k,v in old.items() if k in DEFAULTS['motion_api']}
        try:
            motion['url'] = generation_url(str(motion.get('url', '')))
        except ValueError:
            # Credentials for another service must never follow a changed URL.
            motion.update(enabled=False, api_key='', url=MOTION_API_URL)
        raw['motion_api'] = motion
    return True


def initialize_config(path=CONFIG, legacy=None):
    from fusionvrm.core.paths import create_private
    path=Path(path); legacy=Path(legacy) if legacy is not None else path.with_name('config.toml')
    raw=read_gui_config(path)
    if not isinstance(raw,dict): raise ValueError('config.json must contain an object')
    migrated = migrate_motion_settings(raw)
    if migrated and path.exists():
        backup = path.with_name(path.name + '.pre-motion-api.bak')
        if not create_private(backup, path.read_bytes()) and backup.read_bytes() != path.read_bytes():
            raise ValueError('Existing migration backup differs: '+str(backup))
    if raw.get('unified_config_version') == 1:
        if not remove_retired_settings(raw) and not migrated: return False
        write_config(path,raw)
        return True
    old=tomllib.loads(legacy.read_text(encoding='utf-8')) if legacy.exists() else {}
    migrate_motion_settings(old)
    merged=dict(raw)
    for key, defaults in DEFAULTS.items():
        merged[key]={**defaults,**old.get(key,{}),**raw.get(key,{})}
    for key,value in old.items():
        if key not in merged: merged[key]=value
    remove_retired_settings(merged)
    validate_config(merged)
    for original in (path,legacy):
        if original.exists():
            backup=original.with_name(original.name+'.pre-v0153.bak')
            if not create_private(backup,original.read_bytes()) and backup.read_bytes()!=original.read_bytes():
                raise ValueError('Existing migration backup differs: '+str(backup))
    merged['unified_config_version']=1
    write_config(path,merged)
    return True


def read_config(path=CONFIG):
    path=Path(path)
    if path.suffix=='.toml':
        raw=tomllib.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        migrate_motion_settings(raw)
    else:
        initialize_config(path)
        raw=read_gui_config(path)
    return validate_config(raw)


def validate_config(raw):
    cfg={k:{**v,**raw.get(k,{})} for k,v in DEFAULTS.items()}
    for section in ('stt','llm','motion_api'):
        key=cfg[section]['api_key']
        if not isinstance(key,str) or any(ord(c)<32 or ord(c)>126 for c in key):
            raise ValueError(section+'.api_key must be a printable ASCII string')
    validate_reasoning_effort(cfg['llm']['reasoning_effort'])
    cfg['motion_api'].pop('music_motion', None)
    cfg['autonomous'].pop('generate_motion',None)  # obsolete: always generate
    for key in ('disposable','motion_cache'):
        if not isinstance(cfg['autonomous'][key],bool): raise ValueError('autonomous.'+key+' must be boolean')
    a=cfg['autonomous']
    if a['motion_frequency'] not in ('low','normal','high'):raise ValueError('autonomous.motion_frequency must be low, normal or high')
    for key,lo,hi in [('analysis_interval',.5,10),('motion_interval',1,60),('max_audio_seconds',3,30),('silence_seconds',.1,2),('stale_seconds',.2,10),('manual_override_seconds',0,120)]:
        if not lo<=float(a[key])<=hi: raise ValueError('autonomous.'+key)
    if a['max_audio_seconds']<a['analysis_interval']: raise ValueError('max_audio_seconds must be >= analysis_interval')
    for key in ('stt','llm'):
        s=cfg[key]; check_url(s['base_url'])
        if not 1<=float(s['timeout'])<=300: raise ValueError(key+'.timeout')
        if a['enabled'] and s['enabled'] and not s['model'].strip(): raise ValueError(key+'.model is required')
    e=cfg['expression']
    for key,hi in [('intensity',1),('fade_in',5),('fade_out',5),('duration',30)]:
        if not 0<=float(e[key])<=hi: raise ValueError('expression.'+key)
    m=cfg['mcp']
    if m['host']!='127.0.0.1' or not 1<=int(m['port'])<=65535: raise ValueError('Only localhost MCP is supported')
    steps=cfg['motion_api']['steps']
    if type(steps) is not int or not 1<=steps<=10:raise ValueError('ARDY steps must be 1–10')
    for key in ('pose_conditioning','idle_return','stream','low_latency','pose_stream','pose_recognition','server_steps'):
        if not isinstance(cfg['motion_api'][key],bool):raise ValueError('motion_api.'+key+' must be boolean')
    if not 1<=float(cfg['motion_api']['continuous_chunk_duration'])<=10:raise ValueError('motion_api.continuous_chunk_duration must be 1–10 seconds')
    if cfg['motion_api']['behavior_mode'] not in ('off','recovery','autonomous'):raise ValueError('Invalid behavior mode')
    if not isinstance(cfg['motion_api']['behavior_policy'],str) or len(cfg['motion_api']['behavior_policy'])>2000:raise ValueError('Invalid behavior policy')
    if not 1<=float(cfg['motion_api']['idle_return_delay'])<=300:raise ValueError('motion_api.idle_return_delay must be 1–300 seconds')
    for kind in ('standing','other'):
        m=cfg['motion_api']
        key='idle_return_'+kind+'_prompt'
        if not isinstance(m[key],str) or not 1<=len(m[key].strip())<=4000:raise ValueError('motion_api.'+key+' must contain 1–4000 characters')
        key='idle_return_'+kind+'_duration'
        if not 1<=float(m[key])<=10:raise ValueError('motion_api.'+key+' must be 1–10 seconds')
    if type(cfg['motion_api']['pose_fps']) is not int or not 5<=cfg['motion_api']['pose_fps']<=60:raise ValueError('pose_fps must be 5–60')
    TextMotion.validate(motion_config(cfg))
    return cfg

def motion_config(cfg):
    m = {**DEFAULTS['motion_api'], **cfg['motion_api']}
    return dict(endpoint=m['url'], duration=m['duration'], timeout=m['timeout'],
                steps=m['steps'], server_steps=m['server_steps'], low_latency=m['low_latency'], stream=m['stream'],
                pose_conditioning=m['pose_conditioning'], pose_stream=m['pose_stream'],pose_recognition=m['pose_recognition'],pose_fps=m['pose_fps'])

def check_url(url):
    u=urlsplit(url)
    if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.query or u.fragment: raise ValueError('Invalid HTTP endpoint')

def validate_reasoning_effort(value):
    if value not in REASONING_EFFORTS:
        raise ValueError('llm.reasoning_effort must be one of: '+', '.join(REASONING_EFFORTS))
    return value
