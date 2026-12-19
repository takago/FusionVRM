from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fusionvrm.core import ime


@pytest.mark.parametrize('env,platform,expected', [
    ({'QT_IM_MODULE': 'fcitx'}, 'linux', True),
    ({'QT_IM_MODULE': 'fcitx5'}, 'linux', True),
    ({'QT_IM_MODULE': 'ibus', 'XMODIFIERS': '@im=fcitx'}, 'linux', False),
    ({'XMODIFIERS': '@im=fcitx'}, 'linux', True),
    ({'GTK_IM_MODULE': 'fcitx'}, 'linux', True),
    ({}, 'linux', False),
    ({'QT_IM_MODULE': 'fcitx'}, 'win32', False),
])
def test_fcitx_detection(env, platform, expected):
    assert ime.fcitx_selected(env, platform) is expected


@pytest.mark.parametrize('raw,expected', [('6.10.2+dfsg-1ubuntu2', '6.10.2'),
    ('1:6.10.2-2', '6.10.2'), ('6.8.3', '6.8.3'), ('5.15.2', None), ('', None)])
def test_package_version(raw, expected):
    assert ime.qt_version_from_package(raw) == expected


def test_dpkg_version(monkeypatch):
    monkeypatch.setattr(ime, '_dpkg', lambda args: 'install ok installed\n6.10.2+dfsg-1')
    assert ime.system_qt_version() == '6.10.2'


def test_unsupported_targets():
    assert not ime.target_supported('6.7.3')
    assert not ime.target_supported(None)
    assert ime.target_supported('6.10.2')


def test_no_fcitx_does_not_probe(monkeypatch):
    monkeypatch.setattr(ime, 'fcitx_selected', lambda: False)
    probe = Mock(side_effect=AssertionError('unexpected'))
    monkeypatch.setattr(ime, 'qt_info', probe)
    assert ime.configure(repair=True) == 0
    probe.assert_not_called()


def test_opt_out(monkeypatch):
    monkeypatch.setenv('FUSIONVRM_SKIP_IME', '1')
    monkeypatch.setattr(ime, 'fcitx_selected', Mock(side_effect=AssertionError))
    assert ime.configure(repair=True) == 0


@pytest.fixture
def setup_env(monkeypatch, tmp_path):
    monkeypatch.delenv('FUSIONVRM_SKIP_IME', raising=False)
    monkeypatch.setattr(ime, 'fcitx_selected', lambda: True)
    monkeypatch.setattr(ime, 'private_environment', lambda: True)
    monkeypatch.setattr(ime, '_inside_prefix', lambda p: True)
    src = tmp_path / 'system' / ime.PLUGIN
    src.parent.mkdir()
    src.write_bytes(b'new')
    directory = tmp_path / 'venv' / 'plugins'
    dst = directory / 'platforminputcontexts' / ime.PLUGIN
    monkeypatch.setattr(ime, 'system_plugin', lambda: src)
    monkeypatch.setattr(ime, 'system_qt_version', lambda: '6.10.2')
    monkeypatch.setattr(ime, 'qt_info', lambda: ('6.12.1', directory))
    monkeypatch.setattr(ime, 'probe_plugin', lambda p: (True, ''))
    return src, dst


def test_working_plugin_does_not_change_qt(monkeypatch, setup_env):
    src, dst = setup_env
    align = Mock(side_effect=AssertionError)
    monkeypatch.setattr(ime, 'align_qt', align)
    assert ime.configure(repair=True) == 0
    assert dst.read_bytes() == src.read_bytes()
    assert ime.configure(repair=True) == 0
    align.assert_not_called()


def test_diagnose_read_only(monkeypatch, setup_env):
    _, dst = setup_env
    monkeypatch.setattr(ime, 'align_qt', Mock(side_effect=AssertionError))
    assert ime.configure() == 1
    assert not dst.exists()


def test_missing_plugin_warns(monkeypatch, setup_env):
    monkeypatch.setattr(ime, 'system_plugin', lambda: None)
    assert ime.configure(repair=True) == 1


def test_incompatible_plugin_aligns(monkeypatch, setup_env):
    src, dst = setup_env
    current = ['6.12.1']
    monkeypatch.setattr(ime, 'qt_info', lambda: (current[0], dst.parent.parent))
    monkeypatch.setattr(ime, 'probe_plugin', lambda p: (current[0] == '6.10.2', 'ABI'))
    def align(target, validate):
        current[0] = target
        assert validate()
        return 0
    monkeypatch.setattr(ime, 'align_qt', align)
    assert ime.configure(repair=True) == 0
    assert current[0] == '6.10.2'
    assert dst.read_bytes() == src.read_bytes()


