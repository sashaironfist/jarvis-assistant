"""One turn of conversation, and asking permission before risky things."""

import subprocess
import tempfile
import threading
import unittest
from unittest import mock

from jarvis.tools import Toolbox
from tests.helpers import AssistantTestCase, FakeMouth, answer_when_asked, make_config


class Routing(AssistantTestCase):
    """Slash commands first, then instant phrases, and only then the AI."""

    def test_slash_commands_skip_the_ai(self):
        reply = self.a.handle("/help")
        self.a.brain.ask.assert_not_called()
        message = self.last_reply()
        self.assertEqual(message["text"], reply)
        self.assertTrue(message["intro"].startswith("Here's what I can do."))
        self.assertEqual(len(message["sections"]), 5)

    def test_instant_phrases_skip_the_ai_but_are_remembered(self):
        reply = self.a.handle("light system diagnostics")
        self.assertEqual(reply, "ran diagnostics_scan")
        self.assertEqual(self.tool_calls, [("diagnostics_scan", {"kind": "light"})])
        self.a.brain.ask.assert_not_called()
        self.a.brain.remember.assert_called_once_with("light system diagnostics", "ran diagnostics_scan")
        self.assertEqual(self.events_of("tool")[-1]["name"], "command")

    def test_saying_help_shows_the_help_list(self):
        self.a.handle("what can you do?")
        self.assertEqual(len(self.last_reply()["sections"]), 5)
        self.a.brain.ask.assert_not_called()

    def test_everything_else_goes_to_the_ai(self):
        self.assertEqual(self.a.handle("What's the capital of France?"), "(the AI answers: What's the capital of France?)")
        self.a.brain.ask.assert_called_once_with("What's the capital of France?")
        self.assertEqual(self.tool_calls, [])

    def test_start_over(self):
        self.assertEqual(self.a.handle("start over"), "Done. Fresh start.")
        self.a.brain.reset.assert_called_once()

    def test_window_actions(self):
        self.a.handle("/new")
        self.assertEqual(self.events_of("ui"), [{"action": "clear_chat"}])

    def test_messages_and_state(self):
        self.a.handle("/version")
        user, assistant = [d for d in self.events_of("message")][-2:]
        self.assertEqual((user["role"], user["text"]), ("user", "/version"))
        self.assertEqual(assistant["role"], "assistant")
        self.assertIn("thinking", [d["state"] for d in self.events_of("state")])


class Speaking(AssistantTestCase):
    def setUp(self):
        super().setUp()
        self.a.mouth = self.mouth = FakeMouth()

    def test_typed_replies_are_silent_when_switched_off(self):
        self.a.handle("/speed")
        self.assertEqual(self.mouth.said, [])

    def test_voice_requests_are_always_answered_out_loud(self):
        self.a.handle("/speed", source="voice")
        self.assertEqual(self.mouth.said, ["Speaking speed is +0. Set it with /speed -10 to 10."])

    def test_some_replies_are_spoken_anyway(self):
        self.a.handle("/speed 2")
        self.assertEqual(self.mouth.said, ["Speed set to +2. Like this?"])

    def test_help_speaks_a_short_version(self):
        self.a.handle("/help", source="voice")
        self.assertTrue(self.mouth.said[0].endswith("The full list is on screen."))


class Closing(AssistantTestCase):
    def test_close_yourself(self):
        exits = []
        self.a.on_exit = exits.append
        reply = self.a.handle("close yourself")
        self.assertEqual(reply, "Powering down. Goodbye.")
        self.assertEqual(exits, [False])

    def test_restart_from_the_window(self):
        exits = []
        self.a.on_exit, self.a.can_restart = exits.append, True
        self.assertEqual(self.a.handle("/restart"), "Restarting. Back in a moment.")
        self.assertEqual(exits, [True])

    def test_goodbye_uses_the_title(self):
        self.a.on_exit = lambda restart: None
        self.a.cfg["address_user_as"] = "sir"
        self.assertEqual(self.a.handle("/quit"), "Powering down. Goodbye, sir.")


