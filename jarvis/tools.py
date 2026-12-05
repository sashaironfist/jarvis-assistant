"""Things Jarvis can do on your PC.

Every Toolbox method marked with @tool becomes a function the AI can call.
To add your own, write a method, decorate it with @tool, describe its
parameters, and return a short string: the AI turns that into a spoken reply.
"""

import ctypes
import datetime
import difflib
import os
import re
import subprocess
import threading
import urllib.parse
import urllib.request
import webbrowser

from .config import ROOT

CREATE_NO_WINDOW = 0x08000000


def tool(description, final=False, **params):
    """Mark a Toolbox method as callable by the AI.

    params: name=(type, description) for a required parameter, or
            name=(type, description, False) for an optional one.
            type is a JSON type ("string", "integer") or a list of allowed strings.
    final:  True if the tool's result can be spoken as-is ("Opening Spotify."),
            which skips a second trip through the AI and makes the reply faster.
            Return a string starting with "Error" when it fails, so the AI explains.
    """
    def wrap(fn):
        fn._tool = (description, params, final)
        return fn
    return wrap


# ---------------------------------------------------------------- helpers

def _powershell(script, env_extra=None, timeout=30):
    env = dict(os.environ, **(env_extra or {}))
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command",
         "[Console]::OutputEncoding = [Text.Encoding]::UTF8; " + script],
        capture_output=True, timeout=timeout, env=env, creationflags=CREATE_NO_WINDOW,
    )
    return result.stdout.decode("utf-8", errors="replace").strip()


# Windows virtual-key codes for the media and volume keys
VK = {"volume_mute": 0xAD, "volume_down": 0xAE, "volume_up": 0xAF,
      "next": 0xB0, "previous": 0xB1, "stop": 0xB2, "play_pause": 0xB3}


def _press(vk, times=1):
    user32 = ctypes.windll.user32
    for _ in range(times):
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, 2, 0)  # key up


def _human_duration(seconds):
    parts = []
    for size, unit in ((3600, "hour"), (60, "minute"), (1, "second")):
        n, seconds = divmod(seconds, size)
        if n:
            parts.append(f"{n} {unit}{'s' if n != 1 else ''}")
    return " ".join(parts) or "0 seconds"


# Apps that are not always listed in the Start menu, or that people call by another name
BUILTIN_APPS = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "paint": "mspaint.exe",
    "task manager": "taskmgr.exe",
    "file explorer": "explorer.exe",
    "explorer": "explorer.exe",
    "files": "explorer.exe",
    "command prompt": "cmd.exe",
    "settings": "ms-settings:",
    "control panel": "control.exe",
}
APP_ALIASES = {
    "vs code": "visual studio code",
    "vscode": "visual studio code",
    "edge": "microsoft edge",
    "chrome": "google chrome",
    "store": "microsoft store",
}


def _best_match(query, names):
    q = APP_ALIASES.get(query, query)
    by_lower = {n.lower(): n for n in names}
    if q in by_lower:
        return by_lower[q]
    candidates = [n.lower() for n in names if "uninstall" not in n.lower()]
    for rule in (lambda n: n.startswith(q),
                 lambda n: q in n,
                 lambda n: all(word in n for word in q.split())):
        hits = [n for n in candidates if rule(n)]
        if hits:
            return by_lower[min(hits, key=len)]
    # Typos ("spotfy") are fine, but every word asked for must roughly be there,
    # so "vs code" never opens "Visual Studio".
    for guess in difflib.get_close_matches(q, candidates, n=3, cutoff=0.6):
        if all(difflib.get_close_matches(w, guess.split(), n=1, cutoff=0.75) for w in q.split()):
            return by_lower[guess]
    return None


class _PowerStatus(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]


# ---------------------------------------------------------------- the tools

