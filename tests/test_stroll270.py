import pytest
from fusionvrm.character.stroll_preferences import DEFAULTS, stroll_options, should_pause_stroll


def test_default_preferences_and_validation():
    assert stroll_options() == DEFAULTS
    assert stroll_options({'stroll': True, 'strollSpeed': 'nan', 'strollRadius': 100, 'strollRestMin': 30, 'strollRestMax': 2, 'strollLook': False, 'strollRemarks': False}) == {
        'stroll': True, 'strollSpeed': .5, 'strollRadius': 8, 'strollRestMin': 2, 'strollRestMax': 30, 'strollLook': False, 'strollRemarks': False}
    assert stroll_options({'stroll': 'false'})['stroll'] is False


@pytest.mark.parametrize('condition', ['switching', 'dialog', 'speaking', 'listening', 'busy', 'motion', 'priority', 'manual'])
def test_priority(condition):
    assert not should_pause_stroll()
    assert should_pause_stroll(**{condition: True})
    assert should_pause_stroll(visible=False)
