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
        self.assertAlmostEqual(D.ARBOR_III["length"], 8.1, 6)                 # measured: 3 × 2.7
        self.assertAlmostEqual(D.NEEDLE_ARBOR["length"], 5.4, 6)              # measured: 2 × 2.7
        self.assertEqual({b.od for b in D.NEEDLE_STACK}, {D.NEEDLE_ARBOR["od"]})

    def test_bushings_are_glued_flush_with_the_face_their_collar_bears_on(self):
        p = self.p
        for name in ("bushing_L28", "bushing_L129"):
            for i in range(6):
                b = bb(p[name], i)
                if i % 2:                                        # P2: flush with its underside
                    self.assertAlmostEqual(b.zmin, D.Z_P2, 6)
                elif name == "bushing_L28":                      # P1: flush with its top face
                    self.assertAlmostEqual(b.zmax, D.Z_P1_TOP, 6)
                else:                                            # P1 knob: glued under P1
                    self.assertAlmostEqual(b.zmax, D.Z_P1, 6)
        self.assertAlmostEqual(bb(p["bushing_L90"]).zmax, D.Z_P1_TOP, 6)
        self.assertAlmostEqual(bb(p["cannon"]).zmin, D.CANNON_Z, 6)
        # the knob bushing's OD would break P1's edge: P1 only has a clearance hole there
        edge = D.CASE_W / 2 - D.T040 - D.PLATE_CLEAR
        self.assertGreater(D.R_KNOB + (D.BUSH_KNOB.od + D.BUSH_FIT) / 2, edge)
        self.assertGreater(D.P1_KNOB_HOLE - LASER_TOL, D.KNOB_PIN["d"] + 0.1)
        for b in (D.BUSH_CENTRE, D.BUSH_SENSOR, D.BUSH_KNOB, D.CANNON):
            self.assertGreater(b.od - b.bore, 0.25)
        self.assertEqual((D.BUSH_SENSOR.od, D.BUSH_KNOB.od, D.CANNON.od), (5.9, 8.7, 8.7))

    def test_gears_rest_on_spacers_and_collars(self):
        p = self.p
        rests = [(f"gear_hand_I_{D.Z_HAND}T", "spacer_0"), (f"gear_hand_II_{D.Z_HAND}T", "spacer_I"),
                 (f"gear_hand_III_{D.Z_HAND}T", "spacer_II"), (f"gear_needle_{D.Z_NEEDLE}T", "spacer_III")]
        for tr in D.TRAINS:
            rests.append((f"gear_sensor_{tr['name']}_{D.Z_SENSOR}T", f"collar_sensor_{tr['name']}"))
        for gear, below in rests:
            with self.subTest(gear=gear):
                self.assertAlmostEqual(bb(p[gear]).zmin, bb(p[below]).zmax, 6)
        self.assertAlmostEqual(bb(p["spacer_0"]).zmin, D.Z_P1_TOP, 6)
        for i in range(3):
            self.assertAlmostEqual(bb(p[f"knob_I_{D.Z_KNOB}T"]).zmin, bb(p["collar_knob"], i).zmax, 3)
            self.assertAlmostEqual(bb(p["collar_knob"], i).zmin, D.Z_P1_TOP, 6)
            self.assertAlmostEqual(bb(p["collar_knob_top"], i).zmin, D.KNOB_Z + D.KNOB_FACE, 6)
            self.assertAlmostEqual(D.Z_P2 - bb(p["collar_knob_top"], i).zmax, D.KNOB_ENDSHAKE, 6)
        self.assertTrue(0.15 <= D.KNOB_ENDSHAKE <= 0.5)
        for arbor, level in (("arbor_II", 1), ("arbor_III", 2), ("arbor_needle", 3)):
            self.assertAlmostEqual(bb(p[arbor]).zmin, D.LEVELS[level], 6)   # gear flush with its end

    def test_knob_shaft_spans_both_bushings(self):
        p = self.p
        pin = bb(p["shaft_knob"])
        lo, hi = bb(p["bushing_L129"], 0), bb(p["bushing_L129"], 1)
        self.assertAlmostEqual(pin.zmin, lo.zmin, 6)                          # flush with P1's bushing
        self.assertGreaterEqual(pin.zmax, hi.zmax)                            # through P2's
        self.assertGreaterEqual(D.Z_TOPFACE - pin.zmax, 2.0)                  # under the top face
        self.assertEqual(D.KNOB_PIN["d"], D.KNOB_BORE)                        # thumbwheel straight on it

    def test_sensor_and_hand_gears_share_a_level(self):
        for tr in D.TRAINS:
            with self.subTest(train=tr["name"]):
                self.assertLess(abs(D.sensor_gear_z(tr) - D.LEVELS[tr["level"]]), 0.05)

    def test_shim_stacks_use_stocked_thicknesses(self):
        stacks = ([ts for _, ts in D.SPACERS.values()] + list(D.SENSOR_COLLARS.values())
                  + [D.KNOB_COLLAR, D.KNOB_TOP_COLLAR])
        for ts in stacks:
            self.assertTrue(set(ts) <= STOCK_SHIMS, ts)
        for (size, ts) in D.SPACERS.values():
            self.assertGreaterEqual(sum(ts), 0.25)              # gear faces clear of each other

    def test_hands_are_set_by_the_feeler_not_the_arbor_lengths(self):
        p = self.p
        self.assertAlmostEqual(bb(p["hand_needle"]).zmin, D.Z_P2_TOP + D.HAND_FEELER_T, 6)
        for k, g in D.HAND_GAPS.items():
            self.assertAlmostEqual(g, D.HAND_FEELER_T, 6, k)
        self.assertAlmostEqual(bb(p["hand_I"]).zmax, bb(p["hand_cap_rosette"]).zmin, 6)
        self.assertGreaterEqual(bb(p["hand_needle"]).zmin - (D.Z_P2_TOP + D.STICKER_T), 0.2)
        self.assertGreaterEqual(D.summary()["crystal_clearance"], 1.5)

    def test_arbors_end_inside_their_hands_at_any_bushing_height(self):
        """Each bushing ±KWM_TOL (all the same way), the tube and gauge ±0.1: every arbor still reaches
        HAND_ENGAGE into its hand and stops short of the hand above."""
        tol = {"needle": D.KWM_TOL * len(D.NEEDLE_STACK), "III": D.KWM_TOL * len(D.ARBOR_III_STACK),
               "II": 0.1, "I": 0.1 + 0.09}
        thick = {"needle": D.T032, "III": D.T_HAND, "II": D.T_HAND, "I": D.T_HAND + D.T040}
        for k, proud in D.ARBOR_PROUD.items():
            with self.subTest(arbor=k):
                self.assertGreaterEqual(proud - tol[k], -(thick[k] - D.HAND_ENGAGE))
                if k != "I":                                     # arbor I's top end is the top of the stack
                    self.assertLess(proud + tol[k], D.HAND_FEELER_T)

    def test_cannon_clears_the_needle_gear_and_needle_at_any_height(self):
        p = self.p
        gear_top = bb(p[f"gear_needle_{D.Z_NEEDLE}T"]).zmax
        self.assertGreaterEqual(D.CANNON_Z - gear_top, 0.2)                    # set from its bottom end
        for h in (D.CANNON.height - D.KWM_TOL, D.CANNON.height + D.KWM_TOL):
            top = D.CANNON_Z + h
            self.assertGreaterEqual(bb(p["hand_needle"]).zmin - top, 0.15)
            self.assertGreaterEqual(min(top, D.Z_P2_TOP) - D.Z_P2, 1.4)        # held by most of P2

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
        self.assertGreater(holes[D.JIG_ARBOR_I] - LASER_TOL, D.ARBOR_I["d"] + 0.05)
        self.assertGreater(holes[(0.0, 0.0)] - LASER_TOL, D.CANNON.od + 0.3)    # P2 on the jig, cannon through
        self.assertLess(D.SHIM_4[1], holes[(0.0, 0.0)] - LASER_TOL)             # its shim fits the hole
        # knob shafts: the jig on spare L129s; bottom end flush with P1's knob bushing
        self.assertAlmostEqual(bb(p["shaft_knob"]).zmin, bb(p["jig_bushing"]).zmin, 6)
        self.assertAlmostEqual(bb(p["jig_bushing"]).zmax, bb(jig).zmin, 6)
        mag = bb(p["magnet_I"])
        self.assertAlmostEqual(bb(p["shaft_sensor_I"]).zmin, mag.zmin, 6)          # magnet flush with the end
        self.assertAlmostEqual(bb(p["jig_shim"]).zmin, mag.zmax, 6)
        self.assertAlmostEqual(bb(p["jig_shim"]).zmax, bb(jig).zmin, 6)
        # P2 on the jig: the cannon on its shim on the glass ends flush with the dial face
        self.assertAlmostEqual(bb(p["cannon_shim"]).zmin, D.Z_P2 - D.JIG_T, 6)
        self.assertAlmostEqual(bb(p["cannon"]).zmax, D.Z_P2_TOP, 3)
        # arbor I: jig + gauge tube between the pin's top end and gear I
        gear_top = bb(p[f"gear_hand_I_{D.Z_HAND}T"]).zmax
        self.assertAlmostEqual(bb(p["arbor_I"]).zmax - gear_top, D.JIG_T + D.ARBOR_I_GAUGE["length"], 6)
        self.assertAlmostEqual(bb(p["gauge_tube"]).zmin, gear_top, 6)

    def test_hand_setting_tool_clears_each_arbor_and_presses_its_hub(self):
        for hole, arbor, hub in D.HAND_TOOL_HOLES:
            with self.subTest(hole=hole):
                self.assertGreater(hole - LASER_TOL, arbor + 0.05)
                self.assertLess(hole + LASER_TOL, hub - 0.3)

    def test_hand_feeler_straddles_the_arbors_and_lies_on_the_hub_below(self):
        below = {"needle": D.CANNON.od, "III": D.HAND_HUB_D["needle"], "II": D.HAND_HUB_D["III"],
                 "I": D.HAND_HUB_D["II"]}
        own = {"needle": D.NEEDLE_ARBOR["od"], "III": D.NEEDLE_ARBOR["od"], "II": D.ARBOR_III["od"],
               "I": D.ARBOR_II["od"]}                                   # widest arbor that may stand proud there
        for hand, w, _ in D.FEELER_SLOTS:
            with self.subTest(hand=hand):
                self.assertGreater(w - LASER_TOL, own[hand] + 0.1)
                self.assertLess(w + LASER_TOL, below[hand] - 0.5)
        h = D.FEELER_SIZE / 2
        reach = ((h + D.FEELER_SLOT_END) ** 2 + h ** 2) ** 0.5                 # slot end to the far corner
        self.assertLess(reach, D.DIAL_R_IN)                                    # on P2, not on the sticker
        self.assertAlmostEqual(bb(self.p["hand_feeler"]).zmin, D.Z_P2_TOP, 6)

    def test_sensor_magnet_air_gap_and_endshake(self):
        p = self.p
        for i, tr in enumerate(D.TRAINS):
            mag = bb(p[f"magnet_{tr['name']}"])
            self.assertTrue(0.7 - 1e-6 <= mag.zmin - D.AS5600_CHIP_TOP <= 1.1)
            self.assertGreater(D.Z_P1 - mag.zmax, 0.1)
            self.assertGreaterEqual(mag.zmax - bb(p[f"shaft_sensor_{tr['name']}"]).zmin, D.SENSOR_MAGNET["h"] - 1e-6)
        self.assertAlmostEqual(D.summary()["as5600_magnet_gap"], 0.7, 2)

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
