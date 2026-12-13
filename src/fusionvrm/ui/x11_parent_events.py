"""React to X11 transient-hint changes without polling or changing stacking."""
import ctypes as C
from PySide6.QtCore import QAbstractNativeEventFilter


class PropertyNotify(C.Structure):
    _fields_ = [('response_type', C.c_uint8), ('pad', C.c_uint8),
                ('sequence', C.c_uint16), ('window', C.c_uint32),
                ('atom', C.c_uint32)]


class ParentHintEvents(QAbstractNativeEventFilter):
    def __init__(self, board):
        super().__init__()
        self.board = board

    def nativeEventFilter(self, event_type, message):
        # Qt's XCB backend already selects PropertyChangeMask for QWidget
        # top-level windows. Never consume the event or alter focus/stacking.
        if bytes(event_type) == b'xcb_generic_event_t' and message:
            event = PropertyNotify.from_address(int(message))
            if ((event.response_type & 0x7f) == 28 and event.atom == 68
                    and event.window == self.board._watched_xid):
                self.board.schedule_parent_sync()
        return False, 0
