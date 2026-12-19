"""GUI entry point and headless administrative commands."""
import argparse
import ctypes.util
import importlib.util
import shutil
import sys
from pathlib import Path
from . import __version__
from .core.paths import CONFIG_DIR, DATA_DIR, CACHE_DIR, STATE_DIR, RESOURCES, initialize


def doctor():
    checks={
        'Python >= 3.11':sys.version_info >= (3,11),
        'Renderer': (RESOURCES/'dist/index.html').is_file(),
        'PortAudio':bool(ctypes.util.find_library('portaudio')),
        'XCB cursor':bool(ctypes.util.find_library('xcb-cursor')),
        'OpenGL':bool(ctypes.util.find_library('GL')),
        'pactl':bool(shutil.which('pactl')),
        'parec':bool(shutil.which('parec')),
    }
    for name in ('PySide6','PySide6.QtWebEngineWidgets','numpy','sounddevice','pywebrtc_audio','websockets','onnxruntime','mcp','uvicorn','starlette','jsonschema'):
        try:checks[name]=importlib.util.find_spec(name) is not None
        except (ImportError,ValueError):checks[name]=False
    for name,passed in checks.items():print(f"[{'OK' if passed else 'MISSING'}] {name}")
    if not all(checks.values()):
        print('OS依存関係: sudo apt-get install libportaudio2 libxcb-cursor0 libxcb-shape0 libgl1 libegl1 pulseaudio-utils')
        print('開発環境では ./setup.sh と ./build.sh を確認してください．')
    print('VAD model:', 'OK' if (DATA_DIR/'models/silero_vad.onnx').is_file() else 'optional / fusionvrm --download-vad')
    from .core.ime import configure
    ime_status = configure()
    print('この診断はライブラリの存在確認です．実際のGUI・音声デバイスは検証しません．')
    return int(not all(checks.values()) or bool(ime_status))


def main(argv=None):
    args=list(sys.argv[1:] if argv is None else argv)
    # These administrative commands do not import Qt and can run headlessly.
    if not args or not any(a in ('--paths','--doctor','--init','--migrate','--version','--download-vad','--setup-voxlock','--install-desktop','--uninstall-desktop','--setup-ime','--help','-h') or a.startswith(('--migrate=','--setup-voxlock=')) for a in args):
        if not (RESOURCES/'dist/index.html').is_file():
            print('レンダラーがありません．開発者は ./build.sh または npm run build を実行してください．',file=sys.stderr)
            return 1
        initialize()
        from .ui.main import main as run_gui
        return run_gui(args)
    parser=argparse.ArgumentParser(prog='fusionvrm',description='VRM desktop character')
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--paths',action='store_true');group.add_argument('--doctor',action='store_true')
    group.add_argument('--init',action='store_true');group.add_argument('--migrate',type=Path,metavar='OLD_DIRECTORY')
    group.add_argument('--version',action='version',version=__version__);group.add_argument('--download-vad',action='store_true')
    group.add_argument('--setup-voxlock',nargs='?',const='auto',choices=('auto','cpu','cuda'),help='VoxLock CUDA環境を自動判定・構築')
    group.add_argument('--install-desktop',action='store_true',help='Linuxのアプリケーションメニューに登録')
    group.add_argument('--uninstall-desktop',action='store_true',help='Linuxのアプリケーションメニューから解除')
    group.add_argument('--setup-ime',action='store_true',help='Fcitx5用の専用Qt環境を検査・調整')
    parser.epilog='GUI options: --model PATH, --no-monitor, --safe-view, --no-glass-browser, --no-free-window, --compact-window, --port PORT'
    a=parser.parse_args(args)
    try:
        if a.paths:
            for label,path in [('config',CONFIG_DIR),('data',DATA_DIR),('cache',CACHE_DIR),('state',STATE_DIR),('resources',RESOURCES)]:print(f'{label}: {path}')
        elif a.doctor:return doctor()
        elif a.init:print('設定を作成しました．' if initialize() else '既存の設定を維持しました．')
        elif a.migrate:
            from .core.migration import migrate
            return int(bool(migrate(a.migrate)['conflicts']))
        elif a.install_desktop:
            from .core.desktop_entry import install_desktop
            install_desktop()
        elif a.uninstall_desktop:
            from .core.desktop_entry import uninstall_desktop
            uninstall_desktop()
        elif a.setup_ime:
            from .core.ime import configure
            return configure(repair=True)
        elif a.setup_voxlock:
            from .audio.voxlock_gpu import setup_gpu
            setup_gpu(a.setup_voxlock)
        elif a.download_vad:
            initialize()
            from .audio.audio_monitor import download_model
            print(download_model())
    except (OSError,ValueError,RuntimeError) as exc:
        print(f'FusionVRM: {exc}',file=sys.stderr);return 1
    return 0
