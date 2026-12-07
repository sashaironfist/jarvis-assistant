"""Instant phrases: what each one does, and that ordinary requests still go to the AI."""

import unittest
from unittest import mock

from jarvis.commands import Commands, normalize


class Normalize(unittest.TestCase):
    def test_strips_wake_word_politeness_and_filler(self):
        self.assertEqual(normalize("Hey Jarvis, could you please run S.F.C. diag for me"), "run sfc diagnostics")
        self.assertEqual(normalize("JARVIS close yourself now thanks"), "close yourself")
        self.assertEqual(normalize("ok jarvis, just take a screenshot please"), "take a screenshot")

    def test_spelled_out_tool_names(self):
        self.assertEqual(normalize("D I S M scan"), "dism scan")
        self.assertEqual(normalize("s f c scannow"), "sfc scannow")
        self.assertEqual(normalize("run DSM"), "run dism")

    def test_custom_name(self):
        self.assertEqual(normalize("Friday, lock the computer", name="Friday"), "lock the computer")

    def test_nothing_left(self):
        self.assertEqual(normalize("Hey Jarvis!"), "")


class Phrases(unittest.TestCase):
    def setUp(self):
        self.toolbox = mock.MagicMock()
        self.toolbox.run.side_effect = lambda name, args: f"ran {name}"
        self.toolbox.diagnostics.status.return_value = None
        self.host = mock.MagicMock()
        self.host.hologram_open.return_value = False
        self.commands = Commands({"name": "Jarvis"}, self.toolbox, self.host)

    def tool_for(self, text):
        self.toolbox.run.reset_mock()
        result = self.commands.handle(text)
        self.assertIsNotNone(result, f"{text!r} should be an instant command")
        self.toolbox.run.assert_called_once()
        return self.toolbox.run.call_args.args

    def test_diagnostics(self):
        cases = {
            "light system diagnostics": "light", "quick diagnostics": "light", "Run diagnostics": "light",
            "deep system diagnostics": "deep", "full diagnostics": "deep",
            "run SFC diag": "sfc", "sfc scannow": "sfc", "run the system file checker": "sfc",
            "run DISM diag": "dism", "D.I.S.M. repair": "dism",
            "check disk": "disk", "chkdsk": "disk",
            "network check": "network", "test my internet": "network", "wifi diagnostics": "network",
        }
        for text, kind in cases.items():
            with self.subTest(text=text):
                self.assertEqual(self.tool_for(text), ("diagnostics_scan", {"kind": kind}))

    def test_diagnostics_progress(self):
        self.assertEqual(self.commands.handle("how are the diagnostics going?")[1], "No diagnostics are running.")
        self.toolbox.diagnostics.status.return_value = "SFC is 40% done."
        self.assertEqual(self.commands.handle("diagnostics status")[1], "SFC is 40% done.")

    def test_pc_commands(self):
        cases = {
            "system status": ("system_status", {"what": "overview"}),
            "how's my PC doing": ("system_status", {"what": "overview"}),
            "take a screenshot": ("screenshot", {}),
            "minimise everything": ("windows", {"action": "minimize_all"}),
            "show me the desktop": ("windows", {"action": "minimize_all"}),
            "restore the windows": ("windows", {"action": "restore_all"}),
            "lock the computer": ("power", {"action": "lock"}),
            "cancel the shutdown": ("power", {"action": "cancel"}),
        }
        for text, call in cases.items():
            with self.subTest(text=text):
                self.assertEqual(self.tool_for(text), call)

    def test_remember_goes_straight_into_memory(self):
        self.toolbox.memory.add.return_value = "kept"
        said, reply = self.commands.handle("Jarvis, remember that my sister is called Mia.")
        self.assertEqual(reply, "Got it, I'll remember that.")
        self.toolbox.memory.add.assert_called_once_with("My sister is called Mia")
        self.toolbox.memory.add.reset_mock()
        for text in ["remember to buy milk", "do you remember my name?", "remember when we met?"]:
            with self.subTest(text=text):
                self.assertIsNone(self.commands.handle(text))
        self.toolbox.memory.add.assert_not_called()

    def test_protocols(self):
        self.assertEqual(self.tool_for("house party protocol"), ("run_protocol", {"name": "house party"}))
        self.assertEqual(self.tool_for("Jarvis, engage the lockdown protocol"), ("run_protocol", {"name": "lockdown"}))

    def test_jarvis_itself(self):
        cases = {"close yourself": "quit", "shut down Jarvis": "quit", "self destruct": "quit",
                 "restart yourself": "restart", "mute your mic": "mute_microphone"}
        for text, action in cases.items():
            with self.subTest(text=text):
                self.host.control.reset_mock()
                self.assertIsNotNone(self.commands.handle(text))
                self.host.control.assert_called_once_with(action)

    def test_help(self):
        for text in ["help", "what can you do?", "list your commands", "what commands do you know"]:
            with self.subTest(text=text):
                self.host.slash.handle.reset_mock()
                self.assertIsNotNone(self.commands.handle(text))
                self.host.slash.handle.assert_called_once_with("/help")

    def test_everything_else_goes_to_the_ai(self):
        for text in ["shut down the PC", "restart the computer", "what's the weather in London", "open Spotify",
                     "tell me about the house party protocol history", "explode it", "", "   "]:
            with self.subTest(text=text):
                self.assertIsNone(self.commands.handle(text))
        self.host.control.assert_not_called()
        self.toolbox.run.assert_not_called()

    def test_hologram_phrases_only_while_one_is_open(self):
        self.assertIsNone(self.commands.handle("explode it"))
        self.host.hologram_open.return_value = True
        cases = {"explode it": "explode", "put it back together": "assemble", "stop spinning": "stop spinning",
                 "close the hologram": "close", "reset the view": "reset view",
                 "focus on the left wing": "focus on the left wing", "zoom out": "zoom out"}
        for text, change in cases.items():
            with self.subTest(text=text):
                self.host.hologram.reset_mock()
                self.assertIsNotNone(self.commands.handle(text))
                self.host.hologram.assert_called_once_with("change", change)


if __name__ == "__main__":
    unittest.main()
