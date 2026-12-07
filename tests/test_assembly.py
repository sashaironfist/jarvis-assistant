"""Turning "the cab sits on top of the body" into positions: parts touch, pairs mirror, rows space out."""

import math
import unittest

from jarvis.assembly import Assembler, assemble, clean_entry, compact_entry, euler_xyz, orientation

BODY = {"n": "body", "s": "box", "on": "", "at": "center", "size": [200, 100, 400]}


def by_name(parts):
    return {p["n"]: p for p in parts}


def bounds(part):
    """Min and max corner of a part that isn't turned (or is turned by whole quarter turns)."""
    r = [math.radians(a) for a in part["r"]]
    turned = [abs(round(math.cos(a))) for a in r]
    d = list(part["d"])
    if turned[0] == 0:
        d[1], d[2] = d[2], d[1]
    if turned[2] == 0:
        d[0], d[1] = d[1], d[0]
    return [part["p"][k] - d[k] / 2 for k in range(3)], [part["p"][k] + d[k] / 2 for k in range(3)]


class Placing(unittest.TestCase):
    def test_the_main_part_stands_on_the_ground_at_hologram_size(self):
        body = assemble([BODY])[0]
        self.assertEqual(body["p"], [0, 0.15, 0])
        self.assertEqual(body["d"], [0.6, 0.3, 1.2])   # the longest side becomes 1.2 units

    def test_attached_parts_touch_their_parent(self):
        parts = by_name(assemble([BODY, {"n": "cab", "s": "box", "on": "body", "at": "top", "pos": [0, 0, 0.5],
                                         "size": [180, 60, 120]},
                                  {"n": "light", "s": "box", "on": "body", "at": "front", "size": [40, 20, 10]}]))
        body_lo, body_hi = bounds(parts["body"])
        cab_lo, cab_hi = bounds(parts["cab"])
        self.assertLess(cab_lo[1], body_hi[1], "the cab overlaps the body a little")
        self.assertGreater(cab_lo[1], body_hi[1] - 0.02, "but sits on it, not in it")
        self.assertAlmostEqual(parts["cab"]["p"][2], 0.3)   # halfway to the front of a 1.2-long body
        light_lo, _ = bounds(parts["light"])
        self.assertLess(light_lo[2], body_hi[2])
        self.assertGreater(parts["light"]["p"][2], body_hi[2])

    def test_every_side(self):
        sides = {"top": (1, 1), "bottom": (1, -1), "front": (2, 1), "back": (2, -1), "right": (0, 1), "left": (0, -1)}
        for side, (axis, sign) in sides.items():
            with self.subTest(side=side):
                body, part = assemble([BODY, {"n": "x", "s": "box", "on": "body", "at": side, "size": [10, 10, 10]}])[:2]
                self.assertGreater(sign * (part["p"][axis] - body["p"][axis]), body["d"][axis] / 2)

    def test_center_is_inside(self):
        body, part = assemble([BODY, {"n": "x", "s": "sphere", "on": "body", "at": "center", "size": [10, 10, 10]}])
        self.assertEqual(part["p"], body["p"])

    def test_unknown_parent_falls_back_sensibly(self):
        parts = by_name(assemble([BODY, {"n": "left wing", "s": "box", "on": "body", "at": "left", "size": [100, 5, 50]},
                                  {"n": "flap", "s": "box", "on": "wing", "at": "back", "size": [80, 3, 10]},
                                  {"n": "flag", "s": "box", "on": "mast", "at": "top", "size": [5, 5, 5]}]))
        self.assertAlmostEqual(parts["flap"]["p"][0], parts["left wing"]["p"][0], "'wing' means the left wing")
        self.assertGreater(parts["flag"]["p"][1], parts["body"]["p"][1], "no mast: it goes on the main body")

    def test_missing_size_is_guessed_from_the_parent(self):
        _, part = assemble([BODY, {"n": "knob", "s": "sphere", "on": "body", "at": "top"}])
        self.assertTrue(all(0 < v < 1 for v in part["d"]))


