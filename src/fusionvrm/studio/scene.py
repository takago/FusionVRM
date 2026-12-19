"""Strict declarative Studio format. Never execute LLM code in the avatar renderer."""
import copy
import json
import math
import re
import xml.etree.ElementTree as ET
from .cues import validate_cues
from fusionvrm.media.music_library import valid_music_id
from fusionvrm.core.numbers import is_number_in_range

MAX_SCENE_BYTES = 180_000
MAX_PARTICLES = 256
MAX_KEYS = 48
COLOR = re.compile(r'#[0-9a-fA-F]{6}\Z')
SVG_NS = 'http://www.w3.org/2000/svg'
SVG_TAGS = {'svg','g','path','rect','circle','ellipse','line','polyline','polygon','text','tspan'}
SVG_ATTRS = {'viewBox','width','height','x','y','x1','x2','y1','y2','cx','cy','r','rx','ry','d','points','transform','fill','stroke','opacity','fill-opacity','stroke-opacity','stroke-width','stroke-linecap','stroke-linejoin','fill-rule'}
SVG_TEXT_ATTRS = {'font-size','font-family','font-weight','text-anchor','dominant-baseline','dx','dy'}
SVG_VALUE = re.compile(r'[a-zA-Z0-9#.,+\-\s()%]*\Z')


def svg_texture(raw):
    """Only static, bounded geometry; reject active content and all references."""
    if not isinstance(raw, str) or not 0 < len(raw) <= 12000 or '<!' in raw or '<?' in raw:
        raise ValueError('SVG must be a small static svg fragment')
    try:root = ET.fromstring(raw)
    except ET.ParseError:raise ValueError('Invalid SVG') from None
    elements = list(root.iter())
    if len(elements) > 96:
        raise ValueError('SVG geometry limit')
    total_text = 0
    for el in elements:
        tag = el.tag
        if tag.startswith('{'+SVG_NS+'}'):
            tag = tag[len(SVG_NS)+2:]
        if tag not in SVG_TAGS or (tag == 'svg' and el is not root):
            raise ValueError('SVG tag not allowed')
        el.tag = tag
        is_text = tag in ('text','tspan')
        if (el.text or '').strip() and not is_text:
            raise ValueError('SVG text only allowed in text or tspan')
        if (el.tail or '').strip():
            raise ValueError('SVG trailing text not allowed; use tspan')
        if is_text:
            total_text += len(el.text or '')
            if total_text > 256:
                raise ValueError('SVG text limit (256 characters)')
            if tag == 'tspan' and any(child.tag.rsplit('}',1)[-1] != 'tspan' for child in el):
                raise ValueError('SVG tspan children must be tspan')
            if tag == 'text' and any(child.tag.rsplit('}',1)[-1] != 'tspan' for child in el):
                raise ValueError('SVG text children must be tspan')
            if tag == 'text' and 'font-family' not in el.attrib:
                el.set('font-family','sans-serif')
        for k,v in el.attrib.items():
            if (k not in SVG_ATTRS and not (is_text and k in SVG_TEXT_ATTRS)) or len(v)>4000 or not SVG_VALUE.fullmatch(v) or re.search(r'url\s*\(|javascript|data:|https?',v,re.I):
                raise ValueError('SVG attribute not allowed')
            if k == 'font-family' and v not in ('sans-serif','serif','monospace','system-ui'):
                raise ValueError('SVG font-family must be a generic local font')
            if k == 'font-size':
                try: size = float(v.removesuffix('px'))
                except ValueError: raise ValueError('Invalid SVG font-size') from None
                if not math.isfinite(size) or not 0 < size <= 1000:
                    raise ValueError('SVG font-size out of range')
            if k in ('fill','stroke') and not re.fullmatch(r'none|transparent|#[0-9a-fA-F]{3,8}|[a-zA-Z]{1,20}',v):
                raise ValueError('SVG fill/stroke must be a simple color')
    if root.tag != 'svg':raise ValueError('SVG root required')
    try:
        vb=[float(x) for x in re.split(r'[ ,]+',root.get('viewBox','0 0 100 100').strip())]
        if len(vb)!=4 or not all(math.isfinite(x) and abs(x)<=100000 for x in vb) or min(vb[2:])<=0:raise ValueError()
    except ValueError:raise ValueError('Invalid SVG viewBox') from None
    root.set('viewBox',' '.join(str(x) for x in vb));root.set('width','128');root.set('height','128');root.set('xmlns',SVG_NS)
    return ET.tostring(root,encoding='unicode')


