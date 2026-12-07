"""Slash commands (/help, /model, /voice...), run through a real Assistant with a fake brain."""

import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jarvis import __version__, slash
from jarvis.config import ROOT
from jarvis.slash import SPOKEN_HELP, Reply, _pick
from tests.helpers import AssistantTestCase, FakeDisplay, FakeMouth


class Pick(unittest.TestCase):
    names = ["gemma4:e4b", "gemma4:e2b", "llama3.2:latest", "qwen3:8b"]

    def test_exact_name_and_latest_tag(self):
        self.assertEqual(_pick("gemma4:e2b", self.names), ("gemma4:e2b", []))
        self.assertEqual(_pick("LLAMA3.2", self.names), ("llama3.2:latest", []))

    def test_unique_start_or_word(self):
        self.assertEqual(_pick("qwen", self.names), ("qwen3:8b", []))
        self.assertEqual(_pick("e2b", self.names), ("gemma4:e2b", []))

    def test_ambiguous_and_missing(self):
        self.assertEqual(_pick("gemma", self.names), (None, ["gemma4:e4b", "gemma4:e2b"]))
        self.assertEqual(_pick("mistral", self.names), (None, []))


class ReplyText(unittest.TestCase):
    def test_full_text_lines_up_sections(self):
        r = Reply("Intro.", sections=[{"title": "Things", "items": [("/a", "first"), ("/longer", "second"), ("/x", "")]}])
        self.assertEqual(r.full_text, "Intro.\n\nThings\n  /a       first\n  /longer  second\n  /x")
        self.assertEqual(str(r), r.full_text)

    def test_spoken(self):
        self.assertEqual(Reply("Shown.").spoken, "Shown.")
        self.assertEqual(Reply("Shown.", say="Said.").spoken, "Said.")


