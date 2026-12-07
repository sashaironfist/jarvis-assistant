"""Slash commands: typed shortcuts like /help, /model and /voice (in the chat or the terminal).

They run straight away, without the AI. Each one is a method below marked with @command; /help and
the chat's autocomplete list are built from these, so a new command only needs a new method.
"""

import difflib
import re

from . import __version__
from .config import MODELS_DIR

ON = {"on", "yes", "true", "1", "enable", "enabled"}
OFF = {"off", "no", "false", "0", "disable", "disabled"}

# Said (or typed) like this, these run instantly, without the AI (see commands.py)
INSTANT = [
    ("close yourself / restart yourself", "Quit or restart Jarvis"),
    ("mute your mic", "Stop listening until you click the orb"),
    ("light system diagnostics", "SFC: checks and repairs Windows' files"),
    ("deep system diagnostics", "DISM, then SFC: repairs the Windows image too"),
    ("run SFC diag / run DISM diag", "Just that scan"),
    ("check disk", "CHKDSK scan of drive C"),
    ("network check", "Connection, latency and DNS"),
    ("how are the diagnostics going", "Progress of a running scan"),
    ("system status", "CPU, memory, drives and battery"),
    ("take a screenshot", "Saved to your Screenshots folder"),
    ("minimise everything / restore windows", "Show the desktop, or bring windows back"),
    ("lock the computer", "Locks Windows"),
    ("cancel the shutdown", "Stops a shutdown or restart in progress"),
    ("<name> protocol", "Runs a protocol (see /protocol)"),
    ("help / what can you do", "This list"),
]
HOLOGRAM_PHRASES = [
    ("explode it / put it back together", "Pull the parts apart, or reassemble"),
    ("focus on <part> / zoom out", "Zoom in on one part, or show everything"),
    ("spin it / stop spinning", "The slow turn"),
    ("make it gold (cyan, red, green...)", "Change the colour"),
    ("wireframe / solid", "Show the mesh"),
    ("reset the view / close the hologram", ""),
]
# Things to just ask for: the AI picks the right tool
ASK = [
    ("Open Spotify / Close Notepad", "Apps"),
    ("Search YouTube for lo-fi music", "Web, YouTube, image and map searches"),
    ("What's the weather in London?", "Weather"),
    ("Volume to 30 / Next song", "Sound and media"),
    ("Set a 10 minute timer for pasta", "Timers"),
    ("Remember that... / What are my notes?", "Notes"),
    ("What's using my CPU?", "The busiest apps"),
    ("Find my resume and open it", "Files in your usual folders"),
    ("Snap this window left / Maximise it", "Windows"),
    ("Brightness to 60", "Screen brightness"),
    ("Look up the Eiffel Tower", "A Wikipedia summary"),
    ("Clean up temp files / Update my apps", "Maintenance (asks first)"),
    ("Shut down / Restart the PC / Sleep", "Power (30 seconds to cancel)"),
    ("Run ipconfig", "Any Windows command (asks first)"),
    ("Make a hologram of a jet engine", "Designs a 3D model you can spin around"),
]
SPOKEN_HELP = ("Here's what I can do. Instant commands: close yourself, restart yourself, light or deep system "
               "diagnostics, run S F C or DISM, check disk, network check, system status, take a screenshot, "
               "minimise everything, lock the computer, and any protocol. Or just ask me to open apps, search the "
               "web, check the weather, set timers, take notes, find files, look things up, control the volume "
               "and power, run commands, or make a hologram. The full list is on screen.")


