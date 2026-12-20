"""Catalog local user-provided assets without network access."""
import json
import struct
from pathlib import Path

from fusionvrm.core.paths import DATA_DIR as ROOT


def valid_model(p):
    try:
        with p.open('rb') as f:
            magic, version, length = struct.unpack('<4sII', f.read(12))
            return magic == b'glTF' and version == 2 and length == p.stat().st_size
    except (OSError, struct.error):
        return False


def motion_files(root=None):
    root = root or ROOT / 'motions'
    return {p.relative_to(root).with_suffix('').as_posix(): p for p in sorted(root.rglob('*.vrma')) if p.is_file()}


def read_json(p):
    try:
        data=json.loads(p.read_text(encoding='utf-8'))
        return data if isinstance(data,dict) else {}
    except (OSError, ValueError):
        return {}


def motion_info(name,p):
    meta=read_json(p.with_suffix('.motion.json'))
    custom=read_json(p.with_suffix('.json'))
    meta.update(custom)
    tags=meta.get('tags') or {}
    if not isinstance(tags,dict): tags={}
    lic=meta.get('license') or {}
    if isinstance(lic,str): lic={'spdx':lic}
    if not isinstance(lic,dict): lic={}
    result={'name':name,'title':meta.get('name',p.stem),'description':meta.get('description',p.stem)}
    for key in ('duration','loop','poses'):
        if key in meta: result[key]=meta[key]
    for key in ('kind','energy','bodyParts','locomotion','facing','rootMotion','genre','keywords'):
        if key in tags: result[key]=tags[key]
        elif key in meta: result[key]=meta[key]
    if lic: result['license']=lic
    return result


def search_motions(query='',limit=30,offset=0):
    results=[]
    words=query.casefold().split()
    for name,p in motion_files().items():
        info=motion_info(name,p)
        if words:
            searchable=(name+' '+str(info['description'])).casefold()
            if not all(w in searchable for w in words):continue
        results.append(info)
    return {'total':len(results),'offset':offset,'motions':results[offset:offset+limit]}


def import_model(source, root=None):
    """Copy a valid local GLB to managed storage, without overwriting assets."""
    import hashlib, os, shutil, tempfile
    source=Path(source).expanduser().resolve()
    root=Path(root or ROOT/'characters').resolve()
    if source.suffix.lower()!='.vrm' or not valid_model(source):
        raise ValueError('有効なVRMファイルを指定してください．')
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    if source.is_relative_to(root): return source
    def digest(p):
        with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
    sha=digest(source)
    fd,tmp=tempfile.mkstemp(prefix='.vrm-',dir=root)
    try:
        with os.fdopen(fd,'wb') as out, source.open('rb') as inp: shutil.copyfileobj(inp,out)
        if digest(Path(tmp))!=sha or not valid_model(Path(tmp)): raise ValueError('VRM changed during import')
        for name in (source.stem+'.vrm',source.stem+'-'+sha[:16]+'.vrm',sha+'.vrm'):
            target=root/name
            try: os.link(tmp,target);return target
            except FileExistsError:
                if not target.is_symlink() and target.is_file() and digest(target)==sha:return target
        raise FileExistsError('VRM import name conflict')
    finally: Path(tmp).unlink(missing_ok=True)


def model_thumbnail(path):
    """Read only a bounded, embedded VRM 0/1 thumbnail; never follow image URIs."""
    try:
        path=Path(path)
        with path.open('rb') as f:
            magic,version,total=struct.unpack('<4sII',f.read(12))
            if magic!=b'glTF' or version!=2 or total!=path.stat().st_size:return None
            size,kind=struct.unpack('<I4s',f.read(8))
            if kind!=b'JSON' or not 0<size<=16*1024*1024 or size+28>total:return None
            g=json.loads(f.read(size));length,kind=struct.unpack('<I4s',f.read(8));base=f.tell()
            if kind!=b'BIN\0' or base+length>total:return None
            extensions=g.get('extensions',{});meta=extensions.get('VRMC_vrm',{}).get('meta',{})
            image=meta.get('thumbnailImage')
            if image is None:
                tex=extensions.get('VRM',{}).get('meta',{}).get('texture')
                if type(tex) is not int or tex<0:return None
                image=g['textures'][tex]['source']
            if type(image) is not int or image<0:return None
            entry=g['images'][image];view=entry.get('bufferView')
            if type(view) is not int or view<0 or entry.get('mimeType') not in ('image/png','image/jpeg'):return None
            buf=g['bufferViews'][view];offset=buf.get('byteOffset',0);count=buf['byteLength']
            if buf.get('buffer')!=0 or not 0<count<=4*1024*1024 or offset<0 or offset+count>length:return None
            f.seek(base+offset);return f.read(count)
    except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError,struct.error):return None