class Catalog(AssistantTestCase):
    def test_names_and_aliases_are_unique(self):
        names = [n for c in self.a.slash.catalog() for n in [c["name"], *c["aliases"]]]
        self.assertEqual(len(names), len(set(names)), "two commands share a name or alias")
        self.assertEqual(len(self.a.slash.lookup), len(names))

    def test_every_command_is_described(self):
        for c in self.a.slash.catalog():
            with self.subTest(command=c["name"]):
                self.assertTrue(c["desc"])
                self.assertRegex(c["name"], r"^[a-z]+$")

    def test_every_command_is_in_the_readme(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for c in self.a.slash.catalog():
            with self.subTest(command=c["name"]):
                self.assertRegex(readme, rf"`/{c['name']}\b")


class Help(AssistantTestCase):
    def test_help_lists_everything(self):
        r = self.a.slash.handle("/help")
        self.assertTrue(r.text.startswith("Here's what I can do."))
        self.assertEqual(r.say, SPOKEN_HELP)
        titles = [s["title"] for s in r.sections]
        self.assertEqual(titles, ["Slash commands (type these)", "Instant phrases (say or type them)",
                                  "While a hologram is open", "Or just ask (the AI handles these)", "Protocols"])
        listed = [left.split()[0] for left, _ in r.sections[0]["items"]]
        self.assertEqual(listed, ["/" + c["name"] for c in self.a.slash.catalog()])
        self.assertEqual([left for left, _ in r.sections[4]["items"]], ["house party protocol", "lockdown protocol"])
        self.assertIn('open app Spotify, says "Let\'s get this party started."', r.sections[4]["items"][0][1])

    def test_other_ways_to_ask_for_help(self):
        help_text = self.a.slash.handle("/help").full_text
        for text in ["/", "/?", "/commands", "/HELP", "  /help  "]:
            with self.subTest(text=text):
                self.assertEqual(self.a.slash.handle(text).full_text, help_text)

    def test_no_protocols_section_without_protocols(self):
        self.a.cfg["protocols"] = {}
        titles = [s["title"] for s in self.a.slash.handle("/help").sections]
        self.assertNotIn("Protocols", titles)

    def test_help_on_a_command(self):
        self.assertEqual(self.a.slash.handle("/help model").text,
                         "/model [name]: Show or switch the AI model (any Ollama model that can use tools) (also /ai).")
        self.assertEqual(self.a.slash.handle("/help /speed").text, "/speed [-10 to 10]: How fast I talk.")

    def test_help_topics(self):
        self.assertEqual(self.a.slash.handle("/help diagnostics").sections[0]["title"], "Diagnostics")
        self.assertEqual(self.a.slash.handle("/help holograms").sections[1]["items"][0][0], "/hologram [what to make]")
        self.assertEqual(self.a.slash.handle("/help protocols").sections[0]["title"], "Protocols")
        self.assertTrue(self.a.slash.handle("/help banana").text.startswith("No help on “banana”."))


class UnknownCommands(AssistantTestCase):
    def test_not_a_slash_command(self):
        for text in ["hello", "what is 2/3", ""]:
            with self.subTest(text=text):
                self.assertIsNone(self.a.slash.handle(text))

    def test_typo_gets_a_suggestion(self):
        self.assertEqual(self.a.slash.handle("/hel").text, "I don't know /hel. Did you mean /help? Type /help to see them all.")
        self.assertEqual(self.a.slash.handle("/modle").text,
                         "I don't know /modle. Did you mean /model? Type /help to see them all.")

    def test_unknown(self):
        self.assertEqual(self.a.slash.handle("/xyzzy").text, "I don't know /xyzzy. Type /help to see them all.")

    def test_a_failing_command_reports_instead_of_crashing(self):
        self.a.brain.installed_models.side_effect = RuntimeError("Ollama is down")
        self.assertEqual(self.a.slash.handle("/model").text, "Error: /model didn't work: Ollama is down")


class Model(AssistantTestCase):
    def test_lists_models(self):
        r = self.a.slash.handle("/model")
        self.assertEqual(r.text, "I'm using gemma4:e4b.")
        self.assertIn(("gemma4:e4b", "8B · in use"), r.sections[0]["items"])
        self.assertIn(("qwen3:8b", "8B"), r.sections[0]["items"])
        self.assertEqual(self.a.slash.handle("/ai").text, r.text)

    def test_ambiguous_missing_and_current(self):
        self.assertEqual(self.a.slash.handle("/model gemma4").text, "Which one? gemma4:e4b, gemma4:e2b.")
        self.assertTrue(self.a.slash.handle("/model mistral").text.startswith("“mistral” isn't downloaded."))
        self.assertEqual(self.a.slash.handle("/model gemma4:e4b").text, "I'm already using gemma4:e4b.")
        self.a.brain.switch_model.assert_not_called()

    def test_refuses_models_that_cannot_use_tools(self):
        self.a.brain.capabilities.return_value = ["completion"]
        r = self.a.slash.handle("/model llama3.2")
        self.assertIn("can't use tools", r.text)
        self.a.brain.switch_model.assert_not_called()
        self.assertEqual(self.a.cfg["llm_model"], "gemma4:e4b")

    def test_switches(self):
        r = self.a.slash.handle("/model qwen")
        self.assertTrue(r.text.startswith("Switched to qwen3:8b."))
        self.a.brain.switch_model.assert_called_once_with("qwen3:8b")
        self.assertEqual(self.a.cfg["llm_model"], "qwen3:8b")
        self.assertIn({"llm_model": "qwen3:8b"}, self.events_of("settings"))

    def test_switches_when_capabilities_are_unknown(self):
        self.a.brain.capabilities.return_value = None
        self.a.slash.handle("/model e2b")
        self.a.brain.switch_model.assert_called_once_with("gemma4:e2b")


class Voice(AssistantTestCase):
    def test_without_speech(self):
        self.assertIn("not speaking right now", self.a.slash.handle("/voice").text)

    def test_list_and_switch(self):
        self.a.mouth = mouth = FakeMouth()
        r = self.a.slash.handle("/voice")
        self.assertEqual(r.text, "My voice: Alan (British).")
        self.assertEqual(self.a.slash.handle("/voice british").text, "Which one? Alan (British), Obadiah (British).")
        r = self.a.slash.handle("/voice obadiah")
        self.assertEqual(r.text, "Voice changed to Obadiah (British). How do I sound?")
        self.assertTrue(r.speak)
        self.assertEqual((self.a.cfg["tts_engine"], self.a.cfg["piper_voice"], self.a.cfg["piper_speaker"]),
                         ("piper", "en_GB-semaine-medium", "obadiah"))
        self.assertEqual(mouth.reloads, 1)
        self.a.slash.handle("/voice george")
        self.assertEqual((self.a.cfg["tts_engine"], self.a.cfg["windows_voice"]), ("windows", "Microsoft George"))
        self.assertTrue(self.a.slash.handle("/voice zelda").text.startswith("No voice called “zelda”."))


class Settings(AssistantTestCase):
    def test_speed(self):
        self.assertEqual(self.a.slash.handle("/speed").text, "Speaking speed is +0. Set it with /speed -10 to 10.")
        self.assertEqual(self.a.slash.handle("/speed 15").text, "Speed set to +10. Like this?")
        self.assertEqual(self.a.cfg["speech_rate"], 10)
        self.a.slash.handle("/speed -3")
        self.assertEqual(self.a.cfg["speech_rate"], -3)
        self.assertTrue(self.a.slash.handle("/speed fast").text.startswith("Give me a number"))
        self.assertEqual(self.a.cfg["speech_rate"], -3)

    def test_momentum(self):
        self.assertTrue(self.a.slash.handle("/momentum").text.startswith("Hologram momentum is 70%."))
        display = FakeDisplay()
        self.a.attach_display(display)
        self.assertEqual(self.a.slash.handle("/momentum 200").text, "Hologram momentum set to 150%.")
        self.assertEqual(self.a.cfg["hologram_momentum"], 1.5)
        self.assertEqual(display.calls[-1], ("momentum", 1.5))
        self.assertEqual(self.a.slash.handle("/momentum 0").text, "Holograms now stop when you let go.")
        self.a.slash.handle("/momentum 50%")
        self.assertEqual(self.a.cfg["hologram_momentum"], 0.5)
        self.assertTrue(self.a.slash.handle("/momentum lots").text.startswith("Give me a percentage"))

    def test_on_off_switches(self):
        self.assertEqual(self.a.slash.handle("/speak").text,
                         "Speaking replies to typed messages is off. Change it with /speak on or off.")
        self.assertEqual(self.a.slash.handle("/speak on").text, "I'll read my replies out loud.")
        self.assertTrue(self.a.cfg["speak_typed_replies"])
        self.assertIn({"speak_typed_replies": True}, self.events_of("settings"))
        self.a.slash.handle("/confirm off")
        self.assertFalse(self.a.cfg["confirm_commands"])
        self.assertEqual(self.a.slash.handle("/confirm maybe").text, "Say on or off, like /confirm on.")
        self.assertFalse(self.a.cfg["confirm_commands"])

    def test_memory(self):
        from jarvis.memory import Memory
        with tempfile.TemporaryDirectory() as tmp:
            self.a.toolbox.memory = Memory(Path(tmp) / "memory.json")
            self.assertIn("don't remember anything", self.a.slash.handle("/memory").text)
            self.a.toolbox.memory.add("The user likes jazz")
            r = self.a.slash.handle("/memory")
            self.assertEqual(r.sections[0]["items"][0][0], "The user likes jazz")
            self.assertEqual(self.a.slash.handle("/memory forget jazz").text, "Forgotten: The user likes jazz.")

    def test_update(self):
        from jarvis import updates
        info = {"available": True, "current": "0.3.0", "latest": "0.4.0", "summary": "Faster", "can_install": True,
                "page": "https://github.com/x"}
        with mock.patch.object(updates, "check", return_value=info):
            self.assertIn("Type /update now", self.a.slash.handle("/update").text)
        with mock.patch.object(updates, "check", return_value=dict(info, available=False)):
            self.assertEqual(self.a.slash.handle("/update").text, "You have the newest version (0.3.0).")
        with mock.patch.object(updates, "install", return_value=(True, "Updated.")) as install:
            self.assertEqual(self.a.slash.handle("/update now").text, "Updated.")
            install.assert_called_once()

    def test_effort(self):
        self.assertIn("Effort is normal", self.a.slash.handle("/effort").text)
        self.assertTrue(self.a.slash.handle("/effort thorough").text.startswith("Thorough answers"))
        self.assertEqual(self.a.cfg["effort"], "thorough")
        self.assertIn({"effort": "thorough"}, self.events_of("settings"))
        self.assertIn("Pick quick, normal or thorough", self.a.slash.handle("/effort max").text)
        self.assertEqual(self.a.cfg["effort"], "thorough")

    def test_speech_models(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("small.en", "tiny.en", "half-downloaded"):
                (Path(tmp) / "whisper" / name).mkdir(parents=True)
            for name in ("small.en", "tiny.en"):
                (Path(tmp) / "whisper" / name / "model.bin").write_bytes(b"")
            with mock.patch.object(slash, "MODELS_DIR", Path(tmp)):
                r = self.a.slash.handle("/speech")
                self.assertEqual(r.text, "Speech recognition: small.en.")
                self.assertEqual(r.sections[0]["items"], [("/speech small.en", "accurate, best for accents · in use"),
                                                          ("/speech tiny.en", "fastest")])
                self.assertIn("no microphone", self.a.slash.handle("/speech tiny").text)

    def test_settings_and_window_only_commands(self):
        self.assertIn("in the Jarvis window", self.a.slash.handle("/settings").text)
        self.assertIn("need the Jarvis window", self.a.slash.handle("/hologram").text)
        self.a.attach_display(FakeDisplay())
        self.assertEqual(self.a.slash.handle("/settings").ui, "open_settings")


class Hologram(AssistantTestCase):
    def test_opens_the_projector(self):
        display = FakeDisplay()
        self.a.attach_display(display)
        self.assertEqual(self.a.slash.handle("/holo").text, "Projector open. Try /hologram a sports car.")
        self.assertEqual(display.calls, [("open",)])

    def test_shows_the_last_model(self):
        display = FakeDisplay()
        self.a.attach_display(display)
        self.a.holograms.spec = {"title": "Desk fan", "parts": []}
        self.assertEqual(self.a.slash.handle("/hologram").text, "Projecting Desk fan.")
        self.assertEqual(display.calls, [("show", "Desk fan")])

    def test_makes_one(self):
        self.a.attach_display(FakeDisplay())
        with mock.patch.object(self.a, "hologram", return_value="Fabricating a hologram of a sports car.") as make:
            self.assertEqual(self.a.slash.handle("/hologram a sports car").text, "Fabricating a hologram of a sports car.")
        make.assert_called_once_with("make", "a sports car")


class Tools(AssistantTestCase):
    def test_diag(self):
        cases = {"/diag": "light", "/diag quick": "light", "/diag deep": "deep", "/diagnostics sfc": "sfc",
                 "/diag DISM": "dism", "/diag chkdsk": "disk", "/diag internet": "network"}
        for text, kind in cases.items():
            with self.subTest(text=text):
                self.tool_calls.clear()
                self.a.slash.handle(text)
                self.assertEqual(self.tool_calls, [("diagnostics_scan", {"kind": kind})])

    def test_diag_status_and_typos(self):
        self.assertEqual(self.a.slash.handle("/diag status").text, "No diagnostics are running.")
        self.assertTrue(self.a.slash.handle("/diag wibble").text.startswith("Try /diag light"))
        self.assertEqual(self.tool_calls, [])

    def test_status(self):
        cases = {"/status": "overview", "/status cpu": "top_cpu", "/status RAM": "top_memory",
                 "/status drives": "storage", "/status battery": "battery"}
        for text, what in cases.items():
            with self.subTest(text=text):
                self.tool_calls.clear()
                self.a.slash.handle(text)
                self.assertEqual(self.tool_calls, [("system_status", {"what": what})])
        self.assertTrue(self.a.slash.handle("/status nonsense").text.startswith("Try /status"))

    def test_protocols(self):
        self.assertEqual([left for left, _ in self.a.slash.handle("/protocols").sections[0]["items"]],
                         ["house party", "lockdown"])
        self.a.slash.handle("/protocol house party")
        self.assertEqual(self.tool_calls, [("run_protocol", {"name": "house party"})])
        self.a.cfg["protocols"] = {}
        self.assertTrue(self.a.slash.handle("/protocol").text.startswith("No protocols yet."))

    def test_notes(self):
        self.assertTrue(self.a.slash.handle("/note").text.startswith("What should I note?"))
        self.a.slash.handle("/note the wifi password is on the router")
        self.a.slash.handle("/notes")
        self.assertEqual(self.tool_calls, [("take_note", {"text": "the wifi password is on the router"}),
                                           ("read_notes", {})])

    def test_mic_without_a_microphone(self):
        self.assertEqual(self.a.slash.handle("/mute").text, "There's no microphone in use.")
        self.assertEqual(self.a.slash.handle("/unmute").text, "There's no microphone in use.")


class Conversation(AssistantTestCase):
    def test_new(self):
        r = self.a.slash.handle("/clear")
        self.assertEqual(r.ui, "clear_chat")
        self.a.brain.reset.assert_called_once()

    def test_version(self):
        r = self.a.slash.handle("/about")
        self.assertEqual(r.text, f"Jarvis {__version__}.")
        self.assertRegex(__version__, r"^\d+\.\d+\.\d+$")
        self.assertEqual(dict(r.sections[0]["items"])["AI model"], "gemma4:e4b")

    def test_restart_and_quit_from_the_terminal(self):
        self.assertEqual(self.a.slash.handle("/restart").text, "From the terminal I can't restart myself: just start me again.")
        self.assertEqual(self.a.slash.handle("/quit").text, "Error: I can't close myself from here.")


class Docs(unittest.TestCase):
    def test_help_label_examples_are_real_commands(self):
        """Every /command mentioned in the instant phrase list or topic help exists."""
        source = (ROOT / "jarvis" / "slash.py").read_text(encoding="utf-8")
        names = {fn.slash["name"] for fn in vars(slash.Slash).values() if hasattr(fn, "slash")}
        aliases = {a for fn in vars(slash.Slash).values() if hasattr(fn, "slash") for a in fn.slash["aliases"]}
        for used in set(re.findall(r"[\s“(\"']/([a-z]+)\b", source)):
            with self.subTest(command=used):
                self.assertIn(used, names | aliases)


if __name__ == "__main__":
    unittest.main()
