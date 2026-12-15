"""The brass alethiometer: every part, its material and its place.

Coordinates (mm): origin at the dial centre on the outside of the case floor.
+x points to the hinge, +y to 12 o'clock (the "Hourglass"), +z up out of the
dial. Hand/dial angles use clock convention (0° at 12, clockwise).

Run build.py to export DXF/STEP/renders and to run the interference check.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import cadquery as cq
from shapely import affinity
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

import layout as L
from gears import center_distance, gear_polygon, pitch_radius
from geom import (Profile, annulus, circle, clock, octagon, offset, polar, profile_solid,
                  rect, slot)
from sheetmetal import Tray, WallCut

IN = 25.4

# ---------------------------------------------------------------------------
# Materials (SendCutSend stock) and bend spec for .040" brass
# ---------------------------------------------------------------------------
T040 = 0.040 * IN            # 1.016  brass 260
T063 = 0.063 * IN            # 1.600  brass 260 / aluminium 5052 / clear acrylic
ALU063 = "aluminium 5052 .063\""   # the two tools: cheaper than brass, never in the instrument
T032 = 0.032 * IN            # 0.813  copper 110
T_HAND = 0.015 * IN          # 0.381  1075 blue-tempered spring steel (SendCutSend's only thickness)
HAND_MATERIAL = "spring steel .015\""
BEND_IR = 0.040 * IN         # SendCutSend inside radius, brass .040
K_FACTOR = 0.38
MIN_FLANGE = 0.292 * IN
DENSITY = {"aluminium": 2.68e-3, "brass": 8.53e-3, "copper": 8.94e-3, "acrylic": 1.19e-3, "steel": 7.9e-3, "fr4": 1.85e-3}  # g/mm³

# ---------------------------------------------------------------------------
# Case outline
# ---------------------------------------------------------------------------
CASE_W = L.CASE_W
CASE_CHAMFER = L.CASE_CHAMFER
# ---- Tolerance budget --------------------------------------------------------
# SendCutSend holds about ±0.13 mm on laser-cut features and ±0.25-0.5 mm on bends.
# Holes and slots closer than half the brake die width to a bend line distort
# (sendcutsend.com/guidelines/bend-deformation): .472" die for .040" brass -> 6.0 mm.
BEND_KEEPOUT = {"brass .040\"": 6.0}
# Every fit below is sized so worst-case parts still go together without filing.
SEAM_GAP = 0.45                       # radial gap where upper shell telescopes over lower tray
PLATE_CLEAR = 1.0                     # internal plates to case wall
KNOB_NOTCH_SIDE = 1.2                 # thumbwheel to wall-notch edge, each side
KNOB_NOTCH_BELOW, KNOB_NOTCH_ABOVE = 1.0, 1.5   # notch beyond the wheel stack, below / above
POST_HOLE = 2.7                       # M2 clearance in case and PCB (heads/standoffs cover it)
POST_HOLE_PLATE = 2.5                 # M2 standoff thread through P1/P2
CASE_SCREW_D, CASE_SCREW_HEAD_D = 2.0, 3.8   # DIN 963 slotted, 90-degree countersunk
FLOOR_SCREW_LEN, TOP_SCREW_LEN = 8.0, 4.0    # countersunk lengths include the head
GEAR_BACKLASH = 0.20                  # tooth thinning: sensor and motor gears, and the tight alternates
GEAR_BACKLASH_LOOSE = 0.36            # driven hand and needle gears: run free even with a worst-case fat cut
DRIVEN_GEARS = ("gear_hand_I_32T", "gear_hand_II_32T", "gear_hand_III_32T", "gear_needle_17T")
                                      # (cad/mesh.py checks both; ASSEMBLY.md says when to swap one in)
LOWER_OUTER = octagon(CASE_W, CASE_CHAMFER)
LOWER_INNER = offset(LOWER_OUTER, -T040)
UPPER_OUTER = offset(LOWER_OUTER, SEAM_GAP + T040)
UPPER_INNER = offset(UPPER_OUTER, -T040)

# ---------------------------------------------------------------------------
# Vertical stack (absolute z)
# ---------------------------------------------------------------------------
# floor -> 2.5 mm nylon spacers -> carrier PCB -> M2x12 F-F standoffs -> P1 (movement)
# The bay height is set by the AS5600 chain: socket (L.MODULE_LIFT) + module + chip
# + air gap + sensor magnet + magnet drop below P1.
CARRIER_SPACER, CARRIER_T, CARRIER_STANDOFF = 2.5, 1.6, 12.0
STANDOFF_MF = "Würth 971080244: M2 M-F brass (nickel-plated) hex standoff, 4 mm AF, 8 mm body, 5 mm stud, 5 mm female thread"
GEAR_STANDOFF = HAND_STANDOFF = 8.0       # Würth 971080244 M-F standoffs (8 mm, 5 mm stud), one part for both levels
Z_FLOOR_TOP = T040
Z_CARRIER = Z_FLOOR_TOP + CARRIER_SPACER   # carrier PCB (bottom face)
Z_CARRIER_TOP = Z_CARRIER + CARRIER_T
Z_P1 = Z_CARRIER_TOP + CARRIER_STANDOFF    # movement base plate (bottom face)
Z_P1_TOP = Z_P1 + T063
Z_P2 = Z_P1_TOP + GEAR_STANDOFF            # dial plate
Z_P2_TOP = Z_P2 + T063
Z_TOPFACE = Z_P2_TOP + HAND_STANDOFF       # inside of the case top: rests on the hand standoffs
Z_TOP = Z_TOPFACE + T040                   # outside of the case top
LOWER_H = Z_P1_TOP + 3.0                   # lower tray wall height (seam crosses the thumbwheels)
Z_UPPER_BOTTOM = LOWER_H - 2.0             # upper shell skirt bottom (2 mm overlap)
UPPER_H = Z_TOP - Z_UPPER_BOTTOM
LID_H = 0.300 * IN                         # lid flange (>= SCS min flange .292")
STICKER_T = 0.15
CRYSTAL_T = T063
Z_CRYSTAL = Z_TOPFACE - CRYSTAL_T          # glued under the top face, like a watch crystal

# ---------------------------------------------------------------------------
# Gear train (module 0.8, 20° PA): thin gears laser-cut in .040 brass, thumbwheels bought.
# Shared with the PCB via layout.py
# ---------------------------------------------------------------------------
MODULE = L.MODULE
Z_HAND, Z_SENSOR, Z_KNOB = L.Z_HAND, L.Z_SENSOR, L.Z_KNOB
Z_NEEDLE, Z_MOTOR = L.Z_NEEDLE, L.Z_MOTOR
R_SENSOR = L.R_SENSOR                      # 25.2
R_KNOB = L.R_KNOB
# Thumbwheel: one stock gear, thick enough to grip and to span the three sensor-gear levels.
# Misumi GEAHB0.8-25-5-A-5: free-cutting brass, module 0.8, shape A (no hub), 25 teeth, 5 mm face,
# 5 mm bore. (Misumi's brass family has no 26T and offers a 4 mm bore only up to 23T.)
KNOB_FACE, KNOB_BORE = 5.0, 5.0
KNOB_GEAR_SPEC = ("Misumi GEAHB0.8-25-5-A-5: spur gear, module 0.8, 20° PA, free-cutting brass, shape A "
                  "(no hub), 25 teeth, face width 5 mm, round bore 5 mm H7, straight onto the Ø5 knob shaft (m6: a slide or light press) with Loctite 638")
X27_SHAFT = L.X27_SHAFT                    # 19.95, 0
X27_BODY_D, X27_BODY_H, X27_SHAFT_OFFSET = L.X27_BODY_D, 9.6, L.X27_SHAFT_OFFSET
X27_CENTER = L.X27_CENTER
X27_HOLE_CLEAR, X27_RING_W = 0.5, 2.8   # P1's X27 opening: radial clearance, ring width round it
X27_BRIDGE_MIN = 4.0                     # gaps narrower than this round the ring are filled solid
X27_BODY_BOTTOM = Z_CARRIER_TOP + L.X27_SOCKET_H   # rear pins (4.4 mm) plug into 5 mm sockets
X27_BODY_TOP = X27_BODY_BOTTOM + X27_BODY_H  # motor gear rides on the Ø1 shaft above the collar

FIT = 0.15                                # hands and cap: bonded bores that slide on even when cut -0.13
GEAR_FIT = 0.08                           # gear bores: kept close so each gear runs centred on its arbor
BUSH_FIT = 0.10                           # plate holes over the bushing ODs (Loctite 638 fills the gap)

# ---- No-lathe movement (Dec 2026) --------------------------------------------------------------
# Every shaft, tube, bushing and spacer is a catalogue part that arrives at its final length; nothing
# is cut or turned. Shafts run in KWM brass clock bushings glued into the plates; the nested arbors
# are a stainless dowel pin, a precision stainless tube and KWM bushings glued end to end on a
# mandrel, each running on the next with 0.1 mm diametral play.
# KWM heights vary by maker (Timesavers' American-made ones measure 0.1-0.3 mm under the chart), so
# no bushing height or stacked-bushing length sets anything critical: gear levels come from DIN 988
# shim washers, hand heights from the laser-cut hand feeler, and pin positions from the shaft jig.
@dataclass(frozen=True)
class Bushing:
    L: str          # KWM number (Timesavers American-made KWM, packs of 20)
    bore: float
    height: float   # as measured by Timesavers (CAD uses this)
    od: float
    nominal: float  # KWM chart height
    item: int       # Timesavers item number
    price: float    # per 20-pack, Dec 2026


def kwm(n: str) -> Bushing:
    bore, h, od, nom, price = {"L90": (2.1, 1.9, 3.5, 2.0, 8.50), "L28": (3.2, 1.4, 5.9, 1.5, 8.50),
                               "L129": (5.2, 3.0, 8.7, 3.0, 9.75), "L133": (6.0, 3.0, 8.7, 3.0, 9.75),
                               "L115": (2.6, 2.7, 3.5, 3.0, 8.50), "L121": (3.6, 2.7, 5.9, 3.0, 8.50)}[n]
    return Bushing(n, bore, h, od, nom, 30600 + int(n[1:]), price)


KWM_TOL = 0.1                              # design for every bushing height ±0.1 mm
KWM_SPEC = ("KWM brass clock bushing {L} (bore {bore:g}, OD {od:g}, height {height:g} measured / {nominal:g} chart; "
            "Timesavers American-made KWM 20-pack, item {item}; heights vary by maker: measure on arrival)")
# Plate bushings, oil sink up. Each is glued flush with the plate face its shaft's collar bears on:
# P1's flush with P1's top (gear side), P2's flush with P2's underside (the knob shafts' upper
# collars stop against it). The tall ones stand out on the side away from the gears. The cannon
# (P2's centre bushing) is set from its bottom end on a 0.2 mm shim so it ends flush with the dial.
# The knob bushing's OD 8.7 would break P1's edge, so in P1 it is glued to the underside over a
# clearance hole, centred by a Ø5.2 drill blank.
BUSH_CENTRE, BUSH_SENSOR, BUSH_KNOB, CANNON = kwm("L90"), kwm("L28"), kwm("L129"), kwm("L133")
# Arbors, innermost first. II-III-needle run on the next arbor in with 0.1 mm play.
ARBOR_I = dict(d=2.0, length=22.0, spec="McMaster 93600A163: 316 stainless dowel pin, ISO 2338 m6, Ø2 × 22 mm (pack of 5)")
ARBOR_II = dict(od=2.5, bore=2.1, length=10.0,
                spec="Misumi SPLN2.5-10: 304 stainless precision thin-walled pipe, OD 2.5 / ID 2.1 ±0.02, 10 mm")
ARBOR_III_STACK = (kwm("L115"),) * 3      # 8.1 mm measured, glued end to end on a Ø2.5 mandrel
NEEDLE_STACK = (kwm("L121"),) * 2         # 5.4 mm measured, glued end to end on a Ø3.5 mandrel
ARBOR_III = dict(od=ARBOR_III_STACK[0].od, bore=ARBOR_III_STACK[0].bore, length=sum(b.height for b in ARBOR_III_STACK))
NEEDLE_ARBOR = dict(od=NEEDLE_STACK[0].od, bore=NEEDLE_STACK[0].bore, length=sum(b.height for b in NEEDLE_STACK))
SENSOR_PIN = dict(d=3.0, length=14.0, spec="McMaster 93600A364: 316 stainless dowel pin, ISO 2338 m6, Ø3 × 14 mm (pack of 25)")
KNOB_PIN = dict(d=5.0, length=16.0, spec="Accu HDP-5-16-A4: 316 stainless dowel pin, DIN 7 m6, Ø5 × 16 mm "
                                          "(or the McMaster 93600A Ø5 × 16 equivalent)")
# DIN 988 shim washers (Accu HSHN-<ID>-<OD>-<T>-A2): (ID, OD) and the thicknesses stacked, bottom up
SHIM_ID_TOL = 0.05                        # DIN 988 bores are D12 (+0.02/+0.12): modelled mid-way
SHIM_3, SHIM_4, SHIM_5 = (3.0, 6.0), (4.0, 8.0), (5.0, 10.0)


def shim_code(size, t) -> str:
    return f"Accu HSHN-{size[0]:g}-{size[1]:g}-{t:g}-A2"


# Loose thrust spacers: gear I runs on spacer 0 on the centre bushing; each other arbor rests on a
# spacer on the gear below, so the gears stay at their levels whichever way up the instrument is.
SPACERS = {"0": (SHIM_3, (0.2, 0.2)),     # P1 / centre bushing -> gear I (on arbor I)
           "I": (SHIM_3, (0.5, 0.3)),     # gear I -> gear II (on arbor I)
           "II": (SHIM_3, (0.3,)),        # gear II -> gear III (on arbor II)
           "III": (SHIM_4, (0.5, 0.2))}   # gear III -> needle gear (on arbor III)
# Glued collars on the sensor and knob shafts: they rest on P1's top face and bushing
SENSOR_COLLARS = {"I": (0.2, 0.2), "II": (1.0, 1.0, 0.2), "III": (1.0, 1.0, 1.0, 0.5)}
KNOB_COLLAR = (0.2, 0.2)
KNOB_TOP_COLLAR = (1.0, 1.0, 0.3)         # on the thumbwheel: the knob shaft's upward stop under P2
# Gear levels (bottom faces)
LEVELS = [Z_P1_TOP + sum(SPACERS["0"][1])]
for _k in ("I", "II", "III"):
    LEVELS.append(LEVELS[-1] + T040 + sum(SPACERS[_k][1]))
L0 = LEVELS[0]
KNOB_Z = Z_P1_TOP + sum(KNOB_COLLAR)       # thumbwheel bottom
assert abs(KNOB_Z - L0) < 1e-3
# Sensor magnet: diametric ring on the shaft's bottom end, flush with it
SENSOR_MAGNET = dict(od=6.0, bore=3.0, h=3.0,
                     spec="BuyNeoMagnets R-06-03-03-DN: Ø6 × Ø3 hole × 3 mm N38 ring, diametrically magnetised "
                          "(pack of 10, $15.59)")
SENSOR_ENDSHAKE = 0.2                      # magnet top below P1: set by the 0.2 shim under the jig
AS5600_CHIP_TOP = Z_CARRIER_TOP + L.MODULE_LIFT + 3.1
KNOB_ENDSHAKE = Z_P2 - KNOB_Z - KNOB_FACE - sum(KNOB_TOP_COLLAR)   # top collar to P2's underside
P1_KNOB_HOLE = KNOB_PIN["d"] + 0.4         # clearance for the Ø5 knob shaft through P1
P1_KNOB_PAD = BUSH_KNOB.od / 2 + 1.25      # solid plate round it (the bushing's glue face, the collar)
# Shaft jig: one laser-cut plate (P1's thickness) that sets every pin-to-collar distance
JIG_T = T063
ARBOR_I_GAUGE = dict(length=11.0, spec="Misumi SPLN2.5-11 (same pipe as arbor II, 11 mm): arbor-I height gauge "
                                       "and the mandrel for arbor III")
# Crown: a knurled brass thumb nut on an M2 set screw (the stem) through the case wall's crown hole,
# held inside by an M2 nut that sets the play: no E-clip, nothing turned.
CROWN_KNOB = dict(d=10.0, length=6.0, spec="Accu ZTNM2S-BR: M2 brass high thumb nut, Ø10 knurled, 6 mm long")
CROWN_STEM = dict(d=2.0, length=8.0, spec="M2 × 8 set screw, DIN 913, A2 stainless (e.g. Accu SSF-M2-8-A2): "
                                          "the crown stem, Loctite 222 in the thumb nut, 3.6 mm proud of it")
CROWN_NUT = dict(af=4.0, h=1.6, spec="M2 brass hex nut, 4 mm AF × 1.6 (inside the wall; Loctite 222)")
CROWN_TRAVEL = 0.6                         # thumb nut to the wall: the crown's inward travel
CROWN_TIP_GAP = 0.2                        # stem tip to the switch plunger at rest (B3F stroke 0.25)
CROWN_STEM_PROUD = L.CROWN_TIP_GAP - CROWN_TIP_GAP + CROWN_TRAVEL   # 3.6: stem beyond the thumb nut
CROWN_HOLE = 3.1

# The three framing hands. Knobs at 12 (top), 9 (left), 6 (bottom) o'clock.
TRAINS = [
    dict(name="I", angle=90.0, level=0, arbor=ARBOR_I["d"], arbor_name="Ø2 pin", length=30.6, width=3.0),
    dict(name="II", angle=180.0, level=1, arbor=ARBOR_II["od"], arbor_name="Ø2.5 tube", length=33.0, width=3.2),
    dict(name="III", angle=270.0, level=2, arbor=ARBOR_III["od"], arbor_name="Ø3.5 KWM stack", length=35.4, width=3.4),
]
NEEDLE_LEN, NEEDLE_TAIL = 39.6, 9.5

# ---------------------------------------------------------------------------
# Dial and top face
# ---------------------------------------------------------------------------
DIAL_R_IN, DIAL_R_OUT = 29.0, 41.4         # sticker (see hardware/dial)
SKELETON_R = 28.4
CRYSTAL_R = 44.0
WINDOW_R = 42.0
# Grille ring: inner end clear of the crystal's glue land (Ø88), outer end at least BEND_KEEPOUT
# from the top face's bend lines so SendCutSend's brake doesn't distort the visible slots.
SLOT_R0, SLOT_R1, SLOT_N, SLOT_W = 46.2, 48.9, 90, 1.1
# The crystal (Ø88) is glued to the underside of the top face over the Ø84 window: a 2 mm land all
# round, so the shell turns over and lowers as one piece with nothing loose.
CRYSTAL_LAND = CRYSTAL_R - WINDOW_R
POST_R = L.POST_R
POSTS = L.POSTS

# Electronics placements
SPEAKER = dict(c=(-28.5, 28.5), d=28.0, h=5.0)
MIC = dict(c=(-32.0, -32.0), d=14.0, h=3.0)
# Speaker and mic leads run down to their carrier pads (J5, J4; positions from pcb/make_pcb.py)
SPK_WIRE_HOLE = (-18.5, 29.75)             # leads drop through the seat's open centre, right above J5
SPK_SEAT_OPEN = SPEAKER["d"] - 6.0         # Ø22: the seat ring carries only the speaker's rim
SPK_WIRE_D, MIC_WIRE_D = 1.6, 2.4          # bundle envelopes: 2 and 5 × 30 AWG silicone
J4_PAD_MID, J5_PAD_MID = (-46.0, -22.08), (-18.5, 29.73)
# The leads plug into vertical Molex PicoBlade (1.25 mm) headers J4 / J5 on the carrier, so the
# movement can be lifted out without desoldering. Envelope of header + mated plug:
PICOBLADE_PITCH, PICOBLADE_DEPTH, PICOBLADE_MATED_H = 1.25, 3.4, 6.5
LID_MAGNET_L = polar(54.0, 157.5)          # closure pair, between grille ring and wall
MAGNET_D, MAGNET_H = 5.0, 4.0
USB_BOARD_Z = Z_CARRIER_TOP + L.MODULE_LIFT               # Adafruit #4090 underside (on its socket)
USB_OPENING = (10.0, 4.4)                                 # receptacle 8.94 × 3.26, plug shell 8.4 × 2.6
USB_SCREW_LEN, USB_SCREW_HEAD = 10.0, (3.8, 1.3)           # DIN 84 M2: head Ø3.8 × 1.3
USB = dict(y=L.USBC_PLACE["c"][1], z=USB_BOARD_Z + 1.6 + 1.63)   # receptacle centre, right wall
CROWN_Z = Z_CARRIER_TOP + L.CROWN_SW_ACT_H                # crown axis = switch actuator height
SLIDE_SLOT_CLEAR = 0.6                                    # slider to slot top and bottom
SLIDE_SLOT_END = 1.5                                      # slider to slot end: room for a fingernail behind it
SLIDE_SW_ON_OFFSET = L.SLIDE_SW_TRAVEL                    # slider x from pin 1 in the "on" position
SLIDE_SLOT = (L.SLIDE_SW_TRAVEL / 2 + L.SLIDE_SW_ACT[0] / 2,                 # centre x from pin 1
              L.SLIDE_SW_ACT[0] + L.SLIDE_SW_TRAVEL + 2 * SLIDE_SLOT_END,    # width
              L.SLIDE_SW_ACT[3] - L.SLIDE_SW_ACT[2] + 2 * SLIDE_SLOT_CLEAR)  # height
SLIDE_SLOT_Z = Z_CARRIER_TOP + (L.SLIDE_SW_ACT[2] + L.SLIDE_SW_ACT[3]) / 2
# Guden BR05050404-72: .040 sheet, .091 pin, .500 knuckle pitch.
# Curl clearance and slot width are illustrative, not manufacturer dimensions.
HINGE_KNUCKLES, KNUCKLE_GAP = 5, 0.1
KNUCKLE_LEN = 0.5 * IN - KNUCKLE_GAP
HINGE_PIN_D = 0.091 * IN
HINGE_BARREL_D = HINGE_PIN_D + 0.1 + 2 * T040
HINGE_BODY_DEPTH = 1.060 / 2 * IN               # fixed leaf left at full width (pivot to edge)
HINGE_LID_HEIGHT = LID_H - BEND_IR - T040       # lid leaf trimmed to the lid wall's flat (~5.6 mm)
HINGE_BODY_MOUNTS = (-25.4, -9.5, 9.5, 25.4)   # along the hinge; M2 countersunk from outside into the tapped strip
HINGE_BODY_MOUNT_Z = -8.0                      # below the pivot
HINGE_LID_MOUNTS = (-12.7, 12.7)
HINGE_LID_MOUNT_Z = 3.6
HINGE_NUT_H, HINGE_BODY_SCREW_LEN, HINGE_LID_SCREW_HEAD_D = 1.6, 4.0, 3.0   # DIN 963 M1.6 head ?3.0
HINGE_LID_SCREW_LEN, HINGE_LID_NUT_H = 4.0, 1.3
HINGE_LID_WASHER_D, HINGE_LID_WASHER_T = 4.0, 0.3          # DIN 125 M1.6 washer under each lid nut
HINGE_MOUNT_CLEAR = 2.4
HINGE_BACKING_TAP = 1.6                        # M2×0.4 tap drill: the backing strip is tapped by hand
HINGE_LID_CLEAR = 1.8
# While the purchased hinge is unverified, every file whose geometry depends on it is exported to
# out/sendcutsend_on_hold/ instead of out/sendcutsend/: the shell and lid (hinge holes), the lid
# overlay (sits in the lid), the backing strip and the hinge gauge.
HINGE_HOLD = True
HINGE_DEPENDENT = ("case_upper_shell", "case_lid", "lid_overlay", "hinge_backing_body", "hinge_gauge")
HINGE_REFERENCE_NOTE = (
    "Purchased hinge reference only: confirm curl/leaf offset, knuckle slots and travel "
    "on the actual Guden hinge and update the CAD pivot, mounts and stop before drilling or ordering."
)
# No separate stop: the lid opens flat (180°) and a little past, until the hinge's own leaves
# close onto each other. The leaves are tangent to the barrel on the wall side, so their
# outer faces are (barrel radius - leaf thickness) either side of the pivot when folded.
LID_REST_ANGLE = 180.0                     # "open" pose for renders, GLB and the viewer
_LEAF_OFFSET = HINGE_BARREL_D / 2 - T040
LID_OPEN_ANGLE = 180.0 + 2 * math.degrees(math.atan(_LEAF_OFFSET / HINGE_LID_HEIGHT))   # ~201°


@dataclass
class Part:
    name: str
    kind: str                       # "scs" (laser cut), "scs-bent", "stock", "bought"
    material: str
    solid: cq.Shape                 # in its own local frame
    placements: list = field(default_factory=lambda: [cq.Location()])
    color: tuple = (0.80, 0.62, 0.30)
    group: str = "case"
    profile: Profile | None = None  # flat pattern for laser cutting
    bends: list = field(default_factory=list)
    spec: str = ""                  # stock/thickness description for BOM
    qty_extra: int = 0              # spares to order
    density: str = "brass"
    allow: tuple = ()               # names of parts this may legitimately touch/overlap
    tray: Tray | None = None

    @property
    def qty(self) -> int:
        return len(self.placements)

    def placed(self) -> list[cq.Shape]:
        return [self.solid.moved(loc) for loc in self.placements]


BRASS = (0.83, 0.65, 0.32)
BRASS_DARK = (0.62, 0.46, 0.20)
COPPER = (0.78, 0.42, 0.26)
BLUED = (0.16, 0.20, 0.32)
STEEL = (0.62, 0.63, 0.66)
ALUMINIUM = (0.78, 0.79, 0.80)
PCB = (0.10, 0.35, 0.18)
BLACK = (0.08, 0.08, 0.09)
IVORY = (0.93, 0.89, 0.78)
GLASS = (0.80, 0.90, 0.95)


def loc(x=0.0, y=0.0, z=0.0, rz=0.0) -> cq.Location:
    return cq.Location(cq.Vector(x, y, z), cq.Vector(0, 0, 1), rz)


def flipped(z_top: float) -> cq.Location:
    """Local tray (floor at z=0, walls up) turned over so its floor is the top at z_top."""
    return cq.Location(cq.Vector(0, 0, z_top), cq.Vector(1, 0, 0), 180)


def flat_part(name, profile: Profile, t, *, kind="scs", material="brass .040\"",
              placements=None, color=BRASS, group="movement", spec="", qty_extra=0,
              density="brass", allow=()) -> Part:
    if profile.poly.geom_type != "Polygon":
        raise ValueError(f"{name}: outline is not a single connected piece")
    return Part(name, kind, material, profile_solid(profile, t),
                placements or [loc()], color, group, profile, [], spec or material,
                qty_extra, density, allow)


def cylinder(d, h, x=0.0, y=0.0, z=0.0, hole=0.0) -> cq.Solid:
    s = cq.Solid.makeCylinder(d / 2, h, cq.Vector(x, y, z))
    if hole:
        s = s.cut(cq.Solid.makeCylinder(hole / 2, h + 2, cq.Vector(x, y, z - 1)))
    return s


def box(x0, y0, z0, x1, y1, z1) -> cq.Solid:
    return cq.Solid.makeBox(x1 - x0, y1 - y0, z1 - z0, cq.Vector(x0, y0, z0))


def hexagon(af, h, x, y, z, hole=0.0) -> cq.Solid:
    s = cq.Workplane("XY", origin=(x, y, z)).polygon(6, af / math.cos(math.pi / 6)).extrude(h).val()
    if hole:
        s = s.cut(cylinder(hole, h + 2, x, y, z - 1))
    return s


# ---------------------------------------------------------------------------
# Case: lower tray, upper shell (top face), lid
# ---------------------------------------------------------------------------
def knob_xy(train) -> tuple[float, float]:
    return polar(R_KNOB, train["angle"])


def knob_tip_r() -> float:
    return pitch_radius(MODULE, Z_KNOB) + MODULE


def knob_notch_width(wall_plane: float) -> float:
    """Chord of the knob wheel where it crosses a wall at distance wall_plane."""
    d = wall_plane - R_KNOB
    return 2 * math.sqrt(max(0.0, knob_tip_r() ** 2 - d * d)) + 2 * KNOB_NOTCH_SIDE


def wall_point(poly: Polygon, angle_deg: float) -> tuple[float, float]:
    """Where a ray from the centre at angle_deg meets the polygon boundary."""
    far = polar(200, angle_deg)
    from shapely.geometry import LineString
    p = LineString([(0, 0), far]).intersection(poly.exterior)
    return (p.x, p.y)


def countersunk_tray(tray: Tray) -> cq.Shape:
    """Finished case; the laser-cut blank retains plain pilot holes. Heads: M2 Ø3.8, M1.6 Ø3.0."""
    head = {POST_HOLE: CASE_SCREW_HEAD_D}
    seats = [cq.Solid.makeCone(head[2 * r] / 2, 0, head[2 * r] / 2, cq.Vector(x, y, 0), cq.Vector(0, 0, 1))
             for x, y, r in ((x, y, d / 2) for x, y, d in tray.floor_holes)]
    return tray.formed().cut(*seats)


def lower_tray() -> Part:
    knob_z0 = KNOB_Z - KNOB_NOTCH_BELOW
    cuts = [WallCut(*wall_point(LOWER_OUTER, tr["angle"]), knob_notch_width(CASE_W / 2 - T040),
                    knob_z0, LOWER_H + 1) for tr in TRAINS]
    ux = wall_point(LOWER_OUTER, 0.0)[0]
    # USB-C opening hugging the port: clears the plug shell by ~0.8 mm and the receptacle itself
    # if the bend puts the wall closer. The mouth sits ~1.5 mm in, so the cable's grip stops at
    # the brass: plugs with a short metal shell may not latch fully (user's choice, for looks).
    w_, h_ = USB_OPENING
    cuts.append(WallCut(ux, USB["y"], w_, USB["z"] - h_ / 2, USB["z"] + h_ / 2, rounded=True))
    (cx, cy), _ = crown_axis()
    cuts.append(WallCut(cx, cy, CROWN_HOLE, CROWN_Z - CROWN_HOLE / 2, CROWN_Z + CROWN_HOLE / 2, rounded=True))
    # power slide: reached through a slot in the back wall (the slider stays inside the wall)
    cuts.append(WallCut(ux, L.SW_POWER_PIN1_Y + SLIDE_SLOT[0], SLIDE_SLOT[1],
                        SLIDE_SLOT_Z - SLIDE_SLOT[2] / 2, SLIDE_SLOT_Z + SLIDE_SLOT[2] / 2, rounded=True))
    tray = Tray(LOWER_OUTER, LOWER_H, T040, BEND_IR, K_FACTOR,
                floor_holes=[(x, y, POST_HOLE) for x, y in L.BAY_POSTS], wall_cuts=cuts)
    prof, bends = tray.flat()
    p = Part("case_lower_tray", "scs-bent", "brass .040\"", countersunk_tray(tray), [loc()], BRASS,
             "case", prof, bends, "brass .040\", 8 bends 90° up; hand-countersink 3 floor holes "
             "90° to suit M2 DIN 963 heads (nominal diameter 3.8 mm) after forming", tray=tray)
    return p


def _to_local_upper(x, y, z):
    """Global point -> upper-shell local (tray) coordinates."""
    return x, -y, Z_TOP - z


def crown_axis() -> tuple[tuple[float, float], tuple[float, float]]:
    """Centre of the lower tray's top-right chamfer (outer face) and outward unit direction."""
    pts = list(LOWER_OUTER.exterior.coords)
    # TR chamfer is the edge whose midpoint lies on the +x+y diagonal
    best = None
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        if mx > 0 and my > 0 and abs(mx - my) < 1e-6:
            best = ((x0, y0), (x1, y1), (mx, my))
    (x0, y0), (x1, y1), (mx, my) = best
    L = math.hypot(x1 - x0, y1 - y0)
    e = ((x1 - x0) / L, (y1 - y0) / L)
    if e[1] < 0:
        e = (-e[0], -e[1])
    return (mx, my), (math.sqrt(0.5), math.sqrt(0.5))


