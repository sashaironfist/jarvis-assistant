"""The listening part: microphone, wake word ("hey jarvis") and speech-to-text.

Everything runs offline. openWakeWord listens for the wake word, a loudness check
decides when you've stopped talking, and faster-whisper turns speech into text.
Your voice profile (see profile.py and training.py) tunes all three to you.
"""

import collections
import math
import queue
import threading

import numpy as np
import sounddevice as sd

from .config import MODELS_DIR, PROFILE_DIR

SAMPLE_RATE = 16000
FRAME = 1280                         # 80 ms: the chunk size openWakeWord expects
FRAME_SECONDS = FRAME / SAMPLE_RATE
WHISPER_JUNK = {"", "you", "thanks for watching", "thank you for watching"}
VERIFIER_PATH = PROFILE_DIR / "wake_verifier.pkl"


class Interrupted(Exception):
    """Listening was stopped: Jarvis is shutting down or voice training took the mic."""


def list_input_devices(print_fn=print):
    hostapis = sd.query_hostapis()
    default_in = sd.default.device[0]
    names = []
    for i, dev in enumerate(sd.query_devices()):
        # MME lists each mic once, and it's the kind Jarvis uses
        if dev["max_input_channels"] > 0 and hostapis[dev["hostapi"]]["name"] == "MME" \
                and "Sound Mapper" not in dev["name"]:
            names.append(dev["name"])
            if print_fn:
                print_fn(f" {'*' if i == default_in else ' '} {dev['name']}")
    if print_fn:
        print_fn("(* = Windows default. To use another, put part of its name in config.json as \"input_device\".)")
    return names


def _find_device(wanted):
    if wanted is None or wanted == "":
        return None
    if isinstance(wanted, int):
        return wanted
    wanted = str(wanted).lower()
    hostapis = sd.query_hostapis()
    matches = [i for i, d in enumerate(sd.query_devices())
               if d["max_input_channels"] > 0 and wanted in d["name"].lower()]
    if not matches:
        raise ValueError(f"No microphone matching '{wanted}'. Run: start.bat --list-devices")
    # MME devices accept 16 kHz directly, so prefer those
    mme = [i for i in matches if hostapis[sd.query_devices(i)["hostapi"]]["name"] == "MME"]
    return (mme or matches)[0]


def rms(frame):
    return float(np.sqrt(np.mean(frame.astype(np.float32) ** 2)))


def level(value):
    """Loudness as 0-1 for the GUI (log scale: quiet room ~0, shouting ~1)."""
    return max(0.0, min(1.0, (20 * math.log10(value + 1) - 20) / 50))


def whisper_source(name):
    local = MODELS_DIR / "whisper" / name
    return str(local) if (local / "model.bin").exists() else name


