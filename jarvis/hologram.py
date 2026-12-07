"""Holograms: the AI designs a 3D model from simple shapes, and it appears in the hologram window.

The AI lists the parts (boxes, cylinders, spheres...) as JSON, saying what each one is attached to
and its real size rather than giving coordinates, which small models get wrong; assembly.py works
out the positions. Ollama's structured output keeps the JSON valid, and the reply is streamed, so
each part appears in the window the moment it's written: you watch the model being built.
"""

import json
import re
import threading
import time
import urllib.error
import urllib.request

from .assembly import ARRANGEMENTS, COLOURS, FACINGS, MIRRORS, SHAPES, SIDES, Assembler, compact_entry

SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "plan": {"type": "string"},
        "parts": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "n": {"type": "string"},
                "s": {"type": "string", "enum": SHAPES},
                "on": {"type": "string"},
                "at": {"type": "string", "enum": SIDES},
                "pos": {"type": "array", "items": {"type": "number"}},
                "size": {"type": "array", "items": {"type": "number"}},
                "facing": {"type": "string", "enum": FACINGS},
                "mirror": {"type": "string", "enum": MIRRORS},
                "count": {"type": "integer"},
                "arrange": {"type": "string", "enum": ARRANGEMENTS},
                "tilt": {"type": "number"},
                "c": {"type": "string", "enum": COLOURS},
            },
            "required": ["n", "s", "on", "at", "size", "c"],
            "additionalProperties": False,
        }},
    },
    "required": ["title", "plan", "parts"],
    "additionalProperties": False,
}

RULES = """First write "plan": two or three sentences on what makes the thing recognisable, the main pieces it needs and which shapes build each one. For a scene (a park, a farm, a city street), the first part is the ground and the plan picks three to five landmarks that say what the place is, each built from several parts and placed on the ground with "pos" so they don't overlap. A scene is a table-top model: keep the ground about 1200 across and make each landmark 300 to 500 across, so together they fill it.
Then describe the model as a list of parts. The first part is the main body (a bike's frame, a ship's hull, a robot's torso), never a wheel or a small detail. Every other part is attached \
to a part listed before it, so list them from the main forms outwards, then the details.
Each part:
- "n": a short name. "s": the shape.
- "on": the earlier part it's attached to ("" for the first part). "at": which side of that part it sits on: \
top, bottom, front, back, left, right, or center (inside it or through it).
- "pos" (optional): where along that side, as [x, y, z], each from -1 to 1: x from -1 (left) to 1 (right), \
y from -1 (bottom) to 1 (top), z from -1 (back) to 1 (front). 0 is the middle; the side's own number is ignored.
- "size": its real size in centimetres, [width, height, depth]: width is left to right, height is bottom to top, \
depth is back to front. The model faces the viewer, so a car's length is its depth. How big whole things are \
(all their parts together, not the first part), as [width, height, depth]: person [50, 175, 30], bicycle [60, 105, 175], car [180, 140, 450], bus [250, 320, 1200], \
sailing ship [700, 2000, 3000] (hull [700, 400, 3000]), jet [3500, 1200, 3800], house [1000, 800, 900], \
guitar [40, 100, 10], chair [45, 90, 50], table [150, 75, 90], tree [400, 800, 400], dog [30, 60, 90].
- "facing" (optional): where a cylinder, cone, capsule, dome or torus points its axis (a cone its tip, a dome \
its round top): up (the default), down, front, back, left or right. Wheels face left (or right). A wedge is a \
ramp whose slope faces the front unless "facing" says otherwise.
- "tilt" (optional): degrees a part leans, its top towards the front (positive) or the back (negative): a slide's chute, a bike's tubes, a cannon's barrel. Parts attached to it lean with it.
- "mirror" (optional): "x" adds a matching copy on the other side (left and right), "z" front and back, "xz" \
four copies. Use it for every pair (wheels, wings, arms, legs, eyes, lights) and describe one side only. \
Parts attached to a mirrored part are copied with it.
- "count" and "arrange" (optional): several identical parts. "row_x", "row_y" or "row_z": evenly spaced in a \
line along that direction. "ring": around the edge of the side they're on. "spokes": radiating outwards, like \
blades, rotors and spokes; "facing" is the way the rotor faces, and "size" is [width, length outwards, \
thickness].
- "c": primary for most parts, secondary (darker) for tyres, frames and bases, accent for a contrasting \
highlight, glass for windows, glow for lights and screens.
Shapes: box, sphere, cylinder, cone, capsule (a cylinder with rounded ends), dome (half a sphere, flat side \
down), wedge (a ramp, tall at the back and low at the front), torus (a ring; size [outer diameter, tube \
thickness, outer diameter] when it faces up).
Curves are made from these: a roller-coaster loop or a hoop is a torus facing left (standing upright, \
[tube, diameter, diameter]); a coaster track is long thin boxes with "tilt" for the hills, on cylinder supports.
Use real proportions. Use 12 to 40 parts: the shapes that make it recognisable first, then details."""