def upper_shell() -> Part:
    face = []
    face.append(circle(0, 0, WINDOW_R))
    for i in range(SLOT_N):
        a = 360.0 * i / SLOT_N
        x0, y0 = polar(SLOT_R0, a)
        x1, y1 = polar(SLOT_R1, a)
        face.append(slot(x0, y0, x1, y1, SLOT_W))
    holes = [(x, -y, POST_HOLE) for x, y in POSTS]

    cuts = []
    knob_top = KNOB_Z + KNOB_FACE + KNOB_NOTCH_ABOVE
    for tr in TRAINS:
        x, y = wall_point(UPPER_OUTER, tr["angle"])
        _, ly, _ = _to_local_upper(x, y, 0)
        cuts.append(WallCut(x, ly, knob_notch_width(CASE_W / 2 + SEAM_GAP),
                            Z_TOP - knob_top, UPPER_H + 1))
    # hinge screw holes are laser-cut in the right wall; the leaf is drilled through them
    for y, z in hinge_body_mounts():
        cuts.append(WallCut(HINGE_X, -y, HINGE_MOUNT_CLEAR, -z - HINGE_MOUNT_CLEAR / 2,
                            -z + HINGE_MOUNT_CLEAR / 2, rounded=True))
    tray = Tray(UPPER_OUTER, UPPER_H, T040, BEND_IR, K_FACTOR, floor_cuts=face,
                floor_holes=holes, wall_cuts=cuts)
    prof, bends = tray.flat()
    return Part("case_upper_shell", "scs-bent", "brass .040\"", countersunk_tray(tray), [flipped(Z_TOP)],
                BRASS, "case", prof, bends,
                "brass .040\", 8 bends 90°; after forming hand-countersink the 4 top holes (M2 DIN 963, "
                "Ø3.8 heads), 90°; hinge holes come cut",
                tray=tray)


