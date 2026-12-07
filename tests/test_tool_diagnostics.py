import unittest
import json
from concurrent.futures import ThreadPoolExecutor
from fusionvrm.mcp.tool_diagnostics import ToolLog, example, validate, LOG
from fusionvrm.mcp.realtime_tools import LocalTools
from test_realtime_tools import Registry, call

class DiagnosticsTests(unittest.IsolatedAsyncioTestCase):
    def test_log_bound_and_clear(self):
        log=ToolLog(3)
        with ThreadPoolExecutor(4) as pool:list(pool.map(lambda i:log.add('test','event',value='x'*5000),range(20)))
        seq,rows=log.snapshot();self.assertEqual(seq,20);self.assertEqual(len(rows),3)
        self.assertIn('省略',rows[-1][-1]['value']);log.clear();self.assertEqual(log.snapshot(),(21,[]))
    def test_schema_validation(self):
        d={'name':'set_expression','parameters':{'type':'object','properties':{'name':{'type':'string'},'value':{'type':'number'}},'required':['name','value']}}
        self.assertEqual(validate(d,example(d)),{'name':'happy','value':1.0})
        for raw in ('[]','{}','{"name":"happy","value":"1"}','{"name":"happy","value":NaN}','{"name":"happy","value":1,"extra":1}'):
            with self.assertRaises(Exception):validate(d,raw)
    async def test_same_dispatcher(self):
        registry=Registry();tools=LocalTools(registry);defs=await tools.definitions()
        d=next(x for x in defs if x['name']=='board_show_html');raw=example(d);validate(d,raw)
        result=await tools.execute({'name':d['name'],'arguments':raw});self.assertTrue(json.loads(result)['ok']);self.assertEqual(registry.calls[0],(d['name'],json.loads(raw)))
    async def test_realtime_monitor(self):
        from test_realtime_tools import ToolTests
        LOG.clear();await ToolTests('test_mock_realtime_both_modalities').test_mock_realtime_both_modalities()
        _,rows=LOG.snapshot();stages=[r[3] for r in rows]
        for stage in ('ツール定義送信','session.updated受信','実行要求','実行結果','結果送信','応答継続要求','response.done'):self.assertIn(stage,stages)
        self.assertEqual(stages.count('結果送信'),4)