# Worked examples: they teach the small model the format better than any rules can
EXAMPLES = [
    ("a delivery van", {"title": "Delivery Van", "plan": "A long box body on four wheels, with a tall cargo box at the back and a lower cab at the front. Windows, lights, bumpers and mirrors make it read as a van.", "parts": [
        {"n": "body", "s": "box", "on": "", "at": "center", "size": [200, 110, 520], "c": "primary"},
        {"n": "cargo box", "s": "box", "on": "body", "at": "top", "pos": [0, 0, -0.3], "size": [200, 120, 360],
         "c": "primary"},
        {"n": "cab", "s": "box", "on": "body", "at": "top", "pos": [0, 0, 0.62], "size": [190, 85, 130],
         "c": "primary"},
        {"n": "windscreen", "s": "box", "on": "cab", "at": "front", "pos": [0, 0.15, 0], "size": [170, 60, 6],
         "c": "glass"},
        {"n": "left side window", "s": "box", "on": "cab", "at": "left", "pos": [0, 0.2, 0.1],
         "size": [6, 45, 80], "mirror": "x", "c": "glass"},
        {"n": "wheel", "s": "cylinder", "on": "body", "at": "left", "pos": [0, -0.85, 0.6], "size": [30, 72, 72],
         "facing": "left", "mirror": "xz", "c": "secondary"},
        {"n": "hubcap", "s": "cylinder", "on": "wheel", "at": "left", "size": [5, 36, 36], "facing": "left",
         "c": "accent"},
        {"n": "left headlight", "s": "box", "on": "body", "at": "front", "pos": [-0.7, 0.45, 0],
         "size": [40, 18, 6], "mirror": "x", "c": "glow"},
        {"n": "grille", "s": "box", "on": "body", "at": "front", "pos": [0, 0.3, 0], "size": [90, 30, 5],
         "c": "secondary"},
        {"n": "front bumper", "s": "box", "on": "body", "at": "front", "pos": [0, -0.75, 0], "size": [205, 22, 18],
         "c": "secondary"},
        {"n": "rear bumper", "s": "box", "on": "body", "at": "back", "pos": [0, -0.75, 0], "size": [205, 22, 18],
         "c": "secondary"},
        {"n": "rear door", "s": "box", "on": "cargo box", "at": "back", "size": [160, 105, 4], "c": "secondary"},
        {"n": "left tail light", "s": "box", "on": "cargo box", "at": "back", "pos": [-0.9, -0.4, 0],
         "size": [14, 40, 5], "mirror": "x", "c": "accent"},
        {"n": "left mirror", "s": "box", "on": "cab", "at": "left", "pos": [0, -0.1, 0.8], "size": [10, 22, 14],
         "mirror": "x", "c": "secondary"},
    ]}),
    ("a wind turbine", {"title": "Wind Turbine", "plan": "A very tall thin tower with a capsule-shaped nacelle on top, a hub at its front and three long blades radiating out as spokes.", "parts": [
        {"n": "tower", "s": "cylinder", "on": "", "at": "center", "size": [350, 6000, 350], "c": "primary"},
        {"n": "foundation", "s": "cylinder", "on": "tower", "at": "bottom", "size": [900, 80, 900],
         "c": "secondary"},
        {"n": "door", "s": "box", "on": "tower", "at": "front", "pos": [0, -0.95, 0], "size": [90, 200, 10],
         "c": "secondary"},
        {"n": "nacelle", "s": "capsule", "on": "tower", "at": "top", "pos": [0, 0, -0.3], "size": [320, 320, 1000],
         "facing": "front", "c": "primary"},
        {"n": "hub", "s": "sphere", "on": "nacelle", "at": "front", "size": [300, 300, 300], "c": "secondary"},
        {"n": "nose cone", "s": "cone", "on": "hub", "at": "front", "size": [200, 200, 180], "facing": "front",
         "c": "primary"},
        {"n": "blade", "s": "box", "on": "hub", "at": "center", "size": [180, 3800, 40], "facing": "front",
         "count": 3, "arrange": "spokes", "c": "primary"},
        {"n": "warning light", "s": "sphere", "on": "nacelle", "at": "top", "pos": [0, 0, -0.6],
         "size": [40, 40, 40], "c": "glow"},
    ]}),
    ("a robot", {"title": "Robot", "plan": "A boxy humanoid: torso, head on a neck with glowing eyes, arms built from shoulder, upper arm, forearm and hand, and two legs with feet. One arm and one leg are described and mirrored.", "parts": [
        {"n": "torso", "s": "box", "on": "", "at": "center", "size": [60, 80, 35], "c": "primary"},
        {"n": "chest light", "s": "cylinder", "on": "torso", "at": "front", "pos": [0, 0.3, 0], "size": [16, 16, 4],
         "facing": "front", "c": "glow"},
        {"n": "neck", "s": "cylinder", "on": "torso", "at": "top", "size": [16, 10, 16], "c": "secondary"},
        {"n": "head", "s": "box", "on": "neck", "at": "top", "size": [40, 34, 34], "c": "primary"},
        {"n": "left eye", "s": "sphere", "on": "head", "at": "front", "pos": [-0.45, 0.2, 0], "size": [9, 9, 9],
         "mirror": "x", "c": "glow"},
        {"n": "antenna", "s": "cylinder", "on": "head", "at": "top", "pos": [0.5, 0, 0], "size": [3, 20, 3],
         "c": "secondary"},
        {"n": "left shoulder", "s": "sphere", "on": "torso", "at": "left", "pos": [0, 0.8, 0], "size": [22, 22, 22],
         "mirror": "x", "c": "secondary"},
        {"n": "left upper arm", "s": "cylinder", "on": "left shoulder", "at": "bottom", "size": [14, 38, 14],
         "c": "primary"},
        {"n": "left forearm", "s": "cylinder", "on": "left upper arm", "at": "bottom", "size": [12, 34, 12],
         "c": "primary"},
        {"n": "left hand", "s": "box", "on": "left forearm", "at": "bottom", "size": [14, 14, 10], "c": "secondary"},
        {"n": "hips", "s": "box", "on": "torso", "at": "bottom", "size": [50, 16, 30], "c": "secondary"},
        {"n": "left leg", "s": "cylinder", "on": "hips", "at": "bottom", "pos": [-0.55, 0, 0], "size": [18, 70, 18],
         "mirror": "x", "c": "primary"},
        {"n": "left foot", "s": "box", "on": "left leg", "at": "bottom", "pos": [0, 0, 0.3], "size": [22, 10, 32],
         "c": "secondary"},
    ]}),
    ("a playground", {"title": "Playground", "plan": "A ground plate with three landmarks: a slide (ladder, platform and a sloping chute), a swing set (a top bar on posts with two seats hanging on chains) and a roundabout, plus a bench.", "parts": [
        {"n": "ground", "s": "box", "on": "", "at": "center", "size": [1400, 20, 1000], "c": "secondary"},
        {"n": "slide platform", "s": "box", "on": "ground", "at": "top", "pos": [-0.6, 0, -0.3],
         "size": [120, 200, 120], "c": "primary"},
        {"n": "slide chute", "s": "box", "on": "ground", "at": "top", "pos": [-0.6, 0, 0.12],
         "size": [80, 330, 8], "tilt": -55, "c": "accent"},
        {"n": "ladder rung", "s": "cylinder", "on": "slide platform", "at": "back", "size": [90, 6, 6],
         "facing": "right", "count": 5, "arrange": "row_y", "c": "secondary"},
        {"n": "swing centre post", "s": "cylinder", "on": "ground", "at": "top", "pos": [0.15, 0, 0],
         "size": [12, 260, 12], "c": "primary"},
        {"n": "swing top bar", "s": "cylinder", "on": "swing centre post", "at": "top", "size": [440, 12, 12],
         "facing": "right", "c": "primary"},
        {"n": "swing end post", "s": "cylinder", "on": "swing top bar", "at": "bottom", "pos": [-1, 0, 0],
         "size": [12, 260, 12], "mirror": "x", "c": "primary"},
        {"n": "swing chain", "s": "cylinder", "on": "swing top bar", "at": "bottom", "size": [3, 170, 3],
         "count": 2, "arrange": "row_x", "c": "secondary"},
        {"n": "swing seat", "s": "box", "on": "swing chain", "at": "bottom", "size": [50, 6, 25], "c": "accent"},
        {"n": "roundabout", "s": "cylinder", "on": "ground", "at": "top", "pos": [0.65, 0, 0.5],
         "size": [260, 25, 260], "c": "accent"},
        {"n": "roundabout handle", "s": "cylinder", "on": "roundabout", "at": "top", "size": [6, 70, 6],
         "count": 6, "arrange": "ring", "c": "primary"},
        {"n": "bench", "s": "box", "on": "ground", "at": "top", "pos": [0.6, 0, -0.75], "size": [180, 45, 50],
         "c": "secondary"},
    ]}),
    ("a lighthouse", {"title": "Lighthouse", "plan": "Two stacked cylinders for the striped tower, a gallery with a ring of railing posts, a glass lantern room with a glowing lamp and a cone roof.", "parts": [
        {"n": "lower tower", "s": "cylinder", "on": "", "at": "center", "size": [500, 1400, 500], "c": "primary"},
        {"n": "upper tower", "s": "cylinder", "on": "lower tower", "at": "top", "size": [400, 900, 400],
         "c": "primary"},
        {"n": "stripe", "s": "cylinder", "on": "lower tower", "at": "center", "size": [515, 180, 515], "count": 2,
         "arrange": "row_y", "c": "accent"},
        {"n": "door", "s": "box", "on": "lower tower", "at": "front", "pos": [0, -0.8, 0], "size": [110, 220, 12],
         "c": "secondary"},
        {"n": "window", "s": "box", "on": "upper tower", "at": "front", "size": [60, 90, 12], "count": 3,
         "arrange": "row_y", "c": "glass"},
        {"n": "gallery", "s": "cylinder", "on": "upper tower", "at": "top", "size": [600, 40, 600],
         "c": "secondary"},
        {"n": "railing post", "s": "cylinder", "on": "gallery", "at": "top", "size": [8, 110, 8], "count": 12,
         "arrange": "ring", "c": "secondary"},
        {"n": "lantern room", "s": "cylinder", "on": "gallery", "at": "top", "size": [330, 280, 330], "c": "glass"},
        {"n": "lamp", "s": "sphere", "on": "lantern room", "at": "center", "size": [160, 160, 160], "c": "glow"},
        {"n": "roof", "s": "cone", "on": "lantern room", "at": "top", "size": [380, 220, 380], "c": "secondary"},
        {"n": "ball", "s": "sphere", "on": "roof", "at": "top", "size": [50, 50, 50], "c": "accent"},
    ]}),
]