def lid() -> Part:
    zc = LID_H - HINGE_LID_MOUNT_Z                  # lid-local height of the hinge screws
    cuts = [WallCut(HINGE_X, -y, HINGE_LID_CLEAR, zc - HINGE_LID_CLEAR / 2, zc + HINGE_LID_CLEAR / 2,
                    rounded=True) for y in HINGE_LID_MOUNTS]
    tray = Tray(UPPER_OUTER, LID_H, T040, BEND_IR, K_FACTOR, wall_cuts=cuts)
    prof, bends = tray.flat()
    return Part("case_lid", "scs-bent", "brass .040\"", tray.formed(), [flipped(Z_TOP + LID_H)],
                BRASS, "lid", prof, bends, "brass .040\", 8 bends 90°, SCS bend spec; hinge holes come cut",
                tray=tray)


def lid_overlay() -> Part:
    """Pierced rosette fixed inside the lid (seen when the lid is open)."""
    base = offset(UPPER_INNER, -(BEND_IR + 0.6))
    p = Profile(base)
    border = offset(base, -3.2)
    cells = []
    # central medallion petals
    for i in range(8):
        a = 22.5 + 45 * i
        cells.append(affinity.rotate(slot(*polar(4.2, 0), *polar(7.6, 0), 2.2), a, origin=(0, 0)))
    # two rings of 16 radial cells
    for r0, r1, n, off_a in ((11.0, 24.0, 16, 0.0), (26.0, 41.0, 16, 11.25)):
        for i in range(n):
            a0 = off_a + 360.0 * i / n
            span = 360.0 / n
            cell = annulus(r0, r1).intersection(
                Polygon([(0, 0), polar(80, a0 + 0.9), polar(80, a0 + span - 0.9)]))
            cells.append(cell.buffer(-0.7).buffer(0.4))
    ring = annulus(42.5, 45.5)
    cells.append(ring.difference(unary_union([rect(*polar(44, a), 4.0, 2.0, a) for a in range(0, 360, 30)])))
    # corner fans
    for a in (45, 135, 225, 315):
        for k, rr in enumerate((49.0, 54.0, 59.0)):
            arc = annulus(rr, rr + 3.0).intersection(Polygon([(0, 0), polar(90, a - 14 + k * 2), polar(90, a + 14 - k * 2)]))
            cells.append(arc)
    magnets = [(x, -y) for x, y in (LID_MAGNET_L,)]
    pads = unary_union([circle(x, y, MAGNET_D / 2 + 2.2) for x, y in magnets])
    cut = unary_union(cells).intersection(border.buffer(-0.01)).difference(pads)
    p.cut(cut)
    for x, y in magnets:
        p.hole(x, y, MAGNET_D + 0.4)
    return flat_part("lid_overlay", p, T040, placements=[cq.Location(cq.Vector(0, 0, Z_TOP + LID_H - T040), cq.Vector(1, 0, 0), 180)],
                     group="lid", spec="brass .040\" pierced rosette")


# ---------------------------------------------------------------------------
# Movement plates
# ---------------------------------------------------------------------------
def sensor_xy(train):
    return polar(R_SENSOR, train["angle"])


def sensor_gear_z(train) -> float:
    """Sensor gear bottom: on its shim collar, which rests on P1's top face."""
    return Z_P1_TOP + sum(SENSOR_COLLARS[train["name"]])


def skeleton(outline: Polygon, keep: list[Polygon], ribs: list[tuple], rim=4.0, rib_w=3.0,
             zone: Polygon | None = None, min_void=12.0) -> Polygon:
    """Material to remove: the area inside `outline` (minus a rim) that is not
    needed by `keep` shapes or the straight `ribs` (pairs of points)."""
    free = offset(outline, -rim)
    if zone is not None:
        free = free.intersection(zone)
    solid = unary_union(keep + [slot(*a, *b, rib_w) for a, b in ribs])
    voids = free.difference(solid).buffer(-0.8).buffer(0.8)
    geoms = getattr(voids, "geoms", [voids])
    return unary_union([g for g in geoms if g.area >= min_void])


def p1_plate() -> Part:
    outline = offset(LOWER_INNER, -PLATE_CLEAR)
    p = Profile(outline)
    bearings = [(0.0, 0.0)] + [sensor_xy(t) for t in TRAINS] + [knob_xy(t) for t in TRAINS]
    keep = [circle(x, y, 4.6) for x, y in bearings] + [circle(x, y, 4.4) for x, y in POSTS]
    keep += [circle(*knob_xy(t), P1_KNOB_PAD) for t in TRAINS]      # the knob bushing is glued under here
    keep.append(circle(*X27_CENTER, X27_BODY_D / 2 + X27_HOLE_CLEAR + X27_RING_W))
    keep.append(circle(*SPEAKER["c"], SPEAKER["d"] / 2 + 1.0))            # speaker seat
    ribs = []
    for tr in TRAINS:
        ribs += [((0, 0), sensor_xy(tr)), (sensor_xy(tr), knob_xy(tr))]
    ribs += [((0, 0), X27_CENTER)]
    for x, y in POSTS:
        ribs += [((x, y), (x * 0.55, y * 0.55)), ((x * 0.55, y * 0.55), (0, 0))]
    p.cut(skeleton(outline, keep, ribs))
    # Where ribs and the plate edge graze the X27 ring, the skeleton leaves slivers and hairline slots.
    # Fill every gap narrower than X27_BRIDGE_MIN round the ring so each joint is one solid bridge.
    zone = circle(*X27_CENTER, X27_BODY_D / 2 + X27_HOLE_CLEAR + X27_RING_W + 6.0)
    c = X27_BRIDGE_MIN / 2
    p.add(p.poly.buffer(c, join_style="round").buffer(-c, join_style="round").intersection(zone)
          .intersection(outline))
    p.add(unary_union([Polygon(r) for r in p.poly.interiors                      # and leftover pockets
                       if Polygon(r).area < 40 and Polygon(r).intersects(zone)] or [Polygon()]))
    p.hole(0, 0, BUSH_CENTRE.od + BUSH_FIT)            # KWM bushings: arbor I, sensor and knob shafts
    for tr in TRAINS:
        p.hole(*sensor_xy(tr), BUSH_SENSOR.od + BUSH_FIT)
        p.hole(*knob_xy(tr), P1_KNOB_HOLE)             # clearance: the L129 is glued under P1
    for x, y in POSTS:
        p.hole(x, y, POST_HOLE_PLATE)
    p.cut(circle(*X27_CENTER, X27_BODY_D / 2 + X27_HOLE_CLEAR))   # the carrier's sockets locate the X27
    # Open the speaker seat: its back vents into the bay (more back volume, better sound)
    # and its leads drop straight through to J5
    p.cut(circle(*SPEAKER["c"], SPK_SEAT_OPEN / 2))
    return flat_part("movement_base_plate_P1", p, T063, material="brass .063\"",
                     placements=[loc(z=Z_P1)], spec="brass .063\" (skeletonised; partly visible through P2)",
                     color=BRASS_DARK)


