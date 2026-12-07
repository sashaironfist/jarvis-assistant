"""Holograms: cleaning up what the AI designs, reading it as it streams in, and view commands."""

import io
import json
import random
import unittest
import urllib.error
from unittest import mock

from jarvis.hologram import (EXAMPLES, SCHEMA, Holograms, PartStream, design_prompt, edit_prompt, hologram_model,
                             parse_view, stream_model)
from jarvis.assembly import assemble
from tests.helpers import FakeDisplay, make_config


class Streaming(unittest.TestCase):
    tricky = {"n": 'weird } { " \\ name ]', "s": "box", "on": "body", "at": "top", "size": [1, 1, 1]}
    parts = EXAMPLES[0][1]["parts"]

    def text(self):
        return json.dumps({"title": 'A "quoted" lamp', "parts": self.parts + [self.tricky],
                           "notes": [{"n": "not a part"}]})

    def test_whole_answer_at_once(self):
        stream = PartStream()
        parts = stream.feed(self.text())
        self.assertEqual(len(parts), len(self.parts) + 1)
        self.assertEqual(parts[-1]["n"], self.tricky["n"])
        self.assertEqual(stream.title, 'A "quoted" lamp')

    def test_any_chunk_sizes(self):
        text, rng = self.text(), random.Random(1)
        for _ in range(200):
            stream, parts, i = PartStream(), [], 0
            while i < len(text):
                n = rng.randint(1, 12)
                parts += stream.feed(text[i:i + n])
                i += n
            self.assertEqual([p["n"] for p in parts], [p["n"] for p in self.parts] + [self.tricky["n"]])
            self.assertEqual(stream.title, 'A "quoted" lamp')

    def test_nothing_before_the_parts_list(self):
        self.assertEqual(PartStream().feed('{"title": "Fan", "par'), [])


class Prompts(unittest.TestCase):
    def test_every_example_assembles_and_uses_only_known_fields(self):
        fields = set(SCHEMA["properties"]["parts"]["items"]["properties"])
        for request, design in EXAMPLES:
            with self.subTest(example=request):
                self.assertTrue(design["plan"])
                for part in design["parts"]:
                    self.assertLessEqual(set(part), fields, part["n"])
                    self.assertTrue(part["on"] or part is design["parts"][0], f"{part['n']} isn't attached")
                names = [p["n"] for p in design["parts"]]
                for part in design["parts"][1:]:
                    self.assertIn(part["on"], names[:names.index(part["n"])], f"{part['n']} is on a later part")
                self.assertGreaterEqual(len(assemble(design["parts"])), len(design["parts"]))

    def test_design_prompt_shows_the_examples_then_asks(self):
        messages = design_prompt("a theme park")
        self.assertEqual(messages[0]["role"], "system")
        self.assertIn('"plan"', messages[0]["content"])
        self.assertEqual(len(messages), 2 + 2 * len(EXAMPLES))
        self.assertEqual(messages[-1], {"role": "user", "content": "Build: a theme park"})

    def test_edit_prompt_shows_the_current_design(self):
        spec = {"title": "Van", "parts": [], "design": [{"n": "body", "s": "box", "size": [200, 110, 520]}]}
        last = edit_prompt(spec, "make it red")[-1]["content"]
        self.assertIn('"n":"body"', last)
        self.assertIn("Change: make it red", last)


class Model(unittest.TestCase):
    def test_hologram_model_setting(self):
        self.assertEqual(hologram_model({"llm_model": "chat", "hologram_model": "big"}), "big")
        self.assertEqual(hologram_model({"llm_model": "chat", "hologram_model": ""}), "chat")
        self.assertEqual(hologram_model({"llm_model": "chat"}), "chat")

    def test_missing_hologram_model_falls_back_to_the_chat_model(self):
        answer = json.dumps({"title": "Box", "plan": "one box",
                             "parts": [{"n": "body", "s": "box", "on": "", "at": "center",
                                        "size": [10, 10, 10], "c": "cyan"}]})
        reply = io.BytesIO(json.dumps({"message": {"content": answer}, "done": True}).encode() + b"\n")
        asked = []

        def urlopen(req, timeout):
            model = json.loads(req.data)["model"]
            asked.append(model)
            if model == "big":
                raise urllib.error.HTTPError(req.full_url, 404, "model not found", {}, None)
            return reply

        cfg = {"llm_model": "chat", "hologram_model": "big", "ollama_url": "http://localhost:11434"}
        with mock.patch("urllib.request.urlopen", urlopen):
            spec = stream_model(cfg, design_prompt("a box"), lambda part: None)
        self.assertEqual(asked, ["big", "chat"])
        self.assertEqual(spec["title"], "Box")
        self.assertEqual(len(spec["parts"]), 1)