class Facing(unittest.TestCase):
    def test_rotations(self):
        expected = {"up": [0, 0, 0], "down": [180, 0, 0], "front": [90, 0, 0], "back": [-90, 0, 0],
                    "left": [0, 0, 90], "right": [0, 0, -90]}
        for facing, angles in expected.items():
            with self.subTest(facing=facing):
                self.assertEqual(euler_xyz(orientation("cone", facing)), angles)
        self.assertEqual(euler_xyz(orientation("box", "left")), [0, 0, 0], "boxes don't turn")

    def test_size_is_given_as_the_part_ends_up(self):
        _, wheel = assemble([BODY, {"n": "wheel", "s": "cylinder", "on": "body", "at": "left", "size": [30, 70, 70],
                                    "facing": "left", "mirror": "x"}])[:2]
        self.assertEqual(wheel["r"], [0, 0, 90])
        self.assertAlmostEqual(wheel["d"][1], 0.09)   # the window's cylinder height (its thickness, before turning)
        self.assertAlmostEqual(wheel["d"][0], 0.21)


class Copies(unittest.TestCase):
    wheel = {"n": "wheel", "s": "cylinder", "on": "body", "at": "left", "pos": [0, -0.8, 0.6], "size": [30, 70, 70],
             "facing": "left", "mirror": "xz"}

    def test_mirror_makes_named_copies_on_both_sides(self):
        parts = by_name(assemble([BODY, self.wheel]))
        self.assertEqual(sorted(parts), ["back left wheel", "back right wheel", "body", "front left wheel",
                                         "front right wheel"])
        fl, br = parts["front left wheel"]["p"], parts["back right wheel"]["p"]
        self.assertEqual((fl[0], fl[1], fl[2]), (-br[0], br[1], -br[2]))
        self.assertLess(fl[0], 0)
        self.assertGreater(fl[2], 0)

    def test_side_words_swap(self):
        names = [p["n"] for p in assemble([BODY, {"n": "left headlight", "s": "box", "on": "body", "at": "front",
                                                  "pos": [-0.7, 0, 0], "size": [10, 10, 2], "mirror": "x"}])]
        self.assertEqual(names, ["body", "left headlight", "right headlight"])

    def test_children_follow_every_copy(self):
        parts = by_name(assemble([BODY, self.wheel, {"n": "hubcap", "s": "cylinder", "on": "wheel", "at": "left",
                                                     "size": [5, 30, 30], "facing": "left"}]))
        caps = {n: p for n, p in parts.items() if "hubcap" in n}
        self.assertEqual(len(caps), 4)
        for name, cap in caps.items():
            wheel = parts[name.replace("hubcap", "wheel")]
            self.assertGreater(abs(cap["p"][0]), abs(wheel["p"][0]), f"{name} is on the outside of its wheel")

    def test_limbs_on_a_mirrored_shoulder_get_the_right_names(self):
        names = [p["n"] for p in assemble([BODY, {"n": "left shoulder", "s": "sphere", "on": "body", "at": "left",
                                                  "size": [20, 20, 20], "mirror": "x"},
                                           {"n": "left arm", "s": "cylinder", "on": "left shoulder", "at": "bottom",
                                            "size": [10, 50, 10]}])]
        self.assertEqual(names, ["body", "left shoulder", "right shoulder", "left arm", "right arm"])

    def test_a_mirrored_pair_on_the_centre_line_moves_apart(self):
        parts = assemble([BODY, {"n": "fin", "s": "box", "on": "body", "at": "top", "size": [5, 40, 60], "mirror": "x"}])
        self.assertEqual(len(parts), 3)
        self.assertAlmostEqual(parts[1]["p"][0], -parts[2]["p"][0])
        self.assertGreater(abs(parts[1]["p"][0]), 0.1)

    def test_no_copy_on_top_of_the_original(self):
        parts = assemble([BODY, {"n": "fin", "s": "box", "on": "body", "at": "top", "size": [5, 40, 60], "count": 2,
                                 "arrange": "row_z", "mirror": "x"}])
        self.assertEqual(len(parts), 3)

    def test_rows(self):
        parts = assemble([BODY, {"n": "window", "s": "box", "on": "body", "at": "front", "size": [40, 30, 2],
                                 "count": 3, "arrange": "row_x"}])[1:]
        self.assertEqual([p["n"] for p in parts], ["window 1", "window 2", "window 3"])
        z = [p["p"][0] for p in parts]
        self.assertAlmostEqual(z[1], 0)
        self.assertAlmostEqual(z[0], -z[2])
        self.assertAlmostEqual(z[2] - z[1], z[1] - z[0])

    def test_ring(self):
        disc = {"n": "disc", "s": "cylinder", "on": "", "at": "center", "size": [200, 20, 200]}
        parts = assemble([disc, {"n": "post", "s": "cylinder", "on": "disc", "at": "top", "size": [4, 50, 4],
                                 "count": 8, "arrange": "ring"}])[1:]
        self.assertEqual(len(parts), 8)
        radii = [math.hypot(p["p"][0], p["p"][2]) for p in parts]
        self.assertTrue(all(abs(r - radii[0]) < 1e-3 for r in radii), "all the same distance from the middle")
        self.assertTrue(all(p["p"][1] > 0.1 for p in parts), "on top of the disc")

    def test_spokes(self):
        hub = {"n": "hub", "s": "sphere", "on": "", "at": "center", "size": [100, 100, 100]}
        parts = assemble([hub, {"n": "blade", "s": "box", "on": "hub", "at": "center", "size": [20, 300, 4],
                                "facing": "front", "count": 3, "arrange": "spokes"}])
        centre = parts[0]["p"]
        for blade in parts[1:]:
            with self.subTest(blade=blade["n"]):
                offset = [blade["p"][k] - centre[k] for k in range(3)]
                self.assertAlmostEqual(offset[2], 0, msg="the blades turn around the front-facing axis")
                self.assertAlmostEqual(math.hypot(offset[0], offset[1]), (0.85 * 50 + 150) * 0.012, places=4)
        self.assertGreater(parts[1]["p"][1], centre[1], "the first blade points up")

    def test_part_limit(self):
        assembler = Assembler(max_parts=5)
        made = assembler.add(BODY) + assembler.add({"n": "post", "s": "box", "on": "body", "at": "top",
                                                    "size": [5, 5, 5], "count": 16, "arrange": "row_x"})
        self.assertEqual(len(made), 5)
        self.assertEqual(assembler.add({"n": "more", "s": "box", "size": [1, 1, 1]}), [])


