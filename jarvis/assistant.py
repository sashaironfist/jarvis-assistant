"""The assistant itself: ties the ears, brain and mouth together.

Both the GUI and the console use this. It reports what's happening through
on_event(kind, data):
  state     {"state": starting|idle|listening|thinking|muted|training}
  speaking  {"on": bool}
  level     {"value": 0-1}               microphone loudness, ~12 times a second
  message   {"id", "role": user|assistant, "text", "source": voice|typed|fix, "heard"}
  tool      {"name", "args", "result"}
  notice    {"text"}                      something worth telling the user
  confirm   {"id", "question", "detail"}  asking permission (answer with answer_confirm)
  confirm_done {"id", "answer"}
  task      {"id", "label", "percent", "done"}   progress of something slow (diagnostics)
  settings  {changed settings}            a slash command changed settings (the window refreshes)
  ui        {"action"}                    open_settings / clear_chat (from slash commands)
An assistant message can also carry "intro" and "sections" (titled lists, e.g. /help) for the window to draw.
"""

import itertools
import re
import threading
import time

from .brain import Brain
from .commands import Commands
from .config import save_settings
from .profile import VoiceProfile
from .slash import Reply, Slash
from .tools import Toolbox

SLEEP_PHRASES = ("goodbye", "good bye", "go to sleep", "that's all", "that is all",
                 "never mind", "nevermind", "stop listening", "thanks that's it")
FORGET_PHRASES = ("forget everything", "new conversation", "start over", "clear your memory")
VOICE_KEYS = {"tts_engine", "piper_voice", "piper_speaker", "windows_voice", "speech_rate", "voice_effect"}
# Asking permission: doubt or any "no" beats a yes ("not sure", "yes... no, wait" are not a yes).
HEDGES = re.compile(r"\b(not sure|unsure|maybe|perhaps|probably|possibly|i guess|i think so|dunno|don't know|"
                    r"do not know|no idea|let me think)\b")
NO_WORDS = re.compile(r"\b(no|not|nope|nah|never|don't|do not|cancel|stop|abort|negative|never ?mind|wait|"
                      r"hold on|hang on)\b")
YES_WORDS = re.compile(r"\b(yes|yeah|yep|yup|sure|ok|okay|absolutely|affirmative|go ahead|do it|go for it|"
                       r"confirm(ed)?|proceed|run it|please do|of course|definitely|certainly)\b")


def yes_or_no(text):
    """True for a clear yes, False for no, None if it's not clear (which counts as no)."""
    t = re.sub(r"\bno (?:problem|worries)\b", "", text.lower().replace("’", "'").strip())
    if HEDGES.search(t):
        return None
    if NO_WORDS.search(t):
        return False
    if YES_WORDS.search(t):
        return True
    return None


def matches(text, phrases):
    t = re.sub(r"[^a-z' ]", "", text.lower()).strip()
    return any(t == p or t.endswith(" " + p) or t.startswith(p + " ") for p in phrases)


