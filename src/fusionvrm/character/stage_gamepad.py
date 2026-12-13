"""Nonblocking Linux gamepad input. No grabs, writes, or elevated privileges."""
import array
import errno
import fcntl
import glob
import os
import struct
import time

JSIOCGAXMAP = 0x80406A32
JSIOCGBTNMAP = 0x84006A34
AXES = (0, 1, 3, 4)
BUTTONS = (0x130, 0x131, 0x133, 0x134, 0x136, 0x137, 0x138, 0x139,
           0x13a, 0x13b, 0x13d, 0x13e, 0x220, 0x221, 0x222, 0x223)
EVENT = struct.Struct('@llHHi')  # native Linux input_event ABI


def read_ioctl(fd, nr, size):
    data = bytearray(size)
    fcntl.ioctl(fd, 0x80000000 | (size << 16) | (ord('E') << 8) | nr, data, True)
    return data


def has_bit(bits, code):
    return code // 8 < len(bits) and bool(bits[code // 8] & (1 << (code % 8)))


def standard_pad(axes, buttons):
    result = [bool(buttons.get(code, False)) for code in BUTTONS]
    for i, code in ((6, 2), (7, 5)):
        if code in axes: result[i] |= axes[code] > -.3
    result[12] |= axes.get(17, 0) < -.5
    result[13] |= axes.get(17, 0) > .5
    result[14] |= axes.get(16, 0) < -.5
    result[15] |= axes.get(16, 0) > .5
    triggers = [max(0., min(1., (axes[code]+1.)/2.)) if code in axes else float(result[i]) for i,code in ((6,2),(7,5))]
    return {'axes': [axes.get(code, 0.) for code in AXES], 'buttons': result, 'triggers': triggers}


def normalize_axis(value, minimum, maximum):
    if maximum <= minimum: return 0.
    return max(-1., min(1., 2. * (value - minimum) / (maximum - minimum) - 1.))


