"""Exporting your profile to a zip and importing it on another PC."""

import datetime
import tempfile
import unittest
import zipfile
from pathlib import Path

from jarvis.backup import export_setup, import_setup

NOW = datetime.datetime(2026, 12, 7, 10, 30)


class Backup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.profile = self.root / "profile"
        (self.profile / "diagnostics" / "run").mkdir(parents=True)
        (self.profile / "settings.json").write_text('{"whisper_model": "small.en"}')
        (self.profile / "wake_verifier.pkl").write_bytes(b"\x00\x01voice")
        (self.profile / "diagnostics" / "run" / "log.txt").write_text("this PC only")

    def tearDown(self):
        self.tmp.cleanup()

    def test_export_skips_diagnostics_and_adds_a_note(self):
        path = export_setup(self.root / "out", profile_dir=self.profile, now=NOW)
        self.assertEqual(path.name, "Jarvis-setup-2026-12-07_10-30.zip")
        names = set(zipfile.ZipFile(path).namelist())
        self.assertEqual(names, {"profile/settings.json", "profile/wake_verifier.pkl", "README.txt"})

    def test_round_trip_keeps_the_old_profile(self):
        path = export_setup(self.root / "out", profile_dir=self.profile, now=NOW)
        other = self.root / "other" / "profile"
        other.mkdir(parents=True)
        (other / "settings.json").write_text("{}")
        count, kept = import_setup(path, profile_dir=other, now=NOW)
        self.assertEqual(count, 2)
        self.assertEqual((other / "wake_verifier.pkl").read_bytes(), b"\x00\x01voice")
        self.assertEqual((kept / "settings.json").read_text(), "{}")

    def test_import_refuses_unsafe_or_foreign_zips(self):
        bad = self.root / "bad.zip"
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr("profile/../../evil.txt", "x")
        with self.assertRaises(ValueError):
            import_setup(bad, profile_dir=self.root / "p2")
        self.assertFalse((self.root / "evil.txt").exists())
        foreign = self.root / "foreign.zip"
        with zipfile.ZipFile(foreign, "w") as z:
            z.writestr("photos/cat.jpg", "x")
        with self.assertRaises(ValueError):
            import_setup(foreign, profile_dir=self.root / "p3")

    def test_nothing_to_export(self):
        with self.assertRaises(FileNotFoundError):
            export_setup(self.root, profile_dir=self.root / "empty")


if __name__ == "__main__":
    unittest.main()
