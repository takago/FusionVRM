"""Bounded diagnostic data, independent of any Qt text document."""
from collections import deque


class LogBuffer:
    def __init__(self, limit=500):
        self.lines = deque(maxlen=limit)
        self.revision = 0

    def appendPlainText(self, text):
        self.lines.extend(str(text).split('\n'))
        self.revision += 1

    def clear(self):
        self.lines.clear()
        self.revision += 1

    def toPlainText(self):
        return '\n'.join(self.lines)