def test_unknown_os_version_keeps_qt(monkeypatch, setup_env):
    monkeypatch.setattr(ime, 'system_qt_version', lambda: None)
    monkeypatch.setattr(ime, 'probe_plugin', lambda p: (False, 'ABI'))
    monkeypatch.setattr(ime, 'align_qt', Mock(side_effect=AssertionError))
    assert ime.configure(repair=True) == 1


def test_unowned_plugin_preserved(monkeypatch, setup_env):
    _, dst = setup_env
    dst.parent.mkdir(parents=True)
    dst.write_bytes(b'user')
    monkeypatch.setattr(ime, 'probe_plugin', lambda p: (False, 'ABI'))
    monkeypatch.setattr(ime, 'align_qt', Mock(side_effect=AssertionError))
    assert ime.configure(repair=True) == 1
    assert dst.read_bytes() == b'user'


def test_copy_failure_rolls_back(monkeypatch, setup_env):
    src, dst = setup_env
    monkeypatch.setattr(ime, 'probe_plugin', lambda p: (p == src, 'load error'))
    assert ime.install_plugin(src, dst)[0] is False
    assert not dst.exists()


def test_managed_plugin_update_and_rollback(monkeypatch, setup_env):
    src, dst = setup_env
    assert ime.install_plugin(src, dst)[0]
    old = dst.read_bytes()
    src.write_bytes(b'updated')
    monkeypatch.setattr(ime, 'probe_plugin', lambda p: (p == src, 'load error'))
    assert ime.install_plugin(src, dst)[0] is False
    assert dst.read_bytes() == old
    monkeypatch.setattr(ime, 'probe_plugin', lambda p: (True, ''))
    assert ime.install_plugin(src, dst)[0]
    assert dst.read_bytes() == b'updated'


def test_symlink_not_overwritten(setup_env):
    src, dst = setup_env
    dst.parent.mkdir(parents=True)
    dst.symlink_to(src)
    with pytest.raises(RuntimeError):
        ime.install_plugin(src, dst)
    assert dst.is_symlink()


@pytest.fixture
def mock_pip(monkeypatch):
    monkeypatch.setattr(ime, 'private_environment', lambda: True)
    old = {name: '6.12.1' for name in ime.QT_PACKAGES}
    target = {name: '6.10.2' for name in ime.BASE_PACKAGES}
    monkeypatch.setattr(ime, 'package_versions', lambda: old.copy())
    monkeypatch.setattr(ime, '_pip_plan', lambda v: target)
    monkeypatch.setattr(ime, 'qt_info', lambda: ('6.10.2', Path('/tmp')))
    pip = Mock(return_value=SimpleNamespace(returncode=0))
    monkeypatch.setattr(ime, '_pip', pip)
    return old, target, pip


def test_split_modules_removed_before_reinstall(mock_pip):
    old, target, pip = mock_pip
    assert ime.align_qt('6.10.2', validate=lambda: True) == 0
    calls = [c.args[0] for c in pip.call_args_list]
    assert calls[0] == ['uninstall', '-y', 'pyside6-pdf', 'pyside6-webengine']
    assert '--force-reinstall' in calls[1]
    assert 'pyside6==6.10.2' in calls[1]
    assert calls[2] == ['check']


def test_no_matching_wheel_does_not_modify(monkeypatch, mock_pip):
    _, _, pip = mock_pip
    monkeypatch.setattr(ime, '_pip_plan', lambda v: None)
    assert ime.align_qt('6.10.2') == 1
    pip.assert_not_called()


def test_unknown_package_plan_does_not_modify(monkeypatch, mock_pip):
    _, target, pip = mock_pip
    monkeypatch.setattr(ime, '_pip_plan', lambda v: dict(target, unrelated='1.0'))
    assert ime.align_qt('6.10.2') == 1
    pip.assert_not_called()


@pytest.mark.parametrize('restored,status', [(True,1), (False,2)])
def test_failed_probe_rolls_back(monkeypatch, mock_pip, restored, status):
    old, _, _ = mock_pip
    restore = Mock(return_value=restored)
    monkeypatch.setattr(ime, '_restore_packages', restore)
    assert ime.align_qt('6.10.2', validate=lambda: False) == status
    restore.assert_called_once_with(old)
