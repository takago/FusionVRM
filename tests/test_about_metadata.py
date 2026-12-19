import ast
import json
from pathlib import Path
import tomllib
from fusionvrm import __version__

ROOT = Path(__file__).resolve().parents[1]


def test_about_version_consistency():
    assert (ROOT / 'VERSION').read_text().strip() == __version__
    assert (ROOT / 'src/fusionvrm/resources/VERSION').read_text().strip() == __version__
    assert json.loads((ROOT / 'package.json').read_text())['version'] == __version__
    assert tomllib.loads((ROOT / 'pyproject.toml').read_text())['project']['version'] == __version__


def test_about_menu_shared_and_dialog_nonmodal():
    main = (ROOT / 'src/fusionvrm/ui/main.py').read_text()
    about = (ROOT / 'src/fusionvrm/ui/about_dialog.py').read_text()
    ast.parse(main)
    ast.parse(about)
    assert "m.addAction('FusionVRMについて…',self.open_about)" in (ROOT / "src/fusionvrm/ui/main_menu.py").read_text()
    assert 'self.populate_menu(self.traymenu,True)' in main
    assert 'self.setModal(False)' in about
    assert 'setOpenExternalLinks(True)' in about
    assert 'TAKAGO_LAB' in about
    assert 'Copyright © 2026 Daisuke TAKAGO' in about
    assert (ROOT / 'src/fusionvrm/resources/assets/fusionvrm.png').is_file()