def p2_plate() -> Part:
    outline = offset(UPPER_INNER, -PLATE_CLEAR)
    hinge_clearance = HINGE_BODY_SCREW_LEN - T040 + 0.4     # hinge screw tips, backing strip and nuts
    outline = outline.difference(rect(HINGE_X, 0, 2 * hinge_clearance, hinge_span() + 1.0))
    p = Profile(outline)
    # hidden outer zone (under the top face) is opened up for weight and as the sound path
    keep = [circle(x, y, 4.6) for x, y in POSTS] + [circle(*knob_xy(t), P1_KNOB_PAD) for t in TRAINS]
    keep.append(circle(*MIC["c"], MIC["d"] / 2 + 1.5))
    ribs = [(polar(DIAL_R_OUT + 1, a), polar(80, a)) for a in (0, 22.5, 45, 67.5, 112.5, 135, 157.5,
                                                               202.5, 225, 247.5, 292.5, 315, 337.5)]
    ribs += [(polar(DIAL_R_OUT + 1, t["angle"]), knob_xy(t)) for t in TRAINS]
    zone = Polygon([(-80, -80), (80, -80), (80, 80), (-80, 80)]).difference(circle(0, 0, DIAL_R_OUT + 1.4))
    p.cut(skeleton(outline, keep, ribs, rim=3.0, zone=zone))
    window = circle(0, 0, SKELETON_R)
    keep = [circle(0, 0, 5.4)]
    for a in (90, 180, 270):          # spokes to the sensor-shaft bosses; X27 side left open
        keep.append(slot(0, 0, *polar(SKELETON_R + 1, a), 3.4))
    for tr in TRAINS:
        keep.append(circle(*sensor_xy(tr), BUSH_SENSOR.od / 2 + 1.2))
    # decorative inner ring that the spokes cross
    keep.append(annulus(15.0, 16.6))
    p.cut(window.difference(unary_union(keep)))
    p.hole(0, 0, CANNON.od + BUSH_FIT)
    for tr in TRAINS:
        p.hole(*sensor_xy(tr), BUSH_SENSOR.od + BUSH_FIT)
        p.hole(*knob_xy(tr), BUSH_KNOB.od + BUSH_FIT)
    for x, y in POSTS:
        p.hole(x, y, POST_HOLE_PLATE)
    # mic port (BL); the speaker (TL) and reed wires use the open outer lattice
    mx, my = MIC["c"]
    p.hole(mx, my, 1.2)
    for i in range(6):
        p.hole(*(v + w for v, w in zip((mx, my), polar(2.0, 60 * i))), 1.0)
    return flat_part("dial_plate_P2", p, T063, material="brass .063\"",
                     placements=[loc(z=Z_P2)], spec="brass .063\"")


def crystal() -> Part:
    p = Profile(circle(0, 0, CRYSTAL_R))
    return flat_part("crystal", p, CRYSTAL_T, material="clear acrylic .063\"",
                     placements=[loc(z=Z_CRYSTAL)], color=GLASS, group="case",
                     spec="clear cast acrylic .063\" (or Ø88×1.5 mineral glass); glued under the top face",
                     density="acrylic")


def dial_sticker() -> Part:
    p = Profile(annulus(DIAL_R_IN, DIAL_R_OUT))
    return Part("dial_sticker", "bought", "printed vinyl", profile_solid(p, STICKER_T),
                [loc(z=Z_P2_TOP)], IVORY, "dial", None, [], "hardware/dial/local/dial_print_letter.pdf (generate it with Myth Made's symbols: dial/README.md; the committed hardware/dial/ copy is an emoji placeholder)",
                density="acrylic")


# ---------------------------------------------------------------------------
# Gears, hands, arbors
# ---------------------------------------------------------------------------
def gear_profile(z, hole, pattern=None, backlash=None) -> Profile:
    p = Profile(gear_polygon(MODULE, z, backlash=GEAR_BACKLASH if backlash is None else backlash))
    if pattern:
        p.cut(crossings(z, hole, **pattern))
    p.hole(0, 0, hole)
    return p


def crossings(z, hole, *, kind="curved", n=5, sweep=30.0, spoke=1.2, ring=None) -> Polygon:
    """Clock-wheel style 'crossings': windows cut between a rim and a hub, leaving
    `n` spokes (curved by `sweep` degrees, or straight) and an optional ring
    (radius) — or, for kind='rosette', n round windows. Returns the area to remove."""
    rf = pitch_radius(MODULE, z) - 1.25 * MODULE
    r_rim = rf - 1.3                       # solid rim under the teeth
    r_hub = hole / 2 + 1.7                 # solder land around the arbor
    band = annulus(r_hub, r_rim)
    if kind == "rosette":
        rm = (r_hub + r_rim) / 2
        r_win = min((r_rim - r_hub) / 2 - 0.9, math.pi * rm / n - 1.0)
        wins = [circle(*polar(rm, 360.0 * k / n), r_win) for k in range(n)]
        wins += [circle(*polar(r_rim - 1.0, 360.0 * (k + 0.5) / n), 0.55) for k in range(n)]
        return unary_union(wins).intersection(band.buffer(-0.6))
    keep = []
    for k in range(n):
        a0 = 360.0 * k / n
        pts = []
        for i in range(13):
            t = i / 12
            r = (r_hub - 0.5) + t * (r_rim - r_hub + 1.0)
            pts.append(polar(r, a0 + (sweep * math.sin(t * math.pi / 2) if kind == "curved" else 0.0)))
        keep.append(LineString(pts).buffer(spoke / 2, quad_segs=6))
    if ring:
        keep.append(annulus(ring - spoke / 2, ring + spoke / 2))
    return band.difference(unary_union(keep)).buffer(-0.35).buffer(0.35)


# Crossing patterns for the gears you can see through the dial window.
GEAR_PATTERNS = {
    "I": dict(kind="curved", n=5, sweep=34.0),
    "II": dict(kind="straight", n=6, ring=7.6),
    "III": dict(kind="curved", n=4, sweep=-46.0),
    "sensor": dict(kind="rosette", n=6),
    "motor": dict(kind="curved", n=6, sweep=-28.0),
}


def mesh_rot(direction_deg, z, gap=False):
    """Rotation that puts a tooth (or a gap) of a gear toward direction_deg."""
    return direction_deg + (180.0 / z if gap else 0.0)


def gears(backlash=None, driven=None) -> list[Part]:
    """Every gear. Laser-cut drivers get `backlash` (GEAR_BACKLASH); the driven hand and needle gears
    get `driven` (GEAR_BACKLASH_LOOSE), so each laser-laser pair has one loose gear."""
    driven = GEAR_BACKLASH_LOOSE if driven is None else driven
    parts = []
    for tr in TRAINS:
        od = tr["arbor"]
        z = LEVELS[tr["level"]]
        zs = sensor_gear_z(tr)
        a = tr["angle"]
        sx, sy = sensor_xy(tr)
        kx, ky = knob_xy(tr)
        parts.append(flat_part(f"gear_hand_{tr['name']}_{Z_HAND}T",
                               gear_profile(Z_HAND, od + GEAR_FIT, GEAR_PATTERNS[tr["name"]], driven), T040,
                               placements=[loc(z=z, rz=mesh_rot(a, Z_HAND))]))
        parts.append(flat_part(f"gear_sensor_{tr['name']}_{Z_SENSOR}T",
                               gear_profile(Z_SENSOR, SENSOR_PIN["d"] + GEAR_FIT, GEAR_PATTERNS["sensor"], backlash), T040,
                               placements=[loc(sx, sy, zs, mesh_rot(a + 180, Z_SENSOR, gap=True))]))
        knob = profile_solid(Profile(gear_polygon(MODULE, Z_KNOB)).hole(0, 0, KNOB_BORE), KNOB_FACE)
        parts.append(stock(f"knob_{tr['name']}_{Z_KNOB}T", knob,
                           [loc(kx, ky, KNOB_Z, mesh_rot(a + 180, Z_KNOB))], KNOB_GEAR_SPEC,
                           kind="bought"))
    parts.append(flat_part(f"gear_needle_{Z_NEEDLE}T", gear_profile(Z_NEEDLE, NEEDLE_ARBOR["od"] + GEAR_FIT, None, driven), T040,
                           placements=[loc(z=LEVELS[3], rz=0.0)]))
    parts.append(flat_part(f"gear_motor_{Z_MOTOR}T", gear_profile(Z_MOTOR, 1.0 + GEAR_FIT, GEAR_PATTERNS["motor"], backlash), T040,
                           placements=[loc(*X27_SHAFT, LEVELS[3], mesh_rot(180, Z_MOTOR, gap=True))]))
    return parts


def alternate_gears() -> list[Part]:
    """The driven hand and needle gears again with fuller teeth (GEAR_BACKLASH, marked by a Ø0.5 hole
    in the rim). Ordered with the rest; swapped in if a pair is sloppier than you like and the order
    wasn't cut fat (ASSEMBLY.md §11). Not in the assembly."""
    out = []
    for p in gears(driven=GEAR_BACKLASH):
        if p.name not in DRIVEN_GEARS:
            continue
        p.name += "_T"
        z = int(p.name.split("_")[-2].rstrip("T"))
        rf = pitch_radius(MODULE, z) - 1.25 * MODULE
        safe = p.profile.poly.buffer(-0.35)           # identification: a Ø0.5 hole in the solid rim
        mark = next(xy for a in range(90, 450, 3) for xy in [polar(rf - 0.65, a)]
                    if safe.contains(circle(*xy, 0.25)))
        p.profile.hole(*mark, 0.5)
        p.solid = profile_solid(p.profile, T040)
        p.spec = (f"{p.spec}; tight alternate (Ø0.5 mark hole in the rim), teeth "
                  f"{GEAR_BACKLASH_LOOSE - GEAR_BACKLASH:.2f} mm fuller: fit only to take play out of a pair that runs free")
        out.append(p)
    return out


def hand_shape(length, width, hub_r, tail=5.0, pierce=True) -> Polygon:
    w = width / 2
    blade = Polygon([(0, length), (-w, length * 0.60), (-w * 0.42, hub_r - 0.6),
                     (w * 0.42, hub_r - 0.6), (w, length * 0.60)])
    shape = blade.union(circle(0, 0, hub_r))
    shape = shape.union(Polygon([(0, -tail), (-w * 0.8, -hub_r * 0.6), (w * 0.8, -hub_r * 0.6)]))
    if pierce:
        shape = shape.difference(circle(0, length * 0.60, w * 0.38))
    return shape


def needle_shape(hub_r) -> Polygon:
    blade = Polygon([(0, NEEDLE_LEN), (-0.75, NEEDLE_LEN * 0.55), (-1.15, hub_r - 0.6),
                     (1.15, hub_r - 0.6), (0.75, NEEDLE_LEN * 0.55)])
    tail = Polygon([(-1.0, 0), (1.0, 0), (0.9, -NEEDLE_TAIL + 2.6), (-0.9, -NEEDLE_TAIL + 2.6)])
    weight = circle(0, -NEEDLE_TAIL + 1.0, 2.9).difference(circle(0, -NEEDLE_TAIL + 1.0, 1.3))
    return blade.union(circle(0, 0, hub_r)).union(tail).union(weight)


# Hand heights don't depend on the arbors' lengths: each hand is pressed down onto the laser-cut hand
# feeler (one hand's thickness of spring steel) lying on the dial plate or on the hand below, so the
# needle sits one feeler above P2 and each hand one feeler above the next. The arbors only have to end
# within their hand's hub: ARBOR_PROUD (arbor top - hand top) stays inside HAND_WINDOW for every
# bushing ±KWM_TOL. Hand I and the cap sit on arbor I's top end, which the shaft jig and gauge tube
# put a set distance above gear I (§2.3).
HAND_FEELER_T = T_HAND
Z_NEEDLE_HAND = Z_P2_TOP + HAND_FEELER_T
Z_HANDS = {"III": Z_NEEDLE_HAND + T032 + HAND_FEELER_T}
Z_HANDS["II"] = Z_HANDS["III"] + T_HAND + HAND_FEELER_T
Z_HANDS["I"] = Z_HANDS["II"] + T_HAND + HAND_FEELER_T
Z_CAP = Z_HANDS["I"] + T_HAND
ARBOR_TOPS = {"II": LEVELS[1] + ARBOR_II["length"], "III": LEVELS[2] + ARBOR_III["length"],
              "needle": LEVELS[3] + NEEDLE_ARBOR["length"]}
ARBOR_I_TOP = LEVELS[0] + T040 + JIG_T + ARBOR_I_GAUGE["length"]
HAND_TOPS = {"needle": Z_NEEDLE_HAND + T032, "III": Z_HANDS["III"] + T_HAND, "II": Z_HANDS["II"] + T_HAND,
             "I": Z_CAP + T040}
ARBOR_PROUD = {k: ARBOR_TOPS[k] - HAND_TOPS[k] for k in ("needle", "III", "II")}
ARBOR_PROUD["I"] = ARBOR_I_TOP - HAND_TOPS["I"]
HAND_GAPS = {"needle-III": Z_HANDS["III"] - HAND_TOPS["needle"], "III-II": Z_HANDS["II"] - HAND_TOPS["III"],
             "II-I": Z_HANDS["I"] - HAND_TOPS["II"]}
HAND_ENGAGE = 0.10                         # an arbor must reach this far into its hand
CANNON_SHIM = 0.2                          # the cannon is glued standing on this shim on the glass
CANNON_Z = Z_P2 - JIG_T + CANNON_SHIM      # P2 on the shaft jig: cannon bottom; top ends flush with the dial
DEMO_SYMBOLS = {"I": 1, "II": 10, "III": 23, "needle": 29}   # Sun, Moon, Elephant, Owl