class Permission(AssistantTestCase):
    def ask(self, answer):
        thread, result = answer_when_asked(self.a, answer)
        granted = self.a.confirm("Shut down the PC?", "Save your work first.")
        thread.join(5)
        return granted, result

    def test_typed_yes(self):
        granted, result = self.ask("yes please")
        self.assertTrue(granted)
        self.assertTrue(result["accepted"])
        question = self.events_of("confirm")[-1]
        self.assertEqual((question["question"], question["detail"], question["voice"]),
                         ("Shut down the PC?", "Save your work first.", False))
        self.assertEqual(self.events_of("confirm_done")[-1]["answer"], True)
        self.assertFalse(self.a.pending_confirm)

    def test_typed_no_or_unclear(self):
        for answer in ["no", "maybe", "hmm, not sure", "what?"]:
            with self.subTest(answer=answer):
                granted, _ = self.ask(answer)
                self.assertFalse(granted)
                self.assertEqual(self.events_of("confirm_done")[-1]["answer"], False)

    def test_buttons(self):
        box = {}
        thread = threading.Thread(target=lambda: box.update(granted=self.a.confirm("Delete it?")))
        thread.start()
        for _ in range(500):
            if self.a.pending_confirm:
                break
            threading.Event().wait(0.01)
        cid = self.events_of("confirm")[-1]["id"]
        self.assertFalse(self.a.answer_confirm(cid + 1, True), "an old card's button must not answer this one")
        self.assertTrue(self.a.pending_confirm)
        self.assertTrue(self.a.answer_confirm(cid, True))
        thread.join(5)
        self.assertTrue(box["granted"])
        self.assertFalse(self.a.answer_confirm(cid, True), "nothing is waiting any more")

    def test_state_shows_asking_then_goes_back(self):
        self.a.set_state("idle")
        self.ask("no")
        states = [d["state"] for d in self.events_of("state")]
        self.assertEqual(states[-2:], ["asking", "idle"])


class RecordingHost:
    """Answers every permission question with `answer`, and remembers the questions."""

    def __init__(self, answer):
        self.answer, self.questions = answer, []

    def confirm(self, question, detail=""):
        self.questions.append(question)
        return self.answer

    def announce(self, text):
        pass

    def task(self, *args, **kwargs):
        pass


