"""Common Realtime/Studio microphone setup and exclusive lifetime ownership."""
import threading
from fusionvrm.audio.realtime_audio import AudioIO
from fusionvrm.audio.voice_isolation import VoiceIsolation, SAMPLE

_CAPTURE_LEASE = threading.Lock()


class CaptureSession:
    """One native input session; release only after the capture pump has exited."""
    def __init__(self, mic, speaker, cfg, *, playback=True):
        self.audio = self.isolation = None
        self.closed = False
        if not _CAPTURE_LEASE.acquire(blocking=False):
            raise RuntimeError('前の音声入力が終了処理中です．完了後に再試行してください．')
        try:
            if cfg['voxlock']:
                if not SAMPLE.is_file():
                    raise RuntimeError('VoxLockの登録音声がありません．先に録音してください．')
                self.isolation = VoiceIsolation(device=cfg.get('voxlock_device', 'auto'),
                                                gpu_index=cfg.get('voxlock_gpu_index', 0))
            self.audio = AudioIO(mic, speaker, playback=playback or cfg['aec'],
                                 aec=cfg['aec'], aec_delay=cfg['aec_delay'],
                                 aec_monitor=cfg['aec_monitor'],
                                 aec_monitor_source=cfg['aec_monitor_source'].strip() or 'default',
                                 mic_gain=cfg['mic_gain'], speaker_gain=cfg['speaker_gain'])
            self.audio.start()
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            try:
                if self.isolation is not None:
                    self.isolation.close()
            finally:
                if self.audio is not None:
                    self.audio.close()
        finally:
            _CAPTURE_LEASE.release()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