def hands() -> list[Part]:
    parts = []
    for tr in TRAINS:
        od = tr["arbor"]
        hub = max(od / 2 + 1.5, 3.25)      # also keeps the part above SCS minimum size
        p = Profile(hand_shape(tr["length"], tr["width"], hub))
        p.hole(0, 0, od + FIT)
        parts.append(flat_part(f"hand_{tr['name']}", p, T_HAND, material=HAND_MATERIAL, group="hands",
                               color=BLUED, density="steel",
                               placements=[loc(z=Z_HANDS[tr["name"]], rz=-10 * DEMO_SYMBOLS[tr["name"]])],
                               spec="1075 blue-tempered spring steel .015\" (comes blued; no finishing)"))
    hub = NEEDLE_ARBOR["od"] / 2 + 1.5
    p = Profile(needle_shape(hub))
    p.hole(0, 0, NEEDLE_ARBOR["od"] + FIT)
    parts.append(flat_part("hand_needle", p, T032, material="copper .032\"", group="hands",
                           color=COPPER, density="copper",
                           placements=[loc(z=Z_NEEDLE_HAND, rz=-10 * DEMO_SYMBOLS["needle"])],
                           spec="copper .032\""))
    cap = circle(0, 0, 4.0)
    for i in range(8):
        cap = cap.union(circle(*polar(4.0, 45 * i + 22.5), 1.25))
    p = Profile(cap)
    p.hole(0, 0, ARBOR_I["d"] + FIT)
    for i in range(8):
        p.hole(*polar(3.1, 45 * i + 22.5), 0.9)
    parts.append(flat_part("hand_cap_rosette", p, T040, group="hands", placements=[loc(z=Z_CAP)]))
    return parts


def stock(name, solid, placements, spec, color=BRASS, group="movement", density="brass", kind="stock"):
    return Part(name, kind, spec, solid, placements, color, group, None, [], spec, density=density)


def bought(name, solid, placements, spec, color=BRASS, group="movement", density="brass") -> Part:
    return Part(name, "bought", spec, solid, placements, color, group, None, [], spec, density=density)


def stack_spec(stack) -> str:
    return " + ".join(f"{b.L} ({b.height:g})" for b in stack)


def shim_spec(size, ts, use) -> str:
    codes = ", ".join(shim_code(size, t) for t in ts)
    return (f"{len(ts)} DIN 988 A2 shim washer{'s' if len(ts) > 1 else ''} Ø{size[0]:g}×{size[1]:g}, "
            f"{sum(ts):g} mm stack ({codes}); {use}")


def shim_solid(size, ts) -> cq.Shape:
    return cylinder(size[1], sum(ts), hole=size[0] + SHIM_ID_TOL)


def arbors() -> list[Part]:
    """The movement's bought parts: arbors, shafts, bushings, spacers, collars and magnets.
    Every one is a catalogue part at its final length."""
    parts = []
    a1, a2 = ARBOR_I, ARBOR_II
    parts.append(bought("arbor_I", cylinder(a1["d"], a1["length"]), [loc(z=ARBOR_I_TOP - a1["length"])],
                        f"{a1['spec']}. Gear I glued {JIG_T + ARBOR_I_GAUGE['length']:g} mm below its top end "
                        "(shaft jig + gauge tube); the bottom end hangs free in the bay", STEEL, density="steel"))
    parts.append(bought("arbor_II", cylinder(a2["od"], a2["length"], hole=a2["bore"]), [loc(z=LEVELS[1])],
                        f"{a2['spec']}. Gear II flush with the bottom end; hand II set on the hand feeler, the "
                        "tube ending within its hub", STEEL, density="steel"))
    for name, arbor, stack, level, mandrel in (("arbor_III", ARBOR_III, ARBOR_III_STACK, 2, "the Ø2.5 gauge tube"),
                                               ("arbor_needle", NEEDLE_ARBOR, NEEDLE_STACK, 3, "a Ø3.5 drill blank")):
        parts.append(bought(name, cylinder(arbor["od"], arbor["length"], hole=arbor["bore"]), [loc(z=LEVELS[level])],
                            f"{len(stack)} KWM brass bushings glued end to end on {mandrel} (Loctite 638): "
                            f"{stack_spec(stack)} = {arbor['length']:g} mm measured, OD {arbor['od']:g}, bore "
                            f"{arbor['bore']:g}. Gear flush with the bottom end; the hand is set on the hand feeler and "
                            "the stack only has to end within its hub"))
    c = CANNON
    parts.append(bought("cannon", cylinder(c.od, c.height, hole=c.bore), [loc(z=CANNON_Z)],
                        KWM_SPEC.format(**c.__dict__) + ": P2's centre bushing; glued with P2 lying on the shaft "
                        f"jig and the cannon standing on a {CANNON_SHIM:g} mm shim, so it ends flush with the dial "
                        "face and stands 1.4 mm below P2; the needle arbor runs in it"))
    # plate bushings, each flush with the face its collar bears on
    for b, pts in ((BUSH_CENTRE, [(0.0, 0.0)]), (BUSH_SENSOR, [sensor_xy(t) for t in TRAINS]),
                   (BUSH_KNOB, [knob_xy(t) for t in TRAINS])):
        places = []
        for x, y in pts:
            places.append(loc(x, y, (Z_P1 if b is BUSH_KNOB else Z_P1_TOP) - b.height))
            if b is not BUSH_CENTRE:
                places.append(loc(x, y, Z_P2))
        where = {"L90": "flush with P1's top face (gear I's spacer runs on it), standing out below",
                 "L28": "flush with P1's top face and P2's underside",
                 "L129": "glued under P1 over a clearance hole (centred by a Ø5.2 drill blank), and flush with "
                         "P2's underside standing out above it"}[b.L]
        parts.append(bought(f"bushing_{b.L}", cylinder(b.od, b.height, hole=b.bore), places,
                            KWM_SPEC.format(**b.__dict__) + f": plate bushing, oil sink up, Loctite 638; {where}"))
    for i, (k, (size, ts)) in enumerate(SPACERS.items()):
        z = Z_P1_TOP if k == "0" else LEVELS[i - 1] + T040
        use = "under gear I, on the centre bushing" if k == "0" else f"on gear {k}: the next arbor rests on it"
        parts.append(bought(f"spacer_{k}", shim_solid(size, ts), [loc(z=z)],
                            shim_spec(size, ts, f"loose thrust spacer {use}"), STEEL, density="steel"))
    sp, mg = SENSOR_PIN, SENSOR_MAGNET
    z_pin = Z_P1 - SENSOR_ENDSHAKE - mg["h"]
    for tr in TRAINS:
        n, (sx, sy) = tr["name"], sensor_xy(tr)
        parts.append(bought(f"shaft_sensor_{n}", cylinder(sp["d"], sp["length"]), [loc(sx, sy, z_pin)],
                            f"{sp['spec']}. Collar glued {JIG_T:g} mm + magnet + {SENSOR_ENDSHAKE:g} shim above "
                            "the bottom end (shaft jig)", STEEL, density="steel"))
        ts = SENSOR_COLLARS[n]
        parts.append(bought(f"collar_sensor_{n}", shim_solid(SHIM_3, ts), [loc(sx, sy, Z_P1_TOP)],
                            shim_spec(SHIM_3, ts, f"glued collar: rests on P1, sensor gear {n} on top"), STEEL,
                            density="steel"))
        parts.append(bought(f"magnet_{n}", cylinder(mg["od"], mg["h"], hole=mg["bore"] + 0.02), [loc(sx, sy, z_pin)],
                            f"{mg['spec']}; epoxied flush with the sensor shaft's bottom end", STEEL, density="steel"))
    kp = KNOB_PIN
    knobs = [knob_xy(t) for t in TRAINS]
    parts.append(bought("shaft_knob", cylinder(kp["d"], kp["length"]),
                        [loc(x, y, Z_P1 - BUSH_KNOB.height) for x, y in knobs],
                        f"{kp['spec']}. Bottom end flush with P1's knob bushing: the collar is glued on the shaft jig "
                        "standing on a spare L129. The thumbwheel's 5 mm bore sits directly on it", STEEL,
                        density="steel"))
    parts.append(bought("collar_knob", shim_solid(SHIM_5, KNOB_COLLAR), [loc(x, y, Z_P1_TOP) for x, y in knobs],
                        shim_spec(SHIM_5, KNOB_COLLAR, "glued collar: rests on P1, the thumbwheel on top"),
                        STEEL, density="steel"))
    parts.append(bought("collar_knob_top", shim_solid(SHIM_5, KNOB_TOP_COLLAR),
                        [loc(x, y, KNOB_Z + KNOB_FACE) for x, y in knobs],
                        shim_spec(SHIM_5, KNOB_TOP_COLLAR, f"glued on top of the thumbwheel: the shaft's upward stop, "
                                  f"{KNOB_ENDSHAKE:.1f} mm under P2's bushing"), STEEL, density="steel"))
    return parts


# ---------------------------------------------------------------------------
# Hardware, electronics and fittings (simplified bodies for fit checks/renders)
# ---------------------------------------------------------------------------
def countersunk_screw(length: float, d=CASE_SCREW_D, head_d=CASE_SCREW_HEAD_D) -> cq.Shape:
    head_h = (head_d - d) / 2
    head = cq.Solid.makeCone(head_d / 2, d / 2, head_h)
    shaft = cylinder(d, length - head_h, z=head_h)
    screw = head.fuse(shaft)
    return screw.cut(box(-head_d / 2 - 0.1, -0.25, -0.1,
                         head_d / 2 + 0.1, 0.25, 0.35))


def hardware() -> list[Part]:
    parts = []
    hx = lambda h, z, hole=0.0: [hexagon(4.0, h, x, y, z, hole) for x, y in POSTS]
    for name, h, z, spec in (("standoff_bay", CARRIER_STANDOFF, Z_CARRIER_TOP,
                              f"M2×{CARRIER_STANDOFF:g} F-F brass hex standoff"),
                             ("standoff_gear", GEAR_STANDOFF, Z_P1_TOP, f"{STANDOFF_MF}"),
                             ("standoff_hand", HAND_STANDOFF, Z_P2_TOP, f"{STANDOFF_MF}")):
        posts = L.BAY_POSTS if name == "standoff_bay" else POSTS
        (x0, y0) = posts[0]
        sol = hexagon(4.0, h, x0, y0, z, 2.0)
        parts.append(Part(name, "bought", spec, sol, [loc(x - x0, y - y0) for x, y in posts],
                          BRASS_DARK, "hardware", spec=spec))
    nx, ny = POSTS[0]
    parts.append(Part("standoff_corner", "bought", "M2×4 F-F brass hex standoff",
                      hexagon(4.0, 4.0, nx, ny, Z_P1 - 4.0, 2.0), [loc()], BRASS_DARK, "hardware",
                      spec="M2×4 F-F brass hex standoff, 4 mm AF (top-right gear standoff under P1; "
                           "no bay post there because of the crown switch)"))
    x0, y0 = L.BAY_POSTS[0]
    spacer = cylinder(4.0, CARRIER_SPACER, x0, y0, Z_FLOOR_TOP, hole=2.2)
    parts.append(Part("spacer_carrier", "bought", "M2 nylon spacer 2.5 mm", spacer,
                      [loc(x - x0, y - y0) for x, y in L.BAY_POSTS], IVORY, "hardware",
                      spec="M2 nylon round spacer, 2.5 mm long, ≤ Ø5 OD (e.g. Ettinger 005.81.025, Ø4.0 × Ø2.2; no US-stocked 2.5 mm part confirmed): insulates the PCB from the case"))
    for name, length, posts, solid in (
        ("screw_floor", FLOOR_SCREW_LEN, L.BAY_POSTS, countersunk_screw(FLOOR_SCREW_LEN)),
        ("screw_top", TOP_SCREW_LEN, POSTS, countersunk_screw(TOP_SCREW_LEN).moved(flipped(Z_TOP))),
    ):
        spec = (f"M2×{length:g} brass slotted countersunk screw, DIN 963, 90° (length includes head); brass from the "
                f"UK (Model Fixings, Westfield), or A2 stainless DIN 963 from US stock (silver heads)")
        parts.append(Part(name, "bought", spec, solid, [loc(x, y) for x, y in posts],
                          BRASS_DARK, "hardware", spec=spec))
    return parts


def carrier_outline() -> Polygon:
    w, c = L.octagon_inset(CASE_W, CASE_CHAMFER, T040 + L.CARRIER_CLEAR)
    return octagon(w, c)


def _place_pt(pt, place):
    (x, y), r = place["c"], math.radians(place["rot"])
    return (x + pt[0] * math.cos(r) - pt[1] * math.sin(r), y + pt[0] * math.sin(r) + pt[1] * math.cos(r))


def placed(solid: cq.Solid, place: dict, z: float = 0.0) -> cq.Solid:
    (x, y), rot = place["c"], place["rot"]
    return solid.rotate(cq.Vector(), cq.Vector(0, 0, 1), rot).translate(cq.Vector(x, y, z))


