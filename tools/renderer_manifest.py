"""Collect redistribution notices and record exact frontend input/output hashes."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

ROOT=Path(__file__).resolve().parents[1]
DIST=ROOT/'src/fusionvrm/resources/dist'

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def inputs():
    files=[ROOT/'tools/renderer_manifest.py',ROOT/'index.html',ROOT/'package.json',ROOT/'package-lock.json',*sorted((ROOT/'renderer').rglob('*.js'))]
    return {p.relative_to(ROOT).as_posix():sha(p) for p in files if p.is_file()}
def outputs():
    return {p.relative_to(DIST).as_posix():sha(p) for p in sorted(DIST.rglob('*')) if p.is_file() and p != DIST/'build-manifest.json'}

def validate():
    if not (DIST/'index.html').is_file() or not any((DIST/'assets').glob('*.js')):
        raise RuntimeError('Missing renderer; run ./build.sh')
    manifest = DIST/'build-manifest.json'
    if not manifest.is_file():
        raise RuntimeError('Missing build manifest; run ./build.sh')
    recorded = json.loads(manifest.read_text())
    if recorded.get('inputs') != inputs() or recorded.get('outputs') != outputs():
        raise RuntimeError('Renderer is stale or incomplete; run ./build.sh')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Validate existing renderer without modifying files')
    if parser.parse_args().check:
        validate()
        print('Renderer manifest: OK')
        return
    if not (DIST/'index.html').is_file() or not any((DIST/'assets').glob('*.js')):
        raise SystemExit('Renderer build is missing')
    notices=DIST/'licenses';notices.mkdir(exist_ok=True)
    # Keep package notices for all installed JS dependencies, including transitives.
    for pkg in sorted((ROOT/'node_modules').rglob('package.json')):
        if pkg.is_symlink():continue
        directory=pkg.parent
        try: meta=json.loads(pkg.read_text());name=meta['name'];version=meta['version']
        except (OSError,ValueError,KeyError):continue
        for f in directory.iterdir():
            if f.is_file() and f.name.upper().startswith(('LICENSE','LICENCE','NOTICE','COPYING')):
                target=notices/(name.replace('/','__')+'-'+version)
                target.mkdir(exist_ok=True);shutil.copyfile(f,target/f.name)
    (DIST/'build-manifest.json').write_text(json.dumps({'inputs':inputs(),'outputs':outputs()},indent=2)+'\n')

if __name__=='__main__':main()