class RiskyTools(unittest.TestCase):
    """Nothing here can really run: subprocess, timers and the clean-up helpers are all replaced."""

    def setUp(self):
        self.fake = {}
        for target in ("jarvis.tools.subprocess.run", "jarvis.tools.threading.Timer", "jarvis.tools.pc.clean_temp",
                       "jarvis.tools.pc.empty_recycle_bin"):
            patcher = mock.patch(target)
            self.fake[target.rsplit(".", 1)[1]] = patcher.start()
            self.addCleanup(patcher.stop)
        recycle = mock.patch("jarvis.tools.pc.recycle_bin", return_value=(3, 1024))
        recycle.start()
        self.addCleanup(recycle.stop)

    def toolbox(self, answer, confirm_commands):
        host = RecordingHost(answer)
        return Toolbox(make_config(confirm_commands=confirm_commands), host), host

    def test_power_always_asks_even_with_asking_switched_off(self):
        for action in ["shutdown", "restart", "sleep", "hibernate", "sign_out"]:
            with self.subTest(action=action):
                toolbox, host = self.toolbox(answer=False, confirm_commands=False)
                self.assertEqual(toolbox.run("power", {"action": action}), "Cancelled.")
                self.assertEqual(len(host.questions), 1)
        self.fake["run"].assert_not_called()
        self.fake["Timer"].assert_not_called()

    def test_deleting_always_asks(self):
        toolbox, host = self.toolbox(answer=False, confirm_commands=False)
        self.assertEqual(toolbox.run("maintenance", {"task": "clean_temp"}), "Cancelled.")
        self.assertEqual(toolbox.run("maintenance", {"task": "empty_recycle_bin"}), "Cancelled: the Recycle Bin is untouched.")
        self.assertEqual(len(host.questions), 2)
        self.assertIn("can't be undone", host.questions[1])
        self.fake["clean_temp"].assert_not_called()
        self.fake["empty_recycle_bin"].assert_not_called()

    def test_the_setting_decides_for_everything_else(self):
        toolbox, host = self.toolbox(answer=False, confirm_commands=False)
        self.assertTrue(toolbox._ask("Open Notepad?"))
        self.assertEqual(host.questions, [])
        toolbox, host = self.toolbox(answer=False, confirm_commands=True)
        self.assertFalse(toolbox._ask("Open Notepad?"))
        self.assertEqual(host.questions, ["Open Notepad?"])

    def test_changing_commands_always_ask_and_no_means_nothing_runs(self):
        toolbox, host = self.toolbox(answer=False, confirm_commands=False)
        with mock.patch("jarvis.tools.pc.powershell") as ps:
            result = toolbox.run("run_command", {"command": "Remove-Item C:\\temp\\x", "purpose": "tidy up"})
        self.assertIn("did not run", result)
        self.assertEqual(len(host.questions), 1)
        ps.assert_not_called()

    def test_commands_run_in_a_folder_with_a_time_limit(self):
        toolbox, host = self.toolbox(answer=True, confirm_commands=True)
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch("jarvis.tools.pc.powershell", return_value=(0, "hello", "")) as ps:
            result = toolbox.run("run_command", {"command": "Get-ChildItem", "purpose": "list files",
                                                 "folder": tmp, "minutes": 99})
        self.assertEqual(result, "Exit code 0. Output:\nhello")
        script, timeout = ps.call_args[0][0], ps.call_args[1]["timeout"]
        self.assertTrue(script.startswith("Set-Location -LiteralPath"))
        self.assertEqual(timeout, 10 * 60)  # capped at ten minutes

    def test_slow_commands_are_stopped(self):
        toolbox, _ = self.toolbox(answer=True, confirm_commands=False)
        with mock.patch("jarvis.tools.pc.powershell", side_effect=subprocess.TimeoutExpired("powershell", 90)):
            result = toolbox.run("run_command", {"command": "Get-Process", "purpose": "list apps"})
        self.assertIn("still running", result)

    def test_missing_folder(self):
        toolbox, _ = self.toolbox(answer=True, confirm_commands=False)
        self.assertIn("couldn't find", toolbox.run("run_command", {"command": "dir", "purpose": "list",
                                                                  "folder": "Z:\\no\\such\\place"}))

    def test_terminal_window(self):
        with mock.patch("jarvis.tools.subprocess.Popen") as popen:
            toolbox, host = self.toolbox(answer=False, confirm_commands=False)
            self.assertIn("didn't open", toolbox.run("open_terminal", {"command": "npm run build"}))
            popen.assert_not_called()  # a command in it always asks first
            self.assertTrue(toolbox.run("open_terminal", {}).startswith("Terminal open"))
            self.assertEqual(popen.call_args[0][0][:2], ["powershell.exe", "-NoExit"])
            self.assertEqual(len(host.questions), 1)

    def test_protocol_steps_can_report_what_they_found(self):
        toolbox, _ = self.toolbox(answer=True, confirm_commands=False)
        toolbox.cfg["protocols"] = {"tea": [{"say": "Kettle on."}, {"tool": "set_timer", "seconds": 240, "report": True},
                                            {"tool": "set_timer", "seconds": 60}]}
        reply = toolbox.run("run_protocol", {"name": "tea protocol"})
        self.assertTrue(reply.startswith("Kettle on. "))
        self.assertEqual(reply.count("4 minute"), 1)  # the reported timer, in order
        self.assertNotIn("1 minute", reply)           # the quiet one
        self.assertEqual(self.fake["Timer"].call_count, 2)

    def test_unknown_tools_and_arguments(self):
        toolbox, _ = self.toolbox(answer=False, confirm_commands=True)
        self.assertEqual(toolbox.run("format_c_drive", {}), "Error: there is no tool called format_c_drive.")
        self.assertEqual(toolbox.run("power", {"action": "explode"}), "Error: unknown action explode.")


if __name__ == "__main__":
    unittest.main()
