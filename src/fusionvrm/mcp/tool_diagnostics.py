"""Bounded in-memory diagnostics shared by Realtime and local tool tests."""
import json
import re
import threading
import time
from collections import deque
from jsonschema import Draft202012Validator

EXAMPLES = {
    'show_message': {'text':'ガーン！','duration':5.0,'style':'comic'},
    'board_show_html': {'html':'<body style="background:transparent;color:white"><h1>FusionVRM</h1><p>Tool test</p></body>'},
    'board_set_opacity': {'board_id':1,'opacity':75},
    'board_show_url': {'url':'https://example.org'},
    'generate_motion': {'prompt':'右手を振る', 'duration':3.0},
    'set_expression': {'name':'happy','value':1.0},
    'look_at': {'yaw':15,'pitch':0},
}

class ToolLog:
    def __init__(self, limit=200):
        self.lock=threading.Lock(); self.rows=deque(maxlen=limit); self.seq=0
    def add(self, source, stage, **fields):
        # No HTTP headers, tokens, raw transport errors or full session objects.
        def short(v):
            if not isinstance(v,str): v=json.dumps(v,ensure_ascii=False,default=str)
            # Never retain URL query credentials in the diagnostic monitor.
            v=re.sub(r'(https?://[^\s\"<>?]+)\?[^\s\"<>]*',r'\1?[redacted]',v)
            return v[:4096]+(' … [省略]' if len(v)>4096 else '')
        with self.lock:
            self.seq+=1
            self.rows.append((self.seq,time.strftime('%H:%M:%S'),source,stage,{k:short(v) for k,v in fields.items()}))
    def snapshot(self):
        with self.lock:return self.seq,list(self.rows)
    def clear(self):
        with self.lock:self.rows.clear();self.seq+=1

LOG=ToolLog()

def example(definition):
    schema=definition['parameters']; props=schema.get('properties',{})
    result={k:v for k,v in EXAMPLES.get(definition['name'],{}).items() if k in props}
    for k in schema.get('required',[]):
        if k not in result:
            p=props.get(k,{})
            result[k]=p.get('default',next(iter(p.get('enum',[])),{'string':'','integer':0,'number':0,'boolean':False,'array':[],'object':{}}.get(p.get('type'))))
    return json.dumps(result,ensure_ascii=False,indent=2)

def validate(definition, raw):
    if len(raw.encode('utf-8'))>2*1024*1024:raise ValueError('引数が大きすぎます')
    args=json.loads(raw,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('非有限数は使用できません')))
    if not isinstance(args,dict):raise ValueError('引数はJSONオブジェクトにしてください')
    schema=definition['parameters']; Draft202012Validator.check_schema(schema)
    unknown=set(args)-set(schema.get('properties',{}))
    if unknown:raise ValueError('未定義の引数: '+', '.join(sorted(unknown)))
    Draft202012Validator(schema).validate(args)
    return args
