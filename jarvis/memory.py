"""Things Jarvis knows about you, kept between conversations: your name, your job, the people in your
life, how you like things done. Stored in profile/memory.json (never uploaded) and given to the AI with
every question, so it doesn't have to ask twice.

Say "remember that I'm vegetarian" or "forget what you know about my job", or type /memory."""

import datetime
import json
import re
import threading

from .config import PROFILE_DIR

MAX_FACTS = 60        # oldest ones are dropped after this
MAX_FACT_LENGTH = 200


def _words(text):
    return set(re.findall(r"[a-z0-9']+", text.lower())) - {"the", "a", "an", "my", "i", "is", "am", "are",
                                                          "that", "to", "of", "and", "me", "about", "user"}


class Memory:
    def __init__(self, path=None):
        self.path = path or PROFILE_DIR / "memory.json"
        self._facts = None  # read on first use
        self._lock = threading.Lock()

    @property
    def facts(self):
        """[{"text": "...", "date": "2026-12-07"}], oldest first."""
        if self._facts is None:
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                self._facts = [f for f in data.get("facts", []) if isinstance(f, dict) and f.get("text")]
            except (OSError, ValueError, AttributeError):
                self._facts = []
        return self._facts

    def add(self, text, replaces=""):
        """Remember a fact; `replaces`: words from an older fact it updates (that one is dropped).
        Returns the text kept."""
        text = " ".join(str(text).split())[:MAX_FACT_LENGTH].rstrip(".")
        if not text:
            return None
        with self._lock:
            new, old_words = _words(text), _words(replaces)
            for old in list(self.facts):
                same = _words(old["text"])
                if new and same and len(new & same) / len(new | same) >= 0.8:  # saying the same thing again
                    self.facts.remove(old)
                elif old_words and old_words <= same:  # "lives in Leeds" when the new one is "lives in York"
                    self.facts.remove(old)
            self.facts.append({"text": text, "date": datetime.date.today().isoformat()})
            del self.facts[:-MAX_FACTS]
            self._save()
        return text

    def forget(self, about):
        """Forget facts that mention these words ("all" or "everything" forgets everything).
        Returns the facts removed."""
        about = str(about).strip().lower()
        with self._lock:
            if about in ("all", "everything", "everything about me"):
                gone, self._facts = list(self.facts), []
            else:
                wanted = _words(about)
                # facts with all the words; failing that, facts with any of them
                gone = [f for f in self.facts if wanted and wanted <= _words(f["text"])] or \
                       [f for f in self.facts if wanted & _words(f["text"])]
                self._facts = [f for f in self.facts if f not in gone]
            if gone:
                self._save()
        return [f["text"] for f in gone]

    def forget_exact(self, text):
        with self._lock:
            before = len(self.facts)
            self._facts = [f for f in self.facts if f["text"] != text]
            if len(self._facts) != before:
                self._save()

    def prompt_lines(self):
        if not self.facts:
            return []
        return ["What you know about the user, from earlier conversations (some are in the user's own words, so 'I' and "
                "'my' there mean the user). Use it naturally; don't recite it:"] + \
               [f"- {f['text']}" for f in self.facts]

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"facts": self.facts}, indent=2, ensure_ascii=False), encoding="utf-8")
