from fusionvrm.character.touch_physics import physics_settings

def test_default_disabled():
    assert physics_settings({}) == dict(enabled=False,force=10.,softness=-2.7,damping=.04)

def test_values_are_bounded_and_finite():
    assert physics_settings({'touch_physics':{'enabled':True,'force':999,'softness':'nan','damping':-2}}) == dict(enabled=True,force=150.,softness=-2.7,damping=.01)


def test_saved_force_is_preserved():
    assert physics_settings({"touch_physics":{"force":25}})["force"] == 25.
