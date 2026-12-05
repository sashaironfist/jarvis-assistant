"""Settings. Defaults live here; config.json (next to README.md) overrides them."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"
MODELS_DIR = ROOT / "models"

DEFAULTS = {
    # Personality
    "name": "Jarvis",
    "address_user_as": "",          # e.g. "sir", "ma'am", or your name. Empty = no title.

    # Brain (a local model served by Ollama)
    "llm_model": "gemma4:e4b",
    "ollama_url": "http://localhost:11434",

    # Ears
    "wake_word": "hey_jarvis",      # an openWakeWord model name, or a path to your own .onnx
    "wake_threshold": 0.5,          # 0-1. Raise it if Jarvis wakes up by accident.
    "whisper_model": "base.en",     # tiny.en / base.en / small.en (more accurate, slower)
    "input_device": None,           # None = Windows default mic, or part of the mic's name
    "follow_up_seconds": 5,         # after replying, listen this long for a follow-up without the wake word

    # Mouth
    "tts_engine": "auto",           # auto (Piper if installed, else Windows voice) / piper / windows
    "piper_voice": "en_GB-alan-medium",
    "windows_voice": "David",       # part of an installed Windows voice's name
    "speech_rate": 0,               # -10 (slow) to 10 (fast)

    # Tools
    "units": "metric",              # metric / imperial (weather)
    "home_city": "",                # weather location; empty = guess from your internet connection
    "search_url": "https://www.google.com/search?q={}",
    "notes_file": "notes.txt",
}


def load_config():
    cfg = dict(DEFAULTS)
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH, encoding="utf-8") as f:
            user = json.load(f)
        for key, value in user.items():
            if key.startswith("_"):
                continue  # "_comment" style keys
            if key not in DEFAULTS:
                print(f"[config] Ignoring unknown setting '{key}'.")
                continue
            cfg[key] = value
    return cfg
