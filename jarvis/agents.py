"""Helper agents for long, many-step jobs (research and write up, plan a trip, work through files).

First Hermes Agent (by Nous Research), which runs on this PC with the local AI through Ollama. If it
can't do the job, Claude Code can take over: that one runs online, so Jarvis always asks first.
Both are separate programs; Jarvis only starts them, one job at a time, and reads back their answer.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MAX_ANSWER = 4000  # characters of an agent's answer the AI sees

# Phrases a small model uses when it couldn't do the job, even when it "finished"
GAVE_UP = re.compile(
    r"\b(I\s+(?:can(?:no|')t|could(?:n't| not)|was(?:n't| not) able|am(?: not)? unable|was unable|don't have (?:access|the ability))"
    r"|unable to (?:complete|do|access|find|perform)|not able to (?:complete|do|access))", re.I)


def find_program(name):
    """The program's full path, or None. Hermes installs into %LOCALAPPDATA%\\hermes\\bin, which a
    window opened before the install doesn't have on its PATH yet."""
    found = shutil.which(name)
    if found:
        return found
    extra = [Path(os.environ.get("LOCALAPPDATA", "")) / "hermes" / "bin",
             Path(os.environ.get("APPDATA", "")) / "npm"]
    for folder in extra:
        for suffix in (".exe", ".cmd", ".bat", ""):
            path = folder / f"{name}{suffix}"
            if path.is_file():
                return str(path)
    return None


def gave_up(text):
    """True when an answer is really 'I couldn't do it' (short, and says so near the start)."""
    text = (text or "").strip()
    return not text or (len(text) < 600 and bool(GAVE_UP.search(text[:300])))


def _run(args, minutes):
    """(exit code, text). Exit code None means it ran out of time."""
    try:
        done = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=minutes * 60, creationflags=CREATE_NO_WINDOW, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return None, ""
    return done.returncode, (done.stdout or "").strip() or (done.stderr or "").strip()


def ask_hermes(task, model="", minutes=15):
    """(finished, answer). `hermes -z` prints only the final answer; exit code 0 means it completed."""
    exe = find_program("hermes")
    if not exe:
        return False, "Hermes Agent isn't installed."
    args = [exe, "-z", task] + (["-m", model] if model else [])
    code, text = _run(args, minutes)
    if code is None:
        return False, f"Hermes was still working after {minutes:g} minutes, so I stopped it."
    return code == 0 and not gave_up(text), text


def ask_claude(task, minutes=10):
    """(finished, answer) from Claude Code's one-shot mode. It can't change files or run commands
    here, because nobody is there to approve them."""
    exe = find_program("claude")
    if not exe:
        return False, "Claude Code isn't installed."
    code, text = _run([exe, "-p", task, "--output-format", "text"], minutes)
    if code is None:
        return False, f"Claude was still working after {minutes:g} minutes, so I stopped it."
    return code == 0 and bool(text), text


def short(text):
    text = (text or "").strip()
    return text if len(text) <= MAX_ANSWER else text[:MAX_ANSWER] + "\n...(cut short)"