SYSTEM = ("You are the 3D design engine of a holographic display. You build models out of simple shapes and "
          "reply with JSON only.\n" + RULES)


def _compact(data):
    return json.dumps(data, separators=(",", ":"))


class PartStream:
    """Pulls each complete {...} part out of the "parts" array while the JSON is still arriving."""

    def __init__(self):
        self.text, self.pos, self.closed, self.title = "", None, False, None

    @property
    def plan(self):
        """The plan as far as it's been written (it comes before the parts)."""
        m = re.search(r'"plan"\s*:\s*"((?:[^"\\]|\\.)*)', self.text)
        if not m:
            return ""
        raw = m.group(1)
        if raw.endswith("\\") and not raw.endswith("\\\\"):
            raw = raw[:-1]   # half an escape: wait for the rest
        try:
            return json.loads(f'"{raw}"')
        except json.JSONDecodeError:
            return raw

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


def hologram_model(cfg):
    """The model that designs holograms: its own setting, or the chat model if that's empty."""
    return cfg.get("hologram_model") or cfg["llm_model"]


def set_loaded(cfg, model, keep_alive):
    """Load a model and keep it for keep_alive (like "60m"), or unload it now (0). Never raises."""
    body = json.dumps({"model": model, "keep_alive": keep_alive}).encode()
    req = urllib.request.Request(cfg["ollama_url"].rstrip("/") + "/api/generate", data=body,
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        urllib.request.urlopen(req, timeout=120).close()
    except Exception:
        pass


def stream_model(cfg, messages, on_part, on_title=None, stop=None, on_progress=None):
    """Ask Ollama for a design; calls on_part(part) as each part is placed, and on_progress({"phase":
    "loading" / "planning" / "building", "plan": the plan so far}) as it goes. Returns the full spec:
    {"title", "parts": what the window draws, "design": what the AI wrote (for changes later)}."""
    model = hologram_model(cfg)
    body = {"model": model, "messages": messages, "stream": True, "format": SCHEMA,
            # a separate hologram model is let go as soon as it answers, so the chat model can come back
            "think": False, "keep_alive": "60m" if model == cfg["llm_model"] else 0,
            # same context size as the main chat, so Ollama doesn't reload the model
            "options": {"temperature": 0.4, "num_ctx": 8192}}
    req = urllib.request.Request(cfg["ollama_url"].rstrip("/") + "/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        resp = urllib.request.urlopen(req, timeout=600)
    except urllib.error.HTTPError as e:
        if e.code != 404 or model == cfg["llm_model"]:
            raise
        # the hologram model isn't installed: design with the chat model instead
        return stream_model({**cfg, "hologram_model": ""}, messages, on_part, on_title, stop, on_progress)
    parser, assembler, parts = PartStream(), Assembler(), []
    shown = {"phase": None, "plan": "", "at": 0.0}

    def progress(phase):
        plan = parser.plan
        now = time.time()
        if phase != shown["phase"] or (plan != shown["plan"] and now - shown["at"] > 0.25):
            shown.update(phase=phase, plan=plan, at=now)
            if on_progress:
                on_progress({"phase": phase, "plan": plan})

    progress("loading")
    with resp:
        for line in resp:
            if stop and stop.is_set():
                break
            if not line.strip():
                continue
            msg = json.loads(line)
            if msg.get("error"):
                raise RuntimeError(msg["error"])
            new = parser.feed(msg.get("message", {}).get("content", ""))
            progress("building" if parts or new else "planning")
            for raw in new:
                for part in assembler.add(raw):
                    parts.append(part)
                    on_part(part)
            if parser.title and on_title:
                on_title(parser.title)
                on_title = None
            if msg.get("done"):
                break
    return {"title": parser.title or "Model", "parts": parts,
            "design": [compact_entry(e) for e in assembler.design]}


def design_prompt(description):
    messages = [{"role": "system", "content": SYSTEM}]
    for request, design in EXAMPLES:
        messages += [{"role": "user", "content": f"Build: {request}"},
                     {"role": "assistant", "content": _compact(design)}]
    return messages + [{"role": "user", "content": f"Build: {description}"}]


def edit_prompt(spec, change):
    current = _compact({"title": spec["title"], "parts": spec.get("design") or []})
    return [
        {"role": "system", "content": SYSTEM.replace("You build models", "You edit models")},
        {"role": "user", "content": f"Build: {EXAMPLES[0][0]}"},
        {"role": "assistant", "content": _compact(EXAMPLES[0][1])},
        {"role": "user", "content": f"Here is the current model:\n{current}\n\nChange: {change}\n"
                                    "Reply with the complete updated model, in the same format: keep every part "
                                    "that shouldn't change."},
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
        chat = self.cfg["llm_model"]
        # Two models don't fit in memory together: free the chat model while the hologram model works
        swap = hologram_model(self.cfg) != chat
        try:
            self.display.begin(title or what)
            if swap:
                set_loaded(self.cfg, chat, 0)
            spec = stream_model(self.cfg, messages, on_part=self.display.add_part,
                                on_title=None if title else self.display.set_title, stop=self._stop,
                                on_progress=getattr(self.display, "progress", None))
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
            if swap:  # bring the chat model back, so the next question isn't slow
                threading.Thread(target=set_loaded, args=(self.cfg, chat, "60m"), daemon=True).start()

    def stop(self):
        self._stop.set()
