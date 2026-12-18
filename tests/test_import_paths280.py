"""The application uses canonical module paths rather than compatibility shims."""
import importlib.util

from asyncjob import AsyncJobManager
from fusionvrm.job_adapters import motion, music_download
from fusionvrm.job_bridge import TaskManager
from fusionvrm.media.workspace import session_temp
from fusionvrm.core.config_store import write_config, read_config, motion_config
from fusionvrm.motion import autonomous
from fusionvrm.realtime import realtime_preferences


def test_canonical_import_paths():
    assert AsyncJobManager.__module__ == 'asyncjob.manager'
    assert TaskManager.__module__ == 'fusionvrm.job_bridge'
    assert session_temp.__module__ == 'fusionvrm.media.workspace'
    assert motion.__name__ == 'fusionvrm.job_adapters.motion'
    assert music_download.__name__ == 'fusionvrm.job_adapters.music_download'
    assert importlib.util.find_spec('fusionvrm.job_adapters.music') is None
    for function in (write_config, read_config, motion_config):
        assert function.__module__ == 'fusionvrm.core.config_store'


def test_removed_compatibility_paths():
    assert importlib.util.find_spec('fusionvrm.async_jobs') is None
    assert importlib.util.find_spec('fusionvrm.media.tasks') is None
    assert not hasattr(realtime_preferences, 'write_config')
    for name in ('DEFAULTS', 'REASONING_EFFORTS', 'read_config', 'motion_config'):
        assert not hasattr(autonomous, name)