def number(v,lo,hi):
    if not is_number_in_range(v,lo,hi):raise ValueError(f'Expected number in {lo}..{hi}')
    return float(v)


def boolean(v):
    if type(v) is not bool:raise ValueError('Expected boolean')
    return v


def color(v):
    if not isinstance(v,str) or not COLOR.fullmatch(v):raise ValueError('Expected #RRGGBB')
    return v.lower()


def text(v,limit):
    if not isinstance(v,str) or len(v)>limit or '\x00' in v:raise ValueError('Invalid text')
    return v


def enum(*values):
    def check(v):
        if v not in values:raise ValueError('Expected one of '+', '.join(values))
        return v
    return check


def num(lo,hi):return lambda v:number(v,lo,hi)

SECTIONS={
    'background': {'mode':(enum('desktop','solid','gradient'),'gradient'),'top':(color,'#10182e'),'bottom':(color,'#30304d')},
    'floor': {'anchor':(enum('world','character','camera'),'character'),'enabled':(boolean,True),'color':(color,'#b5b6ff'),'secondary':(color,'#75a8ef'),'opacity':(num(0,1),.22),'glow':(num(0,2),.7),'shimmer':(num(0,2),.35),'scale':(num(.3,6),1.3),'audio':(num(0,1),0),'audio_band':(enum('rms','low','mid','high'),'rms')},
    'lighting': {'key_color':(color,'#ffffff'),'key_intensity':(num(0,4),2),'ambient_color':(color,'#ffffff'),'ambient_intensity':(num(0,4),2),'under_color':(color,'#b4b8ff'),'under_intensity':(num(0,2),.35),'azimuth':(num(-360,360),35),'elevation':(num(-70,85),55),'audio':(num(0,1),0),'audio_band':(enum('rms','low','mid','high'),'rms')},
    'camera': {'enabled':(boolean,False),'yaw':(num(-360,360),0),'pitch':(num(-70,80),12),'zoom':(num(.5,2),1)},
    'motion': {'mode':(enum('keep','off','autonomous'),'keep'),'prompt':(lambda v:text(v,2000),'')},
}
PARTICLE={ 'anchor':(enum('world','character','camera'),'character'),'id':(lambda v:text(v,40),'particles'),'svg':(svg_texture,'<svg viewBox="0 0 100 100"><circle cx="50" cy="50" r="40" fill="#ffffff"/></svg>'),'color':(color,'#ffffff'),'count':(lambda v:int(number(v,0,MAX_PARTICLES)),60),'size':(num(.015,.8),.12),'opacity':(num(0,1),.75),'speed':(num(-3,3),.3),'spin':(num(-8,8),.8),'sway':(num(0,2),.3),'span':(num(2,24),10),'glow':(boolean,False),'audio':(num(0,1),0),'audio_band':(enum('rms','low','mid','high'),'rms')}


def section(raw,spec,base=None):
    if not isinstance(raw,dict) or set(raw)-set(spec):raise ValueError('Unknown section field')
    out={}
    for k,(check,default) in spec.items():
        try:out[k]=check(raw[k]) if k in raw else copy.deepcopy(base.get(k,default) if base is not None else default)
        except ValueError as exc:raise ValueError('Invalid field '+k+': '+str(exc)) from None
    return out


def particles(raw, previous=None):
    """Replace the active group list, inheriting omitted fields by group id.

    A missing id can only be inferred for a single incoming and existing
    group. New groups must supply both id and SVG. All supplied fields,
    including replacement SVGs, remain subject to the original validation.
    """
    if not isinstance(raw,list) or len(raw)>6:raise ValueError('At most 6 particle groups')
    known={p['id']:p for p in (previous or [])}
    out=[]
    for index,item in enumerate(raw):
        try:
            if not isinstance(item,dict):raise ValueError('Expected particle object')
            item=dict(item)
            if 'id' not in item and len(raw)==1 and len(known)==1:
                item['id']=next(iter(known))
            ident=item.get('id')
            if not isinstance(ident,str) or not ident.strip():
                raise ValueError('Particle id required (cannot infer a unique existing group)')
            inherited=known.get(ident)
            if inherited is None and 'svg' not in item:
                raise ValueError(f'New particle {ident!r} requires SVG; reference an existing id or supply svg')
            out.append(section(item,PARTICLE,inherited))
        except ValueError as exc:
            raise ValueError(f'particles[{index}]: {exc}') from None
    if len({x['id'] for x in out})!=len(out) or sum(x['count'] for x in out)>MAX_PARTICLES:raise ValueError('Particle count or duplicate id')
    return out


