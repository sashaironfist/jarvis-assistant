"""Holograms: the AI designs a 3D model from simple shapes, and it appears in the hologram window.

The model is asked for a list of parts (boxes, cylinders, spheres...) as JSON. Ollama's
structured output keeps the JSON valid, and the reply is streamed, so each part appears in
the window the moment it's written: you watch the model being built.
"""

import json
import re
import threading
import time
import urllib.request

SHAPES = ["box", "sphere", "cylinder", "cone", "torus", "capsule", "dome", "wedge"]
COLOURS = ["primary", "secondary", "accent", "glass", "glow"]
MAX_PARTS = 60

SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "parts": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "n": {"type": "string"},
                "s": {"type": "string", "enum": SHAPES},
                "p": {"type": "array", "items": {"type": "number"}},
                "d": {"type": "array", "items": {"type": "number"}},
                "r": {"type": "array", "items": {"type": "number"}},
                "c": {"type": "string", "enum": COLOURS},
            },
            "required": ["n", "s", "p", "d"],
        }},
    },
    "required": ["title", "parts"],
}

RULES = """Coordinates: y is up. The model stands on the ground (lowest point at y=0), centred on x=0, z=0,
and is about 2 units across. The front faces +z.
Each part: "n" short name, "s" shape, "p" [x,y,z] position of its centre, "d" [width,height,depth] size,
"r" [x,y,z] rotation in degrees (leave out if none), "c" colour role: primary, secondary, accent, glass or glow.
Shapes: box; sphere (d = diameters); cylinder, cone and capsule stand upright (d = [diameter, height, diameter]);
dome = half sphere, flat side down; wedge = a ramp, tall at the back (-z) and low at the front (+z);
torus = a ring lying flat (d = [outer diameter, tube thickness, outer diameter]).
To lay a cylinder on its side (wheels, barrels, axles), rotate it 90 degrees around x or z.
Use 12 to 35 parts. Parts must touch or overlap so the model holds together. Include the details that make
it recognisable (wheels, windows, wings, handles, lights, engines...). Symmetric things need both sides as
separate parts: all four wheels of a car (left and right), both wings of a plane, both eyes, both arms.
Use "accent" and "glow" sparingly."""

EXAMPLE = {"title": "Desk lamp", "parts": [
    {"n": "base", "s": "cylinder", "p": [0, 0.04, 0], "d": [0.7, 0.08, 0.7], "c": "secondary"},
    {"n": "lower arm", "s": "cylinder", "p": [0.12, 0.45, 0], "d": [0.06, 0.8, 0.06], "r": [0, 0, -18]},
    {"n": "joint", "s": "sphere", "p": [0.25, 0.85, 0], "d": [0.1, 0.1, 0.1], "c": "accent"},
    {"n": "upper arm", "s": "cylinder", "p": [0.05, 1.05, 0], "d": [0.05, 0.5, 0.05], "r": [0, 0, 60]},
    {"n": "shade", "s": "cone", "p": [-0.25, 1.05, 0], "d": [0.4, 0.35, 0.4], "r": [0, 0, 150], "c": "secondary"},
    {"n": "bulb", "s": "sphere", "p": [-0.3, 0.95, 0], "d": [0.12, 0.12, 0.12], "c": "glow"},
]}


def _vec(v, default, lo, hi):
    try:
        v = [float(x) for x in (v or [])][:3]
    except (TypeError, ValueError):
        v = []
    v += default[len(v):]
    return [round(max(lo, min(hi, x)), 3) for x in v]


def clean_part(part):
    """Keep a part sane: known shape, three numbers per vector, sizes that are visible."""
    if not isinstance(part, dict) or part.get("s") not in SHAPES:
        return None
    return {"n": str(part.get("n") or part["s"])[:40], "s": part["s"],
            "p": _vec(part.get("p"), [0, 0.5, 0], -10, 10),
            "d": [max(0.01, x) for x in _vec(part.get("d"), [0.3, 0.3, 0.3], 0.01, 10)],
            "r": _vec(part.get("r"), [0, 0, 0], -360, 360),
            "c": part.get("c") if part.get("c") in COLOURS else "primary"}


