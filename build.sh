#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if [[ -x .venv/bin/python ]]; then PY=.venv/bin/python; else PY=python3; fi
if [[ -f package-lock.json ]]; then npm install; else npm install; fi
npm run build
"$PY" -m pip wheel --no-deps --wheel-dir dist .
"$PY" - <<'PY'
from pathlib import Path
from zipfile import ZipFile
version=Path('VERSION').read_text().strip()
wheel=Path(f'dist/fusionvrm-{version}-py3-none-any.whl')
with ZipFile(wheel) as z:
    names=z.namelist()
    assert 'fusionvrm/resources/dist/index.html' in names
    assert any(n.startswith('fusionvrm/resources/dist/assets/') and n.endswith('.js') for n in names)
    assert z.testzip() is None
print('Wheel:',wheel)
PY
printf '\n配布前に package-lock.json と src/fusionvrm/resources/dist/ をGitに登録してください．\n'