def patch(raw,base=None):
    if not isinstance(raw,dict) or set(raw)-set(SECTIONS)-{'particles'}:raise ValueError('Unknown scene section')
    out={}
    for k,spec in SECTIONS.items():
        try:out[k]=section(raw.get(k,{}),spec,base.get(k) if base else None)
        except ValueError as exc:raise ValueError('Invalid section '+k+': '+str(exc)) from None
    # A nonempty motion prompt without a mode is an action request, not keep.
    if 'motion' in raw and 'prompt' in raw['motion'] and 'mode' not in raw['motion'] and out['motion']['prompt'].strip():
        out['motion']['mode']='autonomous'
    out['particles']=particles(raw['particles'],base.get('particles',[]) if base else []) if 'particles' in raw else particles(base.get('particles',[]) if base else [])
    if out['motion']['mode']=='autonomous' and not out['motion']['prompt'].strip():raise ValueError('Autonomous motion requires a prompt')
    return out


def validate_scene(raw, current=None):
    """Full canonical scene, or a partial update of the current scene.

    Timeline keys are partial, cumulative changes. Replacing the timeline is
    explicit; omitting it preserves existing keys (not generated code).
    """
    if not isinstance(raw,dict) or set(raw)-{'name','duration','loop','clock','base','timeline','cues','music'}:raise ValueError('Unknown Studio field')
    if len(json.dumps(raw,ensure_ascii=False,allow_nan=False).encode())>MAX_SCENE_BYTES:raise ValueError('Studio scene too large')
    current=current or {}
    duration=number(raw.get('duration',current.get('duration',90)),1,3600)
    base=patch(raw.get('base',{}),current.get('base'))
    keys=raw.get('timeline',current.get('timeline',[]))
    if not isinstance(keys,list) or len(keys)>MAX_KEYS:raise ValueError('Timeline limit')
    # Explicit timelines may start at zero; fold that key into the base.
    # Extend the duration to accommodate explicit future keys, within the
    # same hard 3600-second bound. Never silently truncate an existing timeline.
    previous=-1.; result=[]; state=base
    for index,item in enumerate(keys):
        if not isinstance(item,dict) or set(item)!={'at','set'}:raise ValueError('Invalid keyframe')
        try:at=number(item['at'],0,3600)
        except ValueError as exc:raise ValueError(f'Invalid timeline index {index} at: {exc}') from None
        if at<=previous:raise ValueError(f'Timeline must be strictly increasing at index {index}')
        if at>duration:
            if 'timeline' not in raw:raise ValueError(f'Invalid timeline index {index} at: exceeds duration {duration}')
            duration=at
        try:state=patch(item['set'],state)
        except ValueError as exc:raise ValueError(f'Invalid timeline index {index}: {exc}') from None
        previous=at
        if at==0:
            base=state
            continue
        if at<.001:raise ValueError(f'Invalid timeline index {index} at: Expected zero or number in 0.001..3600')
        # Keep only explicitly modified fields, with canonical validation.
        changes={k:({f:state[k][f] for f in v} if k!='particles' else state[k]) for k,v in item['set'].items()}
        if 'motion' in changes and 'prompt' in changes['motion'] and 'mode' not in changes['motion'] and state['motion']['prompt'].strip():
            changes['motion']['mode']=state['motion']['mode']
        result.append({'at':at,'set':changes});previous=at
    canonical={'name':text(raw.get('name',current.get('name','Studio')),100),'duration':duration,'loop':boolean(raw.get('loop',current.get('loop',False))),'clock':enum('elapsed','music')(raw.get('clock',current.get('clock','elapsed'))),'base':base,'timeline':result}
    if 'music' in raw or 'music' in current:
        ident=raw.get('music',current.get('music'))
        if ident is not None and not valid_music_id(ident):raise ValueError('Invalid music ID')
        canonical['music']=ident
        if 'music' in raw and ident is not None and ident!=current.get('music') and 'clock' not in raw:
            canonical['clock']='music'
        elif 'music' in raw and ident is None and current.get('music') and 'clock' not in raw:
            canonical['clock']='elapsed'
    if 'cues' in raw or 'cues' in current:
        canonical['cues']=validate_cues(raw.get('cues',current.get('cues',[])),duration)
    if len(json.dumps(canonical,ensure_ascii=False).encode())>MAX_SCENE_BYTES:raise ValueError('Canonical Studio scene too large')
    return canonical


def scene_time(scene,seconds):
    seconds=max(0.,float(seconds));d=scene['duration']
    return seconds%d if scene['loop'] else min(seconds,d)