class Reply:
    """What a command answers. sections: titled lists the window draws neatly (and the terminal prints)."""

    def __init__(self, text, say=None, sections=None, ui=None, speak=False):
        self.text = text          # the short answer (shown above any sections)
        self.say = say            # spoken instead of the text (None: speak the text)
        self.sections = sections  # [{"title": str, "items": [[left, right], ...]}]
        self.ui = ui              # something for the window to do: "open_settings", "clear_chat"
        self.speak = speak        # speak it even if replies to typed messages are muted

    @property
    def spoken(self):
        return self.say if self.say is not None else self.text

    @property
    def full_text(self):
        """Everything as plain text (the terminal, and the window's fallback)."""
        lines = [self.text] if self.text else []
        for section in self.sections or []:
            lines += ["", section["title"]]
            width = min(36, max((len(a) for a, _ in section["items"]), default=0))
            lines += [f"  {a.ljust(width)}  {b}".rstrip() for a, b in section["items"]]
        return "\n".join(lines).strip()

    def __str__(self):
        return self.full_text


def command(name, args="", desc="", aliases=()):
    def mark(fn):
        fn.slash = {"name": name, "args": args, "desc": desc, "aliases": list(aliases)}
        return fn
    return mark


def _pick(query, options, key=lambda o: o):
    """Find what the user meant: an exact name, else the only one that starts with or contains it."""
    q = query.lower().strip()
    names = [(o, key(o).lower()) for o in options]
    for test in (lambda n: n == q or n == q + ":latest",
                 lambda n: n.startswith(q),
                 lambda n: re.search(rf"\b{re.escape(q)}", n),
                 lambda n: q in n):
        found = [o for o, n in names if test(n)]
        if len(found) == 1:
            return found[0], []
        if found:
            return None, found
    return None, []


def _describe_step(step):
    if "say" in step:
        return f'says "{step["say"]}"'
    args = " ".join(str(v) for k, v in step.items() if k != "tool")
    return f"{step.get('tool', '?').replace('_', ' ')} {args}".strip()


