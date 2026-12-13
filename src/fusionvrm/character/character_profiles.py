"""Character profiles in application-owned config.json."""
from pathlib import Path
import math
from uuid import uuid4
from copy import deepcopy
from fusionvrm.core.paths import DATA_DIR as ROOT
from fusionvrm.realtime.realtime_preferences import preferences
from fusionvrm.realtime.realtime_client import DEFAULTS


def model_path(value):
    p=Path(value).expanduser()
    return (ROOT/p).resolve() if not p.is_absolute() else p.resolve()


def active(config):
    return next((p for p in config.get('characters',[]) if p['id']==config.get('active_character')),None)


def new_profile(model='',name=None):
    return dict(id=uuid4().hex,name=name or (Path(model).stem if model else '新しいキャラクター'),vrm=str(model),voice='',system_prompt=DEFAULTS['instructions'],view=dict(framing='full',zoom=1.,height=680))


def migrate(config):
    if 'characters' not in config:
        p=new_profile(config.get('model',''))
        rt=preferences(DEFAULTS,config.get('realtime',{}));p.update(voice=rt['voice'],system_prompt=rt['instructions'])
        p['view'].update({k:v for k,v in config.get('view',{}).items() if k in ('framing','zoom','height')})
        config['characters']=[p];config['active_character']=p['id']
    if not active(config):
        if not config['characters']:config['characters'].append(new_profile())
        config['active_character']=config['characters'][0]['id']
    for p in config['characters']:
        v=p.setdefault('view',{})
        if v.get('framing') not in ('full','upper','bust','face'):v['framing']='full'
        for key,default,lo,hi in [('zoom',1.,.5,2.),('height',680,180,2400)]:
            try:
                value=float(v.get(key,default));value=max(lo,min(hi,value)) if math.isfinite(value) else default
            except (TypeError,ValueError):value=default
            v[key]=int(value) if key=='height' else value
    config['schema_version']=max(1,config.get('schema_version',1))
    config.pop('model',None)
    rt=config.get('realtime',{})
    for k in ('voice','instructions'):rt.pop(k,None)
    return active(config)


def session_config(config, common):
    p=active(config)
    return {**common,'voice':p['voice'],'instructions':p['system_prompt']} if p else dict(common)


def common_config(cfg):
    return {k:v for k,v in cfg.items() if k not in ('voice','instructions')}


def duplicate(profile):
    p=deepcopy(profile);p.update(id=uuid4().hex,name=profile['name']+'（コピー）');return p
