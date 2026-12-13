"""X11 input-only shape using checked XCB requests (no Qt event filter)."""
import ctypes as C
import ctypes.util

class Rect(C.Structure):
    _fields_ = [('x', C.c_int16), ('y', C.c_int16), ('width', C.c_uint16), ('height', C.c_uint16)]

class Cookie(C.Structure):
    _fields_ = [('sequence', C.c_uint)]

class Version(C.Structure):
    _fields_ = [('response_type', C.c_uint8), ('pad', C.c_uint8), ('sequence', C.c_uint16), ('length', C.c_uint32), ('major', C.c_uint16), ('minor', C.c_uint16)]

class InputShape:
    def __init__(self):
        self.display=None
        x=C.CDLL(ctypes.util.find_library('xcb') or 'libxcb.so.1')
        s=C.CDLL(ctypes.util.find_library('xcb-shape') or 'libxcb-shape.so.0')
        libc=C.CDLL(None)
        def bind(lib, name, args, result):
            f=getattr(lib,name); f.argtypes=args; f.restype=result; return f
        P=C.c_void_p; I=C.c_int; W=C.c_uint32; B=C.c_uint8; S=C.c_int16
        connect=bind(x,'xcb_connect',[C.c_char_p,C.POINTER(I)],P)
        error=bind(x,'xcb_connection_has_error',[P],I)
        self.disconnect=bind(x,'xcb_disconnect',[P],None)
        self.check=bind(x,'xcb_request_check',[P,Cookie],P)
        self.free=bind(libc,'free',[P],None)
        query=bind(s,'xcb_shape_query_version',[P],Cookie)
        reply=bind(s,'xcb_shape_query_version_reply',[P,Cookie,C.POINTER(P)],C.POINTER(Version))
        self.combine=bind(s,'xcb_shape_rectangles_checked',[P,B,B,B,W,S,S,W,C.POINTER(Rect)],Cookie)
        self.reset_shape=bind(s,'xcb_shape_mask_checked',[P,B,B,W,S,S,W],Cookie)
        self.display=connect(None,None)
        if not self.display or error(self.display):
            self.close();raise RuntimeError('XCB connection failed')
        err=P();v=reply(self.display,query(self.display),C.byref(err))
        ok=bool(v) and (v.contents.major,v.contents.minor)>=(1,1)
        if v:self.free(C.cast(v,P))
        if err:self.free(err)
        if not ok:self.close();raise RuntimeError('X Shape 1.1 required')
    def _check(self,cookie):
        err=self.check(self.display,cookie)
        if err:
            self.free(err)
            return False # e.g. native window replaced during a flag change; retry later
        return True
    def apply(self,window,rects):
        arr=(Rect*len(rects))(*(Rect(*r) for r in rects))
        return self._check(self.combine(self.display,0,2,0,window,0,0,len(arr),arr))
    def reset(self,window):
        return self._check(self.reset_shape(self.display,0,2,window,0,0,0))
    def close(self):
        if self.display:self.disconnect(self.display);self.display=None

def scaled_rects(rects, source_width, source_height, width, height):
    """Scale mask grid to native pixels, rounding outwards to avoid gaps."""
    import math
    if not (0<source_width<=256 and 0<source_height<=256 and 0<width<=32767 and 0<height<=32767):
        raise ValueError('invalid dimensions')
    if len(rects)>8192: raise ValueError('too many rectangles')
    out=[]
    for x,y,w,h in rects:
        if not all(isinstance(v,int) for v in (x,y,w,h)) or min(x,y)<0 or min(w,h)<=0 or x+w>source_width or y+h>source_height: raise ValueError('invalid rectangle')
        a=math.floor(x*width/source_width); b=math.floor(y*height/source_height)
        c=math.ceil((x+w)*width/source_width); d=math.ceil((y+h)*height/source_height)
        out.append((a,b,c-a,d-b))
    return out


def clip_rects(rects, bounds):
    """Intersect input rectangles with one physical-pixel monitor rectangle."""
    a, b, c, d = bounds
    clipped = []
    for x, y, w, h in rects:
        left, top = max(x, a), max(y, b)
        right, bottom = min(x+w, a+c), min(y+h, b+d)
        if right > left and bottom > top:
            clipped.append((left, top, right-left, bottom-top))
    return clipped
