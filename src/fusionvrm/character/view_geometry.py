"""Transparent avatar viewport sizing, independent of vertical camera framing."""
import math

DEFAULT_ASPECTS = {'full': 1.15, 'upper': 2.2, 'bust': 3.5, 'face': 4.5}

def width_for(height, aspect, zoom, available):
    return max(1, min(2400, int(available), max(160, math.ceil(height * aspect * zoom))))

def centered_x(x, old_width, new_width, screen_left, screen_width):
    return round(x+(old_width-new_width)/2)


def stage_anchor(x,y,left,top,width,height):
    # Keep the anchor recoverable while allowing limbs to reach the screen edges.
    return (max(left,min(left+width-1,round(x))),max(top,min(top+height-1,round(y))))

def stage_height(height,available):
    return max(1,min(available,max(180,round(height))))


def desktop_bounds(rects):
    """Bounding rectangle of all screens in global logical coordinates."""
    rects = list(rects)
    left=min(x for x,y,w,h in rects); top=min(y for x,y,w,h in rects)
    return left,top,max(x+w for x,y,w,h in rects)-left,max(y+h for x,y,w,h in rects)-top


def visible_anchor(x,y,rects):
    """Keep the avatar recoverable even in gaps between displays."""
    candidates=[stage_anchor(x,y,*r) for r in rects]
    return min(candidates,key=lambda p:(p[0]-x)**2+(p[1]-y)**2)