class Toolbox:
    def __init__(self, cfg, announce):
        self.cfg = cfg
        self.announce = announce  # speaks a message later, e.g. when a timer ends
        self.notes_path = (ROOT / cfg["notes_file"]).resolve()
        self._apps = None
        self._schemas = self._build_schemas()

    # ---- plumbing

    def _build_schemas(self):
        schemas = []
        for name in sorted(dir(self)):
            meta = getattr(getattr(self, name), "_tool", None)
            if not meta:
                continue
            description, params, _ = meta
            properties, required = {}, []
            for pname, spec in params.items():
                ptype, pdesc = spec[0], spec[1]
                if isinstance(ptype, list):
                    properties[pname] = {"type": "string", "enum": ptype, "description": pdesc}
                else:
                    properties[pname] = {"type": ptype, "description": pdesc}
                if len(spec) < 3 or spec[2]:
                    required.append(pname)
            schemas.append({"type": "function", "function": {
                "name": name, "description": description,
                "parameters": {"type": "object", "properties": properties, "required": required},
            }})
        return schemas

    def schemas(self):
        return self._schemas

    def is_final(self, name):
        meta = getattr(getattr(self, name, None), "_tool", None)
        return bool(meta and meta[2])

    def run(self, name, args):
        fn = getattr(self, name, None)
        meta = getattr(fn, "_tool", None)
        if not meta:
            return f"Error: there is no tool called {name}."
        allowed = meta[1]
        args = {k: v for k, v in (args or {}).items() if k in allowed and v not in (None, "")}
        try:
            return str(fn(**args))
        except TypeError as e:
            return f"Error: wrong arguments for {name}: {e}"
        except Exception as e:  # a tool failing must never crash the assistant
            return f"Error while running {name}: {e}"

    def _start_apps(self):
        """Everything in the Start menu (including Store apps): {name: AppID}."""
        if self._apps is None:
            import json
            raw = _powershell("Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress")
            data = json.loads(raw) if raw else []
            if isinstance(data, dict):
                data = [data]
            self._apps = {item["Name"]: item["AppID"] for item in data if item.get("Name")}
        return self._apps

    # ---- apps

    @tool("Open an app on this PC, e.g. Spotify, Chrome, Notepad, Settings.", final=True,
          name=("string", "The app's name"))
    def open_app(self, name):
        key = name.strip().lower()
        if key in BUILTIN_APPS:
            os.startfile(BUILTIN_APPS[key])
            return f"Opening {name}."
        apps = self._start_apps()
        match = _best_match(key, list(apps))
        if not match:
            return f"Error: couldn't find an app called {name}."
        subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + apps[match]])
        return f"Opening {match}."

    @tool("Close an open app's window (politely, like clicking X, so it can still ask to save).",
          final=True, name=("string", "The app's name, e.g. Notepad or Chrome"))
    def close_app(self, name):
        name = name.strip()
        if len(name) < 3:
            return "Error: that name is too short to match safely."
        script = (
            "$n = [WildcardPattern]::Escape($env:JARVIS_TARGET); "
            "$p = Get-Process | Where-Object { $_.MainWindowHandle -ne 0 -and "
            "($_.ProcessName -like \"*$n*\" -or $_.MainWindowTitle -like \"*$n*\") }; "
            "foreach ($x in $p) { [void]$x.CloseMainWindow(); $x.ProcessName }"
        )
        closed = sorted({line.strip() for line in
                         _powershell(script, {"JARVIS_TARGET": name}).splitlines() if line.strip()})
        if not closed:
            return f"Error: no open window matched {name}."
        return "Closed " + ", ".join(closed) + "."

    # ---- web

    @tool("Open a website in the default browser.", final=True,
          url=("string", "The address, e.g. youtube.com"))
    def open_website(self, url):
        url = url.strip()
        if not url.lower().startswith(("http://", "https://")):
            url = "https://" + url
        webbrowser.open(url)
        host = urllib.parse.urlparse(url).netloc.removeprefix("www.")
        return f"Opening {host or url}."

    @tool("Search for something in the browser: the web, YouTube, images or maps.", final=True,
          query=("string", "What to search for"),
          where=(["web", "youtube", "images", "maps"], "Where to search (default web)", False))
    def web_search(self, query, where="web"):
        q = urllib.parse.quote_plus(query)
        urls = {
            "youtube": f"https://www.youtube.com/results?search_query={q}",
            "images": f"https://www.google.com/search?tbm=isch&q={q}",
            "maps": f"https://www.google.com/maps/search/{q}",
        }
        webbrowser.open(urls.get(where) or self.cfg["search_url"].format(q))
        label = {"youtube": "YouTube", "images": "images", "maps": "maps"}.get(where, "the web")
        return f"Searching {label} for {query}."

    @tool("Get the current weather.",
          city=("string", "City name; leave out for the user's own location", False))
    def get_weather(self, city=""):
        place = city.strip() or self.cfg["home_city"]
        units = "m" if self.cfg["units"] == "metric" else "u"
        url = (f"https://wttr.in/{urllib.parse.quote(place)}"
               f"?format=%l:+%C,+%t+(feels+like+%f),+wind+%w,+humidity+%h&{units}")
        req = urllib.request.Request(url, headers={"User-Agent": "curl/8"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            report = resp.read().decode("utf-8", errors="replace").strip()
        report = re.sub(r"[←-⇿]", "", report)  # drop wind-direction arrows
        return re.sub(r"\+(\d)", r"\1", report)           # "+8°C" -> "8°C"

    # ---- sound and media

    @tool("Change the system volume.", final=True,
          action=(["up", "down", "set", "mute"], "up/down a step, set to a level, or toggle mute"),
          level=("integer", "Volume from 0 to 100; only for 'set'", False))
    def volume(self, action, level=None):
        if action == "mute":
            _press(VK["volume_mute"])
            return "Toggled mute."
        if action in ("up", "down"):
            _press(VK["volume_" + action], 5)  # each press is 2%
            return f"Volume {action}."
        if action == "set":
            if level is None:
                return "Error: 'set' needs a level from 0 to 100."
            level = max(0, min(100, int(float(level))))
            _press(VK["volume_down"], 50)       # to 0
            _press(VK["volume_up"], round(level / 2))
            return f"Volume set to {level} percent."
        return f"Error: unknown action {action}."

    @tool("Control whatever music or video is playing.", final=True,
          action=(["play_pause", "next", "previous", "stop"], "What to do"))
    def media(self, action):
        said = {"play_pause": "Done.", "next": "Skipping.", "previous": "Going back.", "stop": "Stopped."}
        if action not in said:
            return f"Error: unknown action {action}."
        _press(VK[action])
        return said[action]

    # ---- time and notes

    @tool("Set a timer or reminder. Jarvis speaks up when it ends.", final=True,
          seconds=("integer", "How long, in seconds (e.g. 300 for 5 minutes)"),
          label=("string", "What it's for, e.g. 'pasta' or 'call mum'", False))
    def set_timer(self, seconds, label=""):
        secs = int(float(seconds))
        if secs <= 0:
            return "Error: the timer must be longer than 0 seconds."
        message = f"Time's up: {label}." if label else "Time's up."
        timer = threading.Timer(secs, self.announce, args=[message])
        timer.daemon = True
        timer.start()
        return f"Timer set for {_human_duration(secs)}."

    @tool("Save a note. Also use this when the user asks you to remember something.", final=True,
          text=("string", "The note"))
    def take_note(self, text):
        with open(self.notes_path, "a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M}  {text.strip()}\n")
        return "Noted."

    @tool("Read back the user's most recent notes.")
    def read_notes(self):
        if not self.notes_path.exists():
            return "There are no notes yet."
        lines = [l.strip() for l in self.notes_path.read_text(encoding="utf-8").splitlines() if l.strip()]
        return "\n".join(lines[-10:]) or "There are no notes yet."

    # ---- system

    @tool("Get the PC's battery level and whether it is charging.")
    def battery(self):
        status = _PowerStatus()
        ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status))
        if status.BatteryLifePercent == 255:
            return "This PC has no battery, or it can't be read."
        state = "charging" if status.ACLineStatus == 1 else "on battery"
        return f"Battery at {status.BatteryLifePercent} percent, {state}."

    @tool("Lock the computer.", final=True)
    def lock_computer(self):
        ctypes.windll.user32.LockWorkStation()
        return "Locking the PC."