class LinuxGamepad:
    def __init__(self, device=None):
        self.device = device
        self.events = 0
        self.fd = None
        self.retry = 0.
        self.axes = {}
        self.buttons = {}
        self.ranges = {}
        self.path = None
        self.status = 'Linux: 未接続'
        self.backend = None
        self._dropped = False
    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        self.axes.clear(); self.buttons.clear(); self.ranges.clear()
        self.path = self.backend = None
        self._dropped = False
        self.events = 0
        self.retry = 0.
        self.status = 'Linux: 未接続'
    def _event_init(self, fd):
        keys = read_ioctl(fd, 0x21, 96)  # EVIOCGBIT(EV_KEY)
        absbits = read_ioctl(fd, 0x23, 8)  # EVIOCGBIT(EV_ABS)
        # Never treat keyboards, mice, touchpads or arbitrary ABS devices as pads.
        if not any(has_bit(keys, c) for c in (0x130, 0x131, 0x133, 0x134, 0x120)) or not all(has_bit(absbits, c) for c in (0, 1)):
            return False
        self.ranges = {code: (0, 0) for code in (*AXES, 2, 5, 16, 17) if has_bit(absbits, code)}
        self._event_refresh(fd)
        return True
    def _event_refresh(self, fd):
        for code in self.ranges:
            value, minimum, maximum, _, _, _ = struct.unpack('=6i', read_ioctl(fd, 0x40 + code, 24))
            self.ranges[code] = (minimum, maximum)
            self.axes[code] = normalize_axis(value, minimum, maximum)
        keys = read_ioctl(fd, 0x18, 96)  # EVIOCGKEY
        self.buttons = {code: has_bit(keys, code) for code in BUTTONS}
    def connect(self):
        now = time.monotonic()
        if now < self.retry: return
        self.retry = now + 1.
        denied = []
        errors = []
        for backend, pattern in (('js', '/dev/input/js*'), ('evdev', '/dev/input/event*')):
            for path in ([self.device] if self.device and self.device.startswith('/dev/input/'+('js' if backend=='js' else 'event')) else [] if self.device else sorted(glob.glob(pattern))):
                fd = None
                accepted = False
                try:
                    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
                    if backend == 'js':
                        axis = array.array('B', [0] * 64)
                        button = array.array('H', [0] * 512)
                        fcntl.ioctl(fd, JSIOCGAXMAP, axis, True)
                        fcntl.ioctl(fd, JSIOCGBTNMAP, button, True)
                        self.axis_map, self.button_map = axis, button
                    elif not self._event_init(fd):
                        continue
                    self.fd, self.path, self.backend = fd, path, backend
                    self.status = f'Linux: {path} ({backend})'
                    accepted = True
                    return
                except OSError as e:
                    if e.errno in (errno.EACCES, errno.EPERM):
                        if backend == 'js': denied.append(path)
                        else: errors.append(f'{path}: アクセス不可（種類未確認）')
                    elif backend == 'js': errors.append(f'{path}: {e.strerror}')
                finally:
                    if not accepted:
                        if fd is not None: os.close(fd)
                        self.axes.clear(); self.buttons.clear(); self.ranges.clear()
        if denied:
            self.status = 'Linux: 入力デバイスの権限を確認 (' + ', '.join(denied[:3]) + ')'
        elif errors: self.status = 'Linux: ' + errors[0]
        else: self.status = 'Linux: ジョイパッド未検出'
    def _consume_js(self, data):
        for _, value, event, number in struct.iter_unpack('<IhBB', data):
            if not event & 0x80: self.events += 1
            event &= 0x7f
            if event == 2 and number < len(self.axis_map):
                self.axes[self.axis_map[number]] = max(-1., value / 32767.)
            elif event == 1 and number < len(self.button_map):
                self.buttons[self.button_map[number]] = bool(value)
    def _consume_event(self, data):
        for _, _, event, code, value in EVENT.iter_unpack(data):
            if event in (1, 3): self.events += 1
            if event == 0 and code == 3: self._dropped = True  # SYN_DROPPED
            elif self._dropped:
                if event == 0 and code == 0:
                    self._event_refresh(self.fd); self._dropped = False
            elif event == 3 and code in self.ranges:
                self.axes[code] = normalize_axis(value, *self.ranges[code])
            elif event == 1 and code in BUTTONS:
                self.buttons[code] = bool(value)
    def poll(self):
        if self.fd is None: self.connect()
        if self.fd is None: return None
        try:
            for _ in range(32):
                try: data = os.read(self.fd, (8 if self.backend == 'js' else EVENT.size) * 64)
                except BlockingIOError: break
                if not data: self.close(); return None
                if self.backend == 'js': self._consume_js(data)
                else: self._consume_event(data)
        except (OSError, struct.error):
            self.close(); return None
        return standard_pad(self.axes, self.buttons)


def pad_activity(pad, zone=.18):
    return bool(pad and (any(abs(v)>zone for v in pad['axes']) or any(pad['buttons']) or any(v>.02 for v in pad.get('triggers',()))))


class GamepadHub:
    """Watch all available controllers, rather than locking onto the first node.

    js and evdev can refer to the same physical controller. Only one state is
    forwarded at a time; retain the active node until another shows activity.
    """
    def __init__(self):
        self.devices = {}
        self.selected = None
        self.next_scan = 0.
        self.status = 'Linux: 未接続'

    def close(self):
        for device in self.devices.values(): device.close()
        self.devices.clear(); self.selected = None; self.next_scan = 0.
        self.status = 'Linux: 未接続'

    def poll(self):
        now = time.monotonic()
        if now >= self.next_scan:
            self.next_scan = now + 1.
            paths = sorted(glob.glob('/dev/input/js*')) + sorted(glob.glob('/dev/input/event*'))
            for path in list(self.devices):
                if path not in paths:
                    self.devices.pop(path).close()
            for path in paths:
                if path not in self.devices: self.devices[path] = LinuxGamepad(path)
        states = {path: device.poll() for path, device in self.devices.items()}
        live = [path for path, pad in states.items() if pad is not None]
        if self.selected not in live: self.selected = next(iter(live), None)
        if not pad_activity(states.get(self.selected)):
            active = next((path for path in live if pad_activity(states[path])), None)
            if active is not None: self.selected = active
        if self.selected is not None:
            device = self.devices[self.selected]
            self.status = device.status
            pad = states[self.selected]
            return {**pad, 'events': device.events, 'device': self.selected}
        denied = next((d.status for d in self.devices.values() if '権限' in d.status), None)
        self.status = denied or 'Linux: ジョイパッド未検出'
        return None
