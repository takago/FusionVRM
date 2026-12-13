"""Publish the ICCCM transient-parent hint; never restack or focus a window.

Qt's QWidget show path can replace a QWindow transient parent with its
hidden client leader. Write the actual native relationship after mapping.
Only call on visibility/native-handle/parent/property changes, not from a timer loop.
"""
import ctypes as C
import ctypes.util
import sys

from fusionvrm.character.input_shape import Cookie


class PropertyReply(C.Structure):
    _fields_ = [('response_type', C.c_uint8), ('format', C.c_uint8),
                ('sequence', C.c_uint16), ('length', C.c_uint32),
                ('type', C.c_uint32), ('bytes_after', C.c_uint32),
                ('value_len', C.c_uint32)]


def ensure_transient_for(child, parent):
    """Return True if changed, False if already correct, None on X11 failure.

    Parent 0 removes the hint entirely (independent Board).
    Reading before writing is essential: our own PropertyNotify must never
    trigger another write of the same property.
    """
    child, parent = int(child), int(parent)
    if not (0 < child <= 0xffffffff and 0 <= parent <= 0xffffffff) or child == parent:
        return None
    x = C.CDLL(ctypes.util.find_library('xcb') or 'libxcb.so.1')
    libc = C.CDLL(None)
    P, W, I, B = C.c_void_p, C.c_uint32, C.c_int, C.c_uint8

    def bind(lib, name, args, result):
        f = getattr(lib, name)
        f.argtypes, f.restype = args, result
        return f

    connect = bind(x, 'xcb_connect', [C.c_char_p, C.POINTER(I)], P)
    has_error = bind(x, 'xcb_connection_has_error', [P], I)
    disconnect = bind(x, 'xcb_disconnect', [P], None)
    change = bind(x, 'xcb_change_property_checked', [P, B, W, W, W, B, W, P], Cookie)
    delete = bind(x, 'xcb_delete_property_checked', [P, W, W], Cookie)
    check = bind(x, 'xcb_request_check', [P, Cookie], P)
    get = bind(x, 'xcb_get_property', [P, B, W, W, W, W, W], Cookie)
    reply = bind(x, 'xcb_get_property_reply', [P, Cookie, C.POINTER(P)], C.POINTER(PropertyReply))
    value_ptr = bind(x, 'xcb_get_property_value', [C.POINTER(PropertyReply)], P)
    free = bind(libc, 'free', [P], None)
    conn = connect(None, None)
    if not conn:
        return None
    try:
        if has_error(conn):
            return None
        # Predefined X11 atoms: WM_TRANSIENT_FOR=68, WINDOW=33.
        err = P()
        current = reply(conn, get(conn, 0, child, 68, 0, 0, 1), C.byref(err))
        if err or not current:
            if err: free(err)
            if current: free(C.cast(current, P))
            return None
        try:
            r = current.contents
            if parent == 0 and r.type == 0:
                return False
            if (parent != 0 and r.type == 33 and r.format == 32 and r.value_len == 1
                    and r.bytes_after == 0
                    and C.cast(value_ptr(current), C.POINTER(W)).contents.value == parent):
                return False
        finally:
            free(C.cast(current, P))
        value = W(parent)
        error = check(conn, delete(conn, child, 68) if parent == 0 else change(conn, 0, child, 68, 33, 32, 1, C.byref(value)))
        if error:
            free(error)
            return None
        return True
    finally:
        disconnect(conn)


def set_transient_for(child, parent):
    """Return whether the requested native relationship is in place."""
    return ensure_transient_for(child, parent) is not None


def publish_parent(child, parent, label):
    """Best-effort diagnostic; a native failure must not stop the GUI."""
    try:
        changed = ensure_transient_for(child, parent)
        if changed is not None:
            if changed:
                print(f'{label}: WM_TRANSIENT_FOR 0x{child:x} -> 0x{parent:x}', flush=True, file=sys.stderr)
            return True
    except (OSError, AttributeError, ValueError) as exc:
        print(f'{label}: X11 parent hint failed: {exc}', flush=True, file=sys.stderr)
        return False
    print(f'{label}: X11 parent hint failed (0x{child:x} -> 0x{parent:x})', flush=True, file=sys.stderr)
    return False
