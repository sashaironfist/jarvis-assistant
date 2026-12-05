"""The speaking part: text-to-speech with Piper (natural, offline) or a built-in Windows voice.

All speech happens on one background thread, so a timer going off never talks over
a reply, and `speaking` tells the microphone code when to ignore what it hears.
"""

import queue
import re
import threading
import time

from .config import MODELS_DIR

_CHIME = object()


def clean_for_speech(text):
    text = re.sub(r"https?://\S+", "a link", text)
    text = re.sub(r"[*_#`>|~]", "", text)                       # markdown symbols
    text = re.sub(r"^\s*[-•]\s+", "", text, flags=re.M)          # bullet points
    text = re.sub(r"[\U0001F000-\U0001FFFF☀-➿]", "", text)  # emojis
    return re.sub(r"\s+", " ", text).strip()


class PiperVoice:
    def __init__(self, cfg):
        import numpy as np
        import sounddevice as sd
        try:
            from piper_tts import PiperVoice as _Piper, SynthesisConfig
        except ImportError:  # piper-tts older than 1.9
            from piper import PiperVoice as _Piper, SynthesisConfig

        path = MODELS_DIR / "piper" / f"{cfg['piper_voice']}.onnx"
        if not path.exists():
            raise FileNotFoundError(f"Piper voice not found at {path}. Run setup to download it.")
        self.np, self.sd = np, sd
        self.voice = _Piper.load(str(path))
        rate = max(-10, min(10, int(cfg["speech_rate"])))
        self.syn_config = SynthesisConfig(length_scale=1.0 - rate * 0.04)
        self.name = f"Piper ({cfg['piper_voice']})"

    def speak(self, text):
        # Piper hands back one sentence at a time: play each as soon as it's ready.
        for chunk in self.voice.synthesize(text, syn_config=self.syn_config):
            self.sd.play(chunk.audio_int16_array, chunk.sample_rate)
            self.sd.wait()


class WindowsVoice:
    def __init__(self, cfg):
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()  # this runs on the speech thread
        self.voice = win32com.client.Dispatch("SAPI.SpVoice")
        wanted = cfg["windows_voice"].lower()
        for token in self.voice.GetVoices():
            if wanted and wanted in token.GetDescription().lower():
                self.voice.Voice = token
                break
        self.voice.Rate = max(-10, min(10, int(cfg["speech_rate"])))
        self.name = f"Windows ({self.voice.Voice.GetDescription()})"

    def speak(self, text):
        self.voice.Speak(text)


class Mouth:
    def __init__(self, cfg, log=print):
        self.cfg = cfg
        self.log = log
        self.speaking = threading.Event()
        self._queue = queue.Queue()
        self._ready = threading.Event()
        self._error = None
        self.voice = None
        threading.Thread(target=self._worker, daemon=True, name="speech").start()
        self._ready.wait()
        if self._error:
            raise self._error

    def _make_voice(self):
        engine = self.cfg["tts_engine"]
        if engine in ("auto", "piper"):
            try:
                return PiperVoice(self.cfg)
            except Exception as e:
                if engine == "piper":
                    raise
                self.log(f"[voice] Piper not available ({e}); using a Windows voice.")
        return WindowsVoice(self.cfg)

    def _worker(self):
        try:
            self.voice = self._make_voice()
        except Exception as e:
            self._error = e
            self._ready.set()
            return
        self._ready.set()
        while True:
            text, done = self._queue.get()
            self.speaking.set()
            try:
                if text is _CHIME:
                    import winsound
                    winsound.Beep(880, 80)
                    winsound.Beep(1320, 100)
                    time.sleep(0.05)
                else:
                    self.voice.speak(text)
                    time.sleep(0.3)  # let the echo die down before the mic listens again
            except Exception as e:
                self.log(f"[voice error] {e}")
            finally:
                self.speaking.clear()
                if done:
                    done.set()

    def _enqueue(self, item, wait):
        done = threading.Event() if wait else None
        self._queue.put((item, done))
        if done:
            while not done.wait(0.1):  # short waits keep Ctrl+C working
                pass

    def say(self, text, wait=True):
        text = clean_for_speech(text)
        if text:
            self._enqueue(text, wait)

    def announce(self, text):
        """Speak without waiting (for timers and other surprises)."""
        print(f"\n{self.cfg['name']}: {text}")
        self.say(text, wait=False)

    def chime(self):
        self._enqueue(_CHIME, wait=True)
