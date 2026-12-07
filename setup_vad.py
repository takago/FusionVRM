from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from fusionvrm.audio.audio_monitor import download_model, MODEL
if __name__=='__main__': print(MODEL if MODEL.is_file() else download_model())
