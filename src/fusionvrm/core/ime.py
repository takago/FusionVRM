"""Optional Fcitx5 integration for the application's private Python environment.

No system packages are changed. Qt plugin probes run in separate processes so
that Qt is never loaded into the process that changes the Python packages.
"""
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

PLUGIN = 'libfcitx5platforminputcontextplugin.so'
BASE_PACKAGES = ('pyside6', 'pyside6-essentials', 'pyside6-addons', 'shiboken6')
SPLIT_PACKAGES = ('pyside6-pdf', 'pyside6-webengine')
QT_PACKAGES = BASE_PACKAGES + SPLIT_PACKAGES


def _name(value):
    return re.sub(r'[-_.]+', '-', value).lower()


def fcitx_selected(env=None, platform=None):
    env = os.environ if env is None else env
    platform = sys.platform if platform is None else platform
    if not platform.startswith('linux'):
        return False
    module = env.get('QT_IM_MODULE', '').lower()
    if module:
        return bool({'fcitx', 'fcitx5'} & set(re.split(r'[:;,]', module)))
    return (env.get('XMODIFIERS', '').lower() in ('@im=fcitx', '@im=fcitx5')
            or env.get('GTK_IM_MODULE', '').lower() in ('fcitx', 'fcitx5'))


def _run(args, *, capture=True, timeout=30, env=None):
    return subprocess.run(args, text=True, capture_output=capture,
                          timeout=timeout, env=env, check=False)


def _dpkg(args):
    if not shutil.which('dpkg-query'):
        return ''
    result = _run(['dpkg-query', *args])
    return result.stdout.strip() if result.returncode == 0 else ''


def qt_version_from_package(value):
    """Extract the upstream patch version, not the Debian revision/epoch."""
    match = re.match(r'^(?:\d+:)?(6\.\d+\.\d+)(?=$|[+~.-])', value.strip())
    return match.group(1) if match else None


def system_qt_version():
    for name in ('libqt6core6t64', 'libqt6core6'):
        output = _dpkg(['-W', '-f=${Status}\n${Version}', name]).splitlines()
        if len(output) == 2 and output[0] == 'install ok installed':
            return qt_version_from_package(output[1])
    return None


def system_plugin():
    # Prefer the path owned by the installed Debian/Ubuntu package.
    paths = [Path(p) for p in _dpkg(['-L', 'fcitx5-frontend-qt6']).splitlines()
             if p.endswith('/platforminputcontexts/' + PLUGIN)]
    for root in (Path('/usr/lib'), Path('/usr/lib64')):
        paths.extend(sorted(root.glob('*/qt6/plugins/platforminputcontexts/' + PLUGIN)))
        paths.append(root / 'qt6/plugins/platforminputcontexts' / PLUGIN)
    return next((p for p in paths if p.is_file()), None)


def _probe_env():
    env = os.environ.copy()
    # Do not expose the bundled Qt to arbitrary system platform plugins.
    env.pop('QT_PLUGIN_PATH', None)
    return env


def qt_info():
    code = ('import json; from PySide6.QtCore import QLibraryInfo, qVersion; '
            'print(json.dumps([qVersion(), QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath)]))')
    result = _run([sys.executable, '-c', code], env=_probe_env())
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or 'Qt情報を取得できません．')
    version, directory = json.loads(result.stdout)
    return version, Path(directory)


def probe_plugin(path):
    """Check dynamic loading, not actual IME composition or a display session."""
    code = '''
import sys
from PySide6.QtCore import QCoreApplication, QLibrary, QPluginLoader
from PySide6 import QtWidgets, QtDBus, QtWebEngineWidgets, QtMultimedia
app = QCoreApplication([])
loader = QPluginLoader(sys.argv[1])
loader.setLoadHints(QLibrary.LoadHint.ResolveAllSymbolsHint | QLibrary.LoadHint.PreventUnloadHint)
if not loader.load():
    print(loader.errorString(), file=sys.stderr)
    sys.exit(1)
keys = loader.metaData().get('MetaData', {}).get('Keys', [])
if not any(key.lower() in ('fcitx', 'fcitx5') for key in keys):
    print('Fcitx plugin keys not found', file=sys.stderr)
    sys.exit(1)
'''
    result = _run([sys.executable, '-c', code, str(path)], env=_probe_env())
    return result.returncode == 0, (result.stderr.strip() or result.stdout.strip())


