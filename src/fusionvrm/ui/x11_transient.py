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

    Reading before writing is essential: our own PropertyNotify must never
    trigger another write of the same property.
    """
    child, parent = int(child), int(parent)
    if not (0 < child <= 0xffffffff and 0 < parent <= 0xffffffff) or child == parent:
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
            if (r.type == 33 and r.format == 32 and r.value_len == 1
                    and r.bytes_after == 0
                    and C.cast(value_ptr(current), C.POINTER(W)).contents.value == parent):
                return False
        finally:
            free(C.cast(current, P))
        value = W(parent)
        error = check(conn, change(conn, 0, child, 68, 33, 32, 1, C.byref(value)))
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


def is_below_parent(child, parent):
    """Read EWMH stacking order (bottom to top), or None if unavailable.

    Use a separate short-lived X connection; do not subscribe to or change
    root window events. A missing/unmanaged window is not evidence of hiding.
    """
    if not child or not parent or child == parent:
        return None
    try:
        x = C.CDLL(ctypes.util.find_library('X11') or 'libX11.so.6')
        P, W, I, L, U = C.c_void_p, C.c_ulong, C.c_int, C.c_long, C.c_ulong
        def bind(name, args, result):
            f = getattr(x, name)
            f.argtypes, f.restype = args, result
            return f
        open_display = bind('XOpenDisplay', [C.c_char_p], P)
        close = bind('XCloseDisplay', [P], I)
        root = bind('XDefaultRootWindow', [P], W)
        atom = bind('XInternAtom', [P, C.c_char_p, I], W)
        get = bind('XGetWindowProperty', [P,W,W,L,L,I,W,C.POINTER(W),C.POINTER(I),C.POINTER(U),C.POINTER(U),C.POINTER(P)], I)
        free = bind('XFree', [P], I)
        display = open_display(None)
        if not display:
            return None
        data = P()
        try:
            prop = atom(display, b'_NET_CLIENT_LIST_STACKING', 1)
            if not prop:
                return None
            actual, fmt, count, remaining = W(), I(), U(), U()
            status = get(display,root(display),prop,0,65536,0,33,C.byref(actual),C.byref(fmt),C.byref(count),C.byref(remaining),C.byref(data))
            if status or actual.value != 33 or fmt.value != 32 or remaining.value or not data:
                return None
            # Xlib represents format-32 values as unsigned long, also on LP64.
            order = list(C.cast(data,C.POINTER(W))[:count.value])
            if child not in order or parent not in order:
                return None
            return order.index(child) < order.index(parent)
        finally:
            if data: free(data)
            close(display)
    except (OSError, AttributeError, ValueError):
        return None
