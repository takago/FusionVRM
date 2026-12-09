"""Read-only package resources and XDG user directories (never relative to cwd)."""
import os
from pathlib import Path


def xdg(name, fallback):
    value = os.environ.get(name)
    if value and Path(value).is_absolute():
        return Path(value) / 'fusionvrm'
    return Path.home() / fallback / 'fusionvrm'


CONFIG_DIR = xdg('XDG_CONFIG_HOME', '.config')
DATA_DIR = xdg('XDG_DATA_HOME', '.local/share')
CACHE_DIR = xdg('XDG_CACHE_HOME', '.cache')
STATE_DIR = xdg('XDG_STATE_HOME', '.local/state')
RESOURCES = Path(__file__).resolve().parents[1] / 'resources'


def ensure_dirs():
    for path in (CONFIG_DIR, DATA_DIR, CACHE_DIR, STATE_DIR, DATA_DIR/'characters',
                 DATA_DIR/'motions', DATA_DIR/'models', CACHE_DIR/'motions'):
        path.mkdir(mode=0o700, parents=True, exist_ok=True)


def create_private(path, data):
    """Create a file once; never overwrite a regular file or symlink."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return True


def initialize():
    ensure_dirs()
    from .config_store import initialize_config
    return initialize_config(CONFIG_DIR/'config.json')


def temporary_motion_dir(**kwargs):
    import tempfile
    path = CACHE_DIR / 'motions'
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(dir=path, **kwargs)
