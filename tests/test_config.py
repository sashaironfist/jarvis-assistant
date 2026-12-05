"""Settings: config.json, profile/settings.json and the settings the window shows."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jarvis import config, gui
from jarvis.config import CONFIG_PATH, DEFAULTS, load_config, save_settings


class Files(unittest.TestCase):
    def test_config_json_has_no_unknown_settings(self):
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        unknown = [key for key in data if not key.startswith("_") and key not in DEFAULTS]
        self.assertEqual(unknown, [], "misspelt or removed settings in config.json")

    def test_window_settings_exist(self):
        self.assertEqual([k for k in gui.SETTING_KEYS if k not in DEFAULTS], [])

    def test_protocol_steps_are_well_formed(self):
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        for name, steps in {**DEFAULTS["protocols"], **data.get("protocols", {})}.items():
            with self.subTest(protocol=name):
                self.assertTrue(steps)
                for step in steps:
                    self.assertTrue("tool" in step or "say" in step, step)


class LoadAndSave(unittest.TestCase):
    """Uses a temporary folder: your real config.json and profile/ are never read or written here."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.config_file, self.settings_file = self.tmp / "config.json", self.tmp / "profile" / "settings.json"
        for name, value in {"CONFIG_PATH": self.config_file, "USER_SETTINGS_PATH": self.settings_file,
                            "PROFILE_DIR": self.tmp / "profile"}.items():
            patcher = mock.patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_defaults_when_there_are_no_files(self):
        self.assertEqual(load_config(), DEFAULTS)

    def test_your_settings_beat_config_json(self):
        self.config_file.write_text(json.dumps({"_comment": "hi", "name": "Friday", "speech_rate": 2,
                                                "no_such_setting": 1}), encoding="utf-8")
        self.settings_file.parent.mkdir()
        self.settings_file.write_text(json.dumps({"speech_rate": -4}), encoding="utf-8")
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            cfg = load_config()
        self.assertEqual((cfg["name"], cfg["speech_rate"]), ("Friday", -4))
        self.assertNotIn("_comment", cfg)
        self.assertNotIn("no_such_setting", cfg)
        self.assertIn("Ignoring unknown setting 'no_such_setting'", printed.getvalue())

    def test_save_keeps_earlier_changes_and_skips_unknown_ones(self):
        cfg = dict(DEFAULTS)
        self.assertEqual(save_settings(cfg, {"speech_rate": 3, "nonsense": True}), {"speech_rate": 3})
        save_settings(cfg, {"hologram_momentum": 0.5})
        self.assertEqual(json.loads(self.settings_file.read_text(encoding="utf-8")),
                         {"speech_rate": 3, "hologram_momentum": 0.5})
        self.assertEqual((cfg["speech_rate"], cfg["hologram_momentum"]), (3, 0.5))
        self.assertEqual(load_config()["hologram_momentum"], 0.5)


if __name__ == "__main__":
    unittest.main()
