import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from fusionvrm.board.appearance import DEFAULT_OPACITY, initial_appearance, scrollbar_script, SCROLLBAR_CSS


class Settings:
    def __init__(self, values):
        self.values = values
        self.group = ''
    def value(self, key, default, type):
        return type(self.values.get(self.group + key, default))
    def beginGroup(self, group):
        self.group = group + '/'


def test_unconfigured_default_and_layer_inheritance():
    assert initial_appearance(Settings({}), 1) == (DEFAULT_OPACITY, True)
    assert DEFAULT_OPACITY == 25
    settings = Settings({'opacity': 62, 'frame': False})
    assert initial_appearance(settings, 3) == (62, False)
    assert settings.group == 'layer_3/'


def test_explicit_zero_and_individual_frame_preserved():
    assert initial_appearance(Settings({'opacity': 0}), 1) == (0, True)
    assert initial_appearance(Settings({'opacity': 62, 'frame': False, 'layer_2/opacity': 0, 'layer_2/frame': True}), 2) == (0, True)


def test_music_html_keeps_configured_opacity_and_restrictions():
    path = Path(__file__).resolve().parents[1] / 'src/fusionvrm/board/board.py'
    tree = ast.parse(path.read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'MiniBrowser')
    node = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == 'html')
    ns = {'MAX_HTML': 512 * 1024}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), 'exec'), ns)
    for opacity in (0, 25, 70):
        b = SimpleNamespace(clear_media=Mock(), exit_fullscreen=Mock(), page=Mock(), revision=0, interceptor=SimpleNamespace(), appearance=Mock(), panel=Mock(), glass=True, _opacity=opacity, _frame=True, view=Mock(), show_board=Mock())
        ns['html'](b, '<p>lyrics</p>', music=True)
        b.appearance.assert_called_once_with(opacity, True)
        b.panel.setStyleSheet.assert_not_called()
        assert b.interceptor.music_only and b.page.return_value.music_only
        b.view.setHtml.assert_called_once_with('<p>lyrics</p>')


def test_scrollbar_style_has_transparent_track_and_visible_thumb():
    assert '7px' in SCROLLBAR_CSS
    assert 'rgba(229,244,255,.30)' in SCROLLBAR_CSS
    assert '::-webkit-scrollbar-thumb:hover' in SCROLLBAR_CSS
    assert '::-webkit-scrollbar-track' in SCROLLBAR_CSS
    assert 'background: transparent' in SCROLLBAR_CSS
    assert 'fusionvrm-board-scrollbar' in scrollbar_script()
    assert 'appendChild(style)' in scrollbar_script()
