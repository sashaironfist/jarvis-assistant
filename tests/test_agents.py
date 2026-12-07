"""Helper agents: Hermes first (on this PC), Claude only if Hermes can't, and always asking first.
Nothing real runs: the programs are never started."""

import subprocess
import unittest
from unittest import mock

from jarvis import agents
from jarvis.tools import Toolbox
from tests.helpers import make_config
from tests.test_assistant import RecordingHost


class GaveUp(unittest.TestCase):
    def test_spots_a_short_refusal(self):
        for text in ["I can't access the internet from here.", "I was unable to complete this task.", "",
                     "Sorry, I couldn't find that file."]:
            with self.subTest(text=text):
                self.assertTrue(agents.gave_up(text))

    def test_a_real_answer_is_not_giving_up(self):
        self.assertFalse(agents.gave_up("Here's your 3-day plan for Rome:\n1. Colosseum..."))
        long_answer = "Done. " + "Detail. " * 100 + "I can't promise the prices won't change."
        self.assertFalse(agents.gave_up(long_answer))


class Running(unittest.TestCase):
    def done(self, code, out):
        return subprocess.CompletedProcess([], code, stdout=out, stderr="")

    @mock.patch("jarvis.agents.find_program", return_value="hermes.exe")
    @mock.patch("jarvis.agents.subprocess.run")
    def test_hermes_one_shot(self, run, _):
        run.return_value = self.done(0, "The answer.\n")
        self.assertEqual(agents.ask_hermes("plan my week", model="gemma4-e4b-64k"), (True, "The answer."))
        self.assertEqual(run.call_args.args[0], ["hermes.exe", "-z", "plan my week", "-m", "gemma4-e4b-64k"])

    @mock.patch("jarvis.agents.find_program", return_value="hermes.exe")
    @mock.patch("jarvis.agents.subprocess.run")
    def test_hermes_failing_or_giving_up(self, run, _):
        run.return_value = self.done(2, "Partial work")
        self.assertFalse(agents.ask_hermes("x")[0])
        run.return_value = self.done(0, "I'm unable to complete this task.")
        self.assertFalse(agents.ask_hermes("x")[0])
        run.side_effect = subprocess.TimeoutExpired("hermes", 1)
        self.assertEqual(agents.ask_hermes("x", minutes=1)[0], False)

    @mock.patch("jarvis.agents.find_program", return_value="claude.cmd")
    @mock.patch("jarvis.agents.subprocess.run")
    def test_claude_one_shot(self, run, _):
        run.return_value = self.done(0, "Claude's answer")
        self.assertEqual(agents.ask_claude("x"), (True, "Claude's answer"))
        self.assertEqual(run.call_args.args[0][:3], ["claude.cmd", "-p", "x"])


@mock.patch("jarvis.agents.find_program", side_effect=lambda name: f"{name}.exe")
class HandOff(unittest.TestCase):
    def toolbox(self, answer=True, **settings):
        host = RecordingHost(answer)
        return Toolbox(make_config(**settings), host), host

    def test_hermes_does_it(self, _):
        toolbox, host = self.toolbox()
        with mock.patch("jarvis.agents.ask_hermes", return_value=(True, "Done!")) as hermes, \
                mock.patch("jarvis.agents.ask_claude") as claude:
            self.assertIn("Done!", toolbox.run("hand_off", {"task": "plan a trip"}))
        hermes.assert_called_once()
        claude.assert_not_called()
        self.assertEqual(len(host.questions), 1)

    def test_claude_takes_over_when_hermes_cant(self, _):
        toolbox, host = self.toolbox()
        with mock.patch("jarvis.agents.ask_hermes", return_value=(False, "I can't do that.")), \
                mock.patch("jarvis.agents.ask_claude", return_value=(True, "Claude did it")) as claude:
            self.assertIn("Claude did it", toolbox.run("hand_off", {"task": "plan a trip"}))
        claude.assert_called_once()
        self.assertEqual(len(host.questions), 2)
        self.assertIn("Anthropic", host.questions[1])  # says the job leaves the PC

    def test_saying_no_runs_nothing(self, _):
        toolbox, host = self.toolbox(answer=False)
        with mock.patch("jarvis.agents.ask_hermes") as hermes, mock.patch("jarvis.agents.ask_claude") as claude:
            toolbox.run("hand_off", {"task": "plan a trip"})
        hermes.assert_not_called()
        claude.assert_not_called()

    def test_no_claude_when_the_fallback_is_off(self, _):
        toolbox, host = self.toolbox(claude_fallback=False)
        with mock.patch("jarvis.agents.ask_hermes", return_value=(False, "I can't.")), \
                mock.patch("jarvis.agents.ask_claude") as claude:
            self.assertTrue(toolbox.run("hand_off", {"task": "x"}).startswith("Error"))
        claude.assert_not_called()

    def test_turned_off(self, _):
        toolbox, host = self.toolbox(helper_agent=False)
        self.assertTrue(toolbox.run("hand_off", {"task": "x"}).startswith("Error"))
        self.assertEqual(host.questions, [])


if __name__ == "__main__":
    unittest.main()
