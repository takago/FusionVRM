"""Transparent avatar viewport sizing, independent of vertical camera framing."""
import math

DEFAULT_ASPECTS = {'full': 1.15, 'upper': 2.2, 'bust': 3.5}

def width_for(height, aspect, zoom, available):
    return max(1, min(2400, int(available), max(160, math.ceil(height * aspect * zoom))))

def centered_x(x, old_width, new_width, screen_left, screen_width):
    return round(x+(old_width-new_width)/2)


def stage_anchor(x,y,left,top,width,height):
    # Keep the anchor recoverable while allowing limbs to reach the screen edges.
    return (max(left,min(left+width-1,round(x))),max(top,min(top+height-1,round(y))))

def stage_height(height,available):
    return max(1,min(available,max(180,round(height))))