def electronics() -> list[Part]:
    E = []

    def add(name, solid, spec, color=PCB):
        E.append(Part(name, "bought", spec, solid, [loc()], color, "electronics", spec=spec,
                      density="steel"))

    zt = Z_CARRIER_TOP
    zm = zt + L.MODULE_LIFT                                   # socketed module undersides
    # carrier PCB (ordered from a PCB fab; see hardware/pcb)
    pcb = Profile(carrier_outline())
    for x, y in L.BAY_POSTS:
        pcb.hole(x, y, POST_HOLE)
    u = L.ADAFRUIT_USBC
    for hx_, hy_ in u["holes"]:                               # USB breakout screws
        pcb.hole(*_place_pt((hx_, hy_), L.USBC_PLACE), 2.4)
    for x, y in L.X27_PINS.values():
        pcb.hole(x, y, 1.2)
    E.append(Part("pcb_carrier", "pcb", "FR4 1.6 mm, 2 layers", profile_solid(pcb, CARRIER_T),
                  [loc(z=Z_CARRIER)], (0.06, 0.28, 0.14), "electronics", pcb, [],
                  "hardware/pcb (JLCPCB/PCBWay, 2-layer 1.6 mm)", density="fr4"))

    # Sockets: (module placement, [(x, y, along_x, n_pins)] in the module frame)
    def row(x, y, along_x, n):
        return (x, y, along_x, n)
    a = L.ADAFRUIT_AS5600
    sockets = [(L.PROS3_PLACE, [row(7.62, 0, False, 17), row(-7.62, 0, False, 17)]),
               (L.DRV8833_PLACE, [row(-6.35, 0, False, 8), row(6.35, 0, False, 6)]),
               (L.MAX98357_PLACE, [row(0, -6.985, True, 7), row(-1.8, 5.969, True, 1), row(1.7, 5.969, True, 1)])]
    sockets += [(L.AS5600_PLACE[tr["name"]], [row(0, a["header_dy"], True, 6), row(0, a["rest"][0][1], True, 2)])
                for tr in TRAINS]
    sockets += [(L.USBC_PLACE, [row(0, u["header_dy"], True, 8)])]
    strip = None
    for place, rows in sockets:
        for x, y, along_x, n in rows:
            hx, hy = (n * 1.27, 1.27) if along_x else (1.27, n * 1.27)
            body = box(x - hx, y - hy, 0, x + hx, y + hy, L.SOCKET_H)
            body = placed(body, place, zt)
            strip = body if strip is None else strip.fuse(body)
    cx = X27_CENTER[0]
    for sy in (11.43, -11.43):                                # X27: two 1x4 short female headers
        body = box(cx - 5.08, sy - 1.27, zt, cx + 5.08, sy + 1.27, zt + L.X27_SOCKET_H)
        strip = strip.fuse(body)
    E.append(Part("module_sockets", "bought", "5 mm female header sockets", strip, [loc()],
                  BLACK, "electronics", spec="Adafruit #3008 5 mm short female headers, cut to length "
                  "(modules and X27)", density="acrylic"))

    # ProS3[D] (frame: USB-C toward +y), on its headers: 55 mm long, 2 mm longer than the original
    # ProS3 at the antenna end (-y); same pins, which keep their places
    pros3 = box(-8.9, -29.76, 0, 8.9, 24.13, 1.0).fuse(box(-6.5, -14, 1.0, 6.5, 14, 2.6)) \
        .fuse(box(-4.47, 17.3, 1.0, 4.47, 25.1, 4.3)).fuse(box(-3, -27.0, 1.0, 3, -22.0, 5.4))
    pros3 = pros3.fuse(box(-4.2, 25.1, 0.2, 4.2, 37.0, 5.4))  # USB-C cable plug overmould (to J7)
    add("mcu_ProS3", placed(pros3, L.PROS3_PLACE, zm), "Unexpected Maker ProS3[D] (ESP32-S3; Adafruit #6398) + short USB-C cable")
    bx0, by0, bx1, by1 = L.BATTERY_BOX
    add("battery", box(bx0, by0, zt + 0.3, bx1, by1, zt + 4.8), "LiPo 1S 402535 (about 300 mAh) with a JST-PH 2.0 lead and protection circuit", (0.5, 0.5, 0.55))
    drv = box(-8.89, -12.7, 0, 8.89, 12.7, 1.6).fuse(box(-3, -4, 1.6, 3, 4, 2.8))
    add("driver_DRV8833", placed(drv, L.DRV8833_PLACE, zm), "Adafruit DRV8833 #3297")
    amp = box(-8.89, -9.525, 0, 8.89, 9.525, 1.6).fuse(box(-2.5, -4, 1.6, 2.5, 2, 2.6))
    add("amp_MAX98357A", placed(amp, L.MAX98357_PLACE, zm), "Adafruit MAX98357A #3006")
    as5600 = box(-a["w"] / 2, -a["h"] / 2, 0, a["w"] / 2, a["h"] / 2, 1.6) \
        .fuse(box(-2.5, -3.0, 1.6, 2.5, 3.0, 3.1)) \
        .fuse(box(-12.7, -3.0, 1.6, -7.6, 3.0, 4.5)).fuse(box(7.6, -3.0, 1.6, 12.7, 3.0, 4.5))
    for tr in TRAINS:
        add(f"sensor_AS5600_{tr['name']}", placed(as5600, L.AS5600_PLACE[tr["name"]], zm),
            "Adafruit AS5600 #6357, plugged into the carrier")
    # X27.168: rear pins plug into 5 mm sockets, motor gear on the Ø1 shaft
    bx, by = X27_CENTER
    body = cylinder(X27_BODY_D, X27_BODY_H, bx, by, X27_BODY_BOTTOM)
    body = body.fuse(cylinder(2.0, 2.2, *X27_SHAFT, X27_BODY_TOP)).fuse(
        cylinder(1.0, LEVELS[3] + T040 + 0.3 - X27_BODY_TOP, *X27_SHAFT, X27_BODY_TOP))
    body = body.fuse(cylinder(2.0, 2.4, *X27_SHAFT, X27_BODY_BOTTOM - 2.4))
    for px, py in L.X27_PINS.values():
        body = body.fuse(cylinder(0.5, 4.4, px, py, X27_BODY_BOTTOM - 4.4))
    add("motor_X27_168", body, "Juken/Switec X27.168 gauge stepper, with internal stop and 4 rear pins", (0.92, 0.92, 0.88))
    sx, sy = SPEAKER["c"]
    add("speaker", cylinder(SPEAKER["d"], SPEAKER["h"], sx, sy, Z_P1_TOP + 0.2),
        "Same Sky CMS-28468N: 28 mm, 8 Ω, 0.5 W (1 W max), 4.6 mm thick, solder pads", BLACK)
    mx, my = MIC["c"]
    add("mic_INMP441", cylinder(MIC["d"], MIC["h"], mx, my, Z_P2 - 0.5 - MIC["h"]),
        "INMP441 I2S MEMS mic module, the round Ø14 mm board (as modelled; not the square one)", PCB)
    # What holds them: a foam ring under the speaker, a foam tape pad between the mic and P2
    sx_, sy_ = SPEAKER["c"]
    E.append(Part("speaker_foam_ring", "bought", "foam ring", cylinder(SPEAKER["d"], 0.2, sx_, sy_, Z_P1_TOP,
                  hole=SPK_SEAT_OPEN), [loc()], BLACK, "electronics",
                  spec="0.2 mm adhesive foam ring, Ø28 × Ø22: seats and seals the speaker on P1",
                  density="acrylic"))
    mx_, my_ = MIC["c"]
    E.append(Part("mic_foam_tape", "bought", "foam tape", cylinder(MIC["d"], 0.5, mx_, my_, Z_P2 - 0.5, hole=2.5),
                  [loc()], (0.85, 0.85, 0.80), "electronics",
                  spec="0.5 mm double-sided foam tape, Ø14 with a Ø2.5 hole over the mic port: sticks the "
                  "INMP441 to the underside of P2 and seals the port", density="acrylic"))
    # Speaker and mic leads, so the routes are visible and collision-checked
    def run(name, pts, d, color, spec):
        sol = None
        for a, b in zip(pts, pts[1:]):
            va, vb = cq.Vector(*a), cq.Vector(*b)
            seg = cq.Solid.makeCylinder(d / 2, (vb - va).Length, va, vb - va)
            sol = seg if sol is None else sol.fuse(seg)
        for p_ in pts[1:-1]:
            sol = sol.fuse(cq.Solid.makeSphere(d / 2, cq.Vector(*p_)))
        E.append(Part(name, "bought", spec, sol.clean(), [loc()], color, "electronics", spec=spec,
                      density="copper"))
    # Molex PicoBlade vertical headers (53047) with their mated crimp housings (51021)
    zp = Z_CARRIER_TOP + PICOBLADE_MATED_H
    for ref, name, (cx_, cy_), n in (("J4", "conn_mic", J4_PAD_MID, 5), ("J5", "conn_speaker", J5_PAD_MID, 2)):
        half = (n * PICOBLADE_PITCH + 1.7) / 2
        E.append(Part(name, "bought", "Molex PicoBlade", box(cx_ - PICOBLADE_DEPTH / 2, cy_ - half, Z_CARRIER_TOP,
                                                             cx_ + PICOBLADE_DEPTH / 2, cy_ + half, zp),
                      [loc()], (0.93, 0.92, 0.86), "electronics", density="acrylic",
                      spec=f"{ref}: Molex PicoBlade 1.25 mm vertical header 53047-0{n}10 on the carrier, with "
                           f"a {n}-way 51021 crimp housing on the lead (pre-crimped pigtails)"))
    hx, hy = SPK_WIRE_HOLE
    run("wire_speaker", [(hx, hy, Z_P1_TOP + 0.2), (hx, hy, zp + 2.0), (*J5_PAD_MID, zp + 1.0), (*J5_PAD_MID, zp)], SPK_WIRE_D,
        (0.75, 0.12, 0.10), "speaker leads: 2 × 30 AWG, ~10 cm, from its back tabs down through the open "
        "centre of P1's speaker seat to a 2-way PicoBlade plug on J5 (+/−)")
    mz = Z_P2 - 0.5 - MIC["h"]
    run("wire_mic", [(-37.5, -28.5, mz), (-37.5, -28.5, mz - 1.6), (-42.5, -25.5, Z_P1_TOP + 1.0),
                     (-43.5, -24.5, Z_P1 - 3.0), (*J4_PAD_MID, zp + 1.5), (*J4_PAD_MID, zp)],
        MIC_WIRE_D, (0.35, 0.38, 0.45),
        "mic leads: 5 × 30 AWG, ~10 cm, from the INMP441 pins down through P1's open lattice to a "
        "5-way PicoBlade plug on J4 (VDD GND SCK WS SD; tie L/R to GND at the mic)")
    # Battery: JST-PH socket J8 left of the cell, lead from the cell's top end into it
    ex, ey = L.BATTERY_JST_ENTRY
    jw, jd, jh = L.BATTERY_JST_BODY
    add("battery_socket", box(ex - jw / 2, ey - jd, zt, ex + jw / 2, ey, zt + jh),
        "JST S2B-PH-K-S side-entry 2-pin socket (J8), soldered to the carrier", (0.93, 0.92, 0.86))
    plug = box(ex - 2.25, ey, zt + 0.3, ex + 2.25, ey + 2.5, zt + 4.5)
    E.append(Part("battery_plug", "bought", "JST PHR-2 plug", plug, [loc()], (0.93, 0.92, 0.86),
                  "electronics", spec="JST PH 2-pin plug on the LiPo's lead", density="acrylic"))
    zb = zt + 2.4
    run("wire_battery", [(ex, ey + 2.5, zb), (ex, ey + 5.0, zb), (-40.0, -20.0, zb), (-37.5, -15.5, zb),
                         (-34.0, -13.5, zb), (-34.0, -14.5, zb)], 2.0, (0.75, 0.12, 0.10),
        "LiPo lead: red/black 26 AWG with its JST-PH plug, from the cell's top end to J8")
    # USB-C cable: ProS3 plug -> a loop clear of the corner post -> J7 pads
    j7 = (-35.0, 45.49)
    zu = zm + 2.8
    run("wire_usb", [(-33.0, 43.7, zu), (-36.5, 43.7, zu), (-38.0, 46.0, zt + 5.0), (-37.0, 46.5, zt + 2.5),
                     (j7[0], j7[1], zt + 1.6), (j7[0], j7[1], zt + 0.05)], 3.0, (0.12, 0.12, 0.13),
        "short USB-C cable, cut ~6 cm from the plug: red/white/green/black into J7")
    # Power slide switch (C&K OS102011MA1QN1) on the back edge, slider just inside the wall slot
    bw, bd, bh = L.SLIDE_SW_BODY
    aw, reach, az0, az1 = L.SLIDE_SW_ACT
    fx, py = L.SLIDE_SW_FRONT_X, L.SW_POWER_PIN1_Y
    body = box(fx - bd, py - 2.3, zt, fx, py - 2.3 + bw, zt + bh)
    on = py + SLIDE_SW_ON_OFFSET
    body = body.fuse(box(fx, on, zt + az0, fx + reach, on + aw, zt + az1))
    add("switch_power", body, "C&K OS102011MA1QN1 right-angle slide switch (power: off = battery "
        "disconnected)", BLACK)
    # Wall USB-C: Adafruit #4090 on its socket + two 5 mm spacers, receptacle mouth toward the wall
    hw, hh = u["w"] / 2, u["h"] / 2
    usb = box(-hw, -hh, 0, hw, hh, 1.6).fuse(
        cq.Workplane("XZ", origin=(0, hh + 0.23, 1.6 + 1.63)).slot2D(8.94, 3.26).extrude(7.6).val())
    add("usb_c_breakout", placed(usb, L.USBC_PLACE, USB_BOARD_Z),
        "Adafruit USB Type C breakout #4090 (wall port), screwed down on two spacers")
    sp = None
    for hx_, hy_ in u["holes"]:
        c_ = cylinder(4.0, L.MODULE_LIFT, hx_, hy_, 0, hole=2.2)
        sp = c_ if sp is None else sp.fuse(c_)
    E.append(Part("spacer_usb", "bought", "M2 nylon spacer 5 mm", placed(sp, L.USBC_PLACE, Z_CARRIER_TOP),
                  [loc()], IVORY, "electronics",
                  spec="nylon round spacer, 5 mm long, ≤ Ø5 OD ×2 (USB breakout): RAF M0504-25-N (Mouser 761-M0504-25-N) or Ettinger 005.81.050"))
    # M2×10 cheese-head screws from the top through board, spacer and carrier; nuts underneath
    top = USB_BOARD_Z + 1.6
    hx0, hy0 = _place_pt(u["holes"][0], L.USBC_PLACE)
    screw = cylinder(USB_SCREW_HEAD[0], USB_SCREW_HEAD[1], hx0, hy0, top).fuse(
        cylinder(2.0, USB_SCREW_LEN, hx0, hy0, top - USB_SCREW_LEN))
    others = [_place_pt(h, L.USBC_PLACE) for h in u["holes"]]
    E.append(Part("screw_usb", "bought", "M2×10 DIN 84 cheese head", screw,
                  [loc(x - hx0, y - hy0) for x, y in others], BRASS_DARK, "electronics",
                  spec="M2 × 10 brass DIN 84 slotted cheese-head screw (USB breakout, from the top)"))
    E.append(Part("nut_usb", "bought", "M2 hex nut", hexagon(4.0, 1.6, hx0, hy0, Z_CARRIER - 1.6, 2.0),
                  [loc(x - hx0, y - hy0) for x, y in others], BRASS_DARK, "electronics",
                  spec="M2 brass hex nut (USB breakout screws, under the carrier)"))
    # crown: right-angle tactile switch on the carrier, plunger through the lower tray chamfer
    (cx, cy), (dx, dy) = crown_axis()
    ang = math.degrees(math.atan2(dy, dx))

    def along(solid):
        return solid.rotate(cq.Vector(), cq.Vector(0, 0, 1), ang).translate(cq.Vector(cx, cy, CROWN_Z))

    bw, bd, bh = L.CROWN_SW_BODY
    tip = -L.CROWN_TIP_GAP
    front = tip - L.CROWN_SW_ACT_LEN
    sw = box(front - bd, -bw / 2, -L.CROWN_SW_ACT_H, front, bw / 2, bh - L.CROWN_SW_ACT_H).fuse(
        box(front, -1.45, -1.45, tip, 1.45, 1.45))
    add("crown_switch", along(sw), "Omron (Aratas) B3F-3152 right-angle tactile switch on the carrier (B3F-3150 footprint and plunger)")
    # crown: thumb nut outside, M2 set-screw stem through the wall hole, M2 nut inside (outward stop)
    def axial(d, x0, x1, hole=0.0):
        s_ = cq.Solid.makeCylinder(d / 2, x1 - x0, cq.Vector(x0, 0, 0), cq.Vector(1, 0, 0))
        if hole:
            s_ = s_.cut(cq.Solid.makeCylinder(hole / 2, x1 - x0, cq.Vector(x0, 0, 0), cq.Vector(1, 0, 0)))
        return s_

    k0 = CROWN_TRAVEL                                 # thumb nut inner face (x outward, outer wall face at 0)
    stem0 = tip + CROWN_TIP_GAP
    E.append(stock("crown_knob", along(axial(CROWN_KNOB["d"], k0, k0 + CROWN_KNOB["length"], CROWN_STEM["d"])),
                   [loc()], CROWN_KNOB["spec"], group="electronics", kind="bought"))
    E.append(stock("crown_stem", along(axial(CROWN_STEM["d"], stem0, stem0 + CROWN_STEM["length"])), [loc()],
                   CROWN_STEM["spec"], STEEL, group="electronics", density="steel", kind="bought"))
    nut = cq.Workplane("YZ", origin=(-T040 - CROWN_NUT["h"], 0, 0)).polygon(6, CROWN_NUT["af"] / math.cos(math.pi / 6)) \
        .extrude(CROWN_NUT["h"]).val().cut(axial(CROWN_STEM["d"], -T040 - CROWN_NUT["h"] - 1, 0))
    E.append(stock("crown_nut", along(nut), [loc()], CROWN_NUT["spec"], BRASS_DARK, group="electronics",
                   kind="bought"))
    magnet_spec = f"Ø{MAGNET_D:g}×{MAGNET_H:g} mm N52 magnet"
    for x, y in (LID_MAGNET_L,):
        E.append(stock("magnet_body", cylinder(MAGNET_D, MAGNET_H, x, y, Z_TOPFACE - MAGNET_H), [loc()],
                       magnet_spec, STEEL, "case", "steel", "bought"))
    for x, y in (LID_MAGNET_L,):
        E.append(stock("magnet_lid_closure",
                       cylinder(MAGNET_D, MAGNET_H, x, y, Z_TOP + LID_H - T040 - MAGNET_H), [loc()],
                       magnet_spec, STEEL, "lid", "steel", "bought"))
    return E


