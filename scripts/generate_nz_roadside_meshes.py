#!/usr/bin/env python3
"""NZ-Drive v55 roadside hardware meshes (civil-structures agent). Real dimensions in cm, UE axes (X forward = face
normal for signs/markers, Z up, origin at ground level unless noted). Output: data/assets/civil/meshes/*.obj

Standards (data/work/civil/standards.md): TCD Rule W20-3 edge marker posts, M23 W-beam (SGR04B timber strong post,
1.905 m posts, 550 mm rail centre; MASH steel post 790 mm), MSKT terminal, QLDC Southern Light octagonal galvanised
columns with curved outreach, NZ post-and-wire 8-wire farm fence, Aurora 11 kV/LV pole construction.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nz_mesh_builder import Mesh  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data/assets/civil/meshes")


def save(m, name):
    n = m.write(os.path.join(OUT, name + ".obj"))
    print(f"  {name}: {n} tris")


# ------------------------------------------------------------------ signs
def sign_plate():
    """Unit sign plate: 100 x 100 cm quad in the YZ plane, face normal +X, bottom edge at z=0, centred in Y.
    One quad; the masked/opaque two-sided material shows Aircraft Grey on the back face."""
    m = Mesh()
    m.quad("Mat_SignFace", (0, -50, 0), (0, 50, 0), (0, 50, 100), (0, -50, 100), n=(1, 0, 0),
           uv=((0, 1), (1, 1), (1, 0), (0, 0)))
    save(m, "SM_NZSignPlate")
    # sign back channel rails (aluminium stiffeners) for plates >= 600 wide: unit 100 cm long, at x = -0.6 cm
    m = Mesh()
    for z in (22.0, 78.0):
        m.box("Mat_Galv", (-1.6, 0, z), (2.0, 100.0, 3.0))
    save(m, "SM_NZSignBackRails")


def sign_posts():
    # 76.1 mm CHS galvanised, unit 100 cm tall (scaled to height), 40 cm buried below z=0, cap on top
    m = Mesh()
    m.tube("Mat_Galv", (0, 0, -40), (0, 0, 100), 3.8, sides=12)
    m.tube("Mat_Galv", (0, 0, 100), (0, 0, 101.2), 4.2, sides=12)
    save(m, "SM_NZSignPost76")
    m = Mesh()
    m.tube("Mat_Galv", (0, 0, -40), (0, 0, 100), 3.0, sides=10)
    m.tube("Mat_Galv", (0, 0, 100), (0, 0, 101.0), 3.4, sides=10)
    save(m, "SM_NZSignPost60")
    # bracket clamp band (placed at plate rail heights)
    m = Mesh()
    m.box("Mat_Galv", (2.5, 0, 0), (5.0, 9.0, 4.0))
    save(m, "SM_NZSignClamp")


# ------------------------------------------------------------------ edge marker post W20-3
def edge_marker_posts():
    """White post 100 x 50 mm (wide face to traffic), 900 above ground, 300 buried. Red band 150 deep starting
    150 below the top. Front (+X) face: Type A white strip 40x450 centred over the band. Back face: Type B
    (none, straights) or Type C (two yellow 40x130 strips above and below the band, curves)."""
    for variant in ("B", "C"):
        m = Mesh()
        H, W, D = 90.0, 10.0, 5.0
        # body split: below band, band, above band (so band is a separate material)
        m.box("Mat_EMPWhite", (0, 0, (-30 + 60) / 2), (D, W, 90.0))           # -30 .. 60
        m.box("Mat_EMPRed", (0, 0, 67.5), (D * 1.002, W * 1.002, 15.0))      # 60 .. 75
        m.box("Mat_EMPWhite", (0, 0, 82.5), (D, W, 15.0))                     # 75 .. 90
        # rounded cap
        m.tube("Mat_EMPWhite", (0, 0, 90.0), (0, 0, 91.5), 2.4, sides=8)
        # Type A white reflector strip on the front face, centred over the band
        zc = 67.5
        m.quad("Mat_ReflWhite", (D / 2 + 0.15, -2.0, zc - 22.5), (D / 2 + 0.15, 2.0, zc - 22.5), (D / 2 + 0.15, 2.0, zc + 22.5), (D / 2 + 0.15, -2.0, zc + 22.5), n=(1, 0, 0))
        if variant == "C":
            for z0 in (zc + 7.5 + 1.0, zc - 7.5 - 1.0 - 13.0):
                m.quad("Mat_ReflYellow", (-D / 2 - 0.15, 2.0, z0), (-D / 2 - 0.15, -2.0, z0), (-D / 2 - 0.15, -2.0, z0 + 13.0), (-D / 2 - 0.15, 2.0, z0 + 13.0), n=(-1, 0, 0))
        save(m, f"SM_NZEdgeMarker_{variant}")
    # snow-zone variant (W20-3.1A): orange post, same band and reflector layout
    m = Mesh()
    m.box("Mat_EMPOrange", (0, 0, 15.0), (5.0, 10.0, 90.0))
    m.box("Mat_EMPRed", (0, 0, 67.5), (5.01, 10.01, 15.0))
    m.box("Mat_EMPOrange", (0, 0, 82.5), (5.0, 10.0, 15.0))
    m.quad("Mat_ReflWhite", (2.65, -2.0, 45.0), (2.65, 2.0, 45.0), (2.65, 2.0, 90.0), (2.65, -2.0, 90.0), n=(1, 0, 0))
    save(m, "SM_NZEdgeMarker_Snow")
    # Crown Range snow pole: fluorescent orange, ~1.9 m above ground, round 50 mm, reflective band near the top
    m = Mesh()
    m.tube("Mat_EMPOrange", (0, 0, -40), (0, 0, 190), 2.5, 2.2, sides=8)
    m.tube("Mat_ReflWhite", (0, 0, 165), (0, 0, 180), 2.6, 2.6, sides=8, caps=False)
    save(m, "SM_NZSnowPole")


# ------------------------------------------------------------------ W-beam guardrail
def wbeam_profile():
    """W-beam cross-section (y outward from traffic, z), 310 mm deep, 83 mm corrugation; traffic face at y=0."""
    pts = []
    for i in range(0, 25):
        t = i / 24.0
        z = -15.5 + 31.0 * t
        # two peaks (towards traffic, y<0) at z=+-7.9, valley at 0
        y = -8.3 * (0.5 - 0.5 * math.cos(2 * math.pi * 2 * t)) * (0.85 if i in (0, 24) else 1.0)
        pts.append((y + 8.3, z))
    return pts


def guardrail():
    # one bay = 190.5 cm, rail centre at z=0 (placed at 55 cm / 79 cm above ground), traffic on -Y side
    prof = wbeam_profile()
    m = Mesh()
    thick = [(y + 0.27, z) for (y, z) in reversed(prof)]
    m.extrude_x("Mat_Galv", prof + thick, -95.25, 95.25, closed=True)
    # splice bolts (button heads) at one end
    for z in (-11.0, -4.0, 4.0, 11.0):
        m.tube("Mat_Galv", (-93.0, -0.6, z), (-93.0, -1.4, z), 1.1, sides=6)
    save(m, "SM_NZWBeamBay")
    # timber strong post 150x200 (SGR04B) with 150x200x360 timber blockout; rail face at y=0, post behind (+Y)
    m = Mesh()
    m.box("Mat_Timber", (0, 8.3 + 36.0 + 10.0, (-90 + 72) / 2), (15.0, 20.0, 162.0))
    m.box("Mat_Timber", (0, 8.3 + 18.0, 55.0 - 55.0 + 55.0), (15.0, 36.0 - 0.5, 20.0))
    m.tube("Mat_Galv", (0, -0.5, 55.0), (0, 8.3 + 46.0 + 10.0 + 0.5, 55.0), 0.8, sides=6)
    save(m, "SM_NZGuardPostTimber")
    # MASH steel C-post with steel offset blockout (SH): rail centre at 79 cm handled by placement z
    m = Mesh()
    m.box("Mat_Galv", (0, 8.3 + 17.0 + 4.0, (-110 + 72) / 2), (15.0, 1.0, 182.0))
    m.box("Mat_Galv", (0, 8.3 + 17.0 + 8.0, (-110 + 72) / 2), (1.0, 8.0, 182.0))
    m.box("Mat_Galv", (6.5, 8.3 + 17.0 + 7.0, (-110 + 72) / 2), (2.0, 6.0, 182.0))
    m.box("Mat_Galv", (-6.5, 8.3 + 17.0 + 7.0, (-110 + 72) / 2), (2.0, 6.0, 182.0))
    m.box("Mat_Galv", (0, 8.3 + 8.5, 55.0), (12.0, 17.0, 30.0))
    save(m, "SM_NZGuardPostSteel")
    # MSKT terminal head: impact head (rail feeds into it) + yellow/black delineator panel facing traffic (-X)
    m = Mesh()
    m.box("Mat_Galv", (-35.0, 4.0, 0.0), (70.0, 22.0, 62.0))
    m.box("Mat_Galv", (-75.0, 4.0, 0.0), (10.0, 34.0, 70.0))
    m.quad("Mat_Delineator", (-80.2, -12.0, -33.0), (-80.2, 20.0, -33.0), (-80.2, 20.0, 33.0), (-80.2, -12.0, 33.0), n=(-1, 0, 0))
    save(m, "SM_NZGuardTerminalHead")
    # trailing anchor end: rail bent down into a buried anchor (fish-tail end shoe)
    m = Mesh()
    m.oriented_box("Mat_Galv", (-20.0, 6.0, 0.0), (1, 0, 0), (0, 1, 0), (0, 0, 1), 40.0, 4.0, 31.0)
    m.oriented_box("Mat_Galv", (-48.0, 10.0, -6.0), (0.92, 0.3, -0.25), (0, 1, 0), (0, 0, 1), 26.0, 6.0, 26.0)
    save(m, "SM_NZGuardTrailingEnd")


# ------------------------------------------------------------------ farm fence (post and wire)
def fence():
    # treated pine strainer/line post, round 12.5 cm, 125 cm above ground, 75 buried, weathered (grey) material
    m = Mesh()
    m.tube("Mat_FenceTimber", (0, 0, -75), (0, 0, 125), 6.2, 5.8, sides=9)
    save(m, "SM_NZFencePost")
    # steel Y standard (waratah), 150 cm: approximated by three thin fins
    m = Mesh()
    for ang in (90.0, 210.0, 330.0):
        a = math.radians(ang)
        m.oriented_box("Mat_Waratah", (math.cos(a) * 1.2, math.sin(a) * 1.2, 50.0), (math.cos(a), math.sin(a), 0), (-math.sin(a), math.cos(a), 0), (0, 0, 1), 2.4, 0.35, 150.0)
    save(m, "SM_NZFenceWaratah")
    # 8 wires, unit bay 100 cm along X (scaled to bay length), heights per standard 8-wire fence spacing
    m = Mesh()
    heights = (12, 25, 38, 52, 66, 80, 95, 112)
    for z in heights:
        m.tube("Mat_FenceWire", (-50, 0, z), (50, 0, z), 0.2, sides=4, caps=False)
    save(m, "SM_NZFenceWires8")
    # field gate (galvanised 3.6 m pipe gate) for OSM gate nodes
    m = Mesh()
    for z in (20, 50, 80, 110):
        m.tube("Mat_Galv", (0, 0, z), (360, 0, z), 1.6, sides=6, caps=False)
    for x in (0, 120, 240, 360):
        m.tube("Mat_Galv", (x, 0, 18), (x, 0, 112), 1.6, sides=6, caps=False)
    m.tube("Mat_Galv", (0, 0, 20), (120, 0, 110), 1.2, sides=6, caps=False)
    save(m, "SM_NZFarmGate")


# ------------------------------------------------------------------ street lighting
def octagonal_column(m, h, r0=7.0, r1=3.5, mat="Mat_Galv"):
    m.tube(mat, (0, 0, -5), (0, 0, h), r0, r1, sides=8, flat=True, phase=math.pi / 8)
    m.tube(mat, (0, 0, -5), (0, 0, 40), r0 * 1.15, r0 * 1.12, sides=8, flat=True, phase=math.pi / 8)   # base sleeve


def lighting():
    # unit column 100 cm (scaled Z to mounting height): octagonal tapered galvanised (QLDC Southern Light)
    m = Mesh()
    m.tube("Mat_Galv", (0, 0, 0), (0, 0, 100), 7.0, 3.6, sides=8, flat=True, phase=math.pi / 8)
    save(m, "SM_NZLightColumnUnit")
    m = Mesh()
    m.tube("Mat_Galv", (0, 0, -10), (0, 0, 45), 8.2, 8.0, sides=8, flat=True, phase=math.pi / 8)
    m.box("Mat_Galv", (5.0, 0, 30), (3.5, 9.0, 18.0))      # access door
    save(m, "SM_NZLightColumnBase")
    # curved outreach arm (origin at column top, arm towards +X) + slim LED head (Terraled Mini / AEC Italo /
    # Cree XSP / Thorn Civic family: flat die-cast head ~60x25x9 cm)
    for name, reach, rise in (("SM_NZLightArm2m_LED", 200.0, 60.0), ("SM_NZLightArm1m_LED", 100.0, 35.0)):
        m = Mesh()
        pts = []
        for i in range(9):
            t = i / 8.0
            pts.append((reach * t, 0.0, rise * math.sin(t * math.pi / 2)))
        m.polyline_tube("Mat_Galv", [(0, 0, -30)] + pts, 3.0, sides=8)
        hx = reach + 30.0
        m.oriented_box("Mat_LuminaireBody", (hx, 0, rise - 3.0), (0.996, 0, -0.087), (0, 1, 0), (0.087, 0, 0.996), 62.0, 26.0, 8.0)
        m.oriented_box("Mat_LuminaireLens", (hx + 4.0, 0, rise - 7.2), (0.996, 0, -0.087), (0, 1, 0), (0.087, 0, 0.996), 40.0, 18.0, 0.6)
        save(m, name)
    # cobra-head (Gough GL600/700 legacy)
    m = Mesh()
    pts = [(150.0 * i / 8.0, 0.0, 45.0 * math.sin(i / 8.0 * math.pi / 2)) for i in range(9)]
    m.polyline_tube("Mat_Galv", [(0, 0, -30)] + pts, 3.0, sides=8)
    m.tube("Mat_LuminaireBody", (150.0, 0, 42.0), (230.0, 0, 38.0), 13.0, 9.0, sides=10)
    m.oriented_box("Mat_LuminaireLens", (195.0, 0, 30.0), (1, 0, -0.05), (0, 1, 0), (0, 0, 1), 60.0, 20.0, 1.0)
    save(m, "SM_NZLightArm_Cobra")
    # decorative post-top lantern (We-ef ASP / Kendelier / Windsor heritage): black column, lantern on top
    m = Mesh()
    m.tube("Mat_PaintBlack", (0, 0, 0), (0, 0, 100), 6.0, 4.0, sides=12)
    save(m, "SM_NZLightColumnDecoUnit")
    m = Mesh()
    m.tube("Mat_PaintBlack", (0, 0, -10), (0, 0, 80), 12.0, 7.0, sides=12)
    m.tube("Mat_PaintBlack", (0, 0, 80), (0, 0, 95), 10.0, 10.0, sides=12)
    save(m, "SM_NZLightDecoBase")
    m = Mesh()
    m.tube("Mat_PaintBlack", (0, 0, 0), (0, 0, 8), 6.0, 9.0, sides=12)
    m.tube("Mat_LuminaireLens", (0, 0, 8), (0, 0, 48), 14.0, 18.0, sides=12)
    m.tube("Mat_PaintBlack", (0, 0, 48), (0, 0, 60), 22.0, 4.0, sides=12)
    save(m, "SM_NZLightLanternTop")
    # projector (iGuzzini Woody) on a pipe CHS pole: cylinder head tilted down
    m = Mesh()
    m.tube("Mat_Galv", (0, 0, -20), (0, 0, 10), 4.4, sides=10)
    m.tube("Mat_PaintGrey", (0, 0, 15), (22.0, 0, 5.0), 9.0, 9.0, sides=14)
    m.tube("Mat_LuminaireLens", (22.0, 0, 5.0), (22.6, 0, 4.7), 8.0, 8.0, sides=14)
    save(m, "SM_NZLightProjector")
    m = Mesh()
    m.tube("Mat_Galv", (0, 0, 0), (0, 0, 100), 5.7, 5.7, sides=12)
    save(m, "SM_NZPipePoleUnit")
    # bollard light 1.0 m
    m = Mesh()
    m.tube("Mat_PaintGrey", (0, 0, -10), (0, 0, 80), 9.0, 9.0, sides=14)
    m.tube("Mat_LuminaireLens", (0, 0, 80), (0, 0, 95), 8.6, 8.6, sides=14)
    m.tube("Mat_PaintGrey", (0, 0, 95), (0, 0, 102), 9.5, 9.5, sides=14)
    save(m, "SM_NZBollardLight")


# ------------------------------------------------------------------ power reticulation
def power():
    # concrete pole 11 m (9.5 m above ground), tapered 30 -> 19 cm, square-ish prestressed section (8 sides)
    m = Mesh()
    m.tube("Mat_PoleConcrete", (0, 0, -150), (0, 0, 950), 15.0, 9.5, sides=8, flat=True, phase=math.pi / 8)
    save(m, "SM_NZPowerPoleConcrete")
    m = Mesh()
    m.tube("Mat_PoleTimber", (0, 0, -150), (0, 0, 950), 15.5, 11.5, sides=12)
    m.tube("Mat_PoleTimber", (0, 0, 950), (0, 0, 953), 11.5, 1.0, sides=12)
    save(m, "SM_NZPowerPoleTimber")
    # 11 kV head: 2.0 m galvanised crossarm (along Y), 3 pin insulators, braces; LV arm 1.8 m hardwood 120 cm below
    m = Mesh()
    m.box("Mat_Galv", (0, 0, 925.0), (9.0, 200.0, 9.0))
    for y in (-90.0, 0.0, 90.0):
        zb = 929.5 if y != 0.0 else 958.0
        if y == 0.0:
            m.tube("Mat_Galv", (0, 0, 929.5), (0, 0, 952.0), 1.2, sides=6)
        m.tube("Mat_Insulator", (0, y, zb), (0, y, zb + 9.0), 4.5, 3.0, sides=10)
        m.tube("Mat_Insulator", (0, y, zb + 9.0), (0, y, zb + 13.0), 5.5, 2.0, sides=10)
    for s in (-1, 1):
        m.tube("Mat_Galv", (0, s * 60.0, 925.0), (0, s * 2.0, 880.0), 1.1, sides=6, caps=False)
    m.box("Mat_PoleTimberArm", (0, 0, 805.0), (10.0, 180.0, 7.5))
    for y in (-75.0, -25.0, 25.0, 75.0):
        m.tube("Mat_Insulator", (0, y, 808.75), (0, y, 818.0), 3.5, 2.5, sides=8)
    save(m, "SM_NZPowerPoleHead")
    # pole-mounted transformer: grey tank below the LV arm with bushings
    m = Mesh()
    m.tube("Mat_TransformerGrey", (22.0, 0, 640.0), (22.0, 0, 735.0), 26.0, 26.0, sides=14)
    m.box("Mat_Galv", (8.0, 0, 700.0), (16.0, 30.0, 6.0))
    for y in (-12.0, 0.0, 12.0):
        m.tube("Mat_Insulator", (22.0, y, 735.0), (22.0, y, 752.0), 3.0, 2.0, sides=8)
    save(m, "SM_NZPoleTransformer")
    # conductor spans with catenary sag baked for length buckets (scaled slightly in X by placement)
    for L in (20, 35, 50, 70, 90, 120):
        m = Mesh()
        Lc = L * 100.0
        sag = Lc * (0.012 + 0.00004 * L)
        for (y, z0) in ((-90.0, 942.0), (0.0, 971.0), (90.0, 942.0)):
            pts = []
            for i in range(17):
                t = i / 16.0
                pts.append((Lc * t, y, z0 - 4 * sag * t * (1 - t)))
            m.polyline_tube("Mat_Conductor", pts, 0.65, sides=4)
        for y in (-75.0, -25.0, 25.0, 75.0):
            pts = []
            for i in range(17):
                t = i / 16.0
                pts.append((Lc * t, y, 818.0 - 4 * sag * 1.2 * t * (1 - t)))
            m.polyline_tube("Mat_Conductor", pts, 0.6, sides=4)
        save(m, f"SM_NZConductorSpan_{L}m")


# ------------------------------------------------------------------ culvert headwall, sight rail, bollard
def misc():
    m = Mesh()
    # concrete headwall 180 x 25 x 90 with 60 cm pipe mouth (dark disc), wing walls; front (+X) faces the drain
    m.box("Mat_Concrete", (0, 0, 15.0), (25.0, 180.0, 90.0))
    for s in (-1, 1):
        m.oriented_box("Mat_Concrete", (22.0, s * 100.0, 5.0), (0.8, s * 0.6, 0), (-s * 0.6, 0.8, 0), (0, 0, 1), 50.0, 20.0, 70.0)
    m.tube("Mat_PipeDark", (12.6, 0, 0), (13.0, 0, 0), 30.0, 30.0, sides=18)
    m.tube("Mat_Concrete", (8.0, 0, 0), (14.0, 0, 0), 34.0, 34.0, sides=18, caps=False)
    save(m, "SM_NZCulvertHeadwall")
    m = Mesh()
    m.tube("Mat_Galv", (0, 0, -40), (0, 0, 100), 7.0, sides=12)
    m.tube("Mat_Galv", (0, 0, 100), (0, 0, 104), 7.6, 2.0, sides=12)
    m.quad("Mat_ReflWhite", (7.05, -2.0, 85.0), (7.05, 2.0, 85.0), (7.05, 2.0, 95.0), (7.05, -2.0, 95.0), n=(1, 0, 0))
    save(m, "SM_NZBollard")
    # traffic signal: 4.5 m galvanised pole with a 3-aspect head (200 mm aspects, black housing + yellow backboard)
    m = Mesh()
    m.tube("Mat_Galv", (0, 0, -20), (0, 0, 450), 5.7, 5.0, sides=12)
    m.box("Mat_SignalHousing", (18.0, 0, 300.0), (20.0, 28.0, 85.0))
    m.box("Mat_SignalBackboard", (8.0, 0, 300.0), (1.5, 50.0, 105.0))
    for k, mat in enumerate(("Mat_SignalRed", "Mat_SignalAmber", "Mat_SignalGreen")):
        z = 327.0 - k * 27.0
        m.tube(mat, (28.2, 0, z), (28.4, 0, z), 10.0, 10.0, sides=14)
        m.oriented_box("Mat_SignalHousing", (34.0, 0, z + 9.0), (1, 0, 0), (0, 1, 0), (0, 0, 1), 12.0, 24.0, 1.2)
    m.box("Mat_SignalHousing", (6.0, 0, 120.0), (12.0, 22.0, 30.0))  # pedestrian push-button / aspect
    save(m, "SM_NZTrafficSignalPole")


def main():
    os.makedirs(OUT, exist_ok=True)
    sign_plate()
    sign_posts()
    edge_marker_posts()
    guardrail()
    fence()
    lighting()
    power()
    misc()


if __name__ == "__main__":
    main()
