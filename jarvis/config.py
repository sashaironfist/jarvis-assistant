"""Settings.

Three layers, later ones win:
  1. DEFAULTS below
  2. config.json            (shared defaults, part of the project)
  3. profile/settings.json  (your own changes from the GUI; private, never uploaded)
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"
MODELS_DIR = ROOT / "models"
PROFILE_DIR = ROOT / "profile"
USER_SETTINGS_PATH = PROFILE_DIR / "settings.json"

DEFAULTS = {
    # Personality
    "name": "Jarvis",
    "address_user_as": "",          # e.g. "sir", "ma'am", or your name. Empty = no title.

    # Brain (a local model served by Ollama)
    "llm_model": "gemma4:e4b",
    "effort": "normal",  # how hard I think: quick, normal or thorough (right-click the window to change)
    "smart_model": "",  # a bigger model for effort "thorough", e.g. "qwen3.5:9b" (smarter, ~1 min a reply); empty = llm_model
    "notice_active_window": True,  # tell the AI which window you're in, so "this" and "it" make sense
    "hologram_model": "qwen3.5:9b",  # designs holograms; empty = use llm_model
    "update_notice": True,           # tell me when a newer Jarvis is on GitHub, each time the window opens
    "ollama_url": "http://localhost:11434",

    # Ears
    "wake_word": "hey_jarvis",      # an openWakeWord model name, or a path to your own .onnx
    "wake_threshold": 0.5,          # 0-1. Raise it if Jarvis wakes up by accident.
    "whisper_model": "base.en",     # tiny.en / base.en / small.en (more accurate, slower)
    "input_device": None,           # None = Windows default mic, or part of the mic's name
    "follow_up_seconds": 5,         # after replying, listen this long for a follow-up without the wake word
    "pause_seconds": 0.8,           # how long a pause means "I've finished talking"
    "speech_threshold": 250,        # how loud counts as speech (training sets this for your mic)

    # Mouth
    "tts_engine": "auto",           # auto (Piper if installed, else Windows voice) / piper / windows
    "piper_voice": "en_GB-alan-medium",
    "piper_speaker": "",            # for voices with several speakers, e.g. "p232"
    "windows_voice": "David",       # part of an installed Windows voice's name
    "speech_rate": 0,               # -10 (slow) to 10 (fast)
    "voice_effect": "none",         # none / ai (a subtle synthetic shimmer)

    # Chat window
    "speak_typed_replies": True,    # also speak replies to messages you type

    # Tools
    "units": "metric",              # metric / imperial (weather)
    "home_city": "",                # weather location; empty = guess from your internet connection
    "search_url": "https://www.google.com/search?q={}",
    "notes_file": "notes.txt",
    "confirm_commands": True,       # ask before running any command (deleting, shutting down etc. always ask)
    "hologram_momentum": 0.7,       # how far a flicked hologram keeps spinning (0 = stops at once, 1 = long coast)
    "helper_agent": True,           # hand long, many-step jobs to Hermes Agent, if it's installed (asks first)
    "hermes_model": "",             # the model Hermes uses; empty = Hermes's own setting
    "claude_fallback": True,        # if Hermes can't do a job, offer Claude Code (online; always asks first)

    # Protocols: say "<name> protocol". Each step is a tool and its settings, or {"say": "..."}.
    "protocols": {
        "house party": [{"tool": "volume", "action": "set", "level": 70},
                        {"tool": "open_app", "name": "Spotify"},
                        {"say": "House party protocol engaged. Try not to wake the neighbours."}],
        "clean slate": [{"tool": "windows", "action": "minimize_all"},
                        {"say": "Clean slate."}],
        "lockdown": [{"tool": "media", "action": "stop"},
                     {"tool": "windows", "action": "minimize_all"},
                     {"tool": "power", "action": "lock"},
                     {"say": "Lockdown protocol engaged."}],
        "goodnight": [{"tool": "media", "action": "stop"},
                      {"say": "Goodnight."},
                      {"tool": "power", "action": "sleep"}],
        "focus": [{"tool": "windows", "action": "minimize_all"},
                  {"tool": "media", "action": "stop"},
                  {"tool": "volume", "action": "set", "level": 20},
                  {"tool": "set_timer", "seconds": 1500, "label": "focus session: time for a break"},
                  {"say": "Focus protocol engaged. Twenty-five minutes on the clock. "
                          "I'll tell you when to take a break."}],
        # "report": true says what the tool found
        "good morning": [{"say": "Good morning."},
                         {"tool": "get_weather", "report": True},
                         {"tool": "system_status", "what": "overview", "report": True},
                         {"tool": "read_notes", "report": True}],
        "health check": [{"say": "Running a quick health check."},
                         {"tool": "system_status", "what": "overview", "report": True},
                         {"tool": "system_status", "what": "top_cpu", "report": True},
                         {"tool": "system_status", "what": "storage", "report": True}],
        "movie night": [{"tool": "windows", "action": "minimize_all"},
                        {"tool": "volume", "action": "set", "level": 60},
                        {"say": "Movie night protocol. Popcorn is your department."}],
        "silent running": [{"tool": "media", "action": "stop"},
                           {"tool": "volume", "action": "set", "level": 0},
                           {"say": "Silent running."}],
        "back to work": [{"tool": "windows", "action": "restore_all"},
                         {"tool": "volume", "action": "set", "level": 40},
                         {"say": "Welcome back. Everything is where you left it."}],
    },
}


def _read_json(path):
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_config():
    cfg = dict(DEFAULTS)
    for source in (CONFIG_PATH, USER_SETTINGS_PATH):
        for key, value in _read_json(source).items():
            if key.startswith("_"):
                continue  # "_comment" style keys
            if key not in DEFAULTS:
                print(f"[config] Ignoring unknown setting '{key}' in {source.name}.")
                continue
            cfg[key] = value
    return cfg


def save_settings(cfg, changes):
    """Apply changes to cfg and remember them in profile/settings.json."""
    changes = {k: v for k, v in changes.items() if k in DEFAULTS}
    cfg.update(changes)
    PROFILE_DIR.mkdir(exist_ok=True)
    saved = _read_json(USER_SETTINGS_PATH)
    saved.update(changes)
    USER_SETTINGS_PATH.write_text(json.dumps(saved, indent=2), encoding="utf-8")
    return changes
