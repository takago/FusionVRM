"""Scene-local on-demand TTS using existing OpenAI WAV and audio helpers."""
import threading
from collections import OrderedDict


_PLAY_LOCK = threading.Lock()
_CACHE_LIMIT = 12


class CueAudio:
    def __init__(self, config, phrases, speaker=None, gain=1., synth=None, play=None):
        self.stop_event = threading.Event()
        self.play_stop = threading.Event()
        self.cache = OrderedDict()
        self.errors = set()
        self.playing = False
        self.generating = False
        self.lock = threading.Lock()
        self.play_error = False
        self.config = dict(config)
        self.speaker, self.gain = speaker, gain
        self.synth, self.play = synth, play
        self.phrases = list(dict.fromkeys(phrases))

    def trigger(self, phrase):
        with self.lock:
            if self.stop_event.is_set() or self.playing or phrase not in self.phrases:
                return False
            self.playing = True
            self.play_error = False
            self.errors.discard(phrase)
            self.generating = phrase not in self.cache
            self.play_stop = threading.Event()
            stop = self.play_stop
        threading.Thread(target=self._run, args=(phrase, stop), daemon=True).start()
        return True

    def _run(self, phrase, stop):
        try:
            with self.lock:
                raw = self.cache.get(phrase)
                if raw is not None:
                    self.cache.move_to_end(phrase)
            if not raw:
                try:
                    if self.synth is None:
                        from fusionvrm.audio.speech import synthesize
                        from fusionvrm.network.openai_settings import validate_api
                        validate_api(self.config, 'tts')
                        self.synth = synthesize
                    if self.stop_event.is_set() or stop.is_set():
                        return
                    raw = self.synth(self.config['base_url'], self.config['api_key'], self.config['model'], self.config['voice'], phrase)
                    if not raw:
                        raise ValueError('Empty TTS response')
                    with self.lock:
                        if not self.stop_event.is_set() and not stop.is_set():
                            self.cache[phrase] = raw
                            if len(self.cache) > _CACHE_LIMIT:
                                self.cache.popitem(last=False)
                except Exception:
                    with self.lock:
                        if not self.stop_event.is_set() and not stop.is_set():
                            self.errors.add(phrase)
                    return
            with self.lock:
                self.generating = False
            if self.stop_event.is_set() or stop.is_set():
                return
            if self.play is None:
                from fusionvrm.audio.speech import play_pcm
                self.play = play_pcm
            with _PLAY_LOCK:
                if not self.stop_event.is_set() and not stop.is_set():
                    self.play(raw, self.speaker, self.gain, stop)
        except Exception:
            if not stop.is_set() and not self.stop_event.is_set():
                self.play_error = True
        finally:
            with self.lock:
                self.generating = False
                self.playing = False

    def interrupt(self):
        self.play_stop.set()

    def close(self):
        self.stop_event.set()
        self.interrupt()