def motion_at(scene,seconds):
    t=scene_time(scene,seconds);motion=dict(scene['base']['motion'])
    for k in scene['timeline']:
        if k['at']>t:break
        motion.update(k['set'].get('motion',{}))
    return motion


# These are examples and user-selectable presets, not mandatory LLM artwork.
STAR='<svg viewBox="0 0 100 100"><path d="M50 3 L61 35 L96 36 L68 57 L78 94 L50 73 L22 94 L32 57 L4 36 L39 35 Z" fill="#fff3c4"/></svg>'
FLOWER='<svg viewBox="0 0 100 100"><g fill="#f4acd7"><ellipse cx="50" cy="26" rx="17" ry="25"/><ellipse cx="50" cy="26" rx="17" ry="25" transform="rotate(72 50 50)"/><ellipse cx="50" cy="26" rx="17" ry="25" transform="rotate(144 50 50)"/><ellipse cx="50" cy="26" rx="17" ry="25" transform="rotate(216 50 50)"/><ellipse cx="50" cy="26" rx="17" ry="25" transform="rotate(288 50 50)"/></g><circle cx="50" cy="50" r="11" fill="#fff0aa"/></svg>'
# Original pixel-art patterns, drawn for this preset; no game assets used.
def _pixel_svg(rows):
    return '<svg viewBox="0 0 110 130"><g fill="#ffffff">' + ''.join(
        f'<rect x="{10+x*10}" y="{10+y*10}" width="10" height="10"/>'
        for y,row in enumerate(rows) for x,value in enumerate(row) if value == '1'
    ) + '</g></svg>'
PIXEL_ROBOT=_pixel_svg(('000110000', '000110000', '011111110', '010000010', '010101010', '011111110', '001111100', '101111101', '100101001', '000101000', '001101100'))
PIXEL_SHIP=_pixel_svg(('000010000', '000111000', '000111000', '001101100', '101101101', '111111111', '111111111', '100111001', '000101000', '000101000', '000000000'))
PIXEL_CREATURE=_pixel_svg(('000110000', '001111000', '011111100', '010110100', '011111100', '001111000', '000110000', '001110000', '010110100', '100010010', '000000000'))
PIXEL_UFO=_pixel_svg(('000000000', '000111000', '001111100', '001010100', '011111110', '111111111', '101010101', '011111110', '000000000', '001010100', '000000000'))
PRESETS={
    '天の川':{'name':'天の川','duration':90,'loop':True,'base':{'floor':{'opacity':.18,'glow':1.15,'shimmer':.32,'color':'#9ba8ff','secondary':'#d4a8ee'},'lighting':{'under_color':'#a6b9ff','under_intensity':.6},'particles':[{'id':'stars','svg':STAR,'count':100,'size':.065,'speed':.13,'spin':.3,'opacity':.6,'glow':True}]}},
    '花の舞':{'name':'花の舞','duration':90,'loop':True,'base':{'floor':{'color':'#f4bbdd','secondary':'#c9c3ff','opacity':.14,'glow':.8},'lighting':{'under_color':'#ffd0e6','under_intensity':.45},'particles':[{'id':'flowers','svg':FLOWER,'count':70,'size':.22,'speed':.35,'spin':1.1,'sway':.55}]}},
    'サイバー・アーケード':{'name':'サイバー・アーケード','duration':90,'loop':True,'base':{'background':{'mode':'gradient','top':'#070d1e','bottom':'#241039'},'floor':{'color':'#00d9bd','secondary':'#8d38f5','opacity':.20,'glow':1.25,'shimmer':.65,'audio':.35},'lighting':{'key_color':'#d6e8ff','ambient_color':'#b7c4ed','under_color':'#27f5dc','under_intensity':.65},'particles':[{'id':'arcade_robot','svg':PIXEL_ROBOT,'color':'#35f5c5','count':22,'size':0.24,'speed':0.48,'spin':0.35,'sway':.35,'span':10,'glow':True},{'id':'arcade_ship','svg':PIXEL_SHIP,'color':'#bf76ff','count':20,'size':0.22,'speed':0.34,'spin':-0.55,'sway':.35,'span':10,'glow':True},{'id':'arcade_creature','svg':PIXEL_CREATURE,'color':'#f2a7cb','count':18,'size':0.21,'speed':0.4,'spin':0.45,'sway':.35,'span':10,'glow':True},{'id':'arcade_ufo','svg':PIXEL_UFO,'color':'#7acdeb','count':16,'size':0.19,'speed':0.37,'spin':-0.4,'sway':.35,'span':10,'glow':True}],'motion':{'mode':'keep'}}}
}
