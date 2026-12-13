"""Shared lighting preferences and migration of the former headlight switch."""

LIGHT_MODES = ('camera', 'fixed', 'overhead')


def lighting_options(config):
    raw = config.get('stage_options')
    options = dict(raw) if isinstance(raw, dict) else {}
    if options.get('lightMode') not in LIGHT_MODES:
        camera = config.get('desktop_headlight', True) is not False
        options['lightMode'] = 'camera' if camera else 'fixed'
        if camera:
            # The previous camera-follow mode ignored elevation entirely.
            options['lightElevation'] = 60
        else:
            options.setdefault('lightElevation', 55)
    return options
