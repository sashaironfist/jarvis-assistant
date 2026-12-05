"""Permission answers: only a clear yes counts."""

import unittest

from jarvis.assistant import FORGET_PHRASES, matches, yes_or_no


class YesOrNo(unittest.TestCase):
    def check(self, expected, answers):
        for text in answers:
            with self.subTest(text=text):
                self.assertIs(yes_or_no(text), expected)

    def test_clear_yes(self):
        self.check(True, ["yes", "Yes please", "yeah, go ahead", "sure", "ok do it", "okay", "absolutely",
                          "confirm", "of course", "proceed", "yep", "Yes, no problem", "no worries, go for it"])

    def test_no(self):
        self.check(False, ["no", "No thanks", "nope", "nah", "cancel", "stop", "don't", "do not do that",
                           "never mind", "hold on", "wait", "yes... no, wait", "don’t"])

    def test_unclear_answers_are_not_a_yes(self):
        self.check(None, ["", "hmm", "what?", "maybe", "not sure", "hmm not sure", "I guess so", "yes I think so",
                          "probably yes", "I don’t know", "let me think", "perhaps"])


class Matches(unittest.TestCase):
    def test_forget_phrases(self):
        for text in ["start over", "Start over!", "okay, start over", "forget everything please"]:
            with self.subTest(text=text):
                self.assertTrue(matches(text, FORGET_PHRASES))

    def test_not_a_forget_phrase(self):
        for text in ["how do I start over the game", "never forget"]:
            with self.subTest(text=text):
                self.assertFalse(matches(text, FORGET_PHRASES))


if __name__ == "__main__":
    unittest.main()
