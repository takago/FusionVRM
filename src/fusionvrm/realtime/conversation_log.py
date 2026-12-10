"""Bounded conversation transcript, independent of diagnostic messages and Qt."""
from collections import deque

class ConversationLog:
    def __init__(self, limit=300):
        self.entries=deque(maxlen=limit)
        self.revision=0

    def clear(self):
        self.entries.clear();self.revision+=1

    def append_user(self,text):
        if text.strip():
            self.entries.append([None,'User',text.strip()]);self.revision+=1

    def delta(self,response_id,text):
        if not response_id or not text:return
        for entry in reversed(self.entries):
            if entry[0]==response_id and entry[1]=='AI':
                entry[2]+=text;self.revision+=1;return
        if text.strip():
            self.entries.append([response_id,'AI',text]);self.revision+=1

    def toPlainText(self):
        return '\n\n'.join(f'{role}：{text.strip()}' for _,role,text in self.entries if text.strip())