class Repairs(unittest.TestCase):
    """The mistakes small models make, fixed while placing."""

    def test_side_words_move_parts_to_that_side(self):
        parts = by_name(assemble([BODY, {"n": "left headlight", "s": "box", "on": "body", "at": "front", "size": [10, 10, 2]},
                                  {"n": "rear wheel", "s": "cylinder", "on": "body", "at": "left", "size": [30, 70, 70]}]))
        self.assertLess(parts["left headlight"]["p"][0], 0)
        self.assertLess(parts["left rear wheel"]["p"][2], 0)

    def test_parts_on_one_side_are_on_both(self):
        names = sorted(p["n"] for p in assemble([BODY, {"n": "door", "s": "box", "on": "body", "at": "left",
                                                        "size": [2, 60, 80]}]))
        self.assertEqual(names, ["body", "left door", "right door"])

    def test_wheels_roll_sideways(self):
        _, wheel = assemble([BODY, {"n": "front wheel", "s": "cylinder", "on": "body", "at": "bottom",
                                    "size": [35, 55, 35]}])[:2]
        self.assertEqual(wheel["r"], [0, 0, 90])
        self.assertAlmostEqual(wheel["d"][0], wheel["d"][2], msg="round across")
        self.assertLess(wheel["d"][1], wheel["d"][0], msg="and thin")

    def test_blades_become_spokes_once(self):
        fan = [{"n": "housing", "s": "box", "on": "", "at": "center", "size": [100, 50, 100]},
               {"n": "grill", "s": "cylinder", "on": "housing", "at": "front", "size": [110, 70, 110]},
               {"n": "blade", "s": "box", "on": "grill", "at": "center", "size": [100, 10, 20]},
               {"n": "blade", "s": "box", "on": "grill", "at": "center", "size": [100, 10, 20]}]
        parts = assemble(fan)
        self.assertEqual(parts[1]["r"], [90, 0, 0], "the grill faces the front")
        blades = [p for p in parts if "blade" in p["n"]]
        self.assertEqual(len(blades), 3)
        self.assertTrue(all(abs(b["p"][2] - parts[1]["p"][2]) < 1e-6 for b in blades), "turning around the front axis")

    def test_parts_dropped_on_one_spot_spread_out(self):
        ground = {"n": "ground", "s": "box", "on": "", "at": "center", "size": [2000, 20, 1500]}
        rides = [{"n": n, "s": "cylinder", "on": "ground", "at": "top", "size": [300, 300, 300]}
                 for n in ("carousel", "ferris wheel", "coaster")]
        spots = {tuple(p["p"]) for p in assemble([ground] + rides)[1:]}
        self.assertEqual(len(spots), 3)

    def test_wheels_under_a_long_body_go_at_the_four_corners(self):
        parts = assemble([BODY, {"n": "wheel", "s": "cylinder", "on": "body", "at": "bottom", "size": [30, 70, 70],
                                 "mirror": "x"}])[1:]
        self.assertEqual(len(parts), 4)
        self.assertEqual({(p["p"][0] > 0, p["p"][2] > 0) for p in parts},
                         {(True, True), (True, False), (False, True), (False, False)})

    def test_a_right_part_after_a_mirrored_left_one_is_not_built_twice(self):
        wheel = {"s": "cylinder", "on": "body", "at": "left", "size": [30, 70, 70], "mirror": "x"}
        names = [p["n"] for p in assemble([BODY, dict(wheel, n="left wheel"), dict(wheel, n="right wheel"),
                                           {"n": "hubcap", "s": "dome", "on": "right wheel", "at": "right",
                                            "size": [5, 30, 30]}])]
        self.assertEqual(names, ["body", "left wheel", "right wheel", "right hubcap"])

    def test_a_wide_left_wing_on_top_sticks_out_of_the_side(self):
        parts = by_name(assemble([BODY, {"n": "left wing", "s": "wedge", "on": "body", "at": "top",
                                         "pos": [-0.6, 0, 0], "size": [360, 20, 150]}]))
        wing, body = parts["left wing"], parts["body"]
        self.assertLess(wing["p"][0] + wing["d"][0] / 2, body["p"][0] - body["d"][0] / 2 + 0.05)

    def test_tiny_landmarks_grow_with_all_their_parts(self):
        ground = {"n": "ground", "s": "box", "on": "", "at": "center", "size": [1200, 10, 1200]}
        hub = {"n": "hub", "s": "sphere", "on": "ground", "at": "top", "size": [40, 40, 40]}
        rim = {"n": "rim", "s": "torus", "on": "hub", "at": "center", "size": [10, 200, 200], "facing": "front"}
        big = {"n": "coaster", "s": "box", "on": "ground", "at": "top", "pos": [0.5, 0, 0.5], "size": [500, 200, 400]}
        parts = by_name(assemble([ground, hub, rim, big]))
        self.assertAlmostEqual(parts["hub"]["d"][0] / parts["ground"]["d"][0], 100 / 1200, places=3)   # 2.5x at most
        self.assertAlmostEqual(max(parts["rim"]["d"]) / parts["ground"]["d"][0], 500 / 1200, places=3)
        self.assertAlmostEqual(parts["coaster"]["d"][0] / parts["ground"]["d"][0], 500 / 1200, places=3)  # big enough

    def test_a_rotor_hub_is_one_part_and_its_blades_lie_flat(self):
        parts = assemble([BODY, {"n": "rotor hub", "s": "sphere", "on": "body", "at": "top", "size": [30, 30, 30],
                                 "count": 3, "arrange": "spokes"},
                          {"n": "main blade", "s": "box", "on": "rotor hub", "at": "center", "size": [40, 280, 15],
                           "facing": "up", "count": 3, "arrange": "spokes"}])
        self.assertEqual([p["n"] for p in parts if "hub" in p["n"]], ["rotor hub"])
        for blade in parts[2:]:
            self.assertLess(blade["d"][2], blade["d"][1])   # thin along its turning axis...
            self.assertAlmostEqual(abs(blade["r"][0]), 90)  # ...which points up

    def test_windmill_sails_face_forwards(self):
        tower = {"n": "tower", "s": "cylinder", "on": "body", "at": "top", "size": [40, 400, 40]}
        sails = {"n": "sails", "s": "box", "on": "tower", "at": "top", "size": [200, 40, 10], "count": 4,
                 "arrange": "spokes"}
        parts = assemble([BODY, tower, sails])[2:]
        self.assertEqual(len(parts), 4)
        self.assertEqual({round(p["p"][2], 3) for p in parts}, {round(parts[0]["p"][2], 3)})  # in one upright plane
        self.assertEqual(len({round(p["p"][1], 3) for p in parts}), 3)

    def test_a_tail_boom_sticks_out_backwards(self):
        parts = by_name(assemble([BODY, {"n": "tail boom", "s": "box", "on": "body", "at": "back",
                                         "size": [10, 240, 160]}]))
        self.assertEqual(max(parts["tail boom"]["d"]), parts["tail boom"]["d"][2])

    def test_a_cardboard_barn_gets_depth_but_a_fence_does_not(self):
        ground = {"n": "ground", "s": "box", "on": "", "at": "center", "size": [1200, 20, 800]}
        parts = by_name(assemble([ground, {"n": "barn", "s": "box", "on": "ground", "at": "top", "pos": [0.5, 0, 0],
                                           "size": [450, 300, 80]},
                                  {"n": "fence", "s": "box", "on": "ground", "at": "top", "pos": [-0.5, 0, 0],
                                   "size": [400, 100, 10]}]))
        self.assertGreater(parts["barn"]["d"][2], parts["barn"]["d"][0] / 2)
        self.assertLess(parts["fence"]["d"][2], parts["fence"]["d"][0] / 10)

    def test_a_four_legged_body_gets_four_legs_and_no_doubled_shins(self):
        torso = {"n": "torso", "s": "box", "on": "", "at": "center", "size": [140, 60, 300]}
        thigh = {"n": "left thigh", "s": "cylinder", "on": "torso", "at": "bottom", "pos": [-0.7, 0, 0],
                 "size": [28, 100, 28], "mirror": "x"}
        shin = {"n": "left shin", "s": "cylinder", "on": "left thigh", "at": "bottom", "pos": [-0.7, 0, 0],
                "size": [26, 90, 26], "mirror": "x"}
        parts = assemble([torso, thigh, shin])
        thighs = [p for p in parts if "thigh" in p["n"]]
        shins = [p for p in parts if "shin" in p["n"]]
        self.assertEqual((len(thighs), len(shins)), (4, 4))
        for t, s in zip(thighs, shins):   # each shin straight under its thigh
            self.assertAlmostEqual(t["p"][0], s["p"][0])
            self.assertAlmostEqual(t["p"][2], s["p"][2])

    def test_a_robot_standing_up_keeps_two_legs(self):
        body = {"n": "body", "s": "box", "on": "", "at": "center", "size": [100, 160, 60]}
        leg = {"n": "leg", "s": "cylinder", "on": "body", "at": "bottom", "pos": [-0.5, 0, 0], "size": [25, 100, 25],
               "mirror": "x"}
        self.assertEqual(len(assemble([body, leg])), 3)

    def test_a_hull_with_width_and_depth_swapped_is_turned_back(self):
        hull = {"n": "hull", "s": "box", "on": "", "at": "center", "size": [1200, 300, 80]}
        keel = {"n": "keel", "s": "box", "on": "hull", "at": "bottom", "size": [1200, 40, 60]}
        sail = {"n": "sail", "s": "box", "on": "hull", "at": "top", "size": [300, 400, 5]}
        parts = by_name(assemble([hull, keel, sail]))
        for name in ("hull", "keel"):
            self.assertEqual(max(parts[name]["d"]), parts[name]["d"][2], name)
        self.assertLess(parts["sail"]["d"][0], parts["sail"]["d"][2])

    def test_a_wall_stays_a_wall(self):
        parts = assemble([{"n": "castle wall", "s": "box", "on": "", "at": "center", "size": [800, 300, 60]}])
        self.assertGreater(parts[0]["d"][0], parts[0]["d"][2])

    def test_a_flattened_mast_is_made_round(self):
        parts = by_name(assemble([BODY, {"n": "mast", "s": "cylinder", "on": "body", "at": "top",
                                         "size": [180, 450, 30]}]))
        self.assertAlmostEqual(parts["mast"]["d"][0], parts["mast"]["d"][2])

    def test_a_big_wheel_on_a_small_hub_stays_above_ground(self):
        ground = {"n": "ground", "s": "box", "on": "", "at": "center", "size": [1200, 10, 1200]}
        hub = {"n": "hub", "s": "sphere", "on": "ground", "at": "top", "size": [100, 100, 100]}
        rim = {"n": "rim", "s": "torus", "on": "hub", "at": "center", "size": [20, 400, 400], "facing": "left"}
        parts = by_name(assemble([ground, hub, rim]))
        ground_top = parts["ground"]["p"][1] + parts["ground"]["d"][1] / 2
        self.assertGreaterEqual(parts["rim"]["p"][1] - max(parts["rim"]["d"]) / 2, ground_top - 0.01)

    def test_bike_wheels_facing_the_front_are_turned_to_roll_forwards(self):
        frame = {"n": "frame", "s": "box", "on": "", "at": "center", "size": [40, 100, 160]}
        wheel = {"n": "front wheel", "s": "cylinder", "on": "frame", "at": "bottom", "pos": [0, 0, 0.6],
                 "size": [300, 300, 50], "facing": "front"}
        parts = by_name(assemble([frame, wheel]))
        d = parts["front wheel"]["d"]
        self.assertEqual(sorted(d)[0], d[1])           # thin along its axis (the shape's own y)...
        self.assertAlmostEqual(abs(parts["front wheel"]["r"][2]), 90)   # ...which points left to right

    def test_bike_wheels_on_a_short_frame_do_not_overlap(self):
        frame = {"n": "frame", "s": "box", "on": "", "at": "center", "size": [40, 100, 60]}
        wheel = {"s": "cylinder", "on": "frame", "at": "bottom", "size": [300, 300, 50], "facing": "front"}
        parts = by_name(assemble([frame, dict(wheel, n="front wheel", pos=[0, 0, 0.6]),
                                  dict(wheel, n="rear wheel", pos=[0, 0, -0.6])]))
        gap = parts["front wheel"]["p"][2] - parts["rear wheel"]["p"][2]
        self.assertGreater(gap, 300 * parts["frame"]["d"][1] / 100)   # further apart than a wheel is wide

    def test_a_submarine_hull_lies_front_to_back(self):
        parts = assemble([{"n": "hull", "s": "capsule", "on": "", "at": "center", "size": [800, 240, 160]},
                          {"n": "bow", "s": "cone", "on": "hull", "at": "front", "size": [120, 120, 120]}])
        hull, bow = parts
        self.assertGreater(bow["p"][2], hull["p"][2] + 0.3)   # the bow is well in front of the middle
        self.assertAlmostEqual(abs(hull["r"][0]), 90)         # lying down, pointing forwards

    def test_a_long_cylinder_lies_along_its_length(self):
        parts = by_name(assemble([BODY, {"n": "barrel", "s": "cylinder", "on": "body", "at": "top",
                                         "size": [20, 20, 300]}]))
        self.assertAlmostEqual(abs(parts["barrel"]["r"][0]), 90)

    def test_a_wide_flat_cylinder_stays_upright(self):
        parts = by_name(assemble([BODY, {"n": "tower", "s": "cylinder", "on": "body", "at": "top",
                                         "size": [150, 80, 150]}]))
        self.assertEqual(parts["tower"]["r"], [0.0, 0.0, 0.0])

    def test_gable_roof_halves_slope_apart(self):
        walls = {"n": "walls", "s": "box", "on": "", "at": "center", "size": [1200, 800, 600]}
        roof = {"s": "wedge", "on": "walls", "at": "top", "pos": [-0.6, 0, 0], "size": [600, 400, 600]}
        parts = by_name(assemble([walls, dict(roof, n="roof left"), dict(roof, n="roof right", pos=[0.6, 0, 0])]))
        left, right = parts["roof left"], parts["roof right"]
        self.assertAlmostEqual(left["p"][0], -right["p"][0])
        self.assertAlmostEqual(left["p"][0] + left["d"][0] / 2, 0, places=3)   # they meet in the middle
        self.assertNotEqual(left["r"], right["r"])

    def test_tilt_leans_a_part_and_what_hangs_off_it(self):
        tube = {"n": "tube", "s": "box", "on": "body", "at": "top", "size": [10, 100, 10], "tilt": 30}
        cap = {"n": "cap", "s": "sphere", "on": "tube", "at": "top", "size": [20, 20, 20]}
        parts = by_name(assemble([BODY, tube, cap]))
        self.assertAlmostEqual(parts["tube"]["r"][0], 30)
        self.assertGreater(parts["cap"]["p"][2], parts["tube"]["p"][2] + 0.05)   # the top leans to the front
        back = by_name(assemble([BODY, dict(tube, tilt=-30), cap]))
        self.assertLess(back["cap"]["p"][2], back["tube"]["p"][2] - 0.05)

    def test_a_cone_sail_becomes_a_flat_sheet(self):
        hull = {"n": "hull", "s": "box", "on": "", "at": "center", "size": [200, 100, 800]}
        parts = by_name(assemble([hull, {"n": "main sail", "s": "cone", "on": "hull", "at": "top",
                                         "size": [300, 500, 300]}]))
        self.assertEqual(parts["main sail"]["s"], "wedge")
        self.assertLess(parts["main sail"]["d"][0], parts["main sail"]["d"][2] / 5)

    def test_a_sail_on_top_of_a_mast_hangs_behind_it(self):
        hull = {"n": "hull", "s": "box", "on": "", "at": "center", "size": [200, 100, 800]}
        mast = {"n": "mast", "s": "cylinder", "on": "hull", "at": "top", "size": [20, 600, 20]}
        sail = {"n": "main sail", "s": "wedge", "on": "mast", "at": "top", "size": [10, 500, 300]}
        parts = by_name(assemble([hull, mast, sail]))
        mast_top = parts["mast"]["p"][1] + parts["mast"]["d"][1] / 2
        self.assertLess(parts["main sail"]["p"][1], mast_top)              # not floating above the mast
        self.assertLess(parts["main sail"]["p"][2], parts["mast"]["p"][2])  # behind it

    def test_a_loop_de_loop_becomes_an_upright_ring(self):
        ground = {"n": "ground", "s": "box", "on": "", "at": "center", "size": [1200, 10, 1200]}
        loop = {"n": "coaster loop-de-loop", "s": "capsule", "on": "ground", "at": "top", "size": [400, 400, 60]}
        part = by_name(assemble([ground, loop]))["coaster loop-de-loop"]
        self.assertEqual(part["s"], "torus")
        self.assertAlmostEqual(abs(part["r"][2]), 90)   # standing up, ring across the track
        self.assertLess(part["d"][1], part["d"][0] / 5)  # a thin tube

    def test_track_standing_on_end_is_laid_down(self):
        ground = {"n": "ground", "s": "box", "on": "", "at": "center", "size": [1200, 10, 1200]}
        track = {"n": "track straight", "s": "box", "on": "ground", "at": "top", "size": [15, 380, 15]}
        post = {"n": "track support", "s": "box", "on": "ground", "at": "top", "pos": [300, 0, 0], "size": [20, 300, 20]}
        parts = by_name(assemble([ground, track, post]))
        self.assertLess(parts["track straight"]["d"][1], parts["track straight"]["d"][2] / 5)  # lying flat
        self.assertGreater(parts["track support"]["d"][1], parts["track support"]["d"][0])    # posts stay up

    def test_a_huge_ground_is_shrunk_to_table_size(self):
        ground = {"n": "ground", "s": "box", "on": "", "at": "center", "size": [3000, 10, 2000]}
        ride = {"n": "ride", "s": "box", "on": "ground", "at": "top", "size": [400, 400, 400]}
        parts = assemble([ground, ride])
        self.assertAlmostEqual(parts[1]["d"][0] / parts[0]["d"][0], 400 / 1200, places=2)


class Cleaning(unittest.TestCase):
    def test_bad_values_are_replaced(self):
        e = clean_entry({"n": "x" * 99, "s": "blob", "at": "sideways", "pos": [5, "a", 0], "size": [1, -2, 3],
                         "facing": "north", "mirror": "y", "count": 99, "arrange": "pile", "c": "neon"})
        self.assertEqual((len(e["n"]), e["s"], e["at"], e["pos"], e["size"], e["facing"], e["mirror"], e["count"],
                          e["arrange"], e["c"]), (40, "box", "top", [0.0, 0.0, 0.0], None, None, None, 16, None, "primary"))

    def test_hopeless(self):
        for raw in [None, "box", 3, {}]:
            with self.subTest(raw=raw):
                self.assertIsNone(clean_entry(raw))

    def test_compact_drops_defaults(self):
        e = clean_entry({"n": "cab", "s": "box", "on": "body", "at": "top", "size": [1, 2, 3]})
        self.assertEqual(compact_entry(e), {"n": "cab", "s": "box", "on": "body", "at": "top", "size": [1, 2, 3]})


if __name__ == "__main__":
    unittest.main()
