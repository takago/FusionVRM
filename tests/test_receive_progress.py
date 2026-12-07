import unittest
from fusionvrm.realtime.receive_progress import ReceiveProgress, tray_state
from fusionvrm.realtime.realtime_status import RealtimeStatus

class ReceiveTests(unittest.TestCase):
    def test_stream_counts_and_stall(self):
        now=[0];s=RealtimeStatus(lambda *a:None,lambda:now[0]);s.begin();s.event({'type':'response.created','response':{'id':'r'}})
        now[0]=2;s.event({'type':'response.function_call_arguments.delta','response_id':'r','delta':'日本語🙂','name':'board_show_html'})
        self.assertEqual(s.receive_label(),'')
        now[0]=3;s.event({'type':'response.output_text.delta','response_id':'old','delta':'古い'})
        s.event({'type':'response.output_audio.delta','response_id':'r','delta':'BASE64'})
        self.assertEqual(s.receive_label(),'受信中：4 文字')
        now[0]=8;self.assertEqual(s.receive_label(),'サーバ応答待ち：4 文字受信')
        s.event({'type':'response.done','response':{'id':'r','output':[{'type':'function_call','name':'board_show_html'}]},'local_tools_pending':True})
        self.assertEqual(s.receive_label(),'ツール実行待ち：4 文字受信')
        s.event({'type':'response.created','response':{'id':'r2'}})
        s.event({'type':'response.output_audio_transcript.delta','response_id':'r2','delta':'完了'})
        self.assertEqual(s.receive_label(),'受信中：6 文字')
        s.event({'type':'response.done','response':{'id':'r2'}});self.assertEqual(s.receive_label(),'');self.assertEqual(s.received.count,0)
    def test_waiting_without_deltas(self):
        now=[0];p=ReceiveProgress(lambda:now[0]);self.assertEqual(p.label('think',3),'サーバ応答待ち：0 文字受信');self.assertEqual(p.label('recognize',20),'')
    def test_tray_priority(self):
        self.assertEqual(tray_state('board',True,True,True),'busy')
        self.assertEqual(tray_state('',True,True,True),'speaking')
        self.assertEqual(tray_state('',True,False,True),'hidden')
        self.assertEqual(tray_state('error',False),'error')
        self.assertEqual(tray_state('',False,False,True),'connected')
        self.assertEqual(tray_state('',False,False,True,True),'listening')
