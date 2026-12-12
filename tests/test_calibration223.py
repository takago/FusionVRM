import ast
import json
import math
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from fusionvrm.audio.calibration import api_settings, generate_phrases, validate_api
from fusionvrm.audio.realtime_audio import RATE


class Calibration223Tests(unittest.TestCase):
    def test_default_and_persisted_effort(self):
        self.assertEqual(api_settings({}, {'reasoning_effort':'high'}, {})['llm']['reasoning_effort'], 'none')
        for effort in ('auto', 'none', 'low', 'medium', 'high'):
            config = api_settings({'llm':{'reasoning_effort':effort}}, {}, {})
            self.assertEqual(api_settings(config, {}, {})['llm']['reasoning_effort'], effort)
            self.assertNotIn('reasoning_effort', config['tts'])

    def test_llm_payload(self):
        cfg = dict(base_url='http://llm/v1', api_key='key', model='m', timeout=30)
        response = {'choices':[{'message':{'content':'["こんにちは", "そうですね", "今日は何曜日ですか"]'}}]}
        for effort in (None, 'none', 'low', 'medium', 'high', 'auto'):
            with self.subTest(effort=effort), patch('fusionvrm.motion.autonomous.request_json', return_value=response) as request:
                generate_phrases({**cfg, **({'reasoning_effort':effort} if effort is not None else {})})
                payload = json.loads(request.call_args.args[1])
                if effort == 'auto': self.assertNotIn('reasoning_effort', payload)
                else: self.assertEqual(payload['reasoning_effort'], effort or 'none')

    def test_invalid_effort_rejected(self):
        cfg = dict(base_url='http://llm/v1', api_key='', model='m', timeout=30, reasoning_effort='hugh')
        with self.assertRaises(ValueError): validate_api(cfg, 'llm')
        with patch('fusionvrm.motion.autonomous.request_json') as request:
            with self.assertRaises(ValueError): generate_phrases(cfg)
            request.assert_not_called()

    @staticmethod
    def method(name):
        # Exercise the actual UI handler without requiring Qt in headless tests.
        source = Path(__file__).resolve().parents[1]/'src/fusionvrm/ui/calibration.py'
        tree = ast.parse(source.read_text())
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name=='Calibration')
        fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name==name)
        ns = dict(time=time, math=math, RATE=RATE)
        exec(compile(ast.Module(body=[fn], type_ignores=[]), str(source), 'exec'), ns)
        return ns[name]

    def countdown(self):
        return SimpleNamespace(wizard_active=True, countdown=10., count_timer=Mock(), countdown_box=Mock(), countdown_number=Mock(), wizard_phase=Mock(), status=Mock(), steps=[('positive',7,'read',0)], step_index=0, phrases=['こんにちは'], reference=None, record=Mock())

    def test_countdown_numbers_and_record_once(self):
        ui=self.countdown(); tick=self.method('count_tick')
        for now, number in [(6.5,'…'),(7.,'3'),(8.1,'2'),(9.1,'1')]:
            with patch('time.monotonic',return_value=now): tick(ui)
            ui.countdown_number.setText.assert_called_with(number)
            ui.record.assert_not_called()
        with patch('time.monotonic',return_value=10.): tick(ui);tick(ui)
        ui.record.assert_called_once_with('positive',7,automatic=True,text='こんにちは',ref=None)
        ui.countdown_box.hide.assert_called();self.assertIsNone(ui.countdown)

    def test_cancel_hides_countdown_and_no_record(self):
        ui=self.countdown(); ui.wizard_active=False
        self.method('count_tick')(ui)
        ui.count_timer.stop.assert_called_once();ui.countdown_box.hide.assert_called_once();ui.record.assert_not_called()
