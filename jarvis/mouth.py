"""The speaking part: text-to-speech with Piper (natural, offline) or a built-in Windows voice.

All speech happens on one background thread, so a timer going off never talks over
a reply, and `speaking` tells the microphone code when to ignore what it hears.
"""

import json
import queue
import re
import threading
import time

import numpy as np

from .config import MODELS_DIR

_CHIME, _RELOAD = object(), object()

# Friendly names for voices we know. Piper voice packs can hold several speakers.
VOICE_LABELS = {
    "en_GB-alan-medium": "Alan (British male)",
    "en_GB-northern_english_male-medium": "Northern English male",
}
SPEAKER_LABELS = {
    "en_GB-semaine-medium": {
        "obadiah": "Obadiah (British male, deep and measured)",
        "spike": "Spike (British male, brisk)",
        "prudence": "Prudence (British female, calm)",
        "poppy": "Poppy (British female, bright)",
    },
    # VCTK has 109 speakers; these are English men, pitch-checked (deep < 95 Hz < low < 110 < medium).
    "en_GB-vctk-medium": {
        "p226": "p226 (English male, Surrey, low)",
        "p232": "p232 (English male, Southern England, low)",
        "p254": "p254 (English male, Surrey, very deep)",
        "p258": "p258 (English male, Southern England, medium)",
        "p243": "p243 (English male, London, medium)",
        "p274": "p274 (English male, Essex, deep)",
        "p278": "p278 (English male, Cheshire, low)",
        "p270": "p270 (English male, Yorkshire, low)",
    },
}


def clean_for_speech(text):
    text = re.sub(r"https?://\S+", "a link", text)
    text = re.sub(r"[*_#`>|~]", "", text)                       # markdown symbols
    text = re.sub(r"^\s*[-•]\s+", "", text, flags=re.M)          # bullet points
    text = re.sub(r"[\U0001F000-\U0001FFFF☀-➿]", "", text)  # emojis
    return re.sub(r"\s+", " ", text).strip()


def ai_effect(audio, sample_rate):
    """A subtle 'synthetic assistant' sheen: a few very short echoes give a faint metallic
    shimmer, and a touch of extra crispness. Deliberately gentle."""
    out = audio.astype(np.float32).copy()
    for ms, gain in ((7, 0.25), (13, 0.18), (23, 0.10)):
        d = int(sample_rate * ms / 1000)
        out[d:] += gain * audio[:-d]
    out += 0.2 * np.diff(audio, prepend=audio[:1])
    peak = float(np.abs(out).max()) or 1.0
    return out * min(1.0, 0.98 / peak)


