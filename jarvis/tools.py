"""Things Jarvis can do on your PC.

Every Toolbox method marked with @tool becomes a function the AI can call.
To add your own, write a method, decorate it with @tool, describe its
parameters, and return a short string: the AI turns that into a spoken reply.

Anything risky (running a command, shutting down, deleting) asks you first through
self.host.confirm(), which shows a card in the window and, if you spoke, listens for "yes".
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
from pathlib import Path

from . import pc
from .config import ROOT

CREATE_NO_WINDOW = pc.CREATE_NO_WINDOW
MAX_COMMAND_MINUTES = 10   # run_command gives up after this
MAX_COMMAND_OUTPUT = 4000  # characters of a command's output the AI sees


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
    return pc.powershell(script, env_extra, timeout)[1]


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
    "terminal": "wt.exe",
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

# Commands that only look things up. Anything else asks first (and deleting, formatting,
# shutting down and the like always ask, whatever the settings say).
READ_ONLY = re.compile(
    r"^\s*(get-|test-|measure-|select-|where-|sort-|format-|resolve-|find-|compare-|group-|out-string|"
    r"write-output|echo|ipconfig(?!\s*/(release|renew|flushdns))|ping|tracert|nslookup|systeminfo|whoami|hostname|"
    r"tasklist|netstat|dir|ls|type|cat|winget\s+(list|search|show)|powercfg\s+/(a|batteryreport|energy)|wmic\s+\S+\s+get)",
    re.I)
NEVER_KILL = {"system", "smss", "csrss", "wininit", "winlogon", "services", "lsass", "svchost", "dwm",
              "explorer", "fontdrvhost", "registry", "memcompression", "msmpeng"}


def looks_read_only(command):
    if re.search(r"[>]|\|\s*(set|out-file|add-content|remove|stop|clear)", command, re.I):
        return False
    segments = [s for s in re.split(r";|&&|\|\||\|", command) if s.strip()]
    return bool(segments) and all(READ_ONLY.match(s) for s in segments)


def _best_match(query, names):
    q = APP_ALIASES.get(query, query)
    by_lower = {n.lower(): n for n in names}
    if q in by_lower:
        return by_lower[q]
    candidates = [n.lower() for n in names if "uninstall" not in n.lower()]
    squash = lambda s: re.sub(r"[^a-z0-9]", "", s)  # "Q-bit" -> "qbit", matches "qbittorrent"
    sq = squash(q)
    for rule in (lambda n: n.startswith(q),
                 lambda n: q in n,
                 lambda n: all(word in n for word in q.split()),
                 lambda n: len(sq) >= 3 and squash(n).startswith(sq)):
        hits = [n for n in candidates if rule(n)]
        if hits:
            return by_lower[min(hits, key=len)]
    # Typos ("spotfy") are fine, but every word asked for must roughly be there,
    # so "vs code" never opens "Visual Studio".
    for guess in difflib.get_close_matches(q, candidates, n=3, cutoff=0.6):
        if all(difflib.get_close_matches(w, guess.split(), n=1, cutoff=0.75) for w in q.split()):
            return by_lower[guess]
    return None


class _NoHost:
    """Stand-in when the Toolbox is used on its own (tests): never confirms anything."""
    def announce(self, text): print(text)
    def confirm(self, question, detail=""): return False
    def task(self, task_id, label, percent=None, done=False): pass
    def control(self, action): return "Error: not available here."
    def hologram(self, action, text=""): return "Error: holograms need the Jarvis window."


# ---------------------------------------------------------------- the tools

class Toolbox:
    def __init__(self, cfg, host=None):
        self.cfg = cfg
        self.host = host or _NoHost()
        self.notes_path = (ROOT / cfg["notes_file"]).resolve()
        from .attachments import Shelf
        from .memory import Memory
        self.memory = Memory()   # facts about the user (read from profile/memory.json when first needed)
        self.files = Shelf()     # files attached in this session
        self.see = None          # set by the assistant: ask the AI about a picture
        self._apps = None
        from .diagnostics import Diagnostics
        self.diagnostics = Diagnostics(self.host.announce, self.host.task)
        self._schemas = self._build_schemas()

    # ---- plumbing

    def _build_schemas(self):
        schemas = []
        for name in sorted(dir(self)):
            meta = getattr(getattr(self, name), "_tool", None)
            if not meta:
                continue
            description, params, _ = meta
            if "{protocols}" in description:
                description = description.format(protocols=", ".join(self.cfg.get("protocols", {})) or "none")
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

    def _ask(self, question, detail="", always=False):
        """Ask before acting. Things that can't be undone always ask; the rest follow the setting."""
        if always or self.cfg.get("confirm_commands", True):
            return self.host.confirm(question, detail)
        return True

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
        if name.lower() in (self.cfg["name"].lower(), "yourself", "jarvis"):
            return self.host.control("quit")
        script = (
            "$n = [WildcardPattern]::Escape($env:JARVIS_TARGET); "
            "$p = Get-Process | Where-Object { $_.MainWindowHandle -ne 0 -and $_.Id -ne $env:JARVIS_PID -and "
            "($_.ProcessName -like \"*$n*\" -or $_.MainWindowTitle -like \"*$n*\") }; "
            "foreach ($x in $p) { [void]$x.CloseMainWindow(); $x.ProcessName }"
        )
        out = _powershell(script, {"JARVIS_TARGET": name, "JARVIS_PID": str(os.getpid())})
        closed = sorted({line.strip() for line in out.splitlines() if line.strip()})
        if not closed:
            return f"Error: no open window matched {name}."
        return "Closed " + ", ".join(closed) + "."

    @tool("Force-stop a frozen or misbehaving program (it won't get a chance to save). Asks the user first.",
          name=("string", "The program's name, e.g. chrome or notepad"))
    def force_quit(self, name):
        target = name.strip().lower().removesuffix(".exe")
        if len(target) < 3 or target in NEVER_KILL:
            return f"Error: I won't force-stop {name}: Windows needs it."
        out = _powershell("Get-Process | Where-Object { $_.ProcessName -like \"*$env:J_T*\" -and $_.Id -ne $env:J_PID }"
                          " | Select-Object -ExpandProperty ProcessName -Unique", {"J_T": target, "J_PID": str(os.getpid())})
        names = [n for n in out.splitlines() if n.strip() and n.strip().lower() not in NEVER_KILL]
        if not names:
            return f"Error: nothing called {name} is running."
        if not self._ask(f"Force-stop {', '.join(names)}? Anything unsaved will be lost.", always=True):
            return "Cancelled: I left it running."
        _powershell("Stop-Process -Name $env:J_N.Split(',') -Force -ErrorAction SilentlyContinue", {"J_N": ",".join(names)})
        return f"Force-stopped {', '.join(names)}."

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

    @tool("Look up a person, place, thing or event on Wikipedia, for facts you're unsure of or that may be recent.",
          topic=("string", "What to look up"))
    def look_up(self, topic):
        found = pc.wikipedia_summary(topic)
        if not found:
            return f"Error: Wikipedia has nothing on {topic}."
        title, text = found
        return f"From Wikipedia's article '{title}': {text}"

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

    # ---- sound, media and screen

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

    @tool("Change the screen brightness (laptop screens).", final=True,
          action=(["up", "down", "set"], "Brighter, dimmer, or set a level"),
          level=("integer", "Brightness from 0 to 100; only for 'set'", False))
    def brightness(self, action, level=None):
        new = pc.set_brightness(level=level if action == "set" else None,
                                step={"up": 20, "down": -20}.get(action, 0))
        if new is None:
            return "Error: this screen's brightness can't be changed from here (external monitors usually can't)."
        return f"Brightness at {new} percent."

    @tool("Manage windows: minimize everything (show the desktop), bring them back, switch app, "
          "snap the current window left or right, maximize it, or close it.", final=True,
          action=(["minimize_all", "restore_all", "switch", "snap_left", "snap_right", "maximize", "close_window"],
                  "What to do"))
    def windows(self, action):
        k = pc
        keys = {"minimize_all": (k.VK_LWIN, 0x44), "restore_all": (k.VK_LWIN, k.VK_SHIFT, 0x4D),
                "switch": (k.VK_MENU, k.VK_TAB), "snap_left": (k.VK_LWIN, k.VK_LEFT),
                "snap_right": (k.VK_LWIN, k.VK_RIGHT), "maximize": (k.VK_LWIN, k.VK_UP),
                "close_window": (k.VK_MENU, k.VK_F4)}
        if action not in keys:
            return f"Error: unknown action {action}."
        if action == "close_window" and pc.foreground_is_mine():
            return "Error: the active window is mine. Click the window you want closed, then ask again."
        pc.hotkey(*keys[action])
        return {"minimize_all": "Clean slate.", "restore_all": "Windows restored.", "switch": "Switched.",
                "snap_left": "Snapped left.", "snap_right": "Snapped right.", "maximize": "Maximized.",
                "close_window": "Closed it."}[action]

    @tool("Take a screenshot of the whole screen and save it in Pictures\\Screenshots.", final=True)
    def screenshot(self):
        path = pc.screenshot(pc.known_folders()["screenshots"])
        return f"Screenshot saved in your Screenshots folder as {path.stem}."

    @tool("Type text into the window the user is working in, as if typed on the keyboard (dictation).", final=True,
          text=("string", "Exactly what to type"))
    def type_text(self, text):
        if pc.foreground_is_mine():
            return "Error: click the window you want me to type into first."
        pc.type_text(text)
        return "Typed."

    @tool("Read what's on the clipboard, or copy some text to it.",
          action=(["read", "copy"], "Read it, or copy text to it"),
          text=("string", "The text to copy; only for 'copy'", False))
    def clipboard(self, action, text=""):
        if action == "copy":
            if not text:
                return "Error: nothing to copy."
            pc.clipboard_write(text)
            return "Copied to the clipboard."
        content = pc.clipboard_read().strip()
        if not content:
            return "The clipboard is empty, or holds something that isn't text."
        return "The clipboard says: " + (content[:1500] + "..." if len(content) > 1500 else content)

    # ---- files

    @tool("Open a folder (desktop, documents, downloads, pictures, music, videos, screenshots, recycle bin, "
          "or a full path), or find a file by name and open it.",
          action=(["open_folder", "find", "find_and_open"], "Open a folder, list matching files, or open the best match"),
          name=("string", "The folder, or words from the file's name"))
    def files(self, action, name):
        if action == "open_folder":
            key = name.strip().lower().removesuffix(" folder").replace("my ", "")
            if key in ("recycle bin", "trash", "bin"):
                os.startfile("shell:RecycleBinFolder")
                return "Opening the Recycle Bin."
            if key in (self.cfg["name"].lower(), "jarvis"):
                os.startfile(ROOT)
                return f"Opening my folder."
            folder = pc.known_folders().get(key) or Path(name.strip().strip('"'))
            if not folder.is_dir():
                return f"Error: I don't know a folder called {name}."
            os.startfile(folder)
            return f"Opening {folder.name or folder}."
        hits = pc.find_files(name)
        if not hits:
            return f"Error: no files matching {name} in your usual folders."
        if action == "find_and_open":
            os.startfile(hits[0])
            return f"Opening {Path(hits[0]).name}."
        return "Found: " + "; ".join(f"{Path(h).name} in {Path(h).parent.name}" for h in hits)

    # ---- time and notes

    @tool("Set a timer or reminder. Jarvis speaks up when it ends.", final=True,
          seconds=("integer", "How long, in seconds (e.g. 300 for 5 minutes)"),
          label=("string", "What it's for, e.g. 'pasta' or 'call mum'", False))
    def set_timer(self, seconds, label=""):
        secs = int(float(seconds))
        if secs <= 0:
            return "Error: the timer must be longer than 0 seconds."
        message = f"Time's up: {label}." if label else "Time's up."
        timer = threading.Timer(secs, self.host.announce, args=[message])
        timer.daemon = True
        timer.start()
        return f"Timer set for {_human_duration(secs)}."

    @tool("Save a note to read back later: a list, a code, a reminder, something to look up. (For lasting facts "
          "about the user, use remember_fact.)", final=True,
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

    # ---- memory, files and the screen

    @tool("Remember a lasting fact about the user, so you know it in every future conversation: their name, "
          "job, family and friends, likes and dislikes, or how they want things done. Write it as a short "
          "sentence about the user, e.g. 'The user is vegetarian'.", final=True,
          fact=("string", "The fact, as a short sentence"),
          replaces=("string", "Optional: if it updates something you knew (they moved, changed jobs), words from "
                              "the old fact, e.g. 'lives in Leeds'", False))
    def remember_fact(self, fact, replaces=""):
        kept = self.memory.add(fact, replaces)
        return "Got it, I'll remember that." if kept else "Error: there was nothing to remember."

    @tool("Forget facts you remembered about the user, when they ask you to.", final=True,
          about=("string", "What to forget, e.g. 'my job', or 'everything'"))
    def forget_fact(self, about):
        gone = self.memory.forget(about)
        if not gone:
            return "I didn't have anything saved about that."
        return "Forgotten." if len(gone) == 1 else f"Forgotten: {len(gone)} things."

    @tool("Read more of a file the user attached: find the parts that mention a phrase, or read a part by number.",
          name=("string", "The file's name (or part of it)"),
          find=("string", "Optional: words to look for", False),
          part=("integer", "Optional: which part to read, from 1", False))
    def read_file(self, name, find="", part=None):
        file = self.files.find(name)
        if not file:
            have = ", ".join(self.files.files) or "none"
            return f"Error: no attached file called {name}. Attached files: {have}."
        return file.read(find, part)

    @tool("Look at the user's screen and describe what's on it, to answer a question about it (an error "
          "message, a web page, a picture, a game...). Use it only when the user refers to their screen or "
          "what they're looking at. The picture stays on this PC.",
          question=("string", "What to find out from the screen, e.g. 'what does the error say?'"))
    def look_at_screen(self, question):
        if not self.see:
            return "Error: I can't look at the screen right now."
        try:
            jpeg = pc.screen_jpeg()
        except Exception as e:
            return f"Error: I couldn't capture the screen ({e})."
        return "On the screen: " + self.see(
            f"This is a screenshot of the user's PC. {question} Answer precisely: quote any text that matters "
            "(error messages, titles, numbers). Ignore the Jarvis window if you see it.", jpeg)

    # ---- system

    @tool("Report on the PC: an overview (CPU, memory, disk, battery, uptime, network), which apps use the most "
          "CPU or memory, storage, or the battery.",
          what=(["overview", "top_cpu", "top_memory", "storage", "battery"], "What to report (default overview)", False))
    def system_status(self, what="overview"):
        if what == "battery":
            b = pc.battery()
            if not b:
                return "This PC has no battery, or it can't be read."
            return f"Battery at {b[0]} percent, {'charging' if b[1] else 'on battery'}."
        if what in ("top_cpu", "top_memory"):
            procs = pc.top_processes("memory" if what == "top_memory" else "cpu")
            if what == "top_memory":
                return "Most memory: " + ", ".join(f"{pc.friendly_process(p['name'])} {pc.human_bytes(p['memory'])}"
                                                   for p in procs)
            return "Most CPU right now: " + ", ".join(f"{pc.friendly_process(p['name'])} {p['cpu']:.0f}%" for p in procs)
        disks = pc.drives()
        disk_text = ", ".join(f"{d} drive {pc.human_bytes(free)} free of {pc.human_bytes(total)}"
                              for d, free, total in disks)
        if what == "storage":
            return disk_text or "I couldn't read the drives."
        used, total = pc.memory()
        b, ping = pc.battery(), pc.online()
        parts = [f"CPU at {pc.cpu_percent():.0f} percent",
                 f"memory {used / total * 100:.0f} percent used ({pc.human_bytes(used)} of {pc.human_bytes(total)})",
                 disk_text]
        if b:
            parts.append(f"battery {b[0]} percent{' and charging' if b[1] else ''}")
        parts.append(f"up for {pc.human_duration(pc.uptime_seconds())}")
        parts.append(f"online, {ping} milliseconds to the internet" if ping is not None else "offline")
        return "System status: " + "; ".join(p for p in parts if p) + "."

    @tool("Run system diagnostics. light = SFC scan; deep = DISM repair then SFC; sfc or dism on their own; "
          "disk = CHKDSK scan; network = connection check; memory = Windows Memory Diagnostic (needs a restart). "
          "Scans run in their own admin window and Jarvis reports the result when they finish.", final=True,
          kind=(["light", "deep", "sfc", "dism", "disk", "network", "memory"], "Which diagnostics"))
    def diagnostics_scan(self, kind):
        if kind == "network":
            from .diagnostics import network_check
            return network_check()
        if kind == "memory":
            if not self._ask("Windows Memory Diagnostic checks your RAM during a restart. Open it?", always=True):
                return "Cancelled."
            os.startfile("mdsched.exe")
            return "Opening Windows Memory Diagnostic. Choose when to restart, and it tests your memory before Windows starts."
        return self.diagnostics.start(kind)

    @tool("Shut down, restart, sleep, hibernate, sign out or lock the PC, or cancel a planned shutdown. "
          "Asks the user first (except lock and cancel).", final=True,
          action=(["shutdown", "restart", "sleep", "hibernate", "sign_out", "lock", "cancel"], "What to do"))
    def power(self, action):
        if action == "lock":
            ctypes.windll.user32.LockWorkStation()
            return "Locking the PC."
        if action == "cancel":
            done = subprocess.run(["shutdown", "/a"], capture_output=True, creationflags=CREATE_NO_WINDOW)
            return "Shutdown cancelled." if done.returncode == 0 else "There was no shutdown planned."
        questions = {"shutdown": "Shut down the PC? Save your work first.", "restart": "Restart the PC? Save your work first.",
                     "sleep": "Put the PC to sleep?", "hibernate": "Hibernate the PC?",
                     "sign_out": "Sign out of Windows? Open apps will close."}
        if action not in questions:
            return f"Error: unknown action {action}."
        if not self._ask(questions[action], always=True):
            return "Cancelled."
        if action in ("shutdown", "restart"):
            flag = "/s" if action == "shutdown" else "/r"
            subprocess.run(["shutdown", flag, "/t", "30", "/c", f"{self.cfg['name']}: {action} in 30 seconds."],
                           creationflags=CREATE_NO_WINDOW)
            return f"{'Shutting down' if action == 'shutdown' else 'Restarting'} in 30 seconds. Say cancel shutdown to stop it."
        if action == "sleep":
            threading.Timer(2, lambda: ctypes.windll.powrprof.SetSuspendState(0, 0, 0)).start()
            return "Going to sleep. Goodnight."
        if action == "hibernate":
            threading.Timer(2, lambda: subprocess.run(["shutdown", "/h"], creationflags=CREATE_NO_WINDOW)).start()
            return "Hibernating."
        threading.Timer(2, lambda: subprocess.run(["shutdown", "/l"], creationflags=CREATE_NO_WINDOW)).start()
        return "Signing out."

    @tool("Housekeeping: delete old temporary files, empty the Recycle Bin, update all apps with winget, "
          "open Windows Update, make a battery health report, or open Disk Cleanup.", final=True,
          task=(["clean_temp", "empty_recycle_bin", "update_apps", "windows_update", "battery_report", "disk_cleanup"],
                "Which job"))
    def maintenance(self, task):
        if task == "clean_temp":
            if not self._ask("Delete temporary files older than a day? Files in use are skipped.", always=True):
                return "Cancelled."
            return f"Cleaned up {pc.human_bytes(pc.clean_temp())} of temporary files."
        if task == "empty_recycle_bin":
            count, size = pc.recycle_bin()
            if not count:
                return "The Recycle Bin is already empty."
            if not self._ask(f"Permanently delete {count} item{'s' if count != 1 else ''} "
                             f"({pc.human_bytes(size)}) in the Recycle Bin? This can't be undone.", always=True):
                return "Cancelled: the Recycle Bin is untouched."
            pc.empty_recycle_bin()
            return f"Recycle Bin emptied: {pc.human_bytes(size)} freed."
        if task == "update_apps":
            if not self._ask("Update all your apps with winget? It opens a window and may ask for admin rights."):
                return "Cancelled."
            subprocess.Popen(["powershell", "-NoExit", "-Command",
                              "$host.UI.RawUI.WindowTitle = 'J.A.R.V.I.S. // App updates'; winget upgrade --all"],
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
            return "Updating your apps in a new window."
        if task == "windows_update":
            os.startfile("ms-settings:windowsupdate")
            return "Opening Windows Update."
        if task == "battery_report":
            out = ROOT / "profile" / "battery-report.html"
            out.parent.mkdir(exist_ok=True)
            subprocess.run(["powercfg", "/batteryreport", "/output", str(out)], capture_output=True,
                           creationflags=CREATE_NO_WINDOW, timeout=60)
            if not out.exists():
                return "Error: Windows couldn't make a battery report (desktop PCs have none)."
            os.startfile(out)
            return "Battery report ready: it's open in your browser."
        if task == "disk_cleanup":
            subprocess.Popen(["cleanmgr.exe"])
            return "Opening Disk Cleanup."
        return f"Error: unknown task {task}."

    @tool("Run a PowerShell command or a whole multi-line script on this PC when no other tool fits, and get "
          "its output. Good for complicated jobs: loops, pipelines, several steps. Asks the user first, "
          "showing the command.",
          command=("string", "The PowerShell command or script (several lines are fine)"),
          purpose=("string", "In a few words, what it does, e.g. 'list installed printers'"),
          folder=("string", "Optional: the folder to run it in, e.g. 'Downloads' or a full path", False),
          minutes=("number", "Optional: how long it may take, 1 to 10 minutes (default 1.5)", False))
    def run_command(self, command, purpose, folder="", minutes=1.5):
        command = command.strip()
        if not command:
            return "Error: no command given."
        where = self._folder(folder) if folder else None
        if folder and not where:
            return f"Error: I couldn't find the folder {folder}."
        risky = not looks_read_only(command)
        if risky or self.cfg.get("confirm_commands", True):
            shown = f"cd \"{where}\"\n{command}" if where else command
            if not self.host.confirm(f"Run this command to {purpose.rstrip('.')}?", shown):
                return "The user said no, so the command did not run."
        script = f"Set-Location -LiteralPath '{str(where).replace(chr(39), chr(39) * 2)}'; {command}" if where else command
        try:
            minutes = min(max(float(minutes or 1.5), 0.2), MAX_COMMAND_MINUTES)
        except (TypeError, ValueError):
            minutes = 1.5
        try:
            code, out, err = pc.powershell(script, timeout=minutes * 60)
        except subprocess.TimeoutExpired:
            return (f"Error: the command was still running after {minutes:g} minutes, so I stopped it. For long "
                    "jobs, open a terminal window with open_terminal instead.")
        text = "\n".join(t for t in (out, err) if t).strip() or "(no output)"
        if len(text) > MAX_COMMAND_OUTPUT:
            text = text[:MAX_COMMAND_OUTPUT] + "\n...(cut short)"
        return f"Exit code {code}. Output:\n{text}"

    @tool("Open a PowerShell terminal window the user can see and type in, optionally in a folder and "
          "optionally running a command in it first. Use it for long or interactive jobs, or when the user "
          "asks for a terminal, command prompt or PowerShell window.", final=True,
          folder=("string", "Optional: the folder to open it in, e.g. 'Documents' or a full path", False),
          command=("string", "Optional: a command to run in it first (asks the user)", False))
    def open_terminal(self, folder="", command=""):
        where = self._folder(folder) if folder else Path.home()
        if not where:
            return f"Error: I couldn't find the folder {folder}."
        command = (command or "").strip()
        if command and not self.host.confirm("Open a terminal and run this command?", f"cd \"{where}\"\n{command}"):
            return "The user said no, so I didn't open the terminal."
        args = ["powershell.exe", "-NoExit", "-NoLogo"]
        if command:
            args += ["-Command", command]
        subprocess.Popen(args, cwd=str(where), creationflags=subprocess.CREATE_NEW_CONSOLE)
        return f"Terminal open in {where.name or where}." + (" Your command is running in it." if command else "")

    def _folder(self, name):
        """A folder from a full path, or a well-known name like Downloads or Desktop."""
        name = os.path.expandvars(os.path.expanduser(str(name).strip().strip('"')))
        path = Path(name)
        if path.is_absolute():
            return path if path.is_dir() else None
        for base in (Path.home(), Path.home() / "OneDrive"):
            for child in (base / name, base / name.title()):
                if child.is_dir():
                    return child
        return None

    # ---- helper agents

    @tool("Hand a long, many-step job to a helper agent that works on its own for several minutes: "
          "research something and write it up, plan something in detail, work through a set of files. "
          "Only for jobs your other tools can't do in a step or two. Asks the user first.",
          task=("string", "The whole job in the user's words, with every detail and file path they gave"))
    def hand_off(self, task):
        from . import agents
        task = (task or "").strip()
        if not task:
            return "Error: no job given."
        if not self.cfg.get("helper_agent", True):
            return "Error: helper agents are turned off (helper_agent in the settings)."
        answer = ""
        if agents.find_program("hermes"):
            if not self.host.confirm("Hand this job to Hermes? It runs on this PC and can take several minutes.", task):
                return "The user said no, so nothing was handed off."
            self.host.task("agent", "Hermes is working on it…")
            try:
                done, answer = agents.ask_hermes(task, self.cfg.get("hermes_model", ""))
            finally:
                self.host.task("agent", "Hermes", done=True)
            if done:
                return "Hermes finished. Its answer:\n" + agents.short(answer)
        if not (self.cfg.get("claude_fallback", True) and agents.find_program("claude")):
            return "Error: " + ("Hermes couldn't do it: " + agents.short(answer) if answer
                                else "no helper agent is installed (Hermes Agent or Claude Code).")
        why = "Hermes couldn't finish this job. " if answer else ""
        if not self.host.confirm(why + "Ask Claude instead? Claude runs online, so the job is sent to Anthropic.", task):
            return "The user said no to Claude." + (" Hermes's answer was:\n" + agents.short(answer) if answer else "")
        self.host.task("agent", "Claude is working on it…")
        try:
            done, answer = agents.ask_claude(task)
        finally:
            self.host.task("agent", "Claude", done=True)
        return ("Claude finished. Its answer:\n" if done else "Error: Claude couldn't do it either: ") + agents.short(answer)

    # ---- jarvis itself

    @tool("Control yourself: close yourself (quit), restart yourself, or stop listening (mute your microphone).",
          final=True, action=(["quit", "restart", "mute_microphone"], "What to do"))
    def control_yourself(self, action):
        return self.host.control(action)

    @tool("Run one of the user's protocols (a saved routine of actions). Available: {protocols}.", final=True,
          name=("string", "The protocol's name"))
    def run_protocol(self, name):
        protocols = self.cfg.get("protocols", {})
        key = re.sub(r"\s*protocol$", "", name.strip().lower())
        match = key if key in protocols else _best_match(key, list(protocols))
        if not match:
            return f"Error: there's no {name} protocol. You have: {', '.join(protocols) or 'none'}."
        said, errors = [], []
        for step in protocols[match]:
            step = dict(step)
            if "say" in step:
                said.append(step["say"])
                continue
            tool_name, report = step.pop("tool", ""), step.pop("report", False)
            if tool_name == "run_protocol":
                continue  # no protocols inside protocols
            result = self.run(tool_name, step)
            if result.startswith("Error") or result.startswith("Cancelled"):
                errors.append(result.removeprefix("Error: "))
            elif report:  # {"report": true}: say what the tool found (the weather, the system status...)
                said.append(result)
        reply = " ".join(said) or f"{match.title()} protocol complete."
        return reply + (" Some steps failed: " + " ".join(errors) if errors else "")

    # ---- holograms

    @tool("Make a 3D hologram of something the user describes (an object, vehicle, building, gadget...). "
          "It appears in a hologram window they can rotate and zoom.", final=True,
          what=("string", "What to build, with any details the user gave"))
    def make_hologram(self, what):
        return self.host.hologram("make", what)

    @tool("Change the hologram that's showing: edit the model (e.g. 'make the wings longer', 'add a spoiler') "
          "or the view (explode, assemble, spin, stop spinning, change colour, close).", final=True,
          change=("string", "What to change"))
    def change_hologram(self, change):
        return self.host.hologram("change", change)