class Assistant:
    def __init__(self, cfg, on_event=None, log=print, voice=True, speak=True):
        self.cfg = cfg
        self.log = log
        self.emit = on_event or (lambda kind, data: None)
        self.state = "starting"
        self._loop_state = "idle"
        self.running = True
        self.trainer = None
        self._turn = threading.Lock()   # one conversation turn at a time (voice and typing)
        self._ids = itertools.count(1)
        self.profile = VoiceProfile.load()
        self.on_exit = None          # set by the window or console: called with restart=True/False
        self.can_restart = False     # only the window can start a fresh copy of Jarvis
        self.display = self.holograms = None   # the hologram window (window only)
        self._confirm = None         # the question waiting for a yes or no
        self._source = "typed"       # how the current request arrived
        self._exit_after = None      # "quit" / "restart" once the goodbye has been said

        self.mouth = None
        if speak:
            from .mouth import Mouth
            self.mouth = Mouth(cfg, log=log)
            self.mouth.on_speaking = lambda on: self.emit("speaking", {"on": on})

        self.toolbox = Toolbox(cfg, self)
        self.slash = Slash(self)                        # typed /help, /model, /voice...
        self.commands = Commands(cfg, self.toolbox, self)
        self.brain = Brain(cfg, self.toolbox, log=log,
                           on_tool=lambda n, a, r: self.emit("tool", {"name": n, "args": a, "result": r}))
        self.brain.context = self._what_user_is_doing
        self.toolbox.see = self.brain.see
        self._whisper = None  # a speech model for attached audio, when there's no microphone one
        self.brain.check()  # raises BrainUnavailable with advice if Ollama isn't ready
        threading.Thread(target=self.brain.warm_up, daemon=True).start()

        self.ears = None
        if voice:
            from .ears import Ears
            self.ears = Ears(cfg, self.mouth, self.profile, log=log)
            self.ears.on_level = lambda v: self.emit("level", {"value": round(v, 3)})

    # ---- state

    def set_state(self, state):
        self.state = state
        self.emit("state", {"state": state})

    def _loop(self, state):
        self._loop_state = state
        self.set_state(state)

    def announce(self, text):
        self.emit("message", {"id": next(self._ids), "role": "assistant", "text": text, "source": "timer"})
        if self.mouth:
            self.mouth.announce(text)
        else:
            self.log(f"\n{self.cfg['name']}: {text}")

    # ---- talking

    def handle(self, text, source="typed", heard=None, files=()):
        """One turn of conversation, typed or spoken. files: names of attached files. Returns the reply."""
        with self._turn:
            self._source = source
            attached = [f for f in (self.toolbox.files.find(n) for n in files or ()) if f]
            self.emit("message", {"id": next(self._ids), "role": "user", "text": text,
                                  "source": source, "heard": heard,
                                  "files": [{"name": f.name, "summary": f.summary()} for f in attached]})
            if attached:  # questions about files always go to the AI
                self.set_state("thinking")
                result = Reply(self.brain.ask(text.strip() or "I've attached this. Briefly, what is it, and "
                                              "what's worth knowing about it?", files=attached))
            elif matches(text, FORGET_PHRASES):
                self.brain.reset()
                result = Reply("Done. Fresh start.")
            else:
                self.set_state("thinking")
                result = self.slash.handle(text)  # "/help", "/model"...
                if result is None:
                    direct = self.commands.handle(text)  # "close yourself", "light system diagnostics"...
                    if direct:
                        said, result = direct
                        result = result if isinstance(result, Reply) else Reply(result)
                        self.log(f"  [command] {said} -> {result.text}")
                        self.emit("tool", {"name": "command", "args": {"heard": said}, "result": result.text})
                        self.brain.remember(text, result.text)
                if result is None:
                    result = Reply(self.brain.ask(text))
            reply = result.full_text
            self.emit("message", {"id": next(self._ids), "role": "assistant", "text": reply, "source": source,
                                  "intro": result.text, "sections": result.sections})
            if result.ui:
                self.emit("ui", {"action": result.ui})
            if self.mouth and (source == "voice" or self.cfg["speak_typed_replies"] or result.speak):
                self.mouth.say(result.spoken)
            if self._exit_after:
                restart, self._exit_after = self._exit_after == "restart", None
                self.log("Restarting..." if restart else "Closing (asked to).")
                if self.on_exit:
                    self.on_exit(restart)
                return reply
            if source != "voice":
                self.set_state(self._loop_state)
            return reply

    # ---- files and context

    def attach(self, path):
        """Read a file the user attached, ready to send with their next message."""
        from .attachments import read
        f = self.toolbox.files.add(read(path, transcribe=self.transcribe))
        self.log(f"  [file] {f.name}: {f.summary()}")
        return {"name": f.name, "kind": f.kind, "summary": f.summary(), "readable": bool(f.text or f.images)}

    def transcribe(self, path, max_seconds):
        """What's said in an audio or video file (the speech model ignores the pictures)."""
        model = self.ears.whisper if self.ears else self._whisper
        if model is None:
            from faster_whisper import WhisperModel
            from .ears import whisper_source
            model = self._whisper = WhisperModel(whisper_source(self.cfg["whisper_model"]), device="cpu",
                                                 compute_type="int8")
        segments, _ = model.transcribe(str(path), vad_filter=True, beam_size=1)
        lines = []
        for seg in segments:
            if seg.start > max_seconds:
                break
            m, s = divmod(int(seg.start), 60)
            lines.append(f"[{m}:{s:02d}] {seg.text.strip()}")
        return "\n".join(lines)

    def _what_user_is_doing(self):
        if not self.cfg.get("notice_active_window", True):
            return ""
        from .pc import working_window
        win = working_window()
        if not win:
            return "the user is on the desktop"
        title, program = win
        return f"the user is in: {title[:120]}" + (f" ({program})" if program and program not in title else "")

    # ---- asking permission

    @property
    def pending_confirm(self):
        return self._confirm is not None

    def confirm(self, question, detail=""):
        """Ask before doing something risky. Only a clear yes counts; silence or doubt means no."""
        cid, done, box = next(self._ids), threading.Event(), {"answer": None}
        self._confirm = {"id": cid, "done": done, "box": box}
        voice = self._source == "voice" and self.ears is not None and not self.ears.muted
        self.emit("confirm", {"id": cid, "question": question, "detail": detail, "voice": voice})
        previous = self.state
        self.set_state("asking")
        try:
            if self.mouth and (voice or self.cfg["speak_typed_replies"]):
                self.mouth.say(question + (" Yes or no?" if voice else ""))
            if voice:
                threading.Thread(target=self._hear_yes_no, args=(box, done), daemon=True).start()
            done.wait(40 if voice else 120)
        finally:
            self._confirm = None
            answer = box["answer"] is True
            self.emit("confirm_done", {"id": cid, "answer": answer})
            self.set_state(previous)
        return answer

    def _hear_yes_no(self, box, done):
        from .ears import Interrupted
        try:
            for attempt in range(2):
                audio = self.ears.record_command(wait_for_start=7, max_seconds=5, cancel=done)
                if done.is_set():
                    return
                if audio is None:
                    continue
                heard, text = self.ears.transcribe(audio)
                if not text:
                    continue
                self.emit("message", {"id": next(self._ids), "role": "user", "text": text, "source": "voice",
                                      "heard": heard})
                answer = yes_or_no(text)
                if answer is not None:
                    box["answer"] = answer
                    return
                if self.mouth and attempt == 0:
                    self.mouth.say("Sorry: was that a yes, or a no?")
        except Interrupted:
            pass
        finally:
            done.set()

    def answer_confirm(self, cid, yes):
        """From the window's Yes/No buttons (cid None = whatever is being asked)."""
        c = self._confirm
        if c and (cid is None or c["id"] == cid):
            c["box"]["answer"] = bool(yes)
            c["done"].set()
            return True
        return False

    def answer_confirm_text(self, text):
        """'yes' / 'no' typed (chat or console) while a question is waiting. Anything unclear counts as no."""
        self.emit("message", {"id": next(self._ids), "role": "user", "text": text, "source": "typed"})
        return self.answer_confirm(None, yes_or_no(text) is True)

    # ---- things the tools ask of Jarvis itself

    def control(self, action):
        if action == "quit":
            if not self.on_exit:
                return "Error: I can't close myself from here."
            self._exit_after = "quit"
            address = self.cfg["address_user_as"].strip()
            return f"Powering down. Goodbye{', ' + address if address else ''}."
        if action == "restart":
            if not self.can_restart:
                return "From the terminal I can't restart myself: just start me again."
            self._exit_after = "restart"
            return "Restarting. Back in a moment."
        if action == "mute_microphone":
            if not self.ears:
                return "My microphone is already off."
            threading.Timer(0.5, self.set_mic, args=(False,)).start()
            return "Microphone off. Click the orb when you need me."
        return f"Error: unknown action {action}."

    def task(self, task_id, label, percent=None, done=False):
        self.emit("task", {"id": task_id, "label": label,
                           "percent": None if percent is None else round(percent, 1), "done": done})

    def attach_display(self, display):
        """The window gives Jarvis a hologram display."""
        from .hologram import Holograms
        self.display = display
        self.holograms = Holograms(self.cfg, display, self.announce, log=self.log)

    def hologram(self, action, text=""):
        if not self.holograms:
            return "Error: holograms need the Jarvis window (start me without --console)."
        return self.holograms.handle(action, text)

    def hologram_open(self):
        return bool(self.display and self.display.is_open())

    def fix(self, heard, meant, redo=True):
        """'You heard X, but I said Y': learn it, and optionally redo the request."""
        fixes, words = self.profile.learn(heard, meant)
        if redo:
            threading.Thread(target=self.handle, args=(meant, "fix"), daemon=True).start()
        return {"fixes": [{"heard": h, "meant": m} for h, m in fixes], "words": words}

    def run_voice(self):
        """Listen for the wake word forever (call from a thread, or as the console main loop)."""
        from .ears import Interrupted
        self.ears.start()
        if self.mouth:
            self.mouth.say(f"{self.cfg['name']} online.")
        while self.running:
            try:
                self._loop("idle")
                self.ears.wait_for_wake_word()
                if self.mouth:
                    self.mouth.chime()
                self.ears.flush()
                wait = 5.0
                while self.running:  # keep the conversation going until it goes quiet
                    self._loop("listening")
                    audio = self.ears.record_command(wait_for_start=wait)
                    if audio is None:
                        break
                    self._loop("thinking")
                    heard, text = self.ears.transcribe(audio)
                    if not text:
                        break
                    if matches(text, SLEEP_PHRASES):
                        if self.mouth:
                            self.mouth.say("Very good.")
                        break
                    self.handle(text, source="voice", heard=heard)
                    self.ears.flush()
                    wait = float(self.cfg["follow_up_seconds"])
                    if wait <= 0:
                        break
            except Interrupted:
                if self.ears.suspended:
                    self._loop("training")
                elif self.ears.muted:
                    self._loop("muted")
                while self.running and (self.ears.suspended or self.ears.muted):
                    time.sleep(0.1)

    def set_mic(self, on):
        if self.ears:
            self.ears.muted = not on
            if not on:
                self._loop("muted")

    def listen_now(self):
        if self.ears:
            self.set_mic(True)
            self.ears.trigger()

    # ---- settings

    def choose_voice(self, voice_id):
        """voice_id as Mouth.voices() gives it: 'piper|<voice>|<speaker>' or 'windows||<name>'."""
        engine, voice, speaker = voice_id.split("|", 2)
        if engine == "piper":
            return self.apply_settings({"tts_engine": "piper", "piper_voice": voice, "piper_speaker": speaker})
        return self.apply_settings({"tts_engine": "windows", "windows_voice": speaker})

    def apply_settings(self, changes):
        changes = save_settings(self.cfg, changes)
        if self.mouth and VOICE_KEYS & changes.keys():
            self.mouth.reload()
        if self.ears:
            if "wake_threshold" in changes and not self.ears.personal_wake:
                self.ears.wake_threshold = float(changes["wake_threshold"])
            if "whisper_model" in changes and changes["whisper_model"] != self.ears.whisper_name:
                self.ears.load_whisper(changes["whisper_model"])
        return changes

    # ---- voice training

    def start_training(self, apps=()):
        from .training import Trainer
        if not self.ears:
            raise RuntimeError("Voice training needs a microphone.")
        self.ears.suspend()
        self.trainer = Trainer(self.cfg, self.ears, self.profile, log=self.log)
        return self.trainer.plan(apps)

    def training_record(self, kind, index):
        return self.trainer.record(kind, index)

    def finish_training(self, progress=lambda text: None):
        try:
            return self.trainer.analyze(progress)
        finally:
            self.trainer = None
            self.ears.resume()

    def cancel_training(self):
        self.trainer = None
        if self.ears:
            self.ears.resume()

    def shutdown(self, unload=True):
        if not self.running:
            return
        self.running = False
        if self._confirm:
            self.answer_confirm(None, False)
        if self.holograms:
            self.holograms.stop()
        if self.ears:
            self.ears.stop()
        if unload:  # a restart keeps the AI model loaded for the next copy
            self.brain.unload()