class Ears:
    def __init__(self, cfg, mouth, profile, log=print):
        self.cfg = cfg
        self.mouth = mouth
        self.profile = profile
        self.log = log
        self.on_level = None         # called with 0-1 loudness for every 80 ms of audio
        self.frames = queue.Queue()
        self.noise_floor = 150.0
        self.muted = False           # mic turned off from the GUI
        self.running = True
        self._suspended = threading.Event()   # voice training has the mic
        self._trigger = threading.Event()     # "listen now" without the wake word
        self._quiet_frames = 0
        self._warned_muted = False

        log("Loading wake word model...")
        self.load_wake_word()
        log(f"Loading speech recognition ({cfg['whisper_model']})...")
        self.load_whisper(cfg["whisper_model"])

        self.stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                                     blocksize=FRAME, device=_find_device(cfg["input_device"]),
                                     callback=self._on_audio)

    # ---- models

    def make_wake_model(self, verifier_path=None):
        from openwakeword.model import Model
        try:
            base = Model(wakeword_models=[self.cfg["wake_word"]], inference_framework="onnx")
        except Exception as e:
            raise RuntimeError(f"Couldn't load the wake word model ({e}). Run setup again.") from e
        key = next(iter(base.models))
        if not verifier_path:
            return base, key
        model = Model(wakeword_models=[self.cfg["wake_word"]], inference_framework="onnx",
                      custom_verifier_models={key: str(verifier_path)},
                      custom_verifier_threshold=0.05)
        return model, key

    def load_wake_word(self):
        wake = self.profile.wake
        use_verifier = bool(wake.get("verifier")) and VERIFIER_PATH.exists() \
            and wake.get("wake_word") == self.cfg["wake_word"]
        self.wake, self.wake_key = self.make_wake_model(VERIFIER_PATH if use_verifier else None)
        self.wake_threshold = float(wake["threshold"]) if use_verifier else float(self.cfg["wake_threshold"])
        self.personal_wake = use_verifier

    def load_whisper(self, name):
        from faster_whisper import WhisperModel
        self.whisper = WhisperModel(whisper_source(name), device="cpu", compute_type="int8")
        self.whisper_name = name

    # ---- microphone

    def _on_audio(self, indata, frames, time_info, status):
        if self.muted or (self.mouth and self.mouth.speaking.is_set()):
            return  # mic off, or don't listen to ourselves talking
        self.frames.put(indata[:, 0].copy())

    def start(self):
        self.stream.start()
        self.mic_name = sd.query_devices(self.stream.device)["name"]
        self.log(f"Microphone: {self.mic_name}")

    def stop(self):
        self.running = False
        try:
            self.stream.stop()
            self.stream.close()
        except Exception:
            pass

    def flush(self):
        while True:
            try:
                self.frames.get_nowait()
            except queue.Empty:
                return

    def suspend(self):
        """Pause the assistant's listening (voice training uses the mic directly)."""
        self._suspended.set()
        self.flush()

    def resume(self):
        self._suspended.clear()
        self.flush()

    @property
    def suspended(self):
        return self._suspended.is_set()

    def trigger(self):
        """Start listening right away, as if the wake word was heard."""
        self._trigger.set()

    def _next_frame(self, training=False):
        while True:  # short timeouts keep Ctrl+C and shutdown responsive
            if not self.running or (not training and (self._suspended.is_set() or self.muted)):
                raise Interrupted
            try:
                frame = self.frames.get(timeout=0.2)
            except queue.Empty:
                continue
            if self.on_level:
                self.on_level(level(rms(frame)))
            return frame

    def _check_mic_alive(self, value):
        """A working mic always picks up some room hiss (level 5+). A muted one sends ~0."""
        if self._warned_muted:
            return
        self._quiet_frames = self._quiet_frames + 1 if value < 2.0 else 0
        if self._quiet_frames >= 50:  # 4 seconds of near-total silence
            self._warned_muted = True
            self.log("\n[!] The microphone is sending near-total silence, so it's probably MUTED.\n"
                     "    Unmute it (mic key on your keyboard, or Settings > System > Sound > Input),\n"
                     "    or pick another mic: start.bat --list-devices")

    def _track_noise(self, value):
        # Follows the room's background level: drops fast, rises slowly.
        rate = 0.1 if value < self.noise_floor else 0.005
        self.noise_floor += (value - self.noise_floor) * rate

    # ---- listening

    def wait_for_wake_word(self):
        """Returns "wake" when the wake word is heard, or "trigger" for click-to-talk."""
        self.flush()
        self.wake.reset()
        self._trigger.clear()
        while True:
            if self._trigger.is_set():
                self._trigger.clear()
                return "trigger"
            frame = self._next_frame()
            value = rms(frame)
            self._check_mic_alive(value)
            self._track_noise(value)
            scores = self.wake.predict(frame)
            if scores and max(scores.values()) >= self.wake_threshold:
                self.wake.reset()
                return "wake"

    def is_speech(self, value, threshold=None):
        floor = float(self.cfg["speech_threshold"] if threshold is None else threshold)
        return value > max(self.noise_floor * 3, floor)

    def record_command(self, wait_for_start=4.0, max_seconds=15.0, training=False, threshold=None, cancel=None):
        """Record until the speaker goes quiet. Returns None if nobody started talking (or cancel is set)."""
        silence_to_stop = float(self.cfg["pause_seconds"])
        preroll = collections.deque(maxlen=4)  # keep ~0.3 s from just before speech starts
        recorded, started = [], False
        waited = silence = 0.0
        while True:
            frame = self._next_frame(training)
            if cancel is not None and cancel.is_set():
                return None
            speech = self.is_speech(rms(frame), threshold)
            if not started:
                preroll.append(frame)
                if speech:
                    started = True
                    recorded.extend(preroll)
                else:
                    if not training:
                        self._track_noise(rms(frame))
                    waited += FRAME_SECONDS
                    if waited >= wait_for_start:
                        return None
                continue
            recorded.append(frame)
            silence = 0.0 if speech else silence + FRAME_SECONDS
            if silence >= silence_to_stop or len(recorded) * FRAME_SECONDS >= max_seconds:
                return np.concatenate(recorded)

    def transcribe(self, audio, whisper=None, use_profile=True):
        """Returns (what Whisper heard, after your fixes)."""
        samples = audio.astype(np.float32) / 32768.0
        prompt = self.profile.whisper_prompt(self.cfg["name"]) if use_profile else None
        segments, _ = (whisper or self.whisper).transcribe(
            samples, language="en", beam_size=1, vad_filter=True, initial_prompt=prompt)
        heard = " ".join(s.text.strip() for s in segments).strip()
        if heard.lower().strip(" .,!?") in WHISPER_JUNK:
            return "", ""
        return heard, (self.profile.apply(heard) if use_profile else heard)
