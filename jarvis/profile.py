"""Your personal voice profile: words Jarvis should expect, and fixes for things it mishears.

Stored in profile/voice.json, which stays on your PC (it's in .gitignore).
"""

import difflib
import json
import re

from .config import PROFILE_DIR

VOICE_PATH = PROFILE_DIR / "voice.json"

# Everyday words: never learned as "fixes" on their own and never added as "your words".
COMMON_WORDS = set("""
a an the to of in on at for and or but is are was be it this that these those my me i you your
open close start stop set play pause turn up down volume search find show tell what what's whats
how when where who why can could would please hey hi ok okay jarvis timer minute minutes second
seconds hour hours remind me note weather today tomorrow next previous song music with by from
""".split())


def _words(text):
    return re.findall(r"[\w'+-]+", text.lower())


def _normalize_number_words(words):
    small = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five",
             "6": "six", "7": "seven", "8": "eight", "9": "nine", "10": "ten"}
    return [small.get(w, w) for w in words]


def word_accuracy(expected, heard):
    """Share of the expected words that were heard correctly (0-1)."""
    exp = _normalize_number_words(_words(expected))
    got = _normalize_number_words(_words(heard))
    if not exp:
        return 1.0
    matcher = difflib.SequenceMatcher(a=exp, b=got, autojunk=False)
    return sum(block.size for block in matcher.get_matching_blocks()) / len(exp)


def mishearings(expected, heard):
    """Pairs of (what was heard, what was meant) where the two differ.
    'Meant' keeps your capitalisation, so qBittorrent stays qBittorrent."""
    exp_original = re.findall(r"[\w'+-]+", expected)
    exp = _normalize_number_words([w.lower() for w in exp_original])
    got = _normalize_number_words(_words(heard))
    pairs = []
    matcher = difflib.SequenceMatcher(a=got, b=exp, autojunk=False)
    for op, g1, g2, e1, e2 in matcher.get_opcodes():
        if op == "replace":
            pairs.append((" ".join(got[g1:g2]), " ".join(exp_original[e1:e2])))
    return pairs


class VoiceProfile:
    def __init__(self, vocabulary=None, corrections=None, wake=None, trained=None):
        self.vocabulary = list(vocabulary or [])
        self.corrections = dict(corrections or {})
        self.wake = dict(wake or {})        # personal wake word tuning from training
        self.trained = trained              # summary of the last voice training

    # ---- storage

    @classmethod
    def load(cls):
        if VOICE_PATH.exists():
            data = json.loads(VOICE_PATH.read_text(encoding="utf-8"))
            return cls(data.get("vocabulary"), data.get("corrections"), data.get("wake"), data.get("trained"))
        return cls()

    def save(self):
        PROFILE_DIR.mkdir(exist_ok=True)
        VOICE_PATH.write_text(json.dumps(
            {"vocabulary": self.vocabulary, "corrections": self.corrections,
             "wake": self.wake, "trained": self.trained}, indent=2), encoding="utf-8")

    # ---- your words

    def add_word(self, word):
        word = word.strip()
        if word and word.lower() not in (w.lower() for w in self.vocabulary):
            self.vocabulary.append(word)
            self.save()
            return True
        return False

    def remove_word(self, word):
        self.vocabulary = [w for w in self.vocabulary if w.lower() != word.strip().lower()]
        self.save()

    def whisper_prompt(self, name):
        """A hint for the speech model, so it spells your words the way you do."""
        words = [name, "SFC", "DISM", "hologram"] + self.vocabulary[:40]
        return ", ".join(words) + "."

    # ---- fixes

    def add_correction(self, heard, meant):
        heard, meant = heard.strip().lower(), meant.strip()
        if heard and meant and heard != meant.lower():
            self.corrections[heard] = meant
            self.save()
            return True
        return False

    def remove_correction(self, heard):
        self.corrections.pop(heard.strip().lower(), None)
        self.save()

    def apply(self, text):
        """Swap in your fixes, longest first, matching whole words only."""
        for heard in sorted(self.corrections, key=len, reverse=True):
            pattern = r"(?<![\w'])" + re.escape(heard) + r"(?![\w'])"
            text = re.sub(pattern, self.corrections[heard], text, flags=re.IGNORECASE)
        return text

    def learn(self, heard_text, meant_text, add_words=True, save=True):
        """Learn from 'you heard X but I said Y'. Returns (fixes added, words added)."""
        fixes, words = [], []
        for heard, meant in mishearings(meant_text, heard_text):
            # Skip swaps between everyday words ("the" -> "a"): they'd do more harm than good.
            if len(heard) < 3 or all(w in COMMON_WORDS for w in heard.split()):
                continue
            if heard not in self.corrections:
                fixes.append((heard, meant))
            self.corrections[heard] = meant
        # Unusual words you said (names, apps) become hints for the speech model.
        for word in (re.findall(r"[\w'+-]+", meant_text) if add_words else []):
            if len(word) >= 3 and word.lower() not in COMMON_WORDS and not word.isdigit() \
                    and word.lower() not in (w.lower() for w in self.vocabulary):
                self.vocabulary.append(word)
                words.append(word)
        if save:
            self.save()
        return fixes, words
