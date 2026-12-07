"""Validate plain-text overhead messages at the tool boundary."""
import math


def validate_message(text, duration=5.0, style='normal'):
    if not isinstance(text,str):
        raise ValueError('text must be a string')
    text=' '.join(text.split())
    if not 1<=len(text)<=40:
        raise ValueError('message must contain 1–40 characters')
    if isinstance(duration,bool) or not isinstance(duration,(int,float)) or not math.isfinite(duration) or not 1<=duration<=15:
        raise ValueError('duration must be 1–15 seconds')
    if style not in ('normal','summary','comic'):
        raise ValueError('unknown message style')
    return dict(text=text,duration=float(duration),style=style)
