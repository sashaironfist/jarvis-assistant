"""Holograms: cleaning up what the AI designs, reading it as it streams in, and view commands."""

import json
import random
import unittest

from jarvis.hologram import EXAMPLE, Holograms, PartStream, clean_part, parse_view
from tests.helpers import FakeDisplay, make_config


class CleanPart(unittest.TestCase):
    def test_unknown_shapes_are_dropped(self):
        for part in [{"s": "pyramid"}, {"n": "no shape"}, "box", None, 42]:
            with self.subTest(part=part):
                self.assertIsNone(clean_part(part))

    def test_defaults(self):
        self.assertEqual(clean_part({"s": "box"}), {"n": "box", "s": "box", "p": [0, 0.5, 0], "d": [0.3, 0.3, 0.3],
                                                    "r": [0, 0, 0], "c": "primary"})

    def test_limits(self):
        part = clean_part({"n": "x" * 100, "s": "sphere", "p": [100, -100, 1.23456], "d": [0, 50],
                           "r": [720], "c": "neon"})
        self.assertEqual(part["n"], "x" * 40)
        self.assertEqual(part["p"], [10, -10, 1.235])
        self.assertEqual(part["d"], [0.01, 10, 0.3])
        self.assertEqual(part["r"], [360, 0, 0])
        self.assertEqual(part["c"], "primary")

    def test_bad_numbers_fall_back(self):
        self.assertEqual(clean_part({"s": "box", "p": ["left", 1, 2]})["p"], [0, 0.5, 0])
        self.assertEqual(clean_part({"s": "box", "c": "glow"})["c"], "glow")

    def test_the_example_is_valid(self):
        for part in EXAMPLE["parts"]:
            with self.subTest(part=part["n"]):
                self.assertIsNotNone(clean_part(part))


class Streaming(unittest.TestCase):
    tricky = {"n": 'weird } { " \\ name ]', "s": "box", "p": [0, 0, 0], "d": [1, 1, 1]}

    def text(self):
        return json.dumps({"title": 'A "quoted" lamp', "parts": EXAMPLE["parts"] + [self.tricky],
                           "notes": [{"n": "not a part"}]})

    def test_whole_answer_at_once(self):
        stream = PartStream()
        parts = stream.feed(self.text())
        self.assertEqual(len(parts), len(EXAMPLE["parts"]) + 1)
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
            self.assertEqual([p["n"] for p in parts], [p["n"] for p in EXAMPLE["parts"]] + [self.tricky["n"]])
            self.assertEqual(stream.title, 'A "quoted" lamp')

    def test_nothing_before_the_parts_list(self):
        self.assertEqual(PartStream().feed('{"title": "Fan", "par'), [])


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


if __name__ == "__main__":
    unittest.main()
