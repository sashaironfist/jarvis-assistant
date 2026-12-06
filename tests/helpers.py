"""Stand-ins for the parts of Jarvis that need Ollama, a microphone, speakers or the window.

Nothing here talks to Ollama, writes to profile/ or runs anything on the PC.
"""

import threading
import unittest
from unittest import mock

from jarvis import assistant as assistant_module
from jarvis.brain import Brain
from jarvis.config import DEFAULTS
from jarvis.profile import VoiceProfile

PROTOCOLS = {
    "house party": [{"tool": "open_app", "name": "Spotify"}, {"say": "Let's get this party started."}],
    "lockdown": [{"tool": "power", "action": "lock"}],
}
MODELS = [{"name": "gemma4:e4b", "params": "8B"}, {"name": "gemma4:e2b", "params": "5B"},
          {"name": "llama3.2:latest", "params": "3B"}, {"name": "qwen3:8b", "params": "8B"}]
VOICES = [{"id": "piper|en_GB-alan-medium|", "label": "Alan (British)"},
          {"id": "piper|en_GB-semaine-medium|obadiah", "label": "Obadiah (British)"},
          {"id": "windows||Microsoft George", "label": "George (Windows)"}]


def make_config(**overrides):
    cfg = dict(DEFAULTS)
    cfg.update(name="Jarvis", address_user_as="", llm_model="gemma4:e4b", whisper_model="small.en", speech_rate=0,
               speak_typed_replies=False, confirm_commands=True, hologram_momentum=0.7, protocols=dict(PROTOCOLS))
    cfg.update(overrides)
    return cfg


def fake_save_settings(cfg, changes):
    """Like config.save_settings, without writing profile/settings.json."""
    changes = {k: v for k, v in changes.items() if k in DEFAULTS}
    cfg.update(changes)
    return changes


class FakeDisplay:
    """The hologram window."""

    def __init__(self, parts=("Left wing", "Right wing", "Propeller")):
        self.opened, self.parts, self.calls = False, list(parts), []

    def is_open(self):
        return self.opened

    def open(self):
        self.opened = True
        self.calls.append(("open",))

    def show(self, spec):
        self.opened = True
        self.calls.append(("show", spec["title"]))

    def view(self, action, value=None):
        self.calls.append(("view", action, value))
        if action == "close":
            self.opened = False
        if action == "focus" and value:
            return next((p for p in self.parts if value.lower() in p.lower()), None)
        return None

    def set_momentum(self, value):
        self.calls.append(("momentum", value))


class FakeMouth:
    def __init__(self):
        self.said, self.current, self.reloads = [], VOICES[0]["id"], 0

    def say(self, text):
        self.said.append(text)

    def announce(self, text):
        self.said.append(text)

    def voices(self):
        return VOICES

    def current_voice_id(self):
        return self.current

    def reload(self):
        self.reloads += 1


class AssistantTestCase(unittest.TestCase):
    """Gives each test self.a: a real Assistant with a fake brain, no mic, no speakers, and tools that
    only record what they were asked to do (self.tool_calls)."""

    cfg_overrides = {}

    def setUp(self):
        self.events = []
        saver = mock.patch.object(assistant_module, "save_settings", side_effect=fake_save_settings)
        saver.start()
        self.addCleanup(saver.stop)
        with mock.patch.object(Brain, "check"), mock.patch.object(Brain, "warm_up"), \
                mock.patch.object(assistant_module.VoiceProfile, "load", return_value=VoiceProfile()):
            self.a = assistant_module.Assistant(make_config(**self.cfg_overrides),
                                                on_event=lambda kind, data: self.events.append((kind, data)),
                                                log=lambda *parts: None, voice=False, speak=False)
        brain = mock.MagicMock(spec=Brain)
        brain.model = self.a.cfg["llm_model"]
        brain.ask.side_effect = lambda text: f"(the AI answers: {text})"
        brain.installed_models.return_value = [dict(m) for m in MODELS]
        brain.capabilities.return_value = ["completion", "tools"]
        self.a.brain = brain
        self.tool_calls = []
        self.a.toolbox.run = self._run_tool

    def _run_tool(self, name, args):
        self.tool_calls.append((name, args))
        return f"ran {name}"

    def events_of(self, kind):
        return [data for k, data in self.events if k == kind]

    def last_reply(self):
        return [d for d in self.events_of("message") if d["role"] == "assistant"][-1]


def answer_when_asked(assistant, answer, timeout=5):
    """Answer the next permission question from another thread, like someone typing in the chat.
    Returns the thread and a dict that gets what answer_confirm_text returned."""
    result = {}

    def run():
        done = threading.Event()
        for _ in range(int(timeout / 0.01)):
            if assistant.pending_confirm:
                result["accepted"] = assistant.answer_confirm_text(answer)
                done.set()
                return
            done.wait(0.01)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread, result
