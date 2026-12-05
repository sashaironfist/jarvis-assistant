"""Voice training: tunes Jarvis to your voice, accent and mic in about two minutes.

You say "Hey Jarvis" a few times and read some short phrases. Jarvis then works out:
  * how strongly the wake word fires for YOUR voice (and learns a personal wake word check)
  * which speech model understands you best
  * how loud your speech is on your mic, and how long you pause mid-sentence
  * which words it mishears, so it can fix them automatically

Recordings are only kept in memory while training runs. Nothing leaves your PC.
"""

import datetime
import time

import numpy as np

from .config import MODELS_DIR, save_settings
from .ears import FRAME, FRAME_SECONDS, VERIFIER_PATH, rms
from .profile import word_accuracy

WAKE_REPEATS = 5
# Lots of s / z / th sounds: the ones accents and lisps change most.
PHRASES = [
    "Open Spotify",
    "Set a timer for six minutes",
    "What's the weather like in Sydney",
    "Close Discord",
    "Search YouTube for space documentaries",
    "Remind me to call my sister at seven",
    "Turn the volume up a bit",
    "Open the system settings",
]
MAX_APP_PHRASES = 4


def _silence(seconds):
    return np.zeros(int(16000 * seconds), dtype=np.int16)


def _peak(model, key, audio):
    model.reset()
    padded = np.concatenate([_silence(1.0), audio, _silence(0.5)])
    best = 0.0
    for i in range(0, len(padded) - FRAME, FRAME):
        best = max(best, float(model.predict(padded[i:i + FRAME])[key]))
    return best


def _frames_over(model, key, audio, threshold, variants):
    """openWakeWord features for every frame scoring >= threshold (used to train the voice check)."""
    feats = []
    for v in range(variants):
        model.reset()
        start = np.random.randint(0, FRAME) if variants > 1 else 0
        padded = np.concatenate([_silence(1.0), audio[start:], _silence(0.5)])
        for i in range(0, len(padded) - FRAME, FRAME):
            if model.predict(padded[i:i + FRAME])[key] >= threshold:
                feats.append(model.preprocessor.get_features(model.model_inputs[key]))
    return feats