def piper_voices():
    """Installed Piper voices: [{id, label, voice, speaker}]."""
    found = []
    for model in sorted((MODELS_DIR / "piper").glob("*.onnx")):
        name = model.stem
        try:
            info = json.loads(model.with_suffix(".onnx.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        speakers = info.get("speaker_id_map") or {}
        if len(speakers) <= 1:
            found.append({"id": f"piper|{name}|", "label": VOICE_LABELS.get(name, name),
                          "voice": name, "speaker": ""})
            continue
        known = SPEAKER_LABELS.get(name)
        for speaker in (known or speakers):
            if speaker in speakers:
                label = known.get(speaker, speaker) if known else speaker
                found.append({"id": f"piper|{name}|{speaker}", "label": label, "voice": name, "speaker": speaker})
    return found


class PiperVoice:
    def __init__(self, cfg):
        import sounddevice as sd
        try:
            from piper_tts import PiperVoice as _Piper, SynthesisConfig
        except ImportError:  # piper-tts older than 1.9
            from piper import PiperVoice as _Piper, SynthesisConfig

        path = MODELS_DIR / "piper" / f"{cfg['piper_voice']}.onnx"
        if not path.exists():
            raise FileNotFoundError(f"Piper voice not found at {path}. Run setup to download it.")
        self.sd = sd
        self.voice = _Piper.load(str(path))
        speaker_map = self.voice.config.speaker_id_map or {}
        speaker = cfg.get("piper_speaker") or ""
        speaker_id = speaker_map.get(speaker) if speaker else (0 if speaker_map else None)
        rate = max(-10, min(10, int(cfg["speech_rate"])))
        self.syn_config = SynthesisConfig(speaker_id=speaker_id, length_scale=1.0 - rate * 0.04)
        self.effect = cfg.get("voice_effect") == "ai"
        label = SPEAKER_LABELS.get(cfg["piper_voice"], {}).get(speaker) if speaker else None
        label = label or VOICE_LABELS.get(cfg["piper_voice"], cfg["piper_voice"]) + (f", {speaker}" if speaker else "")
        self.name = f"Piper ({label})"
        self.stop_flag = threading.Event()

    def speak(self, text):
        # Piper hands back one sentence at a time: play each as soon as it's ready.
        self.stop_flag.clear()
        for chunk in self.voice.synthesize(text, syn_config=self.syn_config):
            if self.stop_flag.is_set():
                break
            audio = chunk.audio_float_array
            if self.effect:
                audio = ai_effect(audio, chunk.sample_rate)
            self.sd.play(audio.astype(np.float32), chunk.sample_rate)
            self.sd.wait()

    def stop(self):
        self.stop_flag.set()
        self.sd.stop()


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
        self.installed = [t.GetDescription() for t in self.voice.GetVoices()]

    def speak(self, text):
        self.voice.Speak(text)

    def stop(self):
        pass  # SAPI can't be interrupted from another thread; replies are short anyway


class Mouth:
    def __init__(self, cfg, log=print):
        self.cfg = cfg
        self.log = log
        self.on_speaking = None   # called with True/False when speech starts/stops
        self.speaking = threading.Event()
        self.windows_voices = []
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

    def _list_windows_voices(self):
        try:
            import pythoncom
            import win32com.client
            pythoncom.CoInitialize()
            sapi = win32com.client.Dispatch("SAPI.SpVoice")
            return [t.GetDescription() for t in sapi.GetVoices()]
        except Exception:
            return []

    def _worker(self):
        try:
            self.windows_voices = self._list_windows_voices()
            self.voice = self._make_voice()
        except Exception as e:
            self._error = e
            self._ready.set()
            return
        self._ready.set()
        while True:
            item, done = self._queue.get()
            try:
                if item is _RELOAD:
                    self.voice = self._make_voice()
                    continue
                self.speaking.set()
                if self.on_speaking:
                    self.on_speaking(True)
                if item is _CHIME:
                    import winsound
                    winsound.Beep(880, 80)
                    winsound.Beep(1320, 100)
                    time.sleep(0.05)
                else:
                    self.voice.speak(item)
                    time.sleep(0.3)  # let the echo die down before the mic listens again
            except Exception as e:
                self.log(f"[voice error] {e}")
            finally:
                if self.speaking.is_set():
                    self.speaking.clear()
                    if self.on_speaking:
                        self.on_speaking(False)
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

    def stop(self):
        """Cut the current reply short."""
        if self.voice:
            self.voice.stop()

    def reload(self):
        """Switch to the voice now in cfg (after a settings change)."""
        self._enqueue(_RELOAD, wait=True)

    # ---- for the settings screen

    def voices(self):
        options = piper_voices()
        options += [{"id": f"windows||{v}", "label": f"Windows: {v.split(' - ')[0].replace('Microsoft ', '')}",
                     "voice": v, "speaker": ""} for v in self.windows_voices]
        return options

    def current_voice_id(self):
        if isinstance(self.voice, PiperVoice):
            return f"piper|{self.cfg['piper_voice']}|{self.cfg.get('piper_speaker') or ''}"
        for v in self.windows_voices:
            if self.cfg["windows_voice"].lower() in v.lower():
                return f"windows||{v}"
        return ""
