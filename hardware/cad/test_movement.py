"""The no-lathe movement: every arbor, shaft, bushing and spacer is a catalogue part, and every height
comes from a shim stack, a flush end or the shaft jig, never from cutting or measuring."""
import unittest

import design as D
import layout as L

LASER_TOL = 0.13
STOCK_SHIMS = {0.1, 0.2, 0.3, 0.5, 1.0}          # Accu HSHN thicknesses used


def bb(part, i=0):
    return part.placed()[i].BoundingBox()


class MovementStackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = {p.name: p for p in D.gears() + D.hands() + D.arbors() + D.electronics() + D.tooling()}

    def test_nested_arbors_run_with_a_tenth_of_play(self):
        pairs = [(D.ARBOR_I["d"], D.ARBOR_II["bore"]), (D.ARBOR_II["od"], D.ARBOR_III["bore"]),
                 (D.ARBOR_III["od"], D.NEEDLE_ARBOR["bore"]), (D.NEEDLE_ARBOR["od"], D.CANNON.bore),
                 (D.ARBOR_I["d"], D.BUSH_CENTRE.bore)]
        for shaft, bore in pairs:
            with self.subTest(shaft=shaft):
                self.assertTrue(0.05 <= bore - shaft <= 0.15, (shaft, bore))
        for shaft, bore in ((D.SENSOR_PIN["d"], D.BUSH_SENSOR.bore), (D.KNOB_PIN["d"], D.BUSH_KNOB.bore)):
            self.assertTrue(0.05 <= bore - shaft <= 0.25)
        self.assertEqual({b.bore for b in D.ARBOR_III_STACK}, {D.ARBOR_III["bore"]})
        self.assertEqual({b.od for b in D.NEEDLE_STACK}, {D.NEEDLE_ARBOR["od"]})

    def test_bushings_sit_in_the_plates_flush_with_the_glued_face(self):
        p = self.p
        for name in ("bushing_L28", "bushing_L30"):
            for i in range(6):
                b = bb(p[name], i)
                if i % 2 == 0:                                   # P1: flush with its underside
                    self.assertAlmostEqual(b.zmin, D.Z_P1, 6)
                    self.assertTrue(D.Z_P1_TOP - 0.15 <= b.zmax <= D.Z_P1_TOP)
                else:                                            # P2: flush with the dial face
                    self.assertAlmostEqual(b.zmax, D.Z_P2_TOP, 6)
                    self.assertTrue(D.Z_P2 <= b.zmin <= D.Z_P2 + 0.15)
        self.assertAlmostEqual(bb(p["bushing_L90"]).zmin, D.Z_P1, 6)
        self.assertAlmostEqual(bb(p["cannon"]).zmax, D.Z_P2_TOP, 6)
        for b in (D.BUSH_CENTRE, D.BUSH_SENSOR, D.BUSH_KNOB, D.CANNON):
            self.assertGreater(b.od - b.bore, 0.25)

    def test_gears_rest_on_spacers_and_collars(self):
        p = self.p
        rests = [(f"gear_hand_I_{D.Z_HAND}T", "bushing_L90"), (f"gear_hand_II_{D.Z_HAND}T", "spacer_I"),
                 (f"gear_hand_III_{D.Z_HAND}T", "spacer_II"), (f"gear_needle_{D.Z_NEEDLE}T", "spacer_III")]
        for tr in D.TRAINS:
            rests.append((f"gear_sensor_{tr['name']}_{D.Z_SENSOR}T", f"collar_sensor_{tr['name']}"))
        for gear, below in rests:
            with self.subTest(gear=gear):
                self.assertAlmostEqual(bb(p[gear]).zmin, bb(p[below]).zmax, 6)
        for i in range(3):
            self.assertAlmostEqual(bb(p[f"knob_I_{D.Z_KNOB}T"]).zmin, bb(p["collar_knob"], i).zmax, 3)
            self.assertAlmostEqual(bb(p["collar_knob"], i).zmin, D.Z_P1_TOP, 6)
        for arbor, level in (("arbor_II", 1), ("arbor_III", 2), ("arbor_needle", 3)):
            self.assertAlmostEqual(bb(p[arbor]).zmin, D.LEVELS[level], 6)   # gear flush with its end

    def test_sensor_and_hand_gears_share_a_level(self):
        for tr in D.TRAINS:
            with self.subTest(train=tr["name"]):
                self.assertLess(abs(D.sensor_gear_z(tr) - D.LEVELS[tr["level"]]), 0.05)

    def test_shim_stacks_use_stocked_thicknesses(self):
        stacks = [ts for _, ts in D.SPACERS.values()] + list(D.SENSOR_COLLARS.values()) + [D.KNOB_COLLAR]
        for ts in stacks:
            self.assertTrue(set(ts) <= STOCK_SHIMS, ts)
        for (size, ts) in D.SPACERS.values():
            self.assertGreaterEqual(sum(ts), 0.25)              # gear faces clear of each other

    def test_hands_flush_with_their_arbors_and_clear_of_each_other(self):
        p = self.p
        for hand, arbor in (("hand_needle", "arbor_needle"), ("hand_III", "arbor_III"), ("hand_II", "arbor_II")):
            with self.subTest(hand=hand):
                self.assertAlmostEqual(bb(p[hand]).zmax, bb(p[arbor]).zmax, 6)
        self.assertAlmostEqual(bb(p["hand_cap_rosette"]).zmax, bb(p["arbor_I"]).zmax, 6)
        self.assertAlmostEqual(bb(p["hand_I"]).zmax, bb(p["hand_cap_rosette"]).zmin, 6)
        for k, g in D.HAND_GAPS.items():
            self.assertGreaterEqual(g, 0.25, k)
        self.assertGreaterEqual(bb(p["hand_needle"]).zmin - (D.Z_P2_TOP + D.STICKER_T), 0.25)
        self.assertGreaterEqual(bb(p["hand_needle"]).zmin - bb(p["cannon"]).zmax, 0.1)
        self.assertGreaterEqual(bb(p["cannon"]).zmin - bb(p[f"gear_needle_{D.Z_NEEDLE}T"]).zmax, 0.15)

    def test_gear_bores_leave_a_sound_rim(self):
        from gears import pitch_radius
        for z, bore in ((D.Z_NEEDLE, D.NEEDLE_ARBOR["od"] + D.GEAR_FIT), (D.Z_HAND, D.ARBOR_III["od"] + D.GEAR_FIT)):
            rf = pitch_radius(D.MODULE, z) - 1.25 * D.MODULE
            self.assertGreaterEqual(rf - bore / 2, 2.5)

    def test_shaft_jig_sets_the_collars_like_p1(self):
        p = self.p
        jig = p["shaft_jig"]
        self.assertAlmostEqual(D.JIG_T, D.T063)
        self.assertAlmostEqual(bb(jig).zmin, D.Z_P1, 6)
        holes = {(round(x, 3), round(y, 3)): 2 * r for x, y, r in jig.profile.holes}
        for tr in D.TRAINS:
            for xy, pin in ((D.sensor_xy(tr), D.SENSOR_PIN["d"]), (D.knob_xy(tr), D.KNOB_PIN["d"])):
                d = holes[(round(xy[0], 3), round(xy[1], 3))]
                self.assertGreater(d - LASER_TOL, pin + 0.05)
                self.assertLess(d - pin, 0.35)
        self.assertGreater(holes[(0.0, 0.0)] - LASER_TOL, D.ARBOR_I["d"] + 0.05)
        # knob shafts: bottom end on the glass under the jig; sensor shafts: the jig on magnet + shim
        self.assertAlmostEqual(bb(p["shaft_knob"]).zmin, bb(jig).zmin, 6)
        mag = bb(p["magnet_I"])
        self.assertAlmostEqual(bb(p["shaft_sensor_I"]).zmin, mag.zmin, 6)          # magnet flush with the end
        self.assertAlmostEqual(bb(p["jig_shim"]).zmin, mag.zmax, 6)
        self.assertAlmostEqual(bb(p["jig_shim"]).zmax, bb(jig).zmin, 6)
        # arbor I: jig + gauge tube between the pin's top end and gear I
        gear_top = bb(p[f"gear_hand_I_{D.Z_HAND}T"]).zmax
        self.assertAlmostEqual(bb(p["arbor_I"]).zmax - gear_top, D.JIG_T + D.ARBOR_I_GAUGE["length"], 6)
        self.assertAlmostEqual(bb(p["gauge_tube"]).zmin, gear_top, 6)

    def test_hand_setting_tool_clears_inner_arbor_and_bears_on_its_own(self):
        for hole, inner, rim in D.HAND_TOOL_HOLES:
            with self.subTest(hole=hole):
                self.assertGreater(hole - LASER_TOL, inner + 0.05)
                self.assertLess(hole + LASER_TOL, rim - 0.05)

    def test_sensor_magnet_air_gap_and_endshake(self):
        p = self.p
        for i, tr in enumerate(D.TRAINS):
            mag = bb(p[f"magnet_{tr['name']}"])
            self.assertTrue(0.7 - 1e-6 <= mag.zmin - D.AS5600_CHIP_TOP <= 1.1)
            self.assertGreater(D.Z_P1 - mag.zmax, 0.1)
            self.assertGreaterEqual(mag.zmax - bb(p[f"shaft_sensor_{tr['name']}"]).zmin, D.SENSOR_MAGNET["h"] - 1e-6)
        self.assertAlmostEqual(D.summary()["as5600_magnet_gap"], 0.7, 2)

    def test_knob_sleeve_endshake(self):
        p = self.p
        top = bb(p["sleeve_knob"]).zmax
        self.assertAlmostEqual(D.Z_P2_TOP - D.BUSH_KNOB.height - top, D.KNOB_ENDSHAKE, 3)
        self.assertGreater(D.KNOB_ENDSHAKE, 0.1)
        self.assertLessEqual(D.KNOB_SLEEVE["od"], D.KNOB_BORE)
        self.assertGreater(D.KNOB_SLEEVE["bore"], D.KNOB_PIN["d"])

    def test_crown_presses_the_switch_and_is_retained(self):
        stroke = 0.25                                            # B3F-3152
        self.assertGreater(D.CROWN_TRAVEL, D.CROWN_TIP_GAP + stroke)           # it clicks before the knob stops
        self.assertLessEqual(D.CROWN_TRAVEL - D.CROWN_TIP_GAP - stroke, 0.2)   # little overtravel
        self.assertAlmostEqual(D.CROWN_STEM_PROUD, L.CROWN_TIP_GAP - D.CROWN_TIP_GAP + D.CROWN_TRAVEL)
        self.assertGreaterEqual(D.CROWN_STEM["length"] - D.CROWN_STEM_PROUD, 3.0)   # thread in the thumb nut
        self.assertLessEqual(D.CROWN_STEM["length"] - D.CROWN_STEM_PROUD, D.CROWN_KNOB["length"])
        self.assertGreater(D.CROWN_NUT["af"], D.CROWN_HOLE + LASER_TOL)          # inner nut holds it in
        self.assertLess(D.CROWN_STEM["d"], D.CROWN_HOLE - LASER_TOL)
        pressed_plunger = L.CROWN_TIP_GAP + D.CROWN_TRAVEL - D.CROWN_TIP_GAP     # plunger tip, crown home
        self.assertLess(D.T040 + D.CROWN_NUT["h"] + D.CROWN_TRAVEL, pressed_plunger)   # inner nut clears it

    def test_bought_parts_are_valid_solids(self):
        for p in D.arbors():
            with self.subTest(part=p.name):
                self.assertEqual(p.kind, "bought")
                self.assertTrue(p.solid.isValid())
                self.assertTrue(p.spec)


if __name__ == "__main__":
    unittest.main()
