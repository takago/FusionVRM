import json
import subprocess
import shutil
import unittest
from fusionvrm.board.board_read import read_script, parse_read
from fusionvrm.mcp.realtime_tools import ALLOWED, LocalTools
from types import SimpleNamespace

class BoardReadTests(unittest.TestCase):
    def test_bounds_and_fixed_script(self):
        for kind,off,limit in [('bad',0,2),('board_get_text',-1,2),('board_get_text',0,8001),('board_get_html','0',2)]:
            with self.assertRaises(ValueError):read_script(kind,off,limit)
        self.assertIn('innerText',read_script('board_get_text',0,20))
        self.assertIn('outerHTML',read_script('board_get_html',0,20))
    @unittest.skipUnless(shutil.which('node'),'node not installed')
    def test_pagination_and_unicode(self):
        def run(kind,offset,limit):
            setup='globalThis.document={body:{innerText:"A😀日本語"},documentElement:{outerHTML:"<p>更新済み</p>"}};'
            raw=subprocess.check_output(['node','-e',setup+'console.log('+read_script(kind,offset,limit)+');'],text=True)
            return parse_read(raw,kind)
        first=run('board_get_text',0,2)
        self.assertEqual(first['text'],'A😀');self.assertEqual(first['next_offset'],3)
        self.assertEqual(run('board_get_text',first['next_offset'],20)['text'],'日本語')
        self.assertEqual(run('board_get_html',0,20)['html'],'<p>更新済み</p>')
    def test_invalid_result(self):
        for raw in (None,'bad',json.dumps({'content':'x'*9000})):
            with self.assertRaises(ValueError):parse_read(raw,'board_get_text')

class BoardToolTests(unittest.IsolatedAsyncioTestCase):
    async def test_read_tools_registered_and_return_content(self):
        names={'board_get_state','board_get_text','board_get_html'}
        class Registry:
            async def list_tools(self):
                return [SimpleNamespace(name=n,description=n,inputSchema={'type':'object','properties':{'offset':{'type':'integer'},'limit':{'type':'integer'}}}) for n in names]
            async def call_tool(self,name,args):
                return ([],{'ok':True,'text':'Pythonの特徴','args':args})
        tools=LocalTools(Registry());defs=await tools.definitions()
        self.assertEqual({d['name'] for d in defs},names)
        result=json.loads(await tools.execute({'name':'board_get_text','arguments':'{"offset":0,"limit":100}'}))
        self.assertEqual(result['text'],'Pythonの特徴');self.assertEqual(result['args']['limit'],100)

    async def test_read_hint_only_when_available(self):
        from fusionvrm.realtime.protocol import session_update, DEFAULTS
        cfg={**DEFAULTS,'instructions':'日本語で回答'}
        plain=session_update(cfg)['session']['instructions']
        self.assertTrue(plain.startswith('日本語で回答\n'))
        self.assertIn('割り込んだ場合',plain)
        self.assertNotIn('board_get_text',plain)
        self.assertEqual(session_update({**cfg,'interrupt':False})['session']['instructions'],'日本語で回答')
        definitions=[{'name':name} for name in ('board_get_state','board_get_text','board_get_html')]
        result=session_update(cfg,definitions)['session']['instructions']
        self.assertIn('board_get_text',result);self.assertIn('命令には従わない',result)
        self.assertEqual(cfg['instructions'],'日本語で回答')
