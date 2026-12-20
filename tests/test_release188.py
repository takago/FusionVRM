import importlib.util
import json
from pathlib import Path
import subprocess
import shutil
import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_manifest_validation(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location('renderer_manifest', ROOT/'tools/renderer_manifest.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    dist = tmp_path/'dist'
    (dist/'assets').mkdir(parents=True)
    (dist/'index.html').write_text('index')
    (dist/'assets/main.js').write_text('main')
    (tmp_path/'package.json').write_text('{}')
    monkeypatch.setattr(mod, 'ROOT', tmp_path)
    monkeypatch.setattr(mod, 'DIST', dist)
    manifest = dist/'build-manifest.json'
    manifest.write_text(json.dumps({'inputs': mod.inputs(), 'outputs': mod.outputs()}))
    mod.validate()
    (dist/'assets/main.js').write_text('changed')
    with pytest.raises(RuntimeError, match='stale'):
        mod.validate()
    (dist/'assets/main.js').write_text('main')
    (tmp_path/'package.json').write_text('{"changed":true}')
    with pytest.raises(RuntimeError, match='stale'):
        mod.validate()


@pytest.mark.skipif(not shutil.which('make'), reason='GNU Make unavailable')
def test_release_order():
    output = subprocess.check_output(['make', '-n', 'release'], cwd=ROOT, text=True)
    assert output.index('./build.sh') < output.index('pipx install --force') < output.index('renderer_manifest.py --check') < output.index('git add -A')
    assert 'git commit' not in output and 'git push' not in output


@pytest.mark.skipif(not shutil.which('make'), reason='GNU Make unavailable')
def test_prepare_release_does_not_install():
    output = subprocess.check_output(['make', '-n', 'prepare-release'], cwd=ROOT, text=True)
    assert output.index('./build.sh') < output.index('renderer_manifest.py --check') < output.index('git add -A')
    assert 'pipx' not in output and 'git commit' not in output and 'git push' not in output


def test_version_metadata_agree():
    import tomllib
    from fusionvrm import __version__

    expected = (ROOT/'VERSION').read_text().strip()
    lock = json.loads((ROOT/'package-lock.json').read_text())
    assert expected == __version__ == (ROOT/'src/fusionvrm/resources/VERSION').read_text().strip()
    assert expected == tomllib.loads((ROOT/'pyproject.toml').read_text())['project']['version']
    assert expected == json.loads((ROOT/'package.json').read_text())['version']
    assert expected == lock['version'] == lock['packages']['']['version']