def private_environment():
    return (sys.prefix != sys.base_prefix and not getattr(sys, 'real_prefix', None)
            and os.geteuid() != 0)


def _inside_prefix(path):
    return path.resolve().is_relative_to(Path(sys.prefix).resolve())


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.fusionvrm-ime-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(data)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def install_plugin(source, destination):
    """Copy only into the venv, preserving unowned files and rolling back a failed probe."""
    if not private_environment() or not _inside_prefix(destination.parent):
        raise RuntimeError('IMEプラグインの変更は非rootの専用venv内に限定します．')
    if destination.is_symlink():
        raise RuntimeError(f'既存のシンボリックリンクは変更しません: {destination}')
    marker = destination.with_name(destination.name + '.fusionvrm.sha256')
    if marker.is_symlink():
        raise RuntimeError(f'既存のシンボリックリンクは変更しません: {marker}')
    old = destination.read_bytes() if destination.is_file() else None
    old_marker = marker.read_bytes() if marker.is_file() else None
    if old is not None:
        if _digest(source) == _digest(destination):
            return probe_plugin(destination)
        if old_marker != (_digest(destination) + '\n').encode():
            raise RuntimeError(f'既存の管理対象外プラグインは上書きしません: {destination}')
    ok, detail = probe_plugin(source)
    if not ok:
        return ok, detail
    try:
        _atomic_write(destination, source.read_bytes())
        ok, detail = probe_plugin(destination)
        if ok:
            _atomic_write(marker, (_digest(destination) + '\n').encode())
            return True, detail
    except Exception:
        _restore_file(destination, old)
        _restore_file(marker, old_marker)
        raise
    _restore_file(destination, old)
    _restore_file(marker, old_marker)
    return False, detail


def _restore_file(path, data):
    if data is None:
        path.unlink(missing_ok=True)
    else:
        _atomic_write(path, data)


def package_versions():
    versions = {}
    for name in QT_PACKAGES:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            pass
    return versions


def _pip(args, *, capture=False, timeout=1800):
    return _run([sys.executable, '-m', 'pip', '--disable-pip-version-check', *args],
                capture=capture, timeout=timeout)


def target_supported(target):
    return bool(target and re.fullmatch(r'6\.\d+\.\d+', target)
                and tuple(map(int, target.split('.'))) >= (6, 8, 0))


def _pip_plan(target):
    # Resolve in isolation so a leftover split WebEngine/PDF does not influence
    # the plan. No packages are changed if a compatible wheel is unavailable.
    with tempfile.TemporaryDirectory(prefix='fusionvrm-ime-') as tmp:
        report = Path(tmp) / 'plan.json'
        result = _pip(['install', '--dry-run', '--ignore-installed', '--only-binary=:all:',
                       '--report', str(report), f'PySide6=={target}'], capture=True)
        if result.returncode:
            print('IME: 対応するPySide6を取得できません．既存環境を維持します．', file=sys.stderr)
            print(result.stderr.strip(), file=sys.stderr)
            return None
        plan = json.loads(report.read_text())
        return {_name(item['metadata']['name']): item['metadata']['version']
                for item in plan['install']}


def _remove_packages(names):
    return not names or _pip(['uninstall', '-y', *names]).returncode == 0


def _restore_packages(before):
    # Best effort only: the old wheel versions may no longer be available.
    extra = sorted(set(package_versions()) - set(before))
    removed = _remove_packages(extra)
    restored = bool(before) and _pip(['install', '--force-reinstall', '--only-binary=:all:',
                                    '--no-deps', *[f'{n}=={v}' for n, v in before.items()]]).returncode == 0
    return removed and restored and _pip(['check']).returncode == 0


