"""Fail closed rather than distribute an app with no JavaScript renderer."""
from pathlib import Path
import hashlib
import json
from setuptools import setup
from setuptools.command.build_py import build_py

class CheckedBuild(build_py):
    def run(self):
        root = Path(__file__).resolve().parent
        dist = root/'src/fusionvrm/resources/dist'
        if not (dist/'index.html').is_file() or not any((dist/'assets').glob('*.js')):
            raise RuntimeError('Missing renderer: maintainer must run ./build.sh and commit src/fusionvrm/resources/dist/ before pipx installation.')
        manifest=dist/'build-manifest.json'
        if not manifest.is_file():raise RuntimeError('Missing build manifest; run ./build.sh')
        recorded=json.loads(manifest.read_text())
        def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
        sources=[root/'tools/renderer_manifest.py',root/'index.html',root/'package.json',root/'package-lock.json',*sorted((root/'renderer').rglob('*.js'))]
        actual_inputs={p.relative_to(root).as_posix():digest(p) for p in sources if p.is_file()}
        actual_outputs={p.relative_to(dist).as_posix():digest(p) for p in sorted(dist.rglob('*')) if p.is_file() and p!=manifest}
        if recorded.get('inputs')!=actual_inputs or recorded.get('outputs')!=actual_outputs:
            raise RuntimeError('Renderer is stale or incomplete; run ./build.sh')
        super().run()

setup(cmdclass={'build_py': CheckedBuild})
