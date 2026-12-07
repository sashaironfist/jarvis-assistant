"""Works out where every part of a hologram goes.

Small local AI models are bad at 3D coordinates: asked for positions, they left parts floating in
mid-air, put all four wheels on one side and pointed cylinders the wrong way. So the AI doesn't give
positions. It says what each part is attached to and its real size ("the cab sits on top of the
body, towards the front, 190 cm wide"), and this module turns that into exact positions:

    {"n": "cab", "s": "box", "on": "body", "at": "top", "pos": [0, 0, 0.5], "size": [190, 80, 160]}

Parts touch what they're attached to, pairs are mirror images ("mirror": "x" for wheels, wings,
eyes), rows and rings of identical parts are spaced evenly ("count" and "arrange"), and round parts
point where they're told ("facing"). Children follow their parent's copies: a hubcap described on
one wheel appears on all four.

The output parts are what the hologram window draws: {"n", "s", "p" centre, "d" size, "r" rotation
in degrees (three.js XYZ order), "c" colour role}, scaled so the main part is about a unit across.
"""

import difflib
import math
import re

SHAPES = ["box", "sphere", "cylinder", "cone", "capsule", "dome", "wedge", "torus"]
COLOURS = ["primary", "secondary", "accent", "glass", "glow"]
SIDES = ["top", "bottom", "front", "back", "left", "right", "center"]
FACINGS = ["up", "down", "front", "back", "left", "right"]
MIRRORS = ["x", "z", "xz"]
ARRANGEMENTS = ["row_x", "row_y", "row_z", "ring", "spokes"]
MAX_COPIES = 16    # of one part ("count")
MAX_PARTS = 160    # in a whole model
LANDMARK_GROWTH = 2.5  # at most, for a scene's landmarks (see Assembler._enlarge)
GROUND = 1200     # the widest a scene's ground plate gets (centimetres)
SINK = 0.15        # parts overlap by this share of the thinner one, so they look joined

# x is left (-) to right (+), y is down to up, z is back to front (the front faces the viewer)
DIRECTION = {"right": (0, 1), "left": (0, -1), "top": (1, 1), "up": (1, 1), "bottom": (1, -1), "down": (1, -1),
             "front": (2, 1), "back": (2, -1)}
OPPOSITE = {0: {"left": "right", "right": "left"}, 2: {"front": "back", "back": "front"}}
BLADES = {"blade", "blades", "propeller", "propellers", "rotor", "rotors", "spoke", "spokes", "petal", "petals",
          "vane", "vanes"}
HUBS = {"hub", "mast", "shaft", "axle", "spindle", "spinner", "housing", "motor", "nacelle", "cap", "centre", "center",
        "tower", "pole", "base", "head"}
LONG_WAYS = {"boom", "neck", "barrel", "beam", "handle", "snout", "trunk", "bowsprit", "tailboom"}
THIN = {"wall", "walls", "fence", "sign", "board", "panel", "screen", "door", "gate", "billboard", "banner", "flag",
        "path", "road", "track", "rail", "plate", "sheet", "mat"}
LEGS = {"leg", "legs", "thigh", "thighs", "upper leg"}
WHEELS = {"wheel", "wheels", "tyre", "tire", "tyres", "tires", "rim", "hubcap"}
ROUND = {"cylinder", "cone", "capsule", "dome", "torus"}   # shapes with an axis ("facing" points it)
# Where to put the 2nd, 3rd... part dropped on the same spot (fractions across the side)
SPOTS = [(-0.6, -0.5), (0.6, -0.5), (-0.6, 0.5), (0.6, 0.5), (0, -0.6), (0, 0.6), (-0.6, 0), (0.6, 0)]

# ---------------------------------------------------------------- 3x3 matrices (tuples of rows)

IDENTITY = ((1, 0, 0), (0, 1, 0), (0, 0, 1))


