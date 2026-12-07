"""The AI's instructions: effort levels and reading irony. Ollama is faked."""

import json
import unittest
from unittest import mock

from jarvis.brain import Brain, EFFORT_LINES
from jarvis.config import DEFAULTS


class FakeTools:
    def schemas(self):
        return []


def brain(**settings):
    return Brain({**DEFAULTS, **settings}, FakeTools(), log=lambda *a: None)


class Effort(unittest.TestCase):
    def test_each_level_changes_the_instructions(self):
        for level, line in EFFORT_LINES.items():
            with self.subTest(level=level):
                self.assertIn(line, brain(effort=level).system_prompt())

    def test_unknown_level_falls_back_to_normal(self):
        self.assertIn(EFFORT_LINES["normal"], brain(effort="extreme").system_prompt())

    def test_only_thorough_lets_thinking_models_think(self):
        for level, thinks in (("quick", False), ("normal", False), ("thorough", True)):
            b = brain(effort=level)
            with mock.patch.object(b, "_request", return_value={"message": {}}) as request:
                b._chat([])
            with self.subTest(level=level):
                self.assertIs(request.call_args[0][2]["think"], thinks)


class Understanding(unittest.TestCase):
    def test_each_message_says_what_the_user_is_doing(self):
        b = brain()
        b.context = lambda: "the user is in: Error 0x80070005 (Settings)"
        with mock.patch.object(b, "_chat", return_value={"message": {"content": "That's access denied."}}):
            b.ask("what does this mean?")
        self.assertIn("Error 0x80070005", b.history[0]["content"])

    def test_files_go_with_the_message_then_shrink_to_a_note(self):
        from jarvis.attachments import Attachment
        b = brain()
        doc = Attachment("menu.txt", "text", 20, "Soup of the day: leek")
        pic = Attachment("cat.png", "picture", 100, images=[b"\xff\xd8jpeg"])
        sent = []
        with mock.patch.object(b, "_chat", side_effect=lambda msgs: sent.append(json.loads(json.dumps(msgs[-1])))
                               or {"message": {"content": "Leek soup, and a cat."}}):
            self.assertEqual(b.ask("what's this?", files=[doc, pic]), "Leek soup, and a cat.")
        self.assertIn("Soup of the day: leek", sent[0]["content"])
        self.assertEqual(len(sent[0]["images"]), 1)
        kept = b.history[0]
        self.assertNotIn("images", kept)
        self.assertNotIn("leek", kept["content"])
        self.assertIn("menu.txt", kept["content"])

    def test_thorough_uses_the_bigger_model_when_installed(self):
        b = brain(effort="thorough", smart_model="qwen3.5:9b", llm_model="gemma4:e4b")
        b._installed = {"qwen3.5:9b", "gemma4:e4b"}
        self.assertEqual(b.current_model(), "qwen3.5:9b")
        b._installed = {"gemma4:e4b"}
        self.assertEqual(b.current_model(), "gemma4:e4b")  # not installed: stay with the usual one
        self.assertEqual(brain(effort="normal").current_model(), DEFAULTS["llm_model"])

    def test_memory_is_in_the_instructions(self):
        class Tools(FakeTools):
            class memory:
                @staticmethod
                def prompt_lines():
                    return ["- The user is called Sam"]
        self.assertIn("The user is called Sam", Brain({**DEFAULTS}, Tools(), log=lambda *a: None).system_prompt())


class Tone(unittest.TestCase):
    def test_irony_and_sarcasm_are_covered(self):
        prompt = brain().system_prompt()
        self.assertIn("sarcastic", prompt)
        self.assertIn("Never act on a sarcastic order", prompt)


if __name__ == "__main__":
    unittest.main()
