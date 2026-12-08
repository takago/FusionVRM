import unittest
from fusionvrm.realtime.realtime_status import RealtimeStatus

class StatusTests(unittest.TestCase):
    def setUp(self):
        self.now=10
        self.out=[]
        self.s=RealtimeStatus(lambda p,t:self.out.append((p,t)),lambda:self.now)
    def event(self,kind,**kwargs):
        self.s.event(dict(type=kind,**kwargs))
    def test_tool_roundtrip_and_elapsed(self):
        self.s.begin(False)
        self.now=12
        self.event('response.created',response={'id':'r1'})
        self.event('response.output_item.added',response_id='r1',item={'type':'function_call','name':'board_show_html'})
        self.assertEqual(self.out[-1],('board',2))
        self.now=15
        self.event('response.done',response={'id':'r1','output':[{'type':'function_call','name':'board_show_html'}]},local_tools_pending=True)
        self.assertEqual(self.s.phase,'board')
        self.event('response.created',response={'id':'r2'})
        self.assertEqual(self.out[-1],('answer',5))
        self.event('response.done',response={'id':'r1'})
        self.assertEqual(self.s.phase,'answer')
        self.event('response.output_text.delta',response_id='r2',delta='完了')
        self.assertEqual(self.s.phase,'answer')
        self.event('response.done',response={'id':'r2','status':'completed'})
        self.assertIsNone(self.s.started)
    def test_voice_recognition_playback_and_clear(self):
        self.event('input_audio_buffer.speech_started')
        self.assertEqual(self.out[-1],('listen',0))
        self.event('input_audio_buffer.speech_stopped')
        self.assertEqual(self.s.phase,'recognize')
        self.event('conversation.item.input_audio_transcription.completed',transcript='こんにちは')
        self.assertEqual(self.s.phase,'think')
        self.event('response.created',response={'id':'r'})
        self.event('response.output_audio_transcript.delta',response_id='r',delta='こんにちは')
        self.assertEqual(self.s.phase,'think')
        self.s.playing();self.assertEqual(self.s.phase,'think')
        self.event('response.done',response={'id':'r'})
        self.assertIsNone(self.s.started)
    def test_tool_does_not_hide_on_playback(self):
        self.s.begin()
        self.event('response.created',response={'id':'r'})
        self.event('response.function_call_arguments.done',response_id='r',name='generate_motion')
        self.s.playing();self.assertEqual(self.s.phase,'motion')
        self.event('response.done',response={'id':'r','status':'cancelled'})
        self.assertEqual(self.s.phase,'')
    def test_preliminary_text_then_tool(self):
        self.s.begin(False)
        self.event('response.created',response={'id':'r'})
        self.event('response.output_text.delta',response_id='r',delta='作成します')
        self.assertEqual(self.s.phase,'think')
        self.s.playing();self.assertEqual(self.s.phase,'think')
        self.event('response.function_call_arguments.delta',response_id='old',name='generate_motion')
        self.assertEqual(self.s.phase,'think')
        self.event('response.function_call_arguments.delta',name='board_show_html')
        self.assertEqual(self.s.phase,'board')
        self.event('response.done',response={'id':'r','output':[{'type':'function_call','name':'board_show_html'}]},local_tools_pending=True)
        self.assertEqual(self.s.phase,'board')
        self.event('response.created',response={'id':'r2'})
        self.assertEqual(self.s.phase,'answer')
        self.event('response.done',response={'id':'r2'})
        self.assertEqual(self.s.phase,'')
    def test_errors_and_new_turn(self):
        self.s.begin()
        self.event('error')
        self.assertEqual(self.s.phase,'error')
        self.now=20;self.s.begin(False)
        self.assertEqual(self.out[-1],('think',0))
        self.s.clear();self.assertEqual(self.s.phase,'')
    def test_ime_default_buttons_disabled(self):
        from pathlib import Path
        src=(Path(__file__).resolve().parents[1]/'src/fusionvrm/ui/realtime_chat_test.py').read_text()
        self.assertIn('button.setAutoDefault(False);button.setDefault(False)',src)
        self.assertIn('self.input.returnPressed.connect(self.send)',src)
        self.assertIn('Qt.Key.Key_Return, Qt.Key.Key_Enter',src)

    def test_empty_or_discarded_audio(self):
        for event in ('conversation.item.input_audio_transcription.completed','conversation.item.deleted'):
            self.event('input_audio_buffer.speech_started')
            self.event('input_audio_buffer.speech_stopped')
            self.event(event,transcript='  ')
            self.assertEqual(self.s.phase,'')
        self.event('input_audio_buffer.speech_stopped')
        self.now+=29
        self.assertFalse(self.s.expire_recognition())
        self.now+=1
        self.assertTrue(self.s.expire_recognition())
        self.assertEqual(self.s.phase,'')
