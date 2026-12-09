"""Non-destructive import of v0.12.x user data, including model references."""
import filecmp
import json
import os
from pathlib import Path
from .paths import CONFIG_DIR, DATA_DIR, ensure_dirs, create_private


def migrate(source, report=print):
    source = Path(source).expanduser().resolve()
    if not source.is_dir() or not any((source/n).exists() for n in ('config.json','config.toml','characters','motions')):
        raise ValueError('旧FusionVRMの設定・素材が見つかりません．')
    ensure_dirs()
    counts = {'copied': 0, 'skipped': 0, 'conflicts': 0}
    def copy(src, dst, data=None):
        # Do not follow a nested destination directory symlink outside the data tree.
        base = CONFIG_DIR if dst.is_relative_to(CONFIG_DIR) else DATA_DIR
        if any(parent.is_symlink() for parent in dst.parents if parent != base and parent.is_relative_to(base)):
            counts['conflicts']+=1;report(f'CONFLICT (symlink directory): {dst}');return False
        if dst.exists() or dst.is_symlink():
            identical = dst.is_file() and not dst.is_symlink() and (dst.read_bytes()==data if data is not None else filecmp.cmp(src,dst,shallow=False))
            counts['skipped' if identical else 'conflicts'] += 1
            report(f"{'SKIP' if identical else 'CONFLICT (not overwritten)'}: {dst}")
            return identical
        if data is None:
            # Large model files are streamed, with exclusive creation and private permissions.
            import shutil
            dst.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd = os.open(dst, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600)
            try:
                with os.fdopen(fd,'wb') as target, src.open('rb') as original:
                    shutil.copyfileobj(original,target)
            except BaseException:
                dst.unlink(missing_ok=True)
                raise
        elif not create_private(dst,data):
            counts['conflicts']+=1;report(f'CONFLICT (not overwritten): {dst}');return False
        counts['copied']+=1;report(f'COPY: {dst}');return True
    # Record only successfully copied or byte-identical assets, so a conflicting
    # filename can never silently redirect a character to a different model.
    model_map={}
    for folder in ('characters','motions'):
        origin=source/folder
        if not origin.is_dir():continue
        for src in sorted(origin.rglob('*')):
            if not src.is_file() or src.name=='README.txt':continue
            if src.is_symlink() or any(parent.is_symlink() for parent in src.parents if parent!=source and source in parent.parents):
                report(f'SKIP symlink: {src}');counts['skipped']+=1;continue
            dst=DATA_DIR/folder/src.relative_to(origin)
            if copy(src,dst) and folder=='characters': model_map[src.resolve()]=dst.resolve()
    toml=source/'config.toml'
    if toml.is_file():
        target=CONFIG_DIR/'config.json'
        if target.exists() and json.loads(target.read_text()).get('unified_config_version')==1:
            counts['conflicts']+=1;report('CONFLICT (unified configuration already exists): '+str(target))
        else:copy(toml,CONFIG_DIR/'config.toml')
    gui=source/'config.json'
    if gui.is_file():
        cfg=json.loads(gui.read_text(encoding='utf-8'))
        if not isinstance(cfg,dict):raise ValueError('config.json must contain an object')
        def rebase(value):
            if not isinstance(value,str) or not value:return value
            p=Path(value).expanduser();p=(source/p if not p.is_absolute() else p).resolve()
            return str(model_map.get(p,p))
        if 'model' in cfg:cfg['model']=rebase(cfg['model'])
        for profile in cfg.get('characters',[]):
            if isinstance(profile,dict) and 'vrm' in profile:profile['vrm']=rebase(profile['vrm'])
        copy(gui,CONFIG_DIR/'config.json',(json.dumps(cfg,ensure_ascii=False,indent=2)+'\n').encode())
    report(f"copied={counts['copied']} skipped={counts['skipped']} conflicts={counts['conflicts']}")
    return counts
