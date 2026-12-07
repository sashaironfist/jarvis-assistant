"""The one-line installer: the README's line points at it, and the PowerShell scripts parse."""

import re
import shutil
import subprocess
import unittest

from jarvis.config import ROOT

INSTALL_LINE = "irm https://raw.githubusercontent.com/sashaironfist/jarvis-assistant/main/install.ps1 | iex"


class Installer(unittest.TestCase):
    def test_readme_and_script_agree(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        script = (ROOT / "install.ps1").read_text(encoding="utf-8")
        self.assertIn(INSTALL_LINE, readme)
        self.assertIn(INSTALL_LINE, script)
        self.assertIn("setup.ps1", script)  # the rest is the normal setup
        self.assertIn("setup-hermes.ps1", script)  # and the optional helper agent
        self.assertTrue((ROOT / "setup-hermes.ps1").exists())

    def test_hermes_is_installed_the_light_way(self):
        script = (ROOT / "setup-hermes.ps1").read_text(encoding="utf-8")
        self.assertIn("-SkipBrowser -SkipComputerUse", script)
        self.assertIn("http://localhost:11434/v1", script)  # local Ollama, nothing online

    def test_it_never_exits_the_users_window(self):
        # It runs inside the user's own PowerShell (irm | iex), so `exit` would close their window
        script = (ROOT / "install.ps1").read_text(encoding="utf-8")
        code = "\n".join(line for line in script.splitlines() if not line.lstrip().startswith("#"))
        self.assertIsNone(re.search(r"\bexit\b", code))

    @unittest.skipUnless(shutil.which("powershell"), "Windows PowerShell isn't here, so the scripts can't be parsed")
    def test_scripts_parse(self):
        for name in ("install.ps1", "setup.ps1", "setup-hermes.ps1"):
            with self.subTest(script=name):
                check = ("$e = $null; [System.Management.Automation.Language.Parser]::ParseFile("
                         f"'{ROOT / name}', [ref]$null, [ref]$e) | Out-Null; $e | ForEach-Object {{ $_.Message }}")
                done = subprocess.run(["powershell", "-NoProfile", "-Command", check], capture_output=True, text=True)
                self.assertEqual(done.stdout.strip(), "", done.stdout)


if __name__ == "__main__":
    unittest.main()
