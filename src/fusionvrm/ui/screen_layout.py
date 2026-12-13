"""Observe Qt screen topology without a periodic desktop scan."""

class ScreenLayoutWatcher:
    def __init__(self, app, schedule, refresh):
        self.app = app
        self.schedule = schedule
        self.refresh = refresh
        self.pending = False
        self.closed = False
        self.screens = []
        app.screenAdded.connect(self.changed)
        app.screenRemoved.connect(self.changed)
        self.changed()

    def changed(self, *_):
        if self.closed:
            return
        current = list(self.app.screens())
        for screen in self.screens:
            if screen not in current:
                try:
                    screen.geometryChanged.disconnect(self.changed)
                except (RuntimeError, TypeError):
                    pass
        for screen in current:
            if screen not in self.screens:
                screen.geometryChanged.connect(self.changed)
        self.screens = current
        if not self.pending:
            self.pending = True
            self.schedule(self.flush)

    def flush(self):
        self.pending = False
        if not self.closed:
            self.refresh()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.app.screenAdded.disconnect(self.changed)
        self.app.screenRemoved.disconnect(self.changed)
        for screen in self.screens:
            try:
                screen.geometryChanged.disconnect(self.changed)
            except (RuntimeError, TypeError):
                pass
        self.screens.clear()
