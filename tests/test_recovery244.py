"""Exercise the nonblocking settings request without requiring Qt."""
import ast
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

ROOT=Path(__file__).resolve().parents[1]


def dialog():
    path=ROOT/'src/fusionvrm/ui/settings_dialogs.py'
    tree=ast.parse(path.read_text())
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='PoseRecoverySettings')
    clock=Mock(return_value=10.)
    ns={'time':SimpleNamespace(monotonic=clock)}
    methods={'test_pose','poll_pose','cancel_pose','refresh'}
    exec(compile(ast.Module(body=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in methods],type_ignores=[]),str(path),'exec'),ns)
    f=Future()
    d=SimpleNamespace(owner=SimpleNamespace(ctl=SimpleNamespace(submit=Mock(return_value=f)),config={}),pose_future=None,pose_deadline=0.,pose_timer=Mock(),test=Mock(),status=Mock(),show_pose=Mock(),load_values=Mock(),defaults={})
    for name in methods:setattr(d,name,ns[name].__get__(d))
    return d,f,clock


def test_pose_success_and_no_blocking():
    d,f,clock=dialog();d.test_pose();d.owner.ctl.submit.assert_called_once_with('get_body_pose')
    d.test_pose();d.owner.ctl.submit.assert_called_once()
    d.poll_pose();d.show_pose.assert_not_called();assert not f.done()
    state={'ok':True,'pose':{},'posture':{'standing':True}}
    f.set_result(state);d.poll_pose();d.show_pose.assert_called_once_with(state,'')
    assert d.pose_future is None;d.pose_timer.stop.assert_called_once()


def test_timeout_and_close():
    d,f,clock=dialog();d.test_pose();clock.return_value=18.;d.poll_pose()
    assert f.cancelled() and d.pose_future is None
    assert 'タイムアウト' in d.show_pose.call_args.args[1]
    d,f,clock=dialog();d.test_pose();d.cancel_pose(0);d.poll_pose()
    assert f.cancelled();d.show_pose.assert_not_called()


def test_renderer_error():
    d,f,clock=dialog();d.test_pose();f.set_result({'ok':False,'error':'モデル未ロード'});d.poll_pose()
    d.show_pose.assert_called_once_with(None,'モデル未ロード')


def test_dialog_is_modeless_and_reused():
    main=ast.parse((ROOT/'src/fusionvrm/ui/main.py').read_text())
    method=next(n for n in ast.walk(main) if isinstance(n,ast.FunctionDef) and n.name=='open_pose_recovery_settings')
    attrs=[n.attr for n in ast.walk(method) if isinstance(n,ast.Attribute)]
    assert 'exec' not in attrs and 'refresh' in attrs
    assert {'cached_dialog','show_dialog'} <= {n.id for n in ast.walk(method) if isinstance(n,ast.Name)}
    assert 'self.setModal(False)' in (ROOT/'src/fusionvrm/ui/settings_dialogs.py').read_text()