class Slash:
    def __init__(self, assistant):
        self.a = assistant
        self.commands = [fn for fn in (getattr(self, n) for n in vars(type(self))) if hasattr(fn, "slash")]
        self.lookup = {}
        for fn in self.commands:
            for name in [fn.slash["name"], *fn.slash["aliases"]]:
                self.lookup[name] = fn

    def catalog(self):
        """For the chat's autocomplete."""
        return [dict(fn.slash) for fn in self.commands]

    def handle(self, text):
        """Returns a Reply if the text is a slash command, else None."""
        t = text.strip()
        if not t.startswith("/"):
            return None
        name, _, args = t[1:].partition(" ")
        name, args = name.lower(), args.strip()
        fn = self.lookup.get(name or "help")
        if not fn:
            close = difflib.get_close_matches(name, list(self.lookup), n=1, cutoff=0.6)
            return Reply(f"I don't know /{name}.{f' Did you mean /{close[0]}?' if close else ''} "
                         f"Type /help to see them all.")
        try:
            result = fn(args)
        except Exception as e:
            return Reply(f"Error: /{fn.slash['name']} didn't work: {e}")
        return result if isinstance(result, Reply) else Reply(str(result))

    # ---- helpers

    def _set(self, changes):
        changes = self.a.apply_settings(changes)
        self.a.emit("settings", changes)  # the window refreshes its switches
        return changes

    def _toggle(self, key, args, label, on_text, off_text):
        value = args.lower()
        if not value:
            now = bool(self.a.cfg.get(key))
            return Reply(f"{label} is {'on' if now else 'off'}. Change it with /{self._name_of(key)} on or off.")
        if value not in ON | OFF:
            return Reply(f"Say on or off, like /{self._name_of(key)} on.")
        self._set({key: value in ON})
        return Reply(on_text if value in ON else off_text)

    @staticmethod
    def _name_of(key):
        return {"speak_typed_replies": "speak", "confirm_commands": "confirm"}.get(key, key)

    def _usage(self, fn):
        s = fn.slash
        line = f"/{s['name']} {s['args']}".strip()
        also = f" (also {', '.join('/' + a for a in s['aliases'])})" if s["aliases"] else ""
        return line, s["desc"] + also

    def _in_window(self):
        return self.a.display is not None

    # ---- the commands (in the order /help lists them)

    @command("help", "[command or topic]", "What I can do: commands, instant phrases and more", aliases=("commands", "?"))
    def help(self, args):
        if args:
            return self._help_on(args.lstrip("/").lower())
        protocols = [(f"{name} protocol", ", ".join(_describe_step(s) for s in steps))
                     for name, steps in (self.a.cfg.get("protocols") or {}).items()]
        sections = [
            {"title": "Slash commands (type these)", "items": [self._usage(fn) for fn in self.commands]},
            {"title": "Instant phrases (say or type them)", "items": INSTANT},
            {"title": "While a hologram is open", "items": HOLOGRAM_PHRASES},
            {"title": "Or just ask (the AI handles these)", "items": ASK},
        ]
        if protocols:
            sections.append({"title": "Protocols", "items": protocols})
        return Reply("Here's what I can do. Type /help <command> for more on one, or /help diagnostics, "
                     "/help holograms or /help protocols.", say=SPOKEN_HELP, sections=sections)

    def _help_on(self, topic):
        if topic in ("diagnostics", "diagnostic", "diag", "diags", "scans"):
            return Reply("System diagnostics need admin rights: Windows asks you to approve, then a window shows "
                         "the scan and I report back when it's done.", sections=[{"title": "Diagnostics", "items": [
                             ("/diag light", "SFC: checks Windows' files and repairs damaged ones (also just /diag)"),
                             ("/diag deep", "DISM, then SFC (DISM repairs the image SFC repairs from)"),
                             ("/diag sfc / /diag dism", "Just that one"),
                             ("/diag disk", "CHKDSK scan of drive C"),
                             ("/diag network", "Connection, latency and DNS (no admin needed)"),
                             ("/diag status", "How the running scan is going"),
                         ]}])
        if topic in ("holograms", "hologram", "holo", "3d"):
            return Reply("Say or type “make a hologram of …”, or /hologram <what>. Drag to rotate, flick it to "
                         "spin, right-drag to pan, scroll to zoom. In exploded view, click a part to focus on it.",
                         sections=[{"title": "While a hologram is open", "items": HOLOGRAM_PHRASES},
                                   {"title": "Commands", "items": [self._usage(self.lookup["hologram"]),
                                                                   self._usage(self.lookup["momentum"])]}])
        if topic in ("protocols", "protocol"):
            return self.protocol("")
        if topic in ("instant", "phrases", "voice"):
            return Reply("These work instantly, said or typed:", sections=[{"title": "Instant phrases", "items": INSTANT}])
        fn = self.lookup.get(topic)
        if fn:
            line, desc = self._usage(fn)
            return Reply(f"{line}: {desc}.")
        return Reply(f"No help on “{topic}”. Try /help, /help diagnostics, /help holograms or /help protocols.")

    @command("new", "", "Start a fresh conversation (I forget this one)", aliases=("clear", "reset"))
    def new(self, args):
        self.a.brain.reset()
        return Reply("Fresh start: I've forgotten our conversation.", ui="clear_chat")

    @command("model", "[name]", "Show or switch the AI model (any Ollama model that can use tools)", aliases=("ai",))
    def model(self, args):
        brain = self.a.brain
        models = brain.installed_models()
        using = lambda m: m["name"] in (brain.model, brain.model + ":latest")  # noqa: E731
        if not args:
            items = [(m["name"], " · ".join(x for x in (m["params"], "in use" if using(m) else "") if x))
                     for m in models]
            return Reply(f"I'm using {brain.model}.", sections=[
                {"title": "AI models on this PC", "items": items},
                {"title": "Switch", "items": [("/model <name>", "Bigger models are smarter but slower"),
                                              ("ollama pull <name>", "Download another (in a terminal)")]}])
        match, several = _pick(args, models, key=lambda m: m["name"])
        if several:
            return Reply(f"Which one? {', '.join(m['name'] for m in several)}.")
        if not match:
            return Reply(f"“{args}” isn't downloaded. Get it in a terminal with: ollama pull {args}")
        if using(match):
            return Reply(f"I'm already using {match['name']}.")
        caps = brain.capabilities(match["name"])
        if caps is not None and "tools" not in caps:
            return Reply(f"{match['name']} can't use tools, so I couldn't open apps, run commands or do anything "
                         f"on your PC with it. Pick one that can (gemma4, qwen3.5, llama3.1...).")
        brain.switch_model(match["name"])
        self._set({"llm_model": match["name"]})
        return Reply(f"Switched to {match['name']}. The first reply takes a little longer while it loads.")

    @command("voice", "[name]", "Show or switch my voice")
    def voice(self, args):
        mouth = self.a.mouth
        if not mouth:
            return Reply("I'm not speaking right now (started with --mute), so there's no voice to change.")
        voices, current = mouth.voices(), mouth.current_voice_id()
        if not args:
            now = next((v["label"] for v in voices if v["id"] == current), "unknown")
            return Reply(f"My voice: {now}.", sections=[
                {"title": "Voices", "items": [(v["label"], "in use" if v["id"] == current else "") for v in voices]},
                {"title": "Switch", "items": [("/voice <name>", "e.g. /voice alan"),
                                              ("/speed <-10 to 10>", "Talk faster or slower")]}])
        match, several = _pick(args, voices, key=lambda v: v["label"])
        if several:
            return Reply(f"Which one? {', '.join(v['label'] for v in several[:6])}.")
        if not match:
            return Reply(f"No voice called “{args}”. Type /voice to see them.")
        self.a.choose_voice(match["id"])
        self.a.emit("settings", {})
        return Reply(f"Voice changed to {match['label']}. How do I sound?", speak=True)

    @command("speed", "[-10 to 10]", "How fast I talk")
    def speed(self, args):
        if not args:
            return Reply(f"Speaking speed is {self.a.cfg['speech_rate']:+d}. Set it with /speed -10 to 10.")
        try:
            rate = max(-10, min(10, int(args.replace("+", ""))))
        except ValueError:
            return Reply("Give me a number from -10 (slow) to 10 (fast), like /speed 2.")
        self._set({"speech_rate": rate})
        return Reply(f"Speed set to {rate:+d}. Like this?", speak=True)

    @command("speech", "[model]", "Show or switch the speech recognition model (how well I understand you)")
    def speech(self, args):
        available = sorted(p.name for p in (MODELS_DIR / "whisper").iterdir() if (p / "model.bin").exists()) \
            if (MODELS_DIR / "whisper").exists() else []
        current = self.a.cfg["whisper_model"]
        if not args:
            notes = {"tiny.en": "fastest", "base.en": "fast", "small.en": "accurate, best for accents",
                     "medium.en": "most accurate, slow"}
            return Reply(f"Speech recognition: {current}.", sections=[{"title": "Downloaded models", "items": [
                (f"/speech {m}", " · ".join(x for x in (notes.get(m, ""), "in use" if m == current else "") if x))
                for m in available]}])
        if not self.a.ears:
            return Reply("Speech recognition is off (no microphone), so there's nothing to switch.")
        match, several = _pick(args, available)
        if not match:
            return Reply(f"Which one? {', '.join(several or available)}.")
        self._set({"whisper_model": match})
        return Reply(f"Speech recognition switched to {match}.")

    @command("status", "[cpu|memory|storage|battery]", "System status: CPU, memory, drives, battery")
    def status(self, args):
        what = {"": "overview", "cpu": "top_cpu", "memory": "top_memory", "ram": "top_memory",
                "storage": "storage", "disk": "storage", "drives": "storage", "battery": "battery"}.get(args.lower())
        if not what:
            return Reply("Try /status, /status cpu, /status memory, /status storage or /status battery.")
        return Reply(self.a.toolbox.run("system_status", {"what": what}))

    @command("diag", "[light|deep|sfc|dism|disk|network|status]", "Run system diagnostics (light = SFC)",
             aliases=("diagnostics",))
    def diag(self, args):
        kind = args.lower() or "light"
        if kind in ("status", "progress"):
            return Reply(self.a.toolbox.diagnostics.status() or "No diagnostics are running.")
        kind = {"quick": "light", "full": "deep", "chkdsk": "disk", "net": "network", "internet": "network",
                "ram": "memory"}.get(kind, kind)
        if kind not in ("light", "deep", "sfc", "dism", "disk", "network", "memory"):
            return Reply("Try /diag light, /diag deep, /diag sfc, /diag dism, /diag disk or /diag network.")
        return Reply(self.a.toolbox.run("diagnostics_scan", {"kind": kind}))

    @command("protocol", "[name]", "List protocols, or run one", aliases=("protocols",))
    def protocol(self, args):
        protocols = self.a.cfg.get("protocols") or {}
        if not args:
            if not protocols:
                return Reply("No protocols yet. Add some under \"protocols\" in config.json.")
            return Reply("Say “<name> protocol”, or type /protocol <name>. Add your own in config.json.", sections=[
                {"title": "Protocols", "items": [(name, ", ".join(_describe_step(s) for s in steps))
                                                 for name, steps in protocols.items()]}])
        return Reply(self.a.toolbox.run("run_protocol", {"name": args}))

    @command("hologram", "[what to make]", "Open the hologram projector, or make a hologram", aliases=("holo",))
    def hologram(self, args):
        if not self._in_window():
            return Reply("Holograms need the Jarvis window (start me without --console or --text).")
        if args:
            return Reply(self.a.hologram("make", args))
        h, display = self.a.holograms, self.a.display
        if h and h.spec and not h.busy.is_set():
            display.show(h.spec)
            return Reply(f"Projecting {h.spec['title']}.")
        display.open()
        return Reply("Projector open. Try /hologram a sports car.")

    @command("momentum", "[0 to 150]", "How far a flicked hologram keeps spinning (percent)")
    def momentum(self, args):
        if not args:
            return Reply(f"Hologram momentum is {round(self.a.cfg.get('hologram_momentum', 0.7) * 100)}%. "
                         f"Set it with /momentum 0 to 150 (0 stops it dead).")
        try:
            value = max(0, min(150, int(args.rstrip("%"))))
        except ValueError:
            return Reply("Give me a percentage from 0 to 150, like /momentum 70.")
        self._set({"hologram_momentum": value / 100})
        if self.a.display:
            self.a.display.set_momentum(value / 100)
        return Reply(f"Hologram momentum set to {value}%." if value else "Holograms now stop when you let go.")

    @command("notes", "", "Read your latest notes")
    def notes(self, args):
        return Reply(self.a.toolbox.run("read_notes", {}))

    @command("note", "<text>", "Save a note")
    def note(self, args):
        if not args:
            return Reply("What should I note? Like /note the wifi password is on the router.")
        return Reply(self.a.toolbox.run("take_note", {"text": args}))

    @command("mute", "", "Turn my microphone off")
    def mute(self, args):
        if not self.a.ears:
            return Reply("There's no microphone in use.")
        self.a.set_mic(False)
        return Reply("Microphone off. Type /unmute or click the orb when you need me.")

    @command("unmute", "", "Turn my microphone back on")
    def unmute(self, args):
        if not self.a.ears:
            return Reply("There's no microphone in use.")
        self.a.set_mic(True)
        return Reply(f"Listening again. Say “Hey {self.a.cfg['name']}”.")

    @command("speak", "[on|off]", "Speak replies to typed messages, or keep the chat silent")
    def speak(self, args):
        return self._toggle("speak_typed_replies", args, "Speaking replies to typed messages",
                            "I'll read my replies out loud.", "Silent chat: I'll only write my replies.")

    @command("confirm", "[on|off]", "Ask before running commands (risky ones always ask)")
    def confirm(self, args):
        return self._toggle("confirm_commands", args, "Asking before commands",
                            "I'll ask before running commands.",
                            "I'll just run harmless commands. Risky ones still ask first.")

    @command("ps", "[command]", "Run a PowerShell command and show its output, or open a terminal window",
             aliases=("terminal", "cmd", "powershell"))
    def ps(self, args):
        if not args.strip():
            return Reply(self.a.toolbox.run("open_terminal", {}))
        result = self.a.toolbox.run("run_command", {"command": args, "purpose": "run your command"})
        self.a.emit("tool", {"name": "run_command", "args": {"command": args}, "result": result})
        if not result.startswith("Exit code"):
            return Reply(result)
        code = result.split(".", 1)[0].removeprefix("Exit code ")
        return Reply("Done." if code == "0" else f"It finished with exit code {code}.", say="Done.")

    @command("update", "[now]", "Check GitHub for a newer Jarvis, or install it (/update now)")
    def update(self, args):
        from . import updates
        if args.strip().lower() == "now":
            ok, text = updates.install()
            return Reply(text)
        info = updates.check()
        if info is None:
            return Reply("I couldn't reach GitHub to check. Are you online?")
        if not info["available"]:
            return Reply(f"You have the newest version ({info['current']}).")
        how = ("Type /update now to install it." if info["can_install"]
               else f"Download it from {info['page']}, unzip it over this folder, and run setup.bat.")
        news = f" Newest change: {info['summary']}." if info["summary"] else ""
        return Reply(f"Version {info['latest']} is out (you have {info['current']}).{news} {how}",
                     say=f"Version {info['latest']} is out. The details are in the chat.")

    @command("memory", "[forget <words>|forget all]", "What I remember about you, or forget some of it",
             aliases=("memories",))
    def memory(self, args):
        mem = self.a.toolbox.memory
        words = args.strip()
        if words.lower().startswith("forget"):
            what = words[6:].strip()
            if not what:
                return Reply("Forget what? Like /memory forget my job, or /memory forget all.")
            gone = mem.forget(what)
            return Reply(f"Forgotten: {', '.join(gone)}." if gone else "I didn't have anything saved about that.")
        if not mem.facts:
            return Reply("I don't remember anything about you yet. Tell me “remember that I…”.")
        return Reply(f"I remember {len(mem.facts)} things about you.",
                     sections=[{"title": "What I remember", "items": [[f["text"], f["date"]] for f in mem.facts]}],
                     say=f"I remember {len(mem.facts)} things about you. They're in the chat.")

    @command("effort", "[quick|normal|thorough]", "How much thought goes into my answers")
    def effort(self, args):
        levels = {"quick": "Quick answers: short and fast.", "normal": "Normal answers: a sentence or two.",
                  "thorough": "Thorough answers: I'll think first and give more detail. A little slower."}
        value = args.lower().strip()
        if not value:
            return Reply(f"Effort is {self.a.cfg.get('effort', 'normal')}. Change it with /effort quick, normal "
                         "or thorough, or right-click the window.")
        if value not in levels:
            return Reply("Pick quick, normal or thorough, like /effort thorough.")
        self._set({"effort": value})
        return Reply(levels[value])

    @command("settings", "", "Open the settings")
    def settings(self, args):
        if not self._in_window():
            return Reply("Settings are in the Jarvis window, or in config.json.")
        return Reply("Opening settings.", ui="open_settings")

    @command("shortcut", "", "Put a Jarvis shortcut on the desktop")
    def shortcut(self, args):
        from .shortcut import create_shortcut
        return Reply(f"Shortcut made: {create_shortcut(self.a.cfg).stem} is on your desktop.")

    @command("version", "", "Version and what I'm running on", aliases=("about",))
    def version(self, args):
        cfg, mouth = self.a.cfg, self.a.mouth
        voice = next((v["label"] for v in mouth.voices() if v["id"] == mouth.current_voice_id()), "") if mouth else ""
        return Reply(f"{cfg['name']} {__version__}.", say=f"{cfg['name']} version {__version__}.", sections=[
            {"title": "Running on", "items": [("AI model", self.a.brain.model),
                                              ("Speech recognition", cfg["whisper_model"] if self.a.ears else "off"),
                                              ("Voice", voice or "off")]}])

    @command("restart", "", "Restart Jarvis")
    def restart(self, args):
        return Reply(self.a.control("restart"))

    @command("quit", "", "Close Jarvis", aliases=("exit", "close"))
    def quit(self, args):
        return Reply(self.a.control("quit"))
