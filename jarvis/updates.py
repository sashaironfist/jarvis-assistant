"""Is there a newer Jarvis on GitHub? Checked once each time the window opens (unless turned off in
Settings), and installed with one click when you downloaded Jarvis with git.

Nothing about you is sent: it only downloads the version number and the date of the newest change."""

import datetime
import json
import re
import subprocess
import urllib.request

from . import __version__
from .config import ROOT

REPO = "sashaironfist/jarvis-assistant"
PAGE = f"https://github.com/{REPO}"
VERSION_URL = f"https://raw.githubusercontent.com/{REPO}/main/jarvis/__init__.py"
COMMIT_URL = f"https://api.github.com/repos/{REPO}/commits/main"
HEADERS = {"User-Agent": "jarvis-assistant-update-check", "Accept": "application/vnd.github+json"}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _get(url, timeout):
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


def _version(text):
    m = re.search(r'__version__\s*=\s*["\']([^"\']+)', text)
    return m.group(1) if m else None


def _tuple(version):
    return tuple(int(n) for n in re.findall(r"\d+", version or "0"))


def _git(*args, timeout=20):
    try:
        out = subprocess.run(["git", *args], cwd=str(ROOT), capture_output=True, text=True, timeout=timeout,
                             creationflags=NO_WINDOW)
        return out.returncode, out.stdout.strip(), out.stderr.strip()
    except (OSError, subprocess.SubprocessError) as e:
        return 1, "", str(e)


def is_git_checkout():
    return (ROOT / ".git").exists()


def local_commit_date():
    """When the code here last changed (git checkouts only)."""
    if not is_git_checkout():
        return None
    code, out, _ = _git("log", "-1", "--format=%cI", timeout=10)
    return _parse_date(out) if code == 0 else None


def _parse_date(text):
    try:
        return datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def compare(local_version, remote_version, local_date=None, remote_date=None):
    """True if the GitHub copy is newer: a higher version number, or (same version) newer changes."""
    if remote_version and _tuple(remote_version) > _tuple(local_version):
        return True
    if remote_version and _tuple(remote_version) < _tuple(local_version):
        return False
    return bool(local_date and remote_date and remote_date > local_date + datetime.timedelta(minutes=1))


def check(timeout=6, get=_get):
    """{"available", "current", "latest", "summary", "can_install"}, or None if GitHub can't be reached."""
    try:
        remote_version = _version(get(VERSION_URL, timeout))
    except Exception:
        return None
    summary, remote_date = "", None
    try:
        commit = json.loads(get(COMMIT_URL, timeout))
        remote_date = _parse_date(commit["commit"]["committer"]["date"])
        summary = commit["commit"]["message"].splitlines()[0][:120]
    except Exception:
        pass
    return {"available": compare(__version__, remote_version, local_commit_date(), remote_date),
            "current": __version__, "latest": remote_version or "?", "summary": summary,
            "can_install": is_git_checkout(), "page": PAGE}


def install():
    """Download the update with git. Returns (ok, message for the user)."""
    if not is_git_checkout():
        return False, f"This copy wasn't downloaded with git. Download the new version from {PAGE}, then run setup."
    code, branch, _ = _git("rev-parse", "--abbrev-ref", "HEAD")
    if code != 0 or branch != "main":
        return False, f"You're on the '{branch}' branch, so I left it alone. Switch to main to update."
    code, changes, _ = _git("status", "--porcelain", "--untracked-files=no")
    if code != 0 or changes:
        return False, "Some of Jarvis's files have been changed on this PC, so I didn't overwrite them."
    code, out, err = _git("pull", "--ff-only", "origin", "main", timeout=120)
    if code != 0:
        return False, f"The update didn't download: {(err or out).splitlines()[-1] if (err or out) else 'git failed'}"
    if "Already up to date" in out:
        return True, "You already have the newest version."
    return True, "Updated. Run setup.bat once (for any new packages or models), then restart me."