# ---------------------------------------------------------------------------
# Hinge: one purchased brass hinge, screwed on with flush countersunk screws.
# Nothing else outside the case: the leaves themselves are the opening stop.
# ---------------------------------------------------------------------------
HINGE_X = wall_point(UPPER_OUTER, 0.0)[0]       # outer face of the right wall
HINGE_AXIS = (HINGE_X + HINGE_BARREL_D / 2, Z_TOP)


def hinge_span() -> float:
    return HINGE_KNUCKLES * 0.5 * IN


def hinge_body_mounts() -> list[tuple[float, float]]:
    """(y along the hinge, z relative to the pivot) of the body-leaf screws."""
    return [(y, HINGE_BODY_MOUNT_Z) for y in HINGE_BODY_MOUNTS]


def hinge() -> list[Part]:
    total = hinge_span()
    y0 = -total / 2
    spans = [(y0 + i * (KNUCKLE_LEN + KNUCKLE_GAP), y0 + i * (KNUCKLE_LEN + KNUCKLE_GAP) + KNUCKLE_LEN)
             for i in range(HINGE_KNUCKLES)]
    body_k = spans[0::2]
    lid_k = spans[1::2]
    ax, az = HINGE_AXIS
    clear = HINGE_BARREL_D / 2 + 0.3

    def leaf(own, strip_lo, strip_hi, tab_lo, tab_hi) -> Profile:
        poly = rect(0, (strip_lo + strip_hi) / 2, total, strip_hi - strip_lo)
        for a, b in own:
            poly = poly.union(rect((a + b) / 2, (tab_lo + tab_hi) / 2, b - a, tab_hi - tab_lo))
        return Profile(poly)

    # Leaves are drawn in their own XY (x = along the hinge, y = height above the pivot), then stood up
    stand = cq.Location(cq.Vector(HINGE_X, 0, 0), cq.Vector(0, 0, 1), 90) * \
        cq.Location(cq.Vector(), cq.Vector(1, 0, 0), 90)
    body_leaf = leaf(body_k, -HINGE_BODY_DEPTH, -clear, -clear - 0.5, 0.0)
    lid_leaf = leaf(lid_k, clear, HINGE_LID_HEIGHT, 0.0, clear + 0.5)
    body_seats = [(y, z, HINGE_MOUNT_CLEAR, CASE_SCREW_HEAD_D) for y, z in hinge_body_mounts()]
    lid_seats = [(y, HINGE_LID_MOUNT_Z, HINGE_LID_CLEAR, HINGE_LID_SCREW_HEAD_D) for y in HINGE_LID_MOUNTS]
    for prof, seats in ((body_leaf, body_seats), (lid_leaf, lid_seats)):
        for y, z, hole, _ in seats:
            prof.hole(y, z, hole)
    kn = cq.Solid.makeCylinder(HINGE_BARREL_D / 2, KNUCKLE_LEN, cq.Vector(ax, 0, az), cq.Vector(0, 1, 0)) \
        .cut(cq.Solid.makeCylinder((HINGE_PIN_D + 0.1) / 2, KNUCKLE_LEN, cq.Vector(ax, 0, az),
                                   cq.Vector(0, 1, 0)))
    parts = []
    leaf_loc = cq.Location(cq.Vector(0, 0, Z_TOP)) * stand
    for name, prof, seats, spans_, group in (
        ("hinge_leaf_body", body_leaf, body_seats, body_k, "case"),
        ("hinge_leaf_lid", lid_leaf, lid_seats, lid_k, "lid"),
    ):
        solid = profile_solid(prof, T040)
        for y, z, _, head in seats:                       # 90° countersinks: heads sit flush
            solid = solid.cut(cq.Solid.makeCone(head / 2, 0, head / 2,
                                                cq.Vector(y, z, T040), cq.Vector(0, 0, -1)))
        solid = solid.moved(leaf_loc)
        solid = solid.fuse(*(kn.moved(loc(0, a)) for a, _ in spans_))
        parts.append(stock(name, solid, [loc()],
                           "Guden BR05050404-72 brass hinge, "
                           f"{'fixed' if group == 'case' else 'moving'} half of ONE cut-to-length assembly; "
                           "countersink the screw holes 90° in the leaf; " + HINGE_REFERENCE_NOTE,
                           group=group, kind="bought"))
    pin = cq.Solid.makeCylinder(HINGE_PIN_D / 2, total, cq.Vector(ax, y0, az), cq.Vector(0, 1, 0))
    parts.append(stock("hinge_pin", pin, [loc()],
                       "Included in the purchased hinge; have the supplier retain the pin after cutting",
                       group="case", kind="bought"))

    # A backing strip inside the case wall spreads the body screws' load into the .040" sheet and is
    # their nut: it is tapped M2 on the bench (no service taps M2 on a part this small). The two lid
    # screws are M1.6 and use nuts and washers.
    for name, height, z, seats, group, kind in (
        ("hinge_backing_body", 11.0, HINGE_BODY_MOUNT_Z, body_seats, "case", "scs"),
    ):
        profile = Profile(rect(0, z, total, height))
        for y, z_, _, _ in seats:
            profile.hole(y, z_, HINGE_BACKING_TAP)
        backing_loc = cq.Location(cq.Vector(-T040 - T063, 0, Z_TOP)) * stand
        parts.append(flat_part(name, profile, T063, material="brass .063\"", group=group,
                               placements=[backing_loc], kind=kind,
                               spec=f"brass .063\" hinge backing strip, {total:.1f} x {height:g} mm; "
                               f"tap the {len(seats)} Ø{HINGE_BACKING_TAP:g} holes M2×0.4 by hand (ASSEMBLY.md §1.4)"))

    # Flush countersunk screws from outside: into the tapped backing strip (case), or nuts and washers (lid)
    for prefix, seats, length, d, head, nut_af, nut_h, group, inside in (
        ("hinge_body", body_seats, HINGE_BODY_SCREW_LEN, 2.0, CASE_SCREW_HEAD_D, 4.0, HINGE_NUT_H, "case",
         HINGE_X - T040 - T063),
        ("hinge_lid", lid_seats, HINGE_LID_SCREW_LEN, 1.6, HINGE_LID_SCREW_HEAD_D, 3.2, HINGE_LID_NUT_H, "lid",
         HINGE_X - T040 - HINGE_LID_WASHER_T),
    ):
        size = f"M{d:g}"
        for index, (y, z, _, _) in enumerate(seats):
            screw = countersunk_screw(length, d, head).rotate(cq.Vector(), cq.Vector(0, 1, 0), -90) \
                .translate(cq.Vector(HINGE_X + T040, y, az + z))
            parts.append(stock(f"{prefix}_screw_{index + 1}", screw, [loc()],
                               f"{size}x{length:g} DIN 963 slotted countersunk brass screw, from outside",
                               group=group, kind="bought"))
            if group == "case":
                continue                                        # the tapped backing strip is the nut
            nut = hexagon(nut_af, nut_h, 0, 0, 0, d).rotate(cq.Vector(), cq.Vector(0, 1, 0), -90) \
                .translate(cq.Vector(inside, y, az + z))
            parts.append(stock(f"{prefix}_nut_{index + 1}", nut, [loc()],
                               f"{size} brass hex nut, {nut_af:g} mm AF, inside the wall",
                               group=group, kind="bought"))
            if group == "lid":
                washer = cylinder(HINGE_LID_WASHER_D, HINGE_LID_WASHER_T, 0, 0, 0, 1.7) \
                    .rotate(cq.Vector(), cq.Vector(0, 1, 0), -90) \
                    .translate(cq.Vector(HINGE_X - T040, y, az + z))
                parts.append(stock(f"{prefix}_washer_{index + 1}", washer, [loc()],
                                   "M1.6 DIN 125 washer, Ø4 × 0.3 mm, A2 stainless (hidden inside the lid wall)", group=group, kind="bought"))
    return parts


# ---------------------------------------------------------------------------
# Hinge tooling (laser-cut with the case; not part of the instrument)
# ---------------------------------------------------------------------------
def _barrel_slot_width(t: float) -> float:
    """Width a plate of thickness t lying on the leaves needs to pass the hinge barrel."""
    r = HINGE_BARREL_D / 2
    a, b = -r + T040, -r + T040 + t            # plate faces relative to the pivot (x)
    near = 0.0 if a <= 0 <= b else min(abs(a), abs(b))
    return 2 * math.sqrt(r * r - near * near) + 0.25


def _on_hinge(t_offset: float) -> cq.Location:
    """Leaf-style frame (x = along hinge, y = height above pivot, z = thickness) on the leaves."""
    stand = cq.Location(cq.Vector(HINGE_X, 0, 0), cq.Vector(0, 0, 1), 90) * \
        cq.Location(cq.Vector(), cq.Vector(1, 0, 0), 90)
    return cq.Location(cq.Vector(t_offset, 0, Z_TOP)) * stand


def hinge_gauge() -> Part:
    """Flat gauge laid over the closed hinge (barrel through its slot) on the bench. Checks the
    supplier's cut and trim (slot ends = five knuckles, top edge = lid-leaf trim line) and is the
    drilling template for the six leaf holes, which match the holes laser-cut in the case."""
    t = T063
    slot_w, span = _barrel_slot_width(t), hinge_span()
    half = span / 2 + 6.0
    prof = Profile(rect(0, (HINGE_LID_HEIGHT - 12.0) / 2, 2 * half, HINGE_LID_HEIGHT + 12.0))
    prof.cut(rect(0, 0, span + 0.1, slot_w))
    for y, z in hinge_body_mounts():
        prof.hole(y, z, HINGE_MOUNT_CLEAR)
    for y in HINGE_LID_MOUNTS:
        prof.hole(y, HINGE_LID_MOUNT_Z, HINGE_LID_CLEAR)
    solid = profile_solid(prof, t).moved(_on_hinge(T040))
    return Part("hinge_gauge", "scs", ALU063, solid, [loc()], ALUMINIUM, "tools",
                prof, [], f"{ALU063}: slot ends = five knuckles, top edge = lid-leaf trim line "
                f"{HINGE_LID_HEIGHT:.2f} mm from the pivot; drill the six leaf holes through it "
                "(Ø2.4 case leaf, Ø1.8 lid leaf)")