class PartStream:
    """Pulls each complete {...} part out of the "parts" array while the JSON is still arriving."""

    def __init__(self):
        self.text, self.pos, self.closed, self.title = "", None, False, None

    def feed(self, chunk):
        self.text += chunk
        if self.title is None:
            m = re.search(r'"title"\s*:\s*"((?:[^"\\]|\\.)*)"', self.text)
            if m:
                self.title = json.loads(f'"{m.group(1)}"')
        if self.pos is None:
            m = re.search(r'"parts"\s*:\s*\[', self.text)
            if not m:
                return []
            self.pos = m.end()
        if self.closed:
            return []
        # self.pos always sits between parts, so each scan starts outside any object or string
        found, depth, in_str, esc, start = [], 0, False, False, None
        for i in range(self.pos, len(self.text)):
            ch = self.text[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            elif ch == '"':
                in_str = True
            elif ch == "{":
                if depth == 0:
                    start = i
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        found.append(json.loads(self.text[start:i + 1]))
                    except json.JSONDecodeError:
                        pass
                    self.pos = i + 1
            elif ch == "]" and depth == 0:
                self.closed, self.pos = True, i + 1
                break
        return found


def stream_model(cfg, messages, on_part, on_title=None, stop=None):
    """Ask Ollama for a model; calls on_part(part) as each one arrives. Returns the full spec."""
    body = {"model": cfg["llm_model"], "messages": messages, "stream": True, "format": SCHEMA,
            "think": False, "keep_alive": "60m",
            # same context size as the main chat, so Ollama doesn't reload the model
            "options": {"temperature": 0.5, "num_ctx": 8192}}
    req = urllib.request.Request(cfg["ollama_url"].rstrip("/") + "/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    parser, parts = PartStream(), []
    with urllib.request.urlopen(req, timeout=600) as resp:
        for line in resp:
            if stop and stop.is_set():
                break
            if not line.strip():
                continue
            msg = json.loads(line)
            if msg.get("error"):
                raise RuntimeError(msg["error"])
            for raw in parser.feed(msg.get("message", {}).get("content", "")):
                part = clean_part(raw)
                if part and len(parts) < MAX_PARTS:
                    parts.append(part)
                    on_part(part)
            if parser.title and on_title:
                on_title(parser.title)
                on_title = None
            if msg.get("done"):
                break
    return {"title": parser.title or "Model", "parts": parts}


def design_prompt(description):
    return [
        {"role": "system", "content": "You are the 3D design engine of a holographic display. You build models "
                                      "out of simple shapes and reply with JSON only.\n" + RULES},
        {"role": "user", "content": "Build: a desk lamp"},
        {"role": "assistant", "content": json.dumps(EXAMPLE)},
        {"role": "user", "content": f"Build: {description}"},
    ]


def edit_prompt(spec, change):
    compact = json.dumps({"title": spec["title"], "parts": [
        {k: v for k, v in p.items() if not (k == "r" and v == [0, 0, 0]) and not (k == "c" and v == "primary")}
        for p in spec["parts"]]}, separators=(",", ":"))
    return [
        {"role": "system", "content": "You are the 3D design engine of a holographic display. You edit models "
                                      "made of simple shapes and reply with JSON only.\n" + RULES},
        {"role": "user", "content": f"Here is the current model:\n{compact}\n\nChange: {change}\n"
                                    "Reply with the complete updated model: keep every part that shouldn't change."},
    ]


# Things you can say about the view, handled instantly (no AI needed)
VIEW_WORDS = [
    (r"^(?:close|dismiss|hide|clear)\b", ("close", None)),
    (r"\bexplod|\b(?:pull|take|break) (?:it |the model )?apart\b|\bblow (?:it )?up\b", ("explode", None)),
    (r"\b(?:re)?assembl|\bput (?:it )?(?:back )?together\b|\bcollapse\b", ("assemble", None)),
    (r"\bstop (?:spinning|rotating|turning)\b|\bhold (?:it )?still\b|^freeze\b|^stop$", ("spin", False)),
    (r"^(?:spin|rotate|turn)(?: it| the (?:hologram|model|view))?(?: around)?$|^start spinning$", ("spin", True)),
    (r"\breset\b.*\bview\b|^(?:reset|cent(?:re|er))(?: it| the view)?$", ("reset", None)),
    (r"\bwire ?frame\b", ("wireframe", True)),
    (r"^(?:solid|solid view)$", ("wireframe", False)),
]
THEMES = ["cyan", "blue", "gold", "orange", "red", "green", "purple", "white"]


def parse_view(change):
    t = change.lower().strip(" .!?")
    m = re.match(r"^(?:focus|zoom(?: in)?|look|close in) (?:in )?on (?:the |that |its )?(.+)$", t)
    if m:
        return ("focus", m.group(1))
    if re.match(r"^(?:unfocus|stop focusing|show (?:me )?(?:everything|all of it|the whole (?:thing|model))"
                r"|zoom (?:back )?out|back out)$", t):
        return ("focus", None)
    for theme in THEMES:
        if re.search(rf"\b(?:colou?r|make it|turn it|switch to|go)\b.*\b{theme}\b|^{theme}$", t):
            return ("theme", "gold" if theme == "orange" else theme)
    if len(t.split()) <= 6:  # short view commands only; anything longer is a model edit
        for pattern, view in VIEW_WORDS:
            if re.search(pattern, t):
                return view
    return None


class Holograms:
    """Connects the tools to the hologram window (display), which the GUI provides."""

    def __init__(self, cfg, display, announce, log=print):
        self.cfg, self.display, self.announce, self.log = cfg, display, announce, log
        self.spec = None
        self.busy = threading.Event()
        self._stop = threading.Event()

    def handle(self, action, text):
        if action == "make":
            return self._start(text, design_prompt(text), f"Fabricating a hologram of {text.rstrip('.')}.")
        view = parse_view(text)
        if view:
            if not self.display.is_open() and view[0] != "close":
                return "Error: there's no hologram showing. Ask me to make one first."
            found = self.display.view(*view)
            if view[0] == "focus":
                if view[1] is None:
                    return "Showing the whole model."
                return f"Focusing on the {found}." if found else f"I can't find a part called {view[1]}."
            return {"close": "Hologram closed.", "explode": "Exploded view.", "assemble": "Reassembled.",
                    "reset": "View reset.", "theme": f"Switching to {view[1]}.",
                    "wireframe": "Wireframe." if view[1] else "Solid view."}.get(view[0]) or (
                "Spinning." if view[1] else "Holding still.")
        if not self.spec:
            return "Error: there's no hologram to change yet. Ask me to make one first."
        return self._start(text, edit_prompt(self.spec, text), "Updating the hologram.", title=self.spec["title"])

    def _start(self, what, messages, reply, title=None):
        if self.busy.is_set():
            return "I'm still building the last hologram: give me a moment."
        self.busy.set()
        self._stop.clear()
        threading.Thread(target=self._build, args=(what, messages, title), daemon=True).start()
        return reply

    def _build(self, what, messages, title):
        start = time.time()
        try:
            self.display.begin(title or what)
            spec = stream_model(self.cfg, messages, on_part=self.display.add_part,
                                on_title=None if title else self.display.set_title, stop=self._stop)
            if not spec["parts"]:
                raise RuntimeError("the design came back empty")
            self.spec = spec
            self.display.finish({"title": spec["title"], "parts": len(spec["parts"]),
                                 "seconds": round(time.time() - start)})
            self.log(f"  [hologram] {spec['title']}: {len(spec['parts'])} parts in {time.time() - start:.0f}s")
            self.announce(f"Hologram ready: {spec['title']}, {len(spec['parts'])} components.")
        except Exception as e:
            self.log(f"  [hologram error] {e}")
            self.display.fail(str(e))
            self.announce(f"Sorry, the hologram failed: {e}")
        finally:
            self.busy.clear()

    def stop(self):
        self._stop.set()