def _mul(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def _apply(m, v):
    return tuple(sum(m[i][k] * v[k] for k in range(3)) for i in range(3))


def _transpose(m):
    return tuple(tuple(m[j][i] for j in range(3)) for i in range(3))


def _columns(x, y, z):
    """The rotation that turns the local x, y and z axes into these directions."""
    return tuple((x[i], y[i], z[i]) for i in range(3))


def _axis(k, sign=1):
    v = [0, 0, 0]
    v[k] = sign
    return tuple(v)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _rotation(axis, angle):
    """Turning by `angle` radians around one of the main axes (0 x, 1 y, 2 z)."""
    c, s = math.cos(angle), math.sin(angle)
    if axis == 0:
        return ((1, 0, 0), (0, c, -s), (0, s, c))
    if axis == 1:
        return ((c, 0, s), (0, 1, 0), (-s, 0, c))
    return ((c, -s, 0), (s, c, 0), (0, 0, 1))


def _diagonal(k):
    """Mirror along axis k."""
    return tuple(tuple((-1 if i == k else 1) if i == j else 0 for j in range(3)) for i in range(3))


def _half(m, size):
    """Half the size of the box that holds a part of this size turned by m."""
    return tuple(sum(abs(m[i][k]) * size[k] for k in range(3)) / 2 for i in range(3))


def euler_xyz(m):
    """Rotation matrix -> degrees for three.js (XYZ order)."""
    y = math.asin(max(-1.0, min(1.0, m[0][2])))
    if abs(m[0][2]) < 0.9999999:
        x, z = math.atan2(-m[1][2], m[2][2]), math.atan2(-m[0][1], m[0][0])
    else:
        x, z = math.atan2(m[2][1], m[1][1]), 0.0
    return [round(math.degrees(a), 2) + 0.0 for a in (x, y, z)]


def orientation(shape, facing):
    """Which way a shape points. Round shapes point their axis (a cone its tip, a dome its top) where
    `facing` says, up by default; a wedge turns its slope that way, to the front by default."""
    if shape == "wedge":
        return {"back": _rotation(1, math.pi), "right": _rotation(1, math.pi / 2),
                "left": _rotation(1, -math.pi / 2)}.get(facing, IDENTITY)
    if shape not in ROUND:
        return IDENTITY
    return {"down": _rotation(0, math.pi), "front": _rotation(0, math.pi / 2), "back": _rotation(0, -math.pi / 2),
            "right": _rotation(2, -math.pi / 2), "left": _rotation(2, math.pi / 2)}.get(facing, IDENTITY)


def _snap(m):
    """Remove floating-point dust (so 90-degree turns give exact zeros and ones)."""
    return tuple(tuple(0.0 if abs(v) < 1e-9 else round(v, 9) for v in row) for row in m)


# ---------------------------------------------------------------- cleaning what the AI wrote

def _numbers(value, count, lo, hi):
    try:
        values = [float(x) for x in value][:count]
    except (TypeError, ValueError):
        return None
    if len(values) < count or not all(math.isfinite(v) for v in values):
        return None
    return [max(lo, min(hi, v)) for v in values]


def clean_entry(raw):
    """One part as the AI described it, with anything missing or invalid filled in. None if hopeless."""
    if not isinstance(raw, dict):
        return None
    shape = raw.get("s") if raw.get("s") in SHAPES else ("box" if raw.get("size") or raw.get("n") else None)
    if not shape:
        return None
    size = _numbers(raw.get("size"), 3, 0, 1e6)
    try:
        count = max(1, min(MAX_COPIES, int(raw.get("count") or 1)))
    except (TypeError, ValueError):
        count = 1
    return {
        "n": (str(raw.get("n") or shape).strip() or shape)[:40],
        "s": shape,
        "on": str(raw.get("on") or "").strip()[:40],
        "at": raw.get("at") if raw.get("at") in SIDES else "top",
        "pos": _numbers(raw.get("pos"), 3, -1.5, 1.5) or [0.0, 0.0, 0.0],
        "size": size if size and all(v > 0 for v in size) else None,
        "facing": raw.get("facing") if raw.get("facing") in FACINGS else None,
        "mirror": raw.get("mirror") if raw.get("mirror") in MIRRORS else None,
        "count": count,
        "arrange": raw.get("arrange") if raw.get("arrange") in ARRANGEMENTS else None,
        "tilt": (_numbers([raw.get("tilt")], 1, -80, 80) or [0.0])[0],
        "c": raw.get("c") if raw.get("c") in COLOURS else "primary",
    }


def compact_entry(entry):
    """The entry without its defaults, for showing the design back to the AI."""
    out = {"n": entry["n"], "s": entry["s"]}
    if entry["on"]:
        out.update(on=entry["on"], at=entry["at"])
    if any(entry["pos"]):
        out["pos"] = [round(v, 2) for v in entry["pos"]]
    if entry["size"]:
        out["size"] = [round(v, 1) for v in entry["size"]]
    for key, default in (("facing", None), ("mirror", None), ("count", 1), ("arrange", None), ("tilt", 0.0),
                         ("c", "primary")):
        if entry.get(key, default) != default:
            out[key] = entry[key]
    return out


# ---------------------------------------------------------------- placing parts

class Copy:
    """One placed copy of a part (a mirrored wheel, the third blade...).

    frame: the directions its children use for top/front/left (turned for blades and rings).
    flip: (x, z) -1 where this copy is a mirror image, so its children swap left/right or front/back.
    side: words like "front left" for copies of mirrored parts, passed on to their children's names."""

    __slots__ = ("centre", "turn", "size", "frame", "flip", "side")

    def __init__(self, centre, turn, size, frame=IDENTITY, flip=(1, 1), side=""):
        self.centre, self.turn, self.size, self.frame, self.flip, self.side = centre, turn, size, frame, flip, side


class Assembler:
    """Feed it parts as the AI writes them; each call returns the new parts ready to draw."""

    def __init__(self, max_parts=MAX_PARTS):
        self.copies = {}    # part name (lower case) -> [Copy]
        self.root = None    # the first part's name: the main body everything hangs off
        self.unit = None    # design units (centimetres) -> hologram units
        self.design = []    # the cleaned entries, in order (shown to the AI when you ask for a change)
        self.max_parts = max_parts
        self.placed = 0
        self.sides = {}     # part name -> the side it was attached at
        self.slots = {}     # (parent, side) -> spots already taken there
        self.entries = {}   # part name -> its entry
        self.swapped = False  # did the AI give the main part's width and depth the wrong way round?
        self.scene = False  # is the main part the ground of a scene?
        self.mirrored = {}  # part name -> is it (or something it hangs from) mirrored left to right?
        self.scale = {}     # part name -> how much its landmark was enlarged (its parts grow with it)

    # Small models make the same few mistakes; fix them here rather than hoping the prompt prevents them
    def _repair(self, entry, parent):
        e = dict(entry, pos=list(entry["pos"]))
        name, side = e["n"].lower(), e["at"]
        parent_entry = self.entries.get(parent) or {}
        parent_name = parent_entry.get("n", parent or "").lower()
        p_size = parent_entry.get("size") or [100, 100, 100]
        words = set(re.findall(r"[a-z]+", name))

        # a shin under a mirrored thigh is already on both sides: mirroring it again doubles it
        if self.mirrored.get(parent) and "x" in (e["mirror"] or ""):
            e["mirror"] = {"x": None, "xz": "z"}.get(e["mirror"], e["mirror"])
            e["pos"][0] = 0

        # legs under a long, low body: a pair at the front and a pair at the back
        if words & LEGS and side == "bottom" and not e["pos"][2] and not e["arrange"] and e["count"] <= 1 \
                and p_size[1] < max(p_size[0], p_size[2]) and "z" not in (e["mirror"] or "") \
                and not self.mirrored.get(parent):
            e["mirror"] = "xz" if "x" in (e["mirror"] or "") or e["pos"][0] or words & {"left", "right"} else "z"
            e["pos"][2] = 0.6
            if not e["pos"][0]:
                e["pos"][0] = -0.7 if "left" in words else 0.7

        # "left wing" on top of the body but as wide as it: it sticks out of the left side
        sided = words & {"left", "right"}
        if len(sided) == 1 and side in ("top", "bottom") and e["size"] and e["size"][0] >= 0.6 * p_size[0] \
                and not sided & set(re.findall(r"[a-z]+", parent_name)):
            side = e["at"] = sided.pop()
            e["pos"][0] = 0

        # "left headlight" on the front of the body: it goes on the left of it
        if words & {"left", "right"} and side not in ("left", "right") and not e["pos"][0] and not e["mirror"] \
                and not (words & {"left", "right"} & set(re.findall(r"[a-z]+", parent_name))):
            e["pos"][0] = -0.6 if "left" in words else 0.6
        if words & {"front", "back", "rear"} and side not in ("front", "back") and not e["pos"][2] \
                and not (words & {"front", "back", "rear"} & set(re.findall(r"[a-z]+", parent_name))):
            e["pos"][2] = 0.6 if "front" in words else -0.6

        # wheels roll sideways; grilles, lenses and dials face out from where they're attached
        round_ = e["s"] in ("cylinder", "torus", "dome", "capsule", "cone")
        if round_ and e["facing"] in ("front", "back") and side == "bottom" and words & WHEELS \
                and not words & {"steering", "ferris", "water", "gear", "spinning"}:
            e["facing"] = None   # wheels under a bike facing the front: they'd roll sideways
        if round_ and not e["facing"] and words & WHEELS:
            e["facing"] = "left" if side in ("left", "right") or e["pos"][2] \
                or (side not in ("front", "back") and p_size[2] >= p_size[0]) else "front"
            e["size"] = self._thin(e["size"], e["facing"])
        elif round_ and not e["facing"] and side in ("front", "back", "left", "right") and words & {
                "grill", "grille", "guard", "lens", "light", "lights", "headlight", "lamp", "dial", "clock", "face",
                "screen", "disc", "disk", "plate", "hub", "porthole", "speaker", "button", "eye", "eyes"}:
            e["facing"] = side
            e["size"] = self._thin(e["size"], side)

        # a loop-de-loop drawn as a capsule or a box: it's an upright ring, along the way the track runs
        if words & {"loop", "loops", "hoop", "hoops"} and e["size"] and e["arrange"] != "spokes":
            big = max(e["size"])
            tube = max(min(e["size"]), 0.06 * big) if min(e["size"]) < 0.3 * big else 0.08 * big
            e["s"], e["facing"] = "torus", e["facing"] if e["s"] == "torus" and e["facing"] else \
                ("left" if p_size[2] >= p_size[0] else "front")
            e["size"] = [tube, big, big] if e["facing"] in ("left", "right") else \
                [big, big, tube] if e["facing"] in ("front", "back") else [big, tube, big]
            if side == "center" and parent == self.root:
                side = e["at"] = "top"

        # a stretch of track standing on end like a pole: it lies along the ground (or the supports)
        if words & {"track", "tracks", "rail", "rails"} and e["s"] == "box" and e["size"] and \
                not words & {"support", "supports", "pillar", "pillars", "post", "posts", "leg", "legs", "column"}:
            w, h, d = e["size"]
            if h > 2 * max(w, d):
                e["size"] = [max(w, d), min(w, d), h] if p_size[2] >= p_size[0] else [h, min(w, d), max(w, d)]

        # a sail drawn as a cone or a flag as a ball: they're thin, flat sheets
        if words & {"sail", "sails"} and not ("mill" in name or "mill" in parent_name) and e["s"] != "box":
            e["s"] = "wedge"
            if e["size"]:
                e["size"] = [min(e["size"]) if min(e["size"]) < 0.2 * max(e["size"]) else 0.05 * max(e["size"]),
                             e["size"][1], max(e["size"][0], e["size"][2])]
        if words & {"sail", "sails"} and "mast" in parent_name and side == "top":
            # a sail "on top of" its mast: it hangs down behind it, its tall edge along the mast
            side = e["at"] = "back"
            e["facing"] = e["facing"] or "back"
        if words & {"flag", "banner", "pennant"} and e["s"] in ("sphere", "cone", "dome", "cylinder") and e["size"]:
            e["s"] = "box"
            e["size"] = [max(e["size"][0], e["size"][2]), e["size"][1], 0.1 * e["size"][1]]

        # blades, propellers and spokes radiate from the middle (but the hub they turn on is just one part)
        windmill = "mill" in name or "mill" in parent_name
        bladed = (words & BLADES or windmill and words & {"sail", "sails"}) and not words & HUBS
        if words & HUBS and e["arrange"] == "spokes":
            e["arrange"], e["count"] = None, 1
        if bladed and e["arrange"] != "spokes":
            if any(d["n"].lower() == name and d["on"].lower() == e["on"].lower() for d in self.design):
                return None   # the same blades again
            e["arrange"], e["count"] = "spokes", e["count"] if e["count"] > 1 else 3
            if e["size"]:
                small, middle, big = sorted(e["size"])
                e["size"] = [middle, big, small]
        if (bladed or e["arrange"] == "spokes") and not e["facing"]:
            on_side = self.sides.get(parent)
            if side in ("top", "bottom", "center") and p_size[1] > 2 * max(p_size[0], p_size[2]):
                e["facing"] = "front"   # the sails on top of a windmill's tower face forwards
            elif on_side not in (None, "center"):
                e["facing"] = {"top": "up", "bottom": "down"}.get(on_side, on_side)
            else:
                e["facing"] = "up" if side in ("top", "bottom") else "front"

        # a boom, neck or barrel sticking out of the front or back is long that way
        if side in ("front", "back") and e["size"] and words & LONG_WAYS and e["size"][2] < max(e["size"]):
            small, middle, big = sorted(e["size"])
            e["size"] = [small, middle, big] if e["size"][0] <= e["size"][1] else [middle, small, big]

        # the main part had width and depth swapped: so do the parts that are the same shape of mistake
        if self.swapped and e["s"] in ("box", "wedge") and e["size"] and not words & THIN \
                and e["size"][2] < 0.25 * e["size"][0]:
            e["size"] = [e["size"][2], e["size"][1], e["size"][0]]

        # a building or vehicle in a scene as thin as a sheet of card: give it some depth
        if self.scene and parent == self.root and e["s"] == "box" and e["size"] and not e["tilt"] and not words & THIN \
                and e["size"][2] < 0.25 * e["size"][0]:
            e["size"][2] = round(0.6 * e["size"][0], 1)

        # a long cylinder or capsule with no direction given lies along its length (a submarine's hull)
        if e["s"] in ("cylinder", "capsule") and not e["facing"] and e["size"] and e["arrange"] != "spokes":
            longest = max(range(3), key=lambda k: e["size"][k])
            if longest != 1 and all(e["size"][longest] > 1.5 * e["size"][k] for k in range(3) if k != longest):
                e["facing"] = "right" if longest == 0 else "front"

        # the two halves of a gable roof slope down to their own sides, meeting in the middle
        sided = words & {"left", "right"}
        if e["s"] == "wedge" and side == "top" and len(sided) == 1 and not e["facing"] and e["size"] \
                and 0.35 * p_size[0] <= e["size"][0] <= 0.65 * p_size[0]:
            e["facing"] = next(iter(sided))
            e["pos"][0] = -0.5 if "left" in sided else 0.5

        # a mast 180 wide and 30 deep: round things are as wide one way across as the other
        if e["s"] in ROUND and e["size"] and e["arrange"] != "spokes":
            along = {"left": 0, "right": 0, "front": 2, "back": 2}.get(e["facing"], 1)
            a, b = [k for k in range(3) if k != along]
            if max(e["size"][a], e["size"][b]) > 2 * min(e["size"][a], e["size"][b]):
                e["size"][a] = e["size"][b] = min(e["size"][a], e["size"][b])

        # a Ferris wheel centred on a small hub that sits on the ground would be half underground
        on_ground = self.scene and (self.entries.get(parent) or {}).get("on", "").lower() == self.root
        if on_ground and side == "center" and e["size"] and e["size"][1] > 1.5 * p_size[1]:
            side = e["at"] = "top"

        # a part on one side of something is there on both sides (unless it says which side it is)
        if side in ("left", "right") and not e["mirror"] and not words & {"left", "right"} and e["arrange"] != "spokes" \
                and "x" not in (parent_entry.get("mirror") or ""):
            e["mirror"] = "x"

        # a mirrored pair on the centre line would be one part: move it out towards the edge
        if "x" in (e["mirror"] or "") and side not in ("left", "right") and not e["pos"][0] and not e["arrange"]:
            e["pos"][0] = -0.7 if "left" in words else 0.7
        if "z" in (e["mirror"] or "") and side not in ("front", "back") and not e["pos"][2] and not e["arrange"]:
            e["pos"][2] = 0.6

        # a bike's wheels at the front and back of a short frame would overlap: spread them apart
        if words & WHEELS and side == "bottom" and e["pos"][2] and e["size"]:
            across = self._thin(e["size"], e["facing"] or "left")
            needed = 0.55 * across[2]
            if abs(e["pos"][2]) * p_size[2] / 2 < needed:
                e["pos"][2] = math.copysign(needed / (p_size[2] / 2), e["pos"][2])

        # wheels under a long body: a pair at the front and a pair at the back
        if words & WHEELS and side == "bottom" and not e["pos"][2] and not e["arrange"] and e["count"] <= 1 \
                and p_size[2] > 1.5 * p_size[0] and "z" not in (e["mirror"] or ""):
            e["mirror"] = "xz" if "x" in (e["mirror"] or "") else "z"
            e["pos"][2] = 0.65

        # several parts dropped on the same spot: spread them out
        if not any(e["pos"]) and not e["arrange"] and side != "center":
            taken = self.slots.setdefault((parent, side), 0)
            footprint = [v for k, v in enumerate(e["size"] or [1, 1, 1]) if k != DIRECTION[side][0]]
            room = [v for k, v in enumerate(p_size) if k != DIRECTION[side][0]]
            if taken and all(f < 0.6 * r for f, r in zip(footprint, room)):
                spot = SPOTS[(taken - 1) % len(SPOTS)]
                axes = [k for k in range(3) if k != DIRECTION[side][0]]
                e["pos"][axes[0]], e["pos"][axes[1]] = spot[0], (spot[1] if axes[1] != 1 else -spot[1] * 0.5)
            self.slots[(parent, side)] = taken + 1
        return e

    @staticmethod
    def _thin(size, facing):
        """A wheel or a dial: round across, thin along the way it faces."""
        if not size:
            return size
        thin, wide = min(size), max(size)
        return [thin, wide, wide] if facing in ("left", "right") else [wide, thin, wide] if facing in ("up", "down") \
            else [wide, wide, thin]

    def add(self, raw):
        entry = clean_entry(raw)
        if entry is None or self.placed >= self.max_parts:
            return []
        if self.root is None:
            self.design.append(entry)
            made = [(entry["n"], self._place_root(entry))]
        else:
            parent = self._find(entry["on"])
            self._enlarge(entry, parent)
            entry = self._repair(entry, parent)
            if entry is None:
                return []
            twin = self._twin(entry["n"])
            if twin:
                # "right wheel" after a mirrored "left wheel": that pair is already there, so this name means
                # its mirror image (anything attached to it goes there)
                first = self.copies[twin][0].flip
                self.copies[entry["n"].lower()] = [c for c in self.copies[twin] if c.flip != first] \
                    or self.copies[twin]
                self.entries[entry["n"].lower()] = self.entries[twin]
                return []
            self.design.append(entry)
            made = [m for copy in self.copies[parent] for m in self._place(entry, copy)]
        self.sides[entry["n"].lower()] = entry["at"]
        self.mirrored[entry["n"].lower()] = "x" in (entry["mirror"] or "") or \
            (self.root != entry["n"].lower() and self.mirrored.get(self._find(entry["on"]), False))
        self.entries.setdefault(entry["n"].lower(), entry)
        key = entry["n"].lower()
        out = []
        for label, copy in made:
            if self.placed >= self.max_parts:
                break
            self.copies.setdefault(key, []).append(copy)
            out.append(self._draw(label, entry, copy))
            self.placed += 1
        return out

    def _enlarge(self, entry, parent):
        """Small models make a scene's landmarks tiny next to its ground: a Ferris wheel the size of a
        bench. Each thing standing on the ground is enlarged, and every part of it grows to match."""
        scale = self.scale.get(parent, 1.0)
        if self.scene and parent == self.root and entry["size"]:
            ground = self.entries[self.root]["size"]
            scale = min(LANDMARK_GROWTH, max(1.0, 0.3 * max(ground[0], ground[2]) / max(entry["size"])))
        if scale != 1.0 and entry["size"]:
            entry["size"] = [round(v * scale, 1) for v in entry["size"]]
        self.scale[entry["n"].lower()] = scale

    def _twin(self, name):
        """For "right wheel": "left wheel", if that part was mirrored left to right."""
        key = name.lower()
        words = set(key.split()) & {"left", "right"}
        if len(words) != 1:
            return None
        word = words.pop()
        other = re.sub(rf"\b{word}\b", "right" if word == "left" else "left", key)
        mirrored = "x" in ((self.entries.get(other) or {}).get("mirror") or "")
        return other if mirrored and other in self.copies else None

    def _find(self, name):
        """The part `name` refers to: exactly, roughly ("wing" for "left wing"), or else the main body."""
        key = name.lower()
        if key in self.copies:
            return key
        plain = re.sub(r"\b(?:the|left|right|front|back|rear|upper|lower)\b", " ", key).split()
        for candidate in self.copies:
            if plain and " ".join(plain) == " ".join(
                    re.sub(r"\b(?:the|left|right|front|back|rear|upper|lower)\b", " ", candidate).split()):
                return candidate
        close = difflib.get_close_matches(key, list(self.copies), n=1, cutoff=0.6)
        return close[0] if close else self.root

    def _place_root(self, entry):
        size = entry["size"] or [100.0, 100.0, 100.0]
        if size[1] < 0.05 * min(size[0], size[2]) and max(size[0], size[2]) > GROUND:
            # the ground of a scene: small models make it far too big for what stands on it
            scale = GROUND / max(size[0], size[2])
            size = [size[0] * scale, max(size[1] * scale, 5.0), size[2] * scale]
            entry["size"] = size
        words = set(re.findall(r"[a-z]+", entry["n"].lower()))
        if entry["s"] in ("box", "wedge") and size[2] < 0.25 * size[0] and size[1] >= 0.05 * size[0] \
                and not words & THIN:
            # a ship's hull 12 m wide and 80 cm deep: the AI swapped width and depth (and will again)
            self.swapped = True
            size = entry["size"] = [size[2], size[1], size[0]]
        if entry["s"] in ("cylinder", "capsule") and not entry["facing"] and size[0] > 1.5 * max(size[1], size[2]):
            # a submarine 8 m wide: it's long the other way, front to back
            self.swapped = True
            size = entry["size"] = [size[2], size[1], size[0]]
        if entry["s"] in ("cylinder", "capsule") and not entry["facing"] and size[2] > 1.5 * size[1]:
            entry["facing"] = "front"
        turn = orientation(entry["s"], entry["facing"])
        local = self._local_size(turn, size)
        self.root, self.unit = entry["n"].lower(), 1.2 / max(size)
        self.scene = size[1] < 0.05 * min(size[0], size[2])
        return Copy((0.0, _half(turn, local)[1], 0.0), turn, local)

    @staticmethod
    def _local_size(turn, world):
        """The AI gives sizes along x, y, z as the part ends up; the window wants them before turning."""
        return [sum(abs(turn[i][j]) * world[i] for i in range(3)) for j in range(3)]

    def _place(self, entry, parent):
        """Every copy of `entry` attached to one copy of its parent: [(name, Copy)]."""
        side, facing, pos = entry["at"], entry["facing"], list(entry["pos"])
        for axis, flipped in ((0, parent.flip[0] < 0), (2, parent.flip[1] < 0)):
            if flipped:  # a mirrored parent: its children are mirrored too
                side, facing = OPPOSITE[axis].get(side, side), OPPOSITE[axis].get(facing, facing)
                pos[axis] = -pos[axis]
        frame = parent.frame
        p_half = _half(_mul(_transpose(frame), parent.turn), parent.size)   # the parent's extent, in its frame
        size = entry["size"] or [2 * h * 0.3 for h in p_half]
        arrange, count = entry["arrange"], entry["count"]
        if count < 2 and arrange != "spokes":
            arrange = None

        if arrange in ("ring", "spokes"):
            normal, sign = self._normal(side, facing, parent, frame)
            a, b = {0: (2, 1), 1: (0, 2), 2: (0, 1)}[normal]   # the two directions across that axis
        placements = []   # (offset from the parent's centre, turn, size before turning, frame for children)
        for i in range(count if arrange else 1):
            if arrange == "spokes":  # blades, rotors, spokes: radiating out, [width, length outward, thickness]
                angle = 2 * math.pi * i / count
                out = tuple(math.cos(angle) * _axis(b)[k] + math.sin(angle) * _axis(a)[k] for k in range(3))
                n = _axis(normal)
                turn = _snap(_columns(_cross(out, n), out, n))
                local = list(size)
                radius = 0.85 * (p_half[a] + p_half[b]) / 2 + local[1] / 2
                offset = [out[k] * radius for k in range(3)]
                if side != "center":
                    offset[normal] = sign * (p_half[normal] + local[2] / 2 - SINK * min(local[2] / 2, p_half[normal]))
                placements.append((offset, turn, local, turn))
                continue
            base = orientation(entry["s"], facing)
            local = self._local_size(base, size)
            child_frame = IDENTITY
            if entry.get("tilt"):   # leaning forwards (the top towards the front) or backwards
                child_frame = _rotation(0, math.radians(entry["tilt"]))
                base = _snap(_mul(child_frame, base))
            turn = base
            offset = [pos[k] * p_half[k] for k in range(3)]
            if arrange == "ring":
                angle = 2 * math.pi * (i + 0.5) / count
                c_half = _half(base, local)
                ra = max(0.0, p_half[a] - (c_half[a] + c_half[b]) / 2)
                rb = max(0.0, p_half[b] - (c_half[a] + c_half[b]) / 2)
                offset[a], offset[b] = ra * math.cos(angle), rb * math.sin(angle)
                spin = _rotation(normal, angle)
                if abs(_apply(spin, _axis(a))[b] - math.sin(angle)) > 1e-6:
                    spin = _rotation(normal, -angle)
                turn, child_frame = _snap(_mul(spin, base)), _snap(spin)
            elif arrange in ("row_x", "row_y", "row_z"):
                along = "xyz".index(arrange[-1])
                if side != "center" and DIRECTION[side][0] == along:
                    along = 2 if along == 0 else 0
                offset[along] = ((2 * i + 1) / count - 1) * p_half[along]
            c_half = _half(turn, local)
            if side != "center":
                k, s = DIRECTION[side]
                offset[k] = s * (p_half[k] + c_half[k] - SINK * min(c_half[k], p_half[k]))
            placements.append((offset, turn, local, child_frame))

        mirrors = [()]
        if entry["mirror"]:
            mirrors += [(0,)] * ("x" in entry["mirror"]) + [(2,)] * ("z" in entry["mirror"])
            if entry["mirror"] == "xz":
                mirrors.append((0, 2))

        made, numbered = [], len(placements) > 1
        for i, (offset, turn, local, child_frame) in enumerate(placements):
            for axes in mirrors:
                o, t, f, flip = list(offset), turn, child_frame, list(parent.flip)
                if any(abs(offset[k]) < 1e-6 for k in axes):
                    continue  # the mirror image would sit on top of the original
                for k in axes:
                    o[k] = -o[k]
                    t = _snap(_mul(_mul(_diagonal(k), t), _diagonal(0)))   # the same shape, mirrored
                    f = _snap(_mul(_mul(_diagonal(k), f), _diagonal(k)))
                    flip[0 if k == 0 else 1] *= -1
                world = _apply(frame, o)
                copy = Copy(tuple(parent.centre[k] + world[k] for k in range(3)), _snap(_mul(frame, t)),
                            list(local), _snap(_mul(frame, f)), tuple(flip), self._side(entry, o, parent))
                label = entry["n"] + (f" {i + 1}" if numbered else "")
                inherited = tuple(k for k, f in ((0, parent.flip[0]), (2, parent.flip[1])) if f < 0)
                made.append((self._name(label, copy.side, inherited + axes), copy))
        return made

    @staticmethod
    def _normal(side, facing, parent, frame):
        """The axis a ring or spokes turn around: where they face (a rotor facing the front), else the
        side they're on, else the parent's own axis."""
        if facing:
            return DIRECTION[facing]
        if side != "center":
            return DIRECTION[side]
        up = _apply(_mul(_transpose(frame), parent.turn), (0, 1, 0))
        k = max(range(3), key=lambda i: abs(up[i]))
        return k, 1 if up[k] >= 0 else -1

    @staticmethod
    def _side(entry, offset, parent):
        """'front left' for a copy of a mirrored part (children of that copy inherit it)."""
        if not entry["mirror"]:
            return parent.side
        words = []
        if "z" in entry["mirror"]:
            words.append("front" if offset[2] > 0 else "back")
        if "x" in entry["mirror"]:
            words.append("right" if offset[0] > 0 else "left")
        return " ".join(words)

    @staticmethod
    def _name(label, side, axes):
        """Copies get told apart: "left wing" -> "right wing", "wheel" -> "front left wheel"."""
        swapped = label
        for k in axes:
            pattern = r"\b(left|right)\b" if k == 0 else r"\b(front|back|rear)\b"
            swapped = re.sub(pattern, lambda m: {"left": "right", "right": "left", "front": "back",
                                                 "back": "front", "rear": "front"}[m.group(1).lower()], swapped,
                             flags=re.IGNORECASE)
        words = [w for w in side.split() if not re.search(rf"\b{w}\b", swapped, re.IGNORECASE)
                 and not (w in ("front", "back") and re.search(r"\b(front|back|rear)\b", swapped, re.IGNORECASE))
                 and not (w in ("left", "right") and re.search(r"\b(left|right)\b", swapped, re.IGNORECASE))]
        return (" ".join(words) + " " + swapped).strip()[:48]

    def _draw(self, label, entry, copy):
        u = self.unit
        return {"n": label, "s": entry["s"],
                "p": [round(v * u, 4) + 0.0 for v in copy.centre],
                "d": [max(0.002, round(v * u, 4)) for v in copy.size],
                "r": euler_xyz(copy.turn),
                "c": entry["c"]}


def assemble(entries, max_parts=MAX_PARTS):
    """A whole design at once -> the parts to draw."""
    assembler = Assembler(max_parts)
    return [part for raw in entries for part in assembler.add(raw)]