def align_qt(target, validate=None):
    """Align the Qt stack after a successful resolver preflight.

    Returns 0 on success, 1 on safe skip/rollback, 2 if rollback fails.
    """
    if not private_environment() or not target_supported(target):
        print('IME: Qt自動調整は対応バージョンの専用venv内に限定します．', file=sys.stderr)
        return 1
    before = package_versions()
    plan = _pip_plan(target)
    if (plan is None or plan.get('pyside6') != target
            or not set(BASE_PACKAGES) <= set(plan)
            or not set(plan) <= set(QT_PACKAGES)):
        print('IME: Qtパッケージ構成を安全に自動調整できません．既存環境を維持します．', file=sys.stderr)
        return 1
    # Only remove known obsolete split modules. They can share files with older
    # Addons, so reinstall the entire selected stack after removal.
    stale = sorted(set(SPLIT_PACKAGES) & (set(before) - set(plan)))
    specs = [f'{name}=={version}' for name, version in plan.items()]
    print(f'IME: FusionVRM専用Qtを {target} に調整します．', flush=True)
    try:
        if (_remove_packages(stale)
                and _pip(['install', '--force-reinstall', '--only-binary=:all:', '--no-deps', *specs]).returncode == 0
                and _pip(['check']).returncode == 0
                and qt_info()[0] == target
                and (validate is None or validate())):
            return 0
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        print(f'IME: {exc}', file=sys.stderr)
    print('IME: Qt調整に失敗したため元のパッケージ構成への復旧を試みます．', file=sys.stderr)
    try:
        if _restore_packages(before):
            return 1
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        print(f'IME: 復旧エラー: {exc}', file=sys.stderr)
    print('IME: 自動復旧できませんでした．仮想環境の再構築が必要です．', file=sys.stderr)
    return 2


def configure(*, repair=False):
    """Read-only diagnostics by default; repair only when explicitly requested."""
    if repair and os.environ.get('FUSIONVRM_SKIP_IME') == '1':
        print('IME: 自動調整を無効にしています．')
        return 0
    if not fcitx_selected():
        print('IME: Fcitx5未選択（変更なし）．')
        return 0
    try:
        source = system_plugin()
        target = system_qt_version()
        current, directory = qt_info()
        destination = directory / 'platforminputcontexts' / PLUGIN
        print(f'IME: Fcitx / PySide6 Qt {current} / OS Qt {target or "不明"}')
        if destination.is_file():
            ok, detail = probe_plugin(destination)
            if ok:
                print('IME: Fcitx5プラグイン読み込みOK（実際の日本語変換は別途確認）．')
                return 0
            print(f'IME: 既存プラグイン読み込み失敗: {detail}')
        if source is None:
            print('IME: Qt6用Fcitx5プラグインがありません．Mint/Ubuntu: sudo apt install fcitx5-frontend-qt6')
            return 1
        if not repair:
            print('IME: fusionvrm --setup-ime で専用環境を調整できます．')
            return 1
        if not private_environment() or not _inside_prefix(directory):
            print('IME: 非rootの専用venv以外は変更しません．', file=sys.stderr)
            return 1
        if destination.exists() and not destination.is_symlink():
            marker = destination.with_name(destination.name + '.fusionvrm.sha256')
            if (_digest(destination) != _digest(source)
                    and (not marker.is_file() or marker.is_symlink()
                         or marker.read_text() != _digest(destination) + '\n')):
                print(f'IME: 管理対象外の既存プラグインは変更しません: {destination}', file=sys.stderr)
                return 1
        if destination.is_symlink():
            print(f'IME: 既存シンボリックリンクは変更しません: {destination}', file=sys.stderr)
            return 1
        # A plugin may work even if versions differ; probe before changing Qt.
        ok, detail = probe_plugin(source)
        if not ok:
            print(f'IME: OSプラグイン読み込み失敗: {detail}')
            if not target_supported(target) or current == target:
                print('IME: 互換性を確認できません．OS Qtは変更しません．')
                return 1
            status = align_qt(target, validate=lambda: probe_plugin(source)[0])
            if status:
                return status
            _, directory = qt_info()
            destination = directory / 'platforminputcontexts' / PLUGIN
        ok, detail = install_plugin(source, destination)
        if not ok:
            print(f'IME: プラグイン配置後の検査に失敗: {detail}', file=sys.stderr)
            return 1
        print('IME: Fcitx5プラグインを配置・検査しました．日本語変換を確認してください．')
        return 0
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        print(f'IME: {exc}', file=sys.stderr)
        return 1
