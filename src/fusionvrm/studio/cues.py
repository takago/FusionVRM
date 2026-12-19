"""One-shot acting cues, separate from interpolated scene state."""
import math
from fusionvrm.core.head_message import validate_message


def validate_cues(raw, duration):
    if not isinstance(raw,list) or len(raw)>48:raise ValueError('Invalid acting cues (maximum 48)')
    out=[]; speeches=set()
    for i,cue in enumerate(raw):
        try:
            if not isinstance(cue,dict) or set(cue)-{'at','message','speech','expression'} or 'at' not in cue or len(cue)<2:raise ValueError('Invalid cue fields')
            at=cue['at']
            if type(at) not in (int,float) or not math.isfinite(at) or not 0<=at<=duration:raise ValueError('Invalid cue time')
            if out and at<=out[-1]['at']:raise ValueError('Cue times must strictly increase')
            c={'at':float(at)}
            if 'message' in cue:
                m=cue['message']
                if not isinstance(m,dict) or set(m)-{'text','duration','style'} or 'text' not in m:raise ValueError('Invalid message fields')
                c['message']=validate_message(m['text'],m.get('duration',3),m.get('style','comic'))
            if 'speech' in cue:
                s=cue['speech']
                if not isinstance(s,str) or not 1<=len(s.strip())<=120 or '\x00' in s:raise ValueError('Invalid speech text (1–120 characters)')
                c['speech']=s.strip();speeches.add(c['speech'])
                if len(speeches)>12:raise ValueError('Speech limit (12 distinct phrases)')
            if 'expression' in cue:
                e=cue['expression']
                if not isinstance(e,dict) or set(e)-{'name','intensity','duration'} or e.get('name') not in ('happy','angry','sad','relaxed','surprised','neutral'):raise ValueError('Invalid expression')
                v=e.get('intensity',.7);d=e.get('duration',2.)
                if type(v) not in (float,int) or not math.isfinite(v) or not 0<=v<=1 or type(d) not in (float,int) or not math.isfinite(d) or not .1<=d<=15:raise ValueError('Invalid expression range')
                c['expression']={'name':e['name'],'intensity':float(v),'duration':float(d)}
            out.append(c)
        except ValueError as e:raise ValueError(f'Invalid cue index {i}: {e}') from None
    return out


class CueCursor:
    """Emit crossed cues once; do not replay a backlog after a seek or stall."""
    def __init__(self):self.previous=None
    def advance(self,scene,seconds,*,discontinuity=False):
        previous=self.previous;self.previous=seconds
        if discontinuity:return []
        if previous is not None and (seconds<previous or seconds-previous>1.5):return []
        duration=scene['duration'];loop=scene['loop'];cycle=int(seconds//duration) if loop else 0
        due=[]
        for n in range(max(0,cycle-1),cycle+1):
            for cue in scene.get('cues',[]):
                # A cue at the exact end is permitted; zero and end may coincide in loops.
                at=n*duration+cue['at']
                if (previous is None and 0<=at<=seconds and seconds-at<=1.5) or (previous is not None and previous<at<=seconds):due.append((at,cue))
        return [c for _,c in sorted(due,key=lambda x:x[0])]
