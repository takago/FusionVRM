import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import numpy as np
from fusionvrm.audio.realtime_audio import RATE, Resampler
from fusionvrm.audio.voice_isolation import save_sample
from fusionvrm.audio.calibration import wizard_steps
import tempfile

SOURCE=Path(__file__).resolve().parents[1]/'src/fusionvrm/ui/calibration.py'
CLASS=next(x for x in ast.parse(SOURCE.read_text()).body if isinstance(x,ast.ClassDef) and x.name=='Calibration')
def method(name,**ns):
    fn=next(x for x in CLASS.body if isinstance(x,ast.FunctionDef) and x.name==name)
    exec(compile(ast.Module(body=[fn],type_ignores=[]),str(SOURCE),'exec'),ns)
    return ns[name]

def test_wizard_does_not_register():
    assert not any(x[0]=='enroll' for x in wizard_steps(False,True,True))
    source=ast.unparse(next(x for x in CLASS.body if isinstance(x,ast.FunctionDef) and x.name=='start_wizard'))
    assert 'wizard_steps(False,' in source
    assert 'reenroll' not in SOURCE.read_text()
    assert 'pending_enroll' not in SOURCE.read_text()

def test_missing_registration_redirects_without_evaluation():
    with tempfile.TemporaryDirectory() as tmp:
        sample=Path(tmp)/'missing.wav'
        ui=SimpleNamespace(worker=None,wizard_active=False,volume=Mock(),cfg={'voxlock':True},tabs=Mock(),enrollment_tab=object(),warn=Mock())
        ui.volume.value.return_value=50
        method('start_wizard',SAMPLE=sample)(ui)
        ui.tabs.setCurrentWidget.assert_called_once_with(ui.enrollment_tab)
        ui.warn.assert_called_once()

def test_save_only_updates_sample_after_confirmation():
    with tempfile.TemporaryDirectory() as tmp:
        sample=Path(tmp)/'enrollment.wav';sample.write_bytes(b'old')
        yes=object();box=SimpleNamespace(question=Mock(return_value=None),StandardButton=SimpleNamespace(Yes=yes))
        raw=np.full(RATE*5,1000,dtype='<i2').tobytes()
        ui=SimpleNamespace(enrollment=raw,warn=Mock(),enroll_draft=Mock(),invalidate=Mock(),retry_step=1,refresh_enrollment=Mock(),rt=Mock(),refresh=Mock(),status=Mock(),apply_settings=Mock(),run_evaluation=Mock())
        save=method('save_enrollment',QMessageBox=box,np=np,RATE=RATE,Resampler=Resampler,save_sample=lambda x:save_sample(x,sample))
        save(ui);assert sample.read_bytes()==b'old';assert ui.enrollment==raw
        box.question.return_value=yes;save(ui)
        assert sample.read_bytes().startswith(b'RIFF');assert ui.enrollment is None
        ui.warn.assert_not_called();ui.apply_settings.assert_not_called();ui.run_evaluation.assert_not_called();ui.invalidate.assert_called_once()