class Progress(unittest.TestCase):
    def test_reports_loading_planning_then_building_with_the_plan(self):
        answer = json.dumps({"title": "Box", "plan": "One plain box.",
                             "parts": [{"n": "body", "s": "box", "on": "", "at": "center",
                                        "size": [10, 10, 10], "c": "cyan"}]})
        lines = [json.dumps({"message": {"content": answer[i:i + 7]}}) for i in range(0, len(answer), 7)]
        reply = io.BytesIO(("\n".join(lines) + "\n" + json.dumps({"done": True}) + "\n").encode())
        seen = []
        cfg = {"llm_model": "chat", "hologram_model": "", "ollama_url": "http://localhost:11434"}
        with mock.patch("urllib.request.urlopen", lambda req, timeout: reply):
            stream_model(cfg, design_prompt("a box"), lambda part: None, on_progress=seen.append)
        phases = [s["phase"] for s in seen]
        self.assertEqual(sorted(set(phases), key=phases.index), ["loading", "planning", "building"])
        self.assertEqual(seen[-1]["plan"], "One plain box.")

    def test_plan_is_read_while_it_is_still_being_written(self):
        stream = PartStream()
        stream.feed('{"title": "Fan", "plan": "A base, a \\"pole\\" and bla')
        self.assertEqual(stream.plan, 'A base, a "pole" and bla')


class ParseView(unittest.TestCase):
    def test_view_commands(self):
        cases = {
            "Explode it!": ("explode", None), "take it apart": ("explode", None),
            "put it back together": ("assemble", None), "reassemble": ("assemble", None),
            "spin it": ("spin", True), "stop spinning": ("spin", False), "hold still": ("spin", False),
            "reset the view": ("reset", None), "centre": ("reset", None),
            "wireframe": ("wireframe", True), "solid": ("wireframe", False),
            "close the hologram": ("close", None),
            "turn it blue": ("theme", "blue"), "make it orange": ("theme", "gold"), "gold": ("theme", "gold"),
            "focus on the left wing": ("focus", "left wing"), "zoom in on its handle": ("focus", "handle"),
            "close in on the propeller": ("focus", "propeller"),
            "zoom out": ("focus", None), "show me everything": ("focus", None), "unfocus": ("focus", None),
        }
        for text, view in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_view(text), view)

    def test_model_edits_are_not_view_commands(self):
        for text in ["make the base bigger", "add a second propeller",
                     "make the wings longer and add a tail fin to the back of it"]:
            with self.subTest(text=text):
                self.assertIsNone(parse_view(text))


class Handle(unittest.TestCase):
    def setUp(self):
        self.display = FakeDisplay()
        self.holograms = Holograms(make_config(), self.display, announce=lambda text: None, log=lambda *a: None)

    def change(self, text):
        return self.holograms.handle("change", text)

    def test_needs_a_hologram(self):
        self.assertEqual(self.change("explode it"), "Error: there's no hologram showing. Ask me to make one first.")
        self.assertEqual(self.change("close the hologram"), "Hologram closed.")
        self.assertEqual(self.change("add a second propeller"),
                         "Error: there's no hologram to change yet. Ask me to make one first.")

    def test_view_replies(self):
        self.display.opened = True
        cases = {"explode it": "Exploded view.", "assemble": "Reassembled.", "reset the view": "View reset.",
                 "make it red": "Switching to red.", "wireframe": "Wireframe.", "solid": "Solid view.",
                 "spin it": "Spinning.", "stop spinning": "Holding still."}
        for text, reply in cases.items():
            with self.subTest(text=text):
                self.assertEqual(self.change(text), reply)

    def test_focus(self):
        self.display.opened = True
        self.assertEqual(self.change("focus on the propeller"), "Focusing on the Propeller.")
        self.assertEqual(self.display.calls[-1], ("view", "focus", "propeller"))
        self.assertEqual(self.change("focus on the tail"), "I can't find a part called tail.")
        self.assertEqual(self.change("zoom out"), "Showing the whole model.")

    def build(self, hologram_model):
        """Make a hologram with fake Ollama calls; returns the order of loads, unloads and designs."""
        events = []
        self.holograms.display = mock.Mock()  # the real window's begin/add_part/finish
        self.holograms.cfg.update(llm_model="chat", hologram_model=hologram_model)
        fake_design = lambda cfg, *a, **k: events.append("design") or {"title": "Fan", "parts": [{"n": "x"}]}
        with mock.patch("jarvis.hologram.stream_model", fake_design), \
             mock.patch("jarvis.hologram.set_loaded", lambda cfg, m, k: events.append((m, k))), \
             mock.patch("threading.Thread", lambda target, args, daemon: mock.Mock(start=lambda: target(*args))):
            self.holograms._build("a fan", [], None)
        return events

    def test_a_separate_hologram_model_takes_turns_with_the_chat_model(self):
        self.assertEqual(self.build("big"), [("chat", 0), "design", ("chat", "60m")])

    def test_the_chat_model_stays_when_it_designs_too(self):
        self.assertEqual(self.build(""), ["design"])


if __name__ == "__main__":
    unittest.main()
