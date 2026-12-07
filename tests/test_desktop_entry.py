import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

@unittest.skipUnless(sys.platform.startswith('linux'), 'Linux only')
class DesktopEntryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        bin_dir = self.root / 'public bin'; bin_dir.mkdir()
        target = self.root / 'venv-script'; target.write_text('#!/bin/sh\n'); target.chmod(0o755)
        self.command = bin_dir / 'fusionvrm'; self.command.symlink_to(target)
        self.env = {**os.environ, 'HOME': str(self.root), 'XDG_DATA_HOME': str(self.root/'data'),
                    'XDG_CONFIG_HOME': str(self.root/'config'), 'PYTHONPATH': str(ROOT/'src'),
                    'PATH': str(bin_dir)+os.pathsep+os.environ['PATH']}
        self.entry = self.root/'data/applications/fusionvrm.desktop'
        self.icon = self.root/'data/icons/hicolor/256x256/apps/fusionvrm.png'

    def cli(self, arg, code=0):
        p = subprocess.run([sys.executable,'-m','fusionvrm',arg], env=self.env, cwd=self.root, capture_output=True, text=True)
        self.assertEqual(p.returncode,code,p.stdout+p.stderr)
        return p.stdout

    def test_install_remove_and_repeat(self):
        self.cli('--install-desktop'); self.cli('--install-desktop')
        text = self.entry.read_text()
        self.assertIn(f'Exec="{self.command}"',text)
        self.assertIn(f'Icon={self.icon}',text)
        self.assertIn('Terminal=false',text)
        self.assertEqual(self.icon.read_bytes(),(ROOT/'src/fusionvrm/resources/assets/fusionvrm.png').read_bytes())
        self.assertFalse((self.root/'config').exists())
        self.cli('--uninstall-desktop'); self.cli('--uninstall-desktop')
        self.assertFalse(self.entry.exists()); self.assertFalse(self.icon.exists())

    def test_foreign_entry_is_preserved(self):
        self.entry.parent.mkdir(parents=True); self.entry.write_text('foreign')
        self.cli('--install-desktop',1); self.cli('--uninstall-desktop',1)
        self.assertEqual(self.entry.read_text(),'foreign'); self.assertFalse(self.icon.exists())

    def test_foreign_icon_is_preserved(self):
        self.icon.parent.mkdir(parents=True); self.icon.write_bytes(b'foreign')
        self.cli('--install-desktop',1)
        self.assertEqual(self.icon.read_bytes(),b'foreign'); self.assertFalse(self.entry.exists())

    def test_exec_escaping(self):
        from fusionvrm.core.desktop_entry import _exec_arg
        self.assertEqual(_exec_arg('/a b/%x'), '"/a b/%%x"')
        with self.assertRaises(ValueError): _exec_arg('/a\nb')
