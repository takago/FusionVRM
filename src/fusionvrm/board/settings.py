"""Board appearance/geometry in XDG config, preserving legacy Qt settings."""
from PySide6.QtCore import QSettings
from fusionvrm.core.paths import CONFIG_DIR


def board_settings():
    CONFIG_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    target=CONFIG_DIR/'board.ini'
    settings=QSettings(str(target), QSettings.Format.IniFormat)
    if not target.exists():
        old=QSettings('FusionVRM','Board')
        for key in old.allKeys():
            if not settings.contains(key):settings.setValue(key,old.value(key))
        settings.sync()
    return settings