class Trainer:
    def __init__(self, cfg, ears, profile, log=print):
        self.cfg, self.ears, self.profile, self.log = cfg, ears, profile, log
        self.wake_clips, self.phrase_clips, self.phrases = [], [], list(PHRASES)

    def plan(self, apps=()):
        """The script for this session. Your app names get their own 'Open ...' phrases."""
        apps = [a.strip() for a in apps if a.strip()][:MAX_APP_PHRASES]
        for app in apps:
            self.profile.add_word(app)
        self.phrases = list(PHRASES) + [f"Open {app}" for app in apps]
        self.wake_clips = [None] * WAKE_REPEATS
        self.phrase_clips = [None] * len(self.phrases)
        return {"wake_repeats": WAKE_REPEATS, "phrases": self.phrases}

    def record(self, kind, index, timeout=8.0):
        """Record one clip. kind is 'wake' or 'phrase'."""
        self.ears.flush()
        audio = self.ears.record_command(wait_for_start=timeout, max_seconds=4.0 if kind == "wake" else 10.0,
                                         training=True, threshold=100)
        if audio is None:
            return {"ok": False, "message": "I didn't hear anything. Try again a little louder?"}
        result = {"ok": True, "seconds": round(len(audio) / 16000, 1)}
        if kind == "wake":
            self.wake_clips[index] = audio
            model, key = self.ears.make_wake_model()
            result["score"] = round(_peak(model, key, audio), 2)
        else:
            self.phrase_clips[index] = audio
            heard, _ = self.ears.transcribe(audio)
            result["heard"] = heard
        return result

    # ---- the clever bit

    def analyze(self, progress=lambda text: None):
        wakes = [c for c in self.wake_clips if c is not None]
        phrases = [(p, c) for p, c in zip(self.phrases, self.phrase_clips) if c is not None]
        if len(wakes) < 3 or len(phrases) < 4:
            raise ValueError("Not enough recordings yet: please finish the steps first.")
        summary, settings = {}, {}

        progress("Measuring your voice...")
        settings.update(self._loudness_and_pauses([c for _, c in phrases], summary))

        progress("Tuning the wake word to you...")
        settings["wake_threshold"] = self._tune_wake_word(wakes, [c for _, c in phrases], summary)

        progress("Testing which speech model understands you best...")
        settings["whisper_model"], whisper = self._pick_speech_model(phrases, summary, progress)

        progress("Learning the words I mishear...")
        fixes = []
        for expected, heard in summary.pop("_transcripts"):
            added, _ = self.profile.learn(heard, expected, add_words=False, save=False)
            fixes += added
        summary["fixes"] = [{"heard": h, "meant": m} for h, m in fixes]

        self.profile.trained = {"date": datetime.date.today().isoformat(),
                                "accuracy": summary["accuracy"], "model": settings["whisper_model"]}
        self.profile.save()
        save_settings(self.cfg, settings)
        self.ears.load_wake_word()
        if whisper is not None:
            self.ears.whisper, self.ears.whisper_name = whisper, settings["whisper_model"]
        summary["settings"] = settings
        self.wake_clips, self.phrase_clips = [], []  # forget the recordings
        return summary

    def _loudness_and_pauses(self, clips, summary):
        voiced, longest_gap = [], 0.0
        for clip in clips:
            levels = [rms(clip[i:i + FRAME]) for i in range(0, len(clip) - FRAME + 1, FRAME)]
            loud = [v for v in levels if v > max(self.ears.noise_floor * 3, 100)]
            voiced += loud
            # longest quiet stretch between the first and last spoken frame
            spoken = [i for i, v in enumerate(levels) if v > max(self.ears.noise_floor * 3, 100)]
            gap = 0
            for a, b in zip(spoken, spoken[1:]):
                gap = max(gap, b - a - 1)
            longest_gap = max(longest_gap, gap * FRAME_SECONDS)
        speech_level = float(np.median(voiced)) if voiced else 600.0
        threshold = int(min(500, max(100, speech_level * 0.3, self.ears.noise_floor * 2.5)))
        pause = round(min(1.5, max(0.7, longest_gap + 0.4)), 1)
        summary["speech_level"] = int(speech_level)
        summary["pause_seconds"] = pause
        return {"speech_threshold": threshold, "pause_seconds": pause}

    def _tune_wake_word(self, wakes, others, summary):
        model, key = self.ears.make_wake_model()
        pos = [_peak(model, key, c) for c in wakes]
        neg = [_peak(model, key, c) for c in others]
        heard = [p for p in pos if p >= 0.05]
        summary["wake_scores"] = [round(p, 2) for p in pos]
        if not heard:
            summary["wake_note"] = ("The wake word barely reacts to your voice. I've made it as sensitive as is "
                                    "safe, but clicking the orb to talk may work better for you.")
            self.profile.wake = {}
            return 0.15
        threshold = min(0.5, max(0.15, 0.6 * float(np.percentile(heard, 20))))
        if neg and max(neg) >= threshold and max(neg) < min(heard):
            threshold = (max(neg) + min(heard)) / 2  # stay above anything your other speech scored
        threshold = round(threshold, 2)
        summary["wake_threshold"] = threshold

        # A personal voice check on top: learns what YOUR "Hey Jarvis" sounds like.
        self.profile.wake = {}
        if len(heard) >= 3:
            try:
                self._train_voice_check(model, key, wakes, others, summary)
            except Exception as e:
                summary["wake_check"] = f"skipped ({e})"
        return threshold

    def _train_voice_check(self, model, key, wakes, others, summary):
        from openwakeword.custom_verifier_model import train_verifier_model
        import pickle
        positive = []
        for clip in wakes:
            peak = _peak(model, key, clip)
            if peak >= 0.05:
                positive += _frames_over(model, key, clip, peak * 0.5, variants=3)
        negative = []
        for clip in others:
            negative += _frames_over(model, key, clip, 0.0, variants=1)
        if len(positive) < 5 or len(negative) < 10:
            summary["wake_check"] = "skipped (not enough audio)"
            return
        pipeline = train_verifier_model(np.vstack(positive + negative),
                                        np.array([1] * len(positive) + [0] * len(negative)))
        VERIFIER_PATH.parent.mkdir(exist_ok=True)
        with open(VERIFIER_PATH, "wb") as f:
            pickle.dump(pipeline, f)
        # Keep it only if it clearly tells your wake word apart from your other speech.
        checked, _ = self.ears.make_wake_model(VERIFIER_PATH)
        pos = [_peak(checked, key, c) for c in wakes]
        neg = [_peak(checked, key, c) for c in others]
        if min(pos) > max(neg) + 0.1:
            threshold = round(min(0.8, max(0.3, (min(pos) + max(neg)) / 2)), 2)
            self.profile.wake = {"wake_word": self.cfg["wake_word"], "verifier": True, "threshold": threshold}
            summary["wake_check"] = "on"
        else:
            VERIFIER_PATH.unlink(missing_ok=True)
            summary["wake_check"] = "skipped (it didn't help for your voice)"

    def _pick_speech_model(self, phrases, summary, progress):
        from faster_whisper import WhisperModel
        from .ears import whisper_source
        candidates = [n for n in ("base.en", "small.en") if (MODELS_DIR / "whisper" / n / "model.bin").exists()]
        if self.ears.whisper_name not in candidates:
            candidates.insert(0, self.ears.whisper_name)
        results, loaded = {}, {}
        for name in candidates:
            progress(f"Listening back with the {name} model...")
            model = self.ears.whisper if name == self.ears.whisper_name else \
                WhisperModel(whisper_source(name), device="cpu", compute_type="int8")
            loaded[name] = model
            start, scores, transcripts = time.time(), [], []
            for expected, clip in phrases:
                heard, _ = self.ears.transcribe(clip, whisper=model)
                scores.append(word_accuracy(expected, heard))
                transcripts.append((expected, heard))
            results[name] = {"accuracy": float(np.mean(scores)),
                             "seconds": (time.time() - start) / len(phrases), "transcripts": transcripts}
        # The fastest model that's nearly as accurate as the best one wins.
        best = max(results.values(), key=lambda r: r["accuracy"])["accuracy"]
        chosen = next(n for n in candidates if results[n]["accuracy"] >= best - 0.03)
        summary["models"] = {n: {"accuracy": round(r["accuracy"] * 100), "seconds": round(r["seconds"], 1)}
                             for n, r in results.items()}
        summary["accuracy"] = round(results[chosen]["accuracy"] * 100)
        summary["_transcripts"] = results[chosen]["transcripts"]
        summary["examples"] = [{"said": e, "heard": h} for e, h in results[chosen]["transcripts"]]
        return chosen, (loaded[chosen] if chosen != self.ears.whisper_name else None)
