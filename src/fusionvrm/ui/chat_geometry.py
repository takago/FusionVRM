"""Content-sized chat bubbles, capped by the current viewport."""
import math

def bubble_width(available, content, header, role):
    available=max(1,int(available))
    limit=max(1,int(available*(.83 if role=='User' else .94)))
    desired=max(96,math.ceil(content)+34,math.ceil(header)+24)
    return min(limit,desired)
