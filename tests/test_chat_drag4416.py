"""Profile switching and native move/resize are independent."""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

class Point:
    def __init__(self,x,y):self.x,self.y=x,y
    def __sub__(self,other):return Point(self.x-other.x,self.y-other.y)
    def manhattanLength(self):return abs(self.x)+abs(self.y)
    def toPoint(self):return self

class Frame:
    def mousePressEvent(self,e):pass
    def mouseMoveEvent(self,e):pass
    def mouseReleaseEvent(self,e):pass
    def rect(self):return SimpleNamespace(contains=lambda p:True)

class Event:
    def __init__(self,x=0,y=0,buttons=1):self.point=Point(x,y);self.held=buttons;self.accept=Mock();self.ignore=Mock()
    def button(self):return 1
    def buttons(self):return self.held
    def globalPosition(self):return self.point
    def position(self):return self.point

def make_widget(name,native=True):
    path=Path(__file__).resolve().parents[1]/'src/fusionvrm/ui/text_input.py'
    node=next(n for n in ast.parse(path.read_text()).body if isinstance(n,ast.ClassDef) and n.name==name)
    node.body=[n for n in node.body if isinstance(n,ast.FunctionDef) and n.name.startswith('mouse')]
    ns=dict(QFrame=Frame,CornerGrip=Frame,Qt=SimpleNamespace(MouseButton=SimpleNamespace(LeftButton=1),Edge=SimpleNamespace(LeftEdge=1,RightEdge=2,TopEdge=4,BottomEdge=8)),QApplication=SimpleNamespace(startDragDistance=lambda:10))
    helper_tree=ast.parse(path.with_name('window_controls.py').read_text())
    helpers=[n for n in helper_tree.body if isinstance(n,ast.FunctionDef) and n.name in ('request_native_resize','request_native_move')]
    exec(compile(ast.fix_missing_locations(ast.Module(body=[*helpers,node],type_ignores=[])),str(path),'exec'),ns)
    handle=SimpleNamespace(startSystemMove=Mock(return_value=native),startSystemResize=Mock(return_value=native))
    owner=SimpleNamespace(toggle_agent=Mock(),windowHandle=lambda:handle,move=Mock(),setGeometry=Mock())
    h=ns[name]();h.owner=h.board=owner;h.press=None;h.left=h.top=True
    return h,owner,handle

def test_profile_click_only_switches():
    h,o,n=make_widget('ProfileSwitch');h.mousePressEvent(Event());h.mouseReleaseEvent(Event(1,1));o.toggle_agent.assert_called_once();n.startSystemMove.assert_not_called()

def test_profile_drag_does_not_move_or_switch():
    h,o,n=make_widget('ProfileSwitch');h.mousePressEvent(Event());h.mouseMoveEvent(Event(20,20));h.mouseReleaseEvent(Event());o.toggle_agent.assert_not_called();o.move.assert_not_called();n.startSystemMove.assert_not_called()

def test_native_move_requested_on_press():
    h,o,n=make_widget('MoveHeader');e=Event();h.mousePressEvent(e);n.startSystemMove.assert_called_once();e.accept.assert_called_once();o.toggle_agent.assert_not_called()

def test_move_failure_no_manual_fallback():
    h,o,n=make_widget('MoveHeader',False);e=Event();h.mousePressEvent(e);e.ignore.assert_called_once();o.move.assert_not_called()

def test_native_resize_requested_on_press():
    h,o,n=make_widget('ChatGrip');e=Event();h.mousePressEvent(e);n.startSystemResize.assert_called_once_with(5);e.accept.assert_called_once()

def test_resize_failure_no_manual_fallback():
    h,o,n=make_widget('ChatGrip',False);e=Event();h.mousePressEvent(e);e.ignore.assert_called_once();o.setGeometry.assert_not_called()


def test_title_and_profile_use_distinct_native_event_regions():
    path=Path(__file__).resolve().parents[1]/'src/fusionvrm/ui/text_input.py'
    tree=ast.parse(path.read_text())
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='TextInput')
    init=ast.unparse(next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='__init__'))
    assert 'profile = QHBoxLayout(self.profile_switch)' in init
    assert 'profile.addWidget(self.avatar)' in init
    assert 'profile.addWidget(self.switch_icon)' in init
    assert 'names = QVBoxLayout(self.move_header)' in init
    assert 'names.addWidget(brand)' in init
    assert 'names.addWidget(self.name)' in init
    assert 'header.addWidget(self.move_header, 1)' in init
    assert 'for label in (self.avatar, brand, self.name, self.connection_icon, self.connection, self.switch_icon)' in init
    assert 'WA_TransparentForMouseEvents' in init
    assert '⋮⋮' not in path.read_text()


def test_native_resize_clears_previous_manual_gesture():
    path=Path(__file__).resolve().parents[1]/'src/fusionvrm/ui/window_controls.py'
    tree=ast.parse(path.read_text())
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='CornerGrip')
    method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='mousePressEvent')
    ns=dict(Qt=SimpleNamespace(MouseButton=SimpleNamespace(LeftButton=1)),request_native_resize=Mock(return_value=True))
    exec(compile(ast.Module(body=[method],type_ignores=[]),str(path),'exec'),ns)
    grip=SimpleNamespace(start=object(),board=Mock(),left=True,top=True)
    e=Event();ns['mousePressEvent'](grip,e)
    assert grip.start is None
    ns['request_native_resize'].assert_called_once_with(grip.board,True,True)
    e.accept.assert_called_once()
