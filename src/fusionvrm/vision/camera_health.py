"""Camera readiness is based on locally validated, fresh frames, never process creation."""

class CameraHealth:
    TIMEOUT = 3.0
    MAX_FRAME_AGE = 0.5

    def __init__(self, started, startup_timeout=None):
        self.started = started
        self.startup_timeout = startup_timeout or self.TIMEOUT
        self.last_frame = None
        self.sequence = 0

    def accept(self, header, valid, now):
        try:
            acquired = header['acquired_ns'] / 1e9
            sequence = header['sequence']
            if not valid or not 0 <= now-acquired < self.MAX_FRAME_AGE or sequence <= self.sequence:
                return False
        except (KeyError, TypeError, ValueError):
            return False
        self.last_frame = acquired
        self.sequence = sequence
        return True

    def ready(self, now):
        return self.last_frame is not None and not self.expired(now)

    def expired(self, now):
        return now - (self.started if self.last_frame is None else self.last_frame) >= (self.startup_timeout if self.last_frame is None else self.TIMEOUT)