HAND_HUB_D = {"needle": NEEDLE_ARBOR["od"] + 3.0, "III": max(ARBOR_III["od"] + 3.0, 6.5),
              "II": max(ARBOR_II["od"] + 3.0, 6.5), "I": max(ARBOR_I["d"] + 3.0, 6.5)}
HAND_TOOL_HOLES = [                       # (hole, the hand's own arbor it clears, hub it presses): in order
    (6.50, NEEDLE_ARBOR["od"], HAND_HUB_D["needle"]),
    (4.10, ARBOR_III["od"], HAND_HUB_D["III"]),
    (3.00, ARBOR_II["od"], HAND_HUB_D["II"]),
    (2.60, ARBOR_I["d"], HAND_HUB_D["I"]),          # hand I and the cap together
]
# Hand feeler: a 30 mm square of the hands' own spring steel with an open slot on each side, one per
# hand, ending 6 mm from the centre. It lies on the dial plate (needle) or on the hub of the hand below
# and straddles the arbors there; the hand is pressed down onto it and the feeler slid out sideways.
FEELER_SLOTS = [  # (which hand, slot width, direction the slot opens): each slot clears the arbors that
    # may stand a little proud at its level (the hand's own and the one below)
    ("needle", NEEDLE_ARBOR["od"] + 0.5, -90.0), ("III", NEEDLE_ARBOR["od"] + 0.5, 0.0),
    ("II", ARBOR_III["od"] + 0.5, 90.0), ("I", ARBOR_II["od"] + 0.5, 180.0)]
FEELER_SIZE, FEELER_SLOT_END = 30.0, 6.0


def hand_setting_tool() -> Part:
    """Flat paddle: press each hand down onto the hand feeler. Each hole clears the hand's own arbor
    (which may end a little proud of the hand) and bears on its hub; dots count the order of use."""
    t = T063
    prof = Profile(rect(0, 0, 70.0, 16.0))
    for i, (d, _, _) in enumerate(HAND_TOOL_HOLES):
        x = -27.0 + 14.0 * i
        prof.hole(x, -1.0, d)
        for j in range(i + 1):
            prof.hole(x - 1.6 * i + 3.2 * j, 5.2, 1.0)
    return Part("hand_setting_tool", "scs", ALU063, profile_solid(prof, t),
                [loc(0, -120, 0)], ALUMINIUM, "tools", prof, [],
                f"{ALU063}: holes (1-4 dots) press the needle, hands III and II, and hand I with the cap, "
                "down onto the hand feeler")


def hand_feeler() -> Part:
    """Spring-steel feeler: sets every hand one hand-thickness above the dial plate or the hand below,
    whatever the arbors' lengths. Installed placement: needle slot round the arbors, on the dial."""
    h = FEELER_SIZE / 2
    poly = rect(0, 0, FEELER_SIZE, FEELER_SIZE)
    for _, w, ang in FEELER_SLOTS:
        end = polar(FEELER_SLOT_END, ang)
        poly = poly.difference(slot(*end, *polar(h + 2.0, ang), w))
    prof = Profile(poly)
    for k, (_, _, ang) in enumerate(FEELER_SLOTS):          # 1-4 dots beside each slot: the order of use
        for j in range(k + 1):
            prof.hole(*polar(9.5 + 1.5 * j, ang + 25.0), 0.8)
    ex, ey = polar(FEELER_SLOT_END, FEELER_SLOTS[0][2])
    return Part("hand_feeler", "scs", HAND_MATERIAL, profile_solid(prof, HAND_FEELER_T),
                [loc(-ex, -ey, Z_P2_TOP)], BLUED, "tools", prof, [],
                f"{HAND_MATERIAL}: one hand's thickness; four slots (needle, III, II, I clockwise from the "
                "bottom) straddle the arbors while each hand is pressed down onto it (ASSEMBLY.md §7.2)",
                density="steel")


def feeler_offset(hand: str) -> tuple[float, float, float]:
    """Translation from the feeler's installed place to where it lies when setting `hand`."""
    k = [s[0] for s in FEELER_SLOTS].index(hand)
    ex0, ey0 = polar(FEELER_SLOT_END, FEELER_SLOTS[0][2])
    ex, ey = polar(FEELER_SLOT_END, FEELER_SLOTS[k][2])
    below = {"needle": Z_P2_TOP, "III": HAND_TOPS["needle"], "II": HAND_TOPS["III"], "I": HAND_TOPS["II"]}[hand]
    return (ex0 - ex, ey0 - ey, below - Z_P2_TOP)


ALIGN_PIN_LEN = 25.0


def align_pins() -> list[Part]:
    """Plain drill blanks (gauge pins), exactly the bushing bores: slid through each P1/P2 bushing
    pair while the 638 is wet, they line the pairs up. The collared shafts can't do that once P2 is on."""
    parts = []
    for name, d, pts in (("align_pin_3_2", BUSH_SENSOR.bore, [sensor_xy(t) for t in TRAINS]),
                         ("align_pin_5_2", BUSH_KNOB.bore, [knob_xy(t) for t in TRAINS])):
        z0 = Z_P1 - 3.0
        parts.append(Part(name, "bought", f"Ø{d:g} drill blank", cylinder(d, ALIGN_PIN_LEN, z=z0),
                          [loc(x, y) for x, y in pts], STEEL, "tools", density="steel",
                          spec=f"Ø{d:g} mm HSS drill blank (gauge pin), {ALIGN_PIN_LEN:g} mm or longer: aligns the "
                               "P1/P2 bushing pairs while the Loctite cures"))
    return parts


JIG_HOLES = {"arbor_I": ARBOR_I["d"] + 0.2, "sensor": SENSOR_PIN["d"] + 0.2, "knob": KNOB_PIN["d"] + 0.2,
             "mandrel_2_5": ARBOR_II["od"] + 0.15, "mandrel_3_5": 3.5 + 0.15, "cannon": 9.5}
JIG_ARBOR_I = (10.0, 0.0)                  # arbor I's hole (the centre one passes the cannon)
JIG_MANDRELS = {"mandrel_2_5": polar(13.0, 135.0), "mandrel_3_5": polar(13.0, 225.0)}


def shaft_jig() -> Part:
    """One flat plate, P1's thickness, drilled like P1: it sets every distance between a pin's end and
    the collar glued on it, holds the mandrels upright, and is the gluing base for P2's bushings.

    - knob shafts: the plate stands on three spare L129 bushings (one under each Ø5.2 hole), pins down
      through plate and bushing onto the glass: the collar sits on the plate, so the shaft's bottom end
      is flush with P1's knob bushing, whatever that bushing's height;
    - sensor shafts: each pin stands on glass in its magnet with a 0.2 mm shim on the magnet; the plate
      rests on the three shims, so the collar ends 1.6 + 0.2 mm above the magnet, as on P1;
    - arbor I: pin top end down on glass through the Ø2.2 hole, the Ø2.5 gauge tube over it on the
      plate, gear I down onto the tube;
    - arbor III and the needle arbor: their mandrels stand in the Ø2.65 and Ø3.65 holes;
    - P2: underside down on the plate, its bushings dropped in onto the plate, the cannon through the
      Ø9.5 centre hole onto a 0.2 mm shim on the glass."""
    arms = unary_union([slot(0, 0, *knob_xy(t), 13.0) for t in TRAINS] + [circle(0, 0, 17.0)])
    prof = Profile(arms)
    prof.hole(*JIG_ARBOR_I, JIG_HOLES["arbor_I"])
    prof.hole(0, 0, JIG_HOLES["cannon"])
    for t in TRAINS:
        prof.hole(*sensor_xy(t), JIG_HOLES["sensor"])
        prof.hole(*knob_xy(t), JIG_HOLES["knob"])
    for k, xy in JIG_MANDRELS.items():
        prof.hole(*xy, JIG_HOLES[k])
    return Part("shaft_jig", "scs", ALU063, profile_solid(prof, JIG_T), [loc(z=Z_P1)], ALUMINIUM, "tools",
                prof, [], f"{ALU063}: drilled like P1 and as thick; sets the knob- and sensor-shaft collars, "
                "arbor I's gear (with the gauge tube) and holds the arbor mandrels (ASSEMBLY.md §2)")


def jig_gauges() -> list[Part]:
    """Catalogue pieces used with the shaft jig (never fitted to the instrument)."""
    g = ARBOR_I_GAUGE
    z_tube = LEVELS[0] + T040
    sx = [sensor_xy(t) for t in TRAINS]
    return [
        Part("gauge_tube", "bought", g["spec"], cylinder(ARBOR_II["od"], g["length"], hole=ARBOR_II["bore"]),
             [loc(z=z_tube)], STEEL, "tools", density="steel", spec=g["spec"]),
        Part("jig_shim", "bought", "jig shim", shim_solid(SHIM_3, (SENSOR_ENDSHAKE,)),
             [loc(x, y, Z_P1 - SENSOR_ENDSHAKE) for x, y in sx], STEEL, "tools", density="steel",
             spec=shim_spec(SHIM_3, (SENSOR_ENDSHAKE,), "under the shaft jig on each magnet: the sensor shaft's "
                                                         "endshake (3 kept as tools)")),
        Part("jig_bushing", "bought", "spare L129", cylinder(BUSH_KNOB.od, BUSH_KNOB.height, hole=BUSH_KNOB.bore),
             [loc(x, y, Z_P1 - BUSH_KNOB.height) for x, y in (knob_xy(t) for t in TRAINS)], BRASS, "tools",
             spec="3 spare KWM L129 from the pack: feet under the shaft jig when gluing the knob-shaft collars"),
        Part("cannon_shim", "bought", "cannon shim", shim_solid(SHIM_4, (CANNON_SHIM,)),
             [loc(z=CANNON_Z - CANNON_SHIM)], STEEL, "tools", density="steel",
             spec=shim_spec(SHIM_4, (CANNON_SHIM,), "under the cannon on the glass while P2's bushings are glued")),
        Part("mandrel_3_5", "bought", "Ø3.5 drill blank", cylinder(3.5, ALIGN_PIN_LEN, z=LEVELS[3] - 4.0),
             [loc()], STEEL, "tools", density="steel",
             spec=f"Ø3.5 mm HSS drill blank, {ALIGN_PIN_LEN:g} mm or longer: mandrel for the needle arbor's two bushings"),
    ]


def tooling() -> list[Part]:
    return [hinge_gauge(), hand_setting_tool(), hand_feeler(), shaft_jig()] + align_pins() + jig_gauges()


# ---------------------------------------------------------------------------
def all_parts() -> list[Part]:
    parts = [lower_tray(), upper_shell(), lid(), lid_overlay(), p1_plate(), p2_plate(),
             crystal(), dial_sticker()]
    parts += gears() + hands() + arbors() + hardware() + electronics() + hinge()
    return parts


# Intentional contacts the interference check should ignore (pairs of name prefixes)
ALLOWED = [
    ("screw_floor", "standoff_bay"), ("screw_top", "standoff_hand"),
    ("standoff_gear", "standoff_bay"), ("standoff_hand", "standoff_gear"),
    ("shaft_knob", "knob_"),                                        # thumbwheel's 5 mm bore on the Ø5 pin
    ("crown_stem", "crown_knob"), ("crown_stem", "crown_nut"), ("crown_nut", "case_lower_tray"),
    ("wire_battery", "battery"), ("wire_battery", "battery_plug"), ("battery_plug", "battery_socket"),
    ("wire_usb", "mcu_ProS3"),
    ("screw_usb", "usb_c_breakout"), ("screw_usb", "spacer_usb"), ("screw_usb", "nut_usb"),
    ("magnet_lid", "lid_overlay"), ("module_sockets", "motor_X27"),
    ("hinge_body_screw", "hinge_backing_body"),                     # threads in the tapped strip
    ("wire_speaker", "conn_speaker"), ("wire_mic", "conn_mic"),   # X27 pins inside their sockets
]

def lid_open_location(angle: float = LID_REST_ANGLE) -> cq.Location:
    ax, az = HINGE_AXIS
    return (cq.Location(cq.Vector(ax, 0, az)) * cq.Location(cq.Vector(), cq.Vector(0, 1, 0), angle)
            * cq.Location(cq.Vector(-ax, 0, -az)))


def summary() -> dict:
    return dict(
        case_outer=f"{UPPER_OUTER.bounds[2] * 2:.1f} × {UPPER_OUTER.bounds[3] * 2:.1f} mm",
        body_height=round(Z_TOP, 2), closed_height=round(Z_TOP + LID_H, 2),
        knob_protrusion=round(R_KNOB + knob_tip_r() - UPPER_OUTER.bounds[2], 2),
        levels=[round(z, 3) for z in LEVELS], hands=Z_HANDS, cap=round(Z_CAP, 3),
        crystal_clearance=round(Z_CRYSTAL - (Z_CAP + T040), 3),
        x27_body=(round(X27_BODY_TOP - X27_BODY_H, 2), round(X27_BODY_TOP, 2)),
        as5600_magnet_gap=round(Z_P1 - SENSOR_ENDSHAKE - SENSOR_MAGNET["h"] - AS5600_CHIP_TOP, 2),
        hand_gaps={k: round(v, 3) for k, v in HAND_GAPS.items()},
        lid_open_angle=LID_OPEN_ANGLE,
        hinge_fabrication_hold=HINGE_REFERENCE_NOTE,
        needle_ratio=Z_MOTOR / Z_NEEDLE, knob_turns_per_rev=Z_SENSOR / Z_KNOB,
    )
