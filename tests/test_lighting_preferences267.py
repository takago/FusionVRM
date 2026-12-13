from fusionvrm.character.lighting_preferences import lighting_options


def test_new_and_legacy_camera_default():
    assert lighting_options({}) == {'lightMode': 'camera', 'lightElevation': 60}
    old = {'desktop_headlight': True, 'stage_options': {'lightElevation': 20, 'shadowOpacity': 25}}
    assert lighting_options(old) == {'lightMode': 'camera', 'lightElevation': 60, 'shadowOpacity': 25}
    assert old['stage_options']['lightElevation'] == 20


def test_legacy_fixed_retains_settings():
    assert lighting_options({'desktop_headlight': False}) == {'lightMode': 'fixed', 'lightElevation': 55}
    old = {'desktop_headlight': False, 'stage_options': {'lightAzimuth': 80, 'lightElevation': 40}}
    assert lighting_options(old) == {'lightMode': 'fixed', 'lightAzimuth': 80, 'lightElevation': 40}


def test_explicit_new_mode_takes_precedence_and_preserves_elevation():
    for mode in ['camera', 'fixed', 'overhead']:
        options = {'lightMode': mode, 'lightElevation': 75, 'background': 'solid'}
        assert lighting_options({'desktop_headlight': False, 'stage_options': options}) == options


def test_invalid_mode_uses_migration():
    assert lighting_options({'stage_options': {'lightMode': 'broken'}})['lightMode'] == 'camera'
    assert lighting_options({'stage_options': None})['lightMode'] == 'camera'
