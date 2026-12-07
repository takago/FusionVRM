"""Explicit per-user Linux application menu registration (no Qt or sudo)."""
import os
from pathlib import Path
import shutil
import sys
import tempfile

from .paths import DATA_DIR, RESOURCES

MARKER = 'X-FusionVRM-Managed=true'


def desktop_paths():
    base = DATA_DIR.parent
    return (base / 'applications/fusionvrm.desktop',
            base / 'icons/hicolor/256x256/apps/fusionvrm.png')


def _value(text):
    return str(text).replace('\\', '\\\\').replace('\n', '\\n').replace('\r', '\\r').replace('\t', '\\t')


def _exec_arg(path):
    # Desktop Entry Exec quoting, followed by desktop string escaping.
    text = str(path)
    if any(ord(c) < 32 or ord(c) == 127 for c in text):
        raise ValueError('起動コマンドに制御文字を含めることはできません．')
    text = text.replace('%', '%%')
    text = ''.join('\\' + c if c in '\\"`$' else c for c in text)
    return _value('"' + text + '"')


def launcher_path():
    # Preserve the pipx public symlink, not the private venv target.
    candidate = Path(sys.argv[0])
    if candidate.name == 'fusionvrm' and candidate.is_file() and os.access(candidate, os.X_OK):
        return candidate.absolute()
    command = shutil.which('fusionvrm')
    if command:
        return Path(command).absolute()
    raise ValueError('先にpipxでFusionVRMをインストールしてください．')


def _owned(path):
    return (not path.is_symlink() and path.is_file()
            and MARKER in path.read_text(encoding='utf-8').splitlines())


def _exists(path):
    return path.exists() or path.is_symlink()


def _atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.fusionvrm-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
        os.chmod(name, 0o644)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def install_desktop():
    if not sys.platform.startswith('linux'):
        raise ValueError('Linux専用の機能です．')
    entry, icon = desktop_paths()
    command = launcher_path()
    icon_data = (RESOURCES / 'assets/fusionvrm.png').read_bytes()
    owned = _owned(entry)
    if _exists(entry) and not owned:
        raise ValueError(f'既存の管理対象外ファイルを上書きしません: {entry}')
    if _exists(icon) and (icon.is_symlink() or not icon.is_file() or (not owned and icon.read_bytes() != icon_data)):
        raise ValueError(f'既存の管理対象外アイコンを上書きしません: {icon}')
    text = '\n'.join(('[Desktop Entry]', 'Type=Application', 'Name=FusionVRM',
                      'Comment=AI desktop character', 'Comment[ja]=自律型AIデスクトップキャラクター',
                      f'Exec={_exec_arg(command)}', f'Icon={_value(icon)}',
                      'Terminal=false', 'Categories=Utility;', MARKER, ''))
    _atomic_write(icon, icon_data)
    _atomic_write(entry, text.encode('utf-8'))
    print(f'メニューに登録しました．\n{entry}\n{icon}')


def uninstall_desktop():
    if not sys.platform.startswith('linux'):
        raise ValueError('Linux専用の機能です．')
    entry, icon = desktop_paths()
    if not _exists(entry):
        print('メニュー登録はありません．')
        return
    if not _owned(entry):
        raise ValueError(f'管理対象外ファイルを削除しません: {entry}')
    # Do not remove a replaced icon or a symlink.
    if not icon.is_symlink() and icon.is_file() and icon.read_bytes() == (RESOURCES / 'assets/fusionvrm.png').read_bytes():
        icon.unlink()
    entry.unlink()
    print('メニュー登録を解除しました．設定・モデル・モーションは維持します．')
