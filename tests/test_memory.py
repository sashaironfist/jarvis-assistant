"""What Jarvis remembers about you. Uses a temporary file: your real profile/memory.json is never touched."""

import tempfile
import unittest
from pathlib import Path

from jarvis.memory import Memory, MAX_FACTS


class Remembering(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "memory.json"
        self.mem = Memory(self.path)

    def test_facts_are_kept_between_sessions(self):
        self.mem.add("The user is vegetarian.")
        self.assertEqual([f["text"] for f in Memory(self.path).facts], ["The user is vegetarian"])

    def test_updates_and_repeats(self):
        self.mem.add("The user lives in Leeds")
        self.mem.add("The user likes jazz")
        self.mem.add("The user likes rock")           # both can be true: kept
        self.mem.add("The user likes jazz.")          # said again: not doubled
        self.mem.add("The user lives in York", replaces="lives in Leeds")
        self.assertEqual([f["text"] for f in self.mem.facts],
                         ["The user likes rock", "The user likes jazz", "The user lives in York"])

    def test_forgetting(self):
        for fact in ("The user works as a nurse", "The user likes jazz", "The user's sister is Mia"):
            self.mem.add(fact)
        self.assertEqual(self.mem.forget("my job as a nurse"), ["The user works as a nurse"])
        self.assertEqual(self.mem.forget("bagpipes"), [])
        self.assertEqual(len(self.mem.forget("everything")), 2)
        self.assertEqual(Memory(self.path).facts, [])

    def test_only_so_many_facts(self):
        for i in range(MAX_FACTS + 5):
            self.mem.add(f"Fact number {i} is {'x' * i}")
        self.assertEqual(len(self.mem.facts), MAX_FACTS)

    def test_in_the_instructions(self):
        self.assertEqual(self.mem.prompt_lines(), [])
        self.mem.add("The user is called Sam")
        self.assertIn("- The user is called Sam", self.mem.prompt_lines())

    def test_a_broken_file_is_ignored(self):
        self.path.write_text("{not json", encoding="utf-8")
        self.assertEqual(Memory(self.path).facts, [])


if __name__ == "__main__":
    unittest.main()
