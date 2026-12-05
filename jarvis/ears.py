"""The listening part: microphone, wake word ("hey jarvis") and speech-to-text.

Everything runs offline. openWakeWord listens for the wake word, a simple loudness
check decides when you've stopped talking, and faster-whisper turns speech into text.
"""

import collections
import queue

import numpy as np
import sounddevice as sd

from .config import MODELS_DIR

SAMPLE_RATE = 16000
FRAME = 1280                         # 80 ms: the chunk size openWakeWord expects
FRAME_SECONDS = FRAME / SAMPLE_RATE
MIN_SPEECH_RMS = 250                 # never treat anything quieter than this as speech
WHISPER_JUNK = {"", "you", "thanks for watching", "thank you for watching"}


def list_input_devices():
    hostapis = sd.query_hostapis()
    default_in = sd.default.device[0]
    for i, dev in enumerate(sd.query_devices()):
        # MME lists each mic once, and it's the kind Jarvis uses
        if dev["max_input_channels"] > 0 and hostapis[dev["hostapi"]]["name"] == "MME" \
                and "Sound Mapper" not in dev["name"]:
            mark = "*" if i == default_in else " "
            print(f" {mark} {dev['name']}")
    print("(* = Windows default. To use another, put part of its name in config.json as \"input_device\".)")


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


class Ears:
    def __init__(self, cfg, mouth, log=print):
        self.cfg = cfg
        self.mouth = mouth
        self.log = log
        self.frames = queue.Queue()
        self.noise_floor = 150.0
        self._quiet_frames = 0
        self._warned_muted = False

        log("Loading wake word model...")
        from openwakeword.model import Model
        try:
            self.wake = Model(wakeword_models=[cfg["wake_word"]], inference_framework="onnx")
        except Exception as e:
            raise RuntimeError(f"Couldn't load the wake word model ({e}). Run setup again.") from e

        log(f"Loading speech recognition ({cfg['whisper_model']})...")
        from faster_whisper import WhisperModel
        local = MODELS_DIR / "whisper" / cfg["whisper_model"]
        # Use the copy setup downloaded; otherwise fetch it by name (first run only).
        source = str(local) if (local / "model.bin").exists() else cfg["whisper_model"]
        self.whisper = WhisperModel(source, device="cpu", compute_type="int8")

        self.stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                                     blocksize=FRAME, device=_find_device(cfg["input_device"]),
                                     callback=self._on_audio)

    def _on_audio(self, indata, frames, time_info, status):
        if self.mouth.speaking.is_set():
            return  # don't listen to ourselves talking
        self.frames.put(indata[:, 0].copy())

    def start(self):
        self.stream.start()
        name = sd.query_devices(self.stream.device)["name"]
        self.log(f"Microphone: {name}")

    def stop(self):
        self.stream.stop()
        self.stream.close()

    def flush(self):
        while not self.frames.empty():
            try:
                self.frames.get_nowait()
            except queue.Empty:
                break

    def _next_frame(self):
        while True:  # short timeouts keep Ctrl+C working
            try:
                return self.frames.get(timeout=0.2)
            except queue.Empty:
                continue

    @staticmethod
    def _rms(frame):
        return float(np.sqrt(np.mean(frame.astype(np.float32) ** 2)))

    def _check_mic_alive(self, rms):
        """A working mic always picks up some room hiss (level 5+). A muted one sends ~0."""
        if self._warned_muted:
            return
        self._quiet_frames = self._quiet_frames + 1 if rms < 2.0 else 0
        if self._quiet_frames >= 50:  # 4 seconds of near-total silence
            self._warned_muted = True
            self.log("\n[!] The microphone is sending near-total silence, so it's probably MUTED.\n"
                     "    Unmute it (mic key on your keyboard, or Settings > System > Sound > Input),\n"
                     "    or pick another mic: start.bat --list-devices")

    def _track_noise(self, rms):
        # Follows the room's background level: drops fast, rises slowly.
        rate = 0.1 if rms < self.noise_floor else 0.005
        self.noise_floor += (rms - self.noise_floor) * rate

    def wait_for_wake_word(self):
        self.flush()
        self.wake.reset()
        threshold = float(self.cfg["wake_threshold"])
        while True:
            frame = self._next_frame()
            rms = self._rms(frame)
            self._check_mic_alive(rms)
            self._track_noise(rms)
            scores = self.wake.predict(frame)
            if scores and max(scores.values()) >= threshold:
                self.wake.reset()
                return

    def record_command(self, wait_for_start=4.0, silence_to_stop=0.8, max_seconds=15.0):
        """Record until the speaker goes quiet. Returns None if nobody started talking."""
        preroll = collections.deque(maxlen=4)  # keep ~0.3 s from just before speech starts
        recorded, started = [], False
        waited = silence = 0.0
        while True:
            frame = self._next_frame()
            rms = self._rms(frame)
            is_speech = rms > max(self.noise_floor * 3, MIN_SPEECH_RMS)
            if not started:
                preroll.append(frame)
                if is_speech:
                    started = True
                    recorded.extend(preroll)
                else:
                    waited += FRAME_SECONDS
                    if waited >= wait_for_start:
                        return None
                continue
            recorded.append(frame)
            silence = 0.0 if is_speech else silence + FRAME_SECONDS
            if silence >= silence_to_stop or len(recorded) * FRAME_SECONDS >= max_seconds:
                return np.concatenate(recorded)

    def transcribe(self, audio):
        samples = audio.astype(np.float32) / 32768.0
        segments, _ = self.whisper.transcribe(samples, language="en", beam_size=1, vad_filter=True)
        text = " ".join(s.text.strip() for s in segments).strip()
        return "" if text.lower().strip(" .,!?") in WHISPER_JUNK else text
