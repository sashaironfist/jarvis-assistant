"""The window's pages: their scripts parse, they only call Python functions that exist, and three.js is there."""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from jarvis import gui
from jarvis.config import ROOT

UI = ROOT / "jarvis" / "ui"


def page(name):
    return (UI / name).read_text(encoding="utf-8")


def public_methods(cls):
    return {n for n in vars(cls) if not n.startswith("_") and callable(getattr(cls, n))}


class Pages(unittest.TestCase):
    def test_main_window_calls_exist(self):
        called = set(re.findall(r"\bapi\.([a-z_]+)\(", page("index.html")))
        self.assertTrue(called)
        self.assertEqual(sorted(called - public_methods(gui.Bridge)), [])

    def test_hologram_window_calls_exist(self):
        called = set(re.findall(r"\bapi\.([a-z_]+)\(", page("holo.html")))
        self.assertTrue(called)
        self.assertEqual(sorted(called - public_methods(gui.HoloApi)), [])

    def test_three_js_is_vendored(self):
        importmap = re.search(r'<script type="importmap">(.*?)</script>', page("holo.html"), re.S)
        self.assertIsNotNone(importmap)
        for name, target in json.loads(importmap.group(1))["imports"].items():
            with self.subTest(module=name):
                self.assertTrue((UI / target).exists(), target)
        for name in re.findall(r'from "three/addons/([^"]+)"', page("holo.html")):
            with self.subTest(addon=name):
                self.assertTrue((UI / "vendor" / "three" / "addons" / name).exists(), name)
        self.assertTrue((UI / "vendor" / "three" / "LICENSE").exists())


class DroppedFiles(unittest.TestCase):
    """Dropped files: Python tells the page where each one is on disk (pywebview only gives that to Python)."""

    def test_python_tells_the_page_where_dropped_files_are(self):
        sent = []
        window = type("Window", (), {"run_js": lambda self, js: sent.append(js)})()
        g = gui.Gui({"name": "Jarvis"})
        g.window = window
        g._on_drop({"dataTransfer": {"files": [
            {"name": "talk.mp4", "pywebviewFullPath": r"C:\Videos\talk.mp4"},
            {"name": "from-a-web-page.png"}]}})
        self.assertEqual(len(sent), 1)
        found = json.loads(re.search(r"jarvisDropPaths\((.*)\)$", sent[0]).group(1))
        self.assertEqual(found, [["talk.mp4", r"C:\Videos\talk.mp4"], ["from-a-web-page.png", ""]])

    def test_the_page_waits_for_python(self):
        html = page("index.html")
        self.assertIn("window.jarvisDropPaths =", html)
        self.assertNotIn("file.pywebviewFullPath", html)  # never set on the page's own File objects


@unittest.skipUnless(shutil.which("node"), "Node.js isn't installed, so the page scripts can't be syntax-checked")
class Scripts(unittest.TestCase):
    def test_page_scripts_parse(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("index.html", "holo.html"):
                scripts = re.findall(r'<script(?: type="module")?>(.*?)</script>', page(name), re.S)
                self.assertTrue(scripts, name)
                for i, source in enumerate(scripts):
                    with self.subTest(page=name, script=i):
                        file = Path(tmp) / f"{name}.{i}.mjs"
                        file.write_text(re.sub(r"^import .*$", "", source, flags=re.M), encoding="utf-8")
                        done = subprocess.run(["node", "--check", str(file)], capture_output=True, text=True)
                        self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
