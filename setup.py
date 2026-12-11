"""Fail closed rather than distribute an app with no JavaScript renderer."""
from pathlib import Path
import runpy
from setuptools import setup
from setuptools.command.build_py import build_py


class CheckedBuild(build_py):
    def run(self):
        root = Path(__file__).resolve().parent
        validator = runpy.run_path(str(root / 'tools/renderer_manifest.py'))
        validator['validate']()
        super().run()


setup(cmdclass={'build_py': CheckedBuild})
