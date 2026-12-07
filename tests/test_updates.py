"""The "a newer Jarvis is out" check. Nothing here touches the internet: GitHub is faked."""

import datetime
import json
import unittest
from unittest import mock

from jarvis import updates

UTC = datetime.timezone.utc


def fake_github(version="9.9.9", date="2030-01-01T00:00:00Z", message="Make it better\n\nDetails"):
    def get(url, timeout):
        if url == updates.VERSION_URL:
            return f'"""Jarvis."""\n__version__ = "{version}"\n'
        return json.dumps({"commit": {"committer": {"date": date}, "message": message}})
    return get


class Compare(unittest.TestCase):
    def test_a_higher_version_number_is_newer(self):
        self.assertTrue(updates.compare("0.2.0", "0.10.0"))
        self.assertFalse(updates.compare("0.2.0", "0.1.9"))
        self.assertFalse(updates.compare("0.2.0", "0.2.0"))

    def test_same_version_with_newer_changes_counts(self):
        old = datetime.datetime(2026, 1, 1, tzinfo=UTC)
        self.assertTrue(updates.compare("0.2.0", "0.2.0", old, old + datetime.timedelta(days=1)))
        self.assertFalse(updates.compare("0.2.0", "0.2.0", old, old + datetime.timedelta(seconds=20)))
        self.assertFalse(updates.compare("0.2.0", "0.1.0", old, old + datetime.timedelta(days=1)))


class Check(unittest.TestCase):
    def test_reports_a_newer_version_and_its_summary(self):
        with mock.patch.object(updates, "local_commit_date", return_value=None):
            info = updates.check(get=fake_github())
        self.assertTrue(info["available"])
        self.assertEqual(info["latest"], "9.9.9")
        self.assertEqual(info["summary"], "Make it better")

    def test_no_internet_means_no_notice(self):
        def offline(url, timeout):
            raise OSError("no network")
        self.assertIsNone(updates.check(get=offline))

    def test_a_broken_commit_reply_still_compares_versions(self):
        def get(url, timeout):
            return '__version__ = "0.0.1"' if url == updates.VERSION_URL else "not json"
        with mock.patch.object(updates, "local_commit_date", return_value=None):
            info = updates.check(get=get)
        self.assertFalse(info["available"])
        self.assertEqual(info["summary"], "")


class Install(unittest.TestCase):
    def test_refuses_without_git(self):
        with mock.patch.object(updates, "is_git_checkout", return_value=False):
            ok, text = updates.install()
        self.assertFalse(ok)
        self.assertIn("github.com", text)

    def test_refuses_on_another_branch(self):
        with mock.patch.object(updates, "is_git_checkout", return_value=True), \
             mock.patch.object(updates, "_git", return_value=(0, "feature/x", "")):
            ok, text = updates.install()
        self.assertFalse(ok)
        self.assertIn("feature/x", text)

    def test_refuses_when_files_were_changed(self):
        replies = iter([(0, "main", ""), (0, " M jarvis/gui.py", "")])
        with mock.patch.object(updates, "is_git_checkout", return_value=True), \
             mock.patch.object(updates, "_git", side_effect=lambda *a, **k: next(replies)):
            ok, _ = updates.install()
        self.assertFalse(ok)

    def test_pulls_when_safe(self):
        calls = []
        replies = iter([(0, "main", ""), (0, "", ""), (0, "Fast-forward\n 2 files changed", "")])
        def git(*args, **kwargs):
            calls.append(args)
            return next(replies)
        with mock.patch.object(updates, "is_git_checkout", return_value=True), \
             mock.patch.object(updates, "_git", side_effect=git):
            ok, text = updates.install()
        self.assertTrue(ok)
        self.assertEqual(calls[-1], ("pull", "--ff-only", "origin", "main"))
        self.assertIn("restart", text)


if __name__ == "__main__":
    unittest.main()
