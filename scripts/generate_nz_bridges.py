#!/usr/bin/env python3
"""NZ-Drive v55 bridges (civil-structures agent): one superstructure mesh per real bridge, built along the real deck
alignment, plus pier records that the game grounds on the loaded terrain (piers are unit-height meshes scaled to the
probed depth, so they reach the river bed whatever terrain is loaded).

Evidence per bridge: data/work/civil/bridges.md. Outputs:
  data/assets/civil/meshes/SM_NZBridge_<key>.obj, SM_NZBridgePier_*.obj, SM_NZBridgeSeal.obj
  ue5/NZDrive/Content/NZData/civil_bridges.json

Deck reference: road bridges follow the road actor, whose spline runs through the engineered points + 23 cm
(the carriageway crown). The seal itself is the road actor's (its deck variant is replaced by SM_NZBridgeSeal, a
seal-only strip with the road shader's V convention); everything outside the seal edge is built here.
"""
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from nz_mesh_builder import Mesh  # noqa: E402
from place_nz_roadside import DEM  # noqa: E402

NZDATA = os.path.join(ROOT, "ue5/NZDrive/Content/NZData")
OUT_MESH = os.path.join(ROOT, "data/assets/civil/meshes")
OUT_JSON = os.path.join(NZDATA, "civil_bridges.json")
SEAL_VAR_H = 400.0      # SM_NZBridgeSeal modelled seal half width (cm); the road actor scales it laterally
DECK_OUTER = 260.0      # road shader V convention: V = 0.5 + y / (2 * (H + DeckOuterBeyondSealCm))

# ------------------------------------------------------------------------------------------- specs (evidence)
ROAD = {
    202089336: dict(key="KawarauFalls", type="steel_girder", spans=[36, 45, 45, 45, 45, 36], seal_half=500, lanes=2,
                    girders=4, girder_depth=210, path="east", path_w=300, pier="column_hammer",
                    note="2018 NZTA/McConnell Dowell: 4 weathering-steel plate girders, single-column piers, 252 m, 14 m, shared path downstream (S); barrier forms inferred"),
    93908701: dict(key="ShotoverSH6", type="psc_girder", spans=[32.3] * 10, seal_half=440, lanes=2, girders=6, girder_depth=150,
                   pier="twin_column", note="1975 MWD prestressed concrete, 322 m (S); span count, beams and piers inferred (10 x 32 m precast I-beams, twin columns)"),
    188250057: dict(key="ArrowSH6", type="psc_girder", spans=[20.3, 20.3], seal_half=440, lanes=2, girders=6, girder_depth=95,
                    pier="wall", note="SH6 Arrow River, 41 m, 10 m wide (OSM); type not found: two-span precast concrete on a wall pier (inferred)"),
    24869147: dict(key="EdithCavell", type="arch", spans=[33.0], seal_half=195, lanes=1, arch_rise=1000, pier=None,
                   note="1917-19 F.W. Furkert, two separate concrete parabolic arch ribs, spandrel struts, stone abutments, one lane, deck 27.4 m above river (S Heritage NZ 4371); span/rise/railing inferred"),
    191207834: dict(key="McChesney", type="slab", spans=[12.0, 11.8], seal_half=360, lanes=2, pier="wall",
                    note="Gorge Road McChesney Creek, 24 m; OSM 2 lanes (widening project ~2011); concrete slab inferred"),
    1393511381: dict(key="MillCreek", type="slab", spans=[8.4], seal_half=185, lanes=1, pier=None,
                     note="Speargrass Flat Rd Mill Creek, 8.4 m one lane (OSM + RAMM one-lane signs); single-span slab inferred"),
    30488456: dict(key="BallaratSt", type="stone_arch", spans=[10.5], seal_half=300, lanes=2, pier=None, footpaths=True,
                   note="1882 schist voussoir arch, solid stone parapet with coping (S Heritage NZ 7097)"),
    792425885: dict(key="StanleySt", type="slab", spans=[16.0], seal_half=360, lanes=2, pier=None, footpaths=True,
                    note="Horne Creek, 16 m; urban concrete slab with footpaths inferred"),
    792425887: dict(key="TempletonWay", type="slab", spans=[9.8], seal_half=300, lanes=1, pier=None, footpaths=True,
                    note="Horne Creek, 9.8 m one-way; slab inferred"),
    1022376468: dict(key="RobinsRd", type="slab", spans=[10.8], seal_half=300, lanes=2, pier=None, footpaths=True,
                     note="Horne Creek 'ROBINS RD BRIDGE' (RAMM name plate), 10.8 m, footpaths both sides (OSM); slab inferred"),
    386279719: dict(key="TarameaLn", type="slab", spans=[13.1], seal_half=300, lanes=2, pier=None, note="residential 13 m; slab inferred"),
    695029644: dict(key="StreamsideLn", type="slab", spans=[13.9], seal_half=300, lanes=2, pier=None, note="residential 14 m; slab inferred"),
    1303849605: dict(key="AyrAve1", type="slab", spans=[18.5], seal_half=300, lanes=2, pier=None, note="residential 18.5 m; slab inferred"),
    1536068650: dict(key="AyrAve2", type="slab", spans=[15.9], seal_half=300, lanes=2, pier=None, note="residential 16 m; slab inferred"),
    660945137: dict(key="OtagoRd", type="slab", spans=[6.2], seal_half=280, lanes=2, pier=None, note="6 m; culvert-slab inferred"),
    810721077: dict(key="BackcountryTrack", type="slab", spans=[6.1], seal_half=260, lanes=1, pier=None, note="6 m unpaved; slab inferred"),
}
PATH = {   # non-road (OSM civil) bridges with their own deck
    190016864: dict(key="KawarauHeritage", type="dam_bridge", width=460, note="1926 Kawarau Falls dam bridge: 11 concrete piers 2.1 x 15.5 m, 10 Stoney roller gate bays 12.2 m, gates 2.3 m high, single-lane deck now walk/cycle (S ENZ, Heritage NZ 7448)"),
    169542731: dict(key="OldShotover", type="deck_truss", width=540, note="1915 Lower Shotover: 172.5 m, three 30.5 m Pratt deck trusses (timber top chords, steel bottom chords/rods), concrete piers, timber trestles east end, timber deck, one lane, 16.2 m above water (S ENZ)"),
    1376046829: dict(key="KimiAkau", type="suspension", width=200, note="Kimi-akau 90 m suspension footbridge over the Shotover (S trailhub); towers/cables inferred"),
    188250033: dict(key="Edgar", type="suspension", width=180, note="Edgar Bridge 80 m suspension over the Arrow gorge (S Wikipedia)"),
    188250049: dict(key="SouthernDiscoveries", type="suspension", width=180, note="Southern Discoveries 65 m suspension over the Arrow (OSM bridge:structure)"),
}


# ------------------------------------------------------------------------------------------- geometry helpers
def densify(pts, step=200.0):
    """Catmull-Rom densify (matches the road actor's spline closely); pts [(x, y, z)]."""
    if len(pts) < 2:
        return pts
    P = [pts[0]] + list(pts) + [pts[-1]]
    out = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        L = math.dist(p1[:2], p2[:2])
        n = max(1, int(L / step))
        for k in range(n):
            t = k / n
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * ((2 * p1[j]) + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2 + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3) for j in range(3)))
    out.append(tuple(pts[-1]))
    return out


class Frames:
    def __init__(self, pts):
        self.p = pts
        self.ch = [0.0]
        for i in range(1, len(pts)):
            self.ch.append(self.ch[-1] + math.dist(pts[i - 1][:2], pts[i][:2]))
        self.L = self.ch[-1]

    def at(self, s):
        s = max(0.0, min(self.L, s))
        for i in range(1, len(self.p)):
            if self.ch[i] >= s or i == len(self.p) - 1:
                a, b = self.p[i - 1], self.p[i]
                seg = max(1e-6, self.ch[i] - self.ch[i - 1])
                t = (s - self.ch[i - 1]) / seg
                P = tuple(a[j] + (b[j] - a[j]) * t for j in range(3))
                tx, ty = (b[0] - a[0]) / seg, (b[1] - a[1]) / seg
                return P, (tx, ty), (ty, -tx)     # pos, tangent, LEFT
        return self.p[-1], (1, 0), (0, -1)


def sweep(m, mat, fr, s0, s1, prof, origin, closed=True, step=200.0, prof_fn=None):
    """Sweep a (y_left, z) profile along the alignment between chainages; prof_fn(s) may return a profile per
    station (same vertex count). Coordinates relative to origin."""
    n = max(1, int(math.ceil((s1 - s0) / step)))
    rings = []
    for k in range(n + 1):
        s = s0 + (s1 - s0) * k / n
        P, T, Lf = fr.at(s)
        pr = prof_fn(s) if prof_fn else prof
        rings.append([(P[0] + Lf[0] * y - origin[0], P[1] + Lf[1] * y - origin[1], P[2] + z - origin[2]) for (y, z) in pr])
        rings[-1] = (rings[-1], pr, s)
    npts = len(rings[0][0])
    segs = npts if closed else npts - 1
    for k in range(n):
        A, prA, sA = rings[k]
        B, prB, sB = rings[k + 1]
        cy = sum(p[0] for p in prA) / npts
        cz = sum(p[1] for p in prA) / npts
        P, T, Lf = fr.at((sA + sB) / 2)
        for i in range(segs):
            j = (i + 1) % npts
            y0, z0 = prA[i]
            y1, z1 = prA[j]
            dy, dz = y1 - y0, z1 - z0
            l = math.hypot(dy, dz) or 1.0
            ny, nz = -dz / l, dy / l
            if ny * ((y0 + y1) / 2 - cy) + nz * ((z0 + z1) / 2 - cz) < 0:
                ny, nz = -ny, -nz
            nrm = (Lf[0] * ny, Lf[1] * ny, nz)
            m.quad(mat, A[i], A[j], B[j], B[i], n=nrm, uv=((0, 0), (l / 100, 0), (l / 100, (sB - sA) / 100), (0, (sB - sA) / 100)))
    # end caps (flat) for closed profiles
    if closed:
        for (ring, pr, s), sgn in ((rings[0], -1), (rings[-1], 1)):
            P, T, Lf = fr.at(s)
            nrm = (T[0] * sgn, T[1] * sgn, 0.0)
            c = tuple(sum(p[t] for p in ring) / npts for t in range(3))
            for i in range(npts):
                m.tri(mat, (c, ring[i], ring[(i + 1) % npts]), ((0.5, 0.5), (0, 0), (1, 0)), (nrm, nrm, nrm), nrm)


def place_box(m, mat, fr, s, y, z, sx, sy, sz, origin, yaw_extra=0.0):
    """Box centred at chainage s, lateral y (left +), height z (centre) relative to the deck crown."""
    P, T, Lf = fr.at(s)
    c = (P[0] + Lf[0] * y - origin[0], P[1] + Lf[1] * y - origin[1], P[2] + z - origin[2])
    ax = (T[0], T[1], 0.0)
    ay = (-Lf[0], -Lf[1], 0.0)
    if yaw_extra:
        ca, sa = math.cos(yaw_extra), math.sin(yaw_extra)
        ax, ay = (ax[0] * ca - ax[1] * sa, ax[0] * sa + ax[1] * ca, 0), (ay[0] * ca - ay[1] * sa, ay[0] * sa + ay[1] * ca, 0)
    m.oriented_box(mat, c, ax, ay, (0, 0, 1), sx, sy, sz)


def place_tube(m, mat, fr, s0, y0, z0, s1, y1, z1, r, origin, sides=8):
    P0, _, L0 = fr.at(s0)
    P1, _, L1 = fr.at(s1)
    a = (P0[0] + L0[0] * y0 - origin[0], P0[1] + L0[1] * y0 - origin[1], P0[2] + z0 - origin[2])
    b = (P1[0] + L1[0] * y1 - origin[0], P1[1] + L1[1] * y1 - origin[1], P1[2] + z1 - origin[2])
    m.tube(mat, a, b, r, sides=sides)


# ------------------------------------------------------------------------------------------- shared parts
def rail_post_and_rail(m, fr, origin, side, y_face, z_base, height=110.0, post_sp=200.0, rails=(55, 90), mat="Mat_Galv", s0=0.0, s1=None):
    """Galvanised steel post-and-rail bridge barrier/balustrade; side +1 left / -1 right; y_face = inner face."""
    s1 = fr.L if s1 is None else s1
    n = max(1, int((s1 - s0) / post_sp))
    for k in range(n + 1):
        s = s0 + (s1 - s0) * k / n
        place_box(m, mat, fr, s, side * (y_face + 6.0), z_base + height / 2, 10.0, 12.0, height, origin)
    for rz in rails:
        sweep(m, mat, fr, s0, s1, [(side * (y_face - 1.0), z_base + rz - 7), (side * (y_face - 1.0), z_base + rz + 7),
                                    (side * (y_face + 9.0), z_base + rz + 7), (side * (y_face + 9.0), z_base + rz - 7)], origin)


def balustrade_mesh(m, fr, origin, side, y_face, z_base, height=140.0, s0=0.0, s1=None):
    """Pedestrian/cyclist balustrade: galvanised posts at 2 m, top rail, vertical bars (as a thin infill panel)."""
    s1 = fr.L if s1 is None else s1
    rail_post_and_rail(m, fr, origin, side, y_face, z_base, height, 200.0, (height - 5.0, 15.0), "Mat_Galv", s0, s1)
    n = max(1, int((s1 - s0) / 12.0))
    for k in range(n):
        s = s0 + (s1 - s0) * (k + 0.5) / n
        place_box(m, "Mat_Galv", fr, s, side * (y_face + 4.0), z_base + height / 2, 1.6, 1.6, height - 25.0, origin)


def concrete_kerb_edge(m, fr, origin, side, seal, top, width, soffit, mat="Mat_StructConcrete", s0=0.0, s1=None):
    """Kerb/edge beam from the seal edge outward: top at `top` above crown, down to `soffit`."""
    s1 = fr.L if s1 is None else s1
    y0 = side * seal
    y1 = side * (seal + width)
    prof = [(y0, -12.0), (y0, top - 2.0), (y0 + side * 3.0, top), (y1, top), (y1, soffit), (y0 + side * 15.0, soffit)]
    sweep(m, mat, fr, s0, s1, prof if side > 0 else list(reversed(prof)), origin)


def concrete_balustrade(m, fr, origin, side, y_in, zb, s0=0.0, s1=None):
    """Edith Cavell balustrade (Commons 16935395687): light post-and-rail with slender posts ~1.8 m apart, top and mid
    rails, concrete pillars at the ends. (No street-level frame of this bridge exists in the KartaView index.)"""
    s1 = fr.L if s1 is None else s1
    L = s1 - s0
    n = max(1, int(round(L / 180.0)))
    for k in range(n + 1):
        s_ = s0 + L * k / n
        place_box(m, "Mat_WhitePaint", fr, s_, side * (y_in + 20.0), zb + 55.0, 14.0, 14.0, 110.0, origin)
    for rz, rh, rw in ((104.0, 10.0, 16.0), (62.0, 8.0, 12.0)):
        sweep(m, "Mat_WhitePaint", fr, s0, s1, [(side * (y_in + 20.0 - rw / 2), zb + rz), (side * (y_in + 20.0 + rw / 2), zb + rz),
                                               (side * (y_in + 20.0 + rw / 2), zb + rz + rh), (side * (y_in + 20.0 - rw / 2), zb + rz + rh)], origin)
    for s_ in (s0, s1):
        place_box(m, "Mat_OldConcrete", fr, s_, side * (y_in + 20.0), zb + 70.0, 46.0, 46.0, 140.0, origin)


def concrete_balustrade_unused(m, fr, origin, side, y_in, zb, s0=0.0, s1=None):
    """Edith Cavell 1919 balustrade (Commons 16935395687): heavy pillars at the ends and every ~6.4 m panel,
    slender concrete posts ~1.6 m apart, a concrete top rail and a thin mid rail."""
    s1 = fr.L if s1 is None else s1
    L = s1 - s0
    npan = max(1, int(round(L / 640.0)))
    for k in range(npan + 1):
        s = s0 + L * k / npan
        big = k in (0, npan)
        place_box(m, "Mat_OldConcrete", fr, s, side * (y_in + 16.0), zb + (70.0 if big else 58.0), 46.0 if big else 30.0, 46.0 if big else 30.0,
                  140.0 if big else 116.0, origin)
        if big:
            place_box(m, "Mat_OldConcrete", fr, s, side * (y_in + 16.0), zb + 142.0, 54.0, 54.0, 6.0, origin)
        if k < npan:
            for j in range(1, 4):
                sj = s + (L / npan) * j / 4.0
                place_box(m, "Mat_OldConcrete", fr, sj, side * (y_in + 16.0), zb + 50.0, 13.0, 13.0, 100.0, origin)
    sweep(m, "Mat_OldConcrete", fr, s0, s1, [(side * (y_in + 8.0), zb + 100.0), (side * (y_in + 24.0), zb + 100.0), (side * (y_in + 24.0), zb + 112.0),
                                             (side * (y_in + 8.0), zb + 112.0)], origin)
    sweep(m, "Mat_Galv", fr, s0, s1, [(side * (y_in + 14.0), zb + 52.0), (side * (y_in + 18.0), zb + 52.0), (side * (y_in + 18.0), zb + 56.0),
                                      (side * (y_in + 14.0), zb + 56.0)], origin)


def deck_edge_and_crossbeams(m, fr, origin, seal, half, z_top, depth=60.0, sp=250.0, s0=0.0, s1=None):
    """Deep stained deck edge beams with cross-beam ends showing beneath every ~2.5 m (photo)."""
    s1 = fr.L if s1 is None else s1
    for side in (+1, -1):
        sweep(m, "Mat_OldConcrete", fr, s0, s1, [(side * (half - 30.0), z_top), (side * (half + 2.0), z_top), (side * (half + 2.0), z_top - depth),
                                                 (side * (half - 30.0), z_top - depth)], origin)
    n = max(1, int((s1 - s0) / sp))
    for k in range(n + 1):
        s_ = s0 + (s1 - s0) * k / n
        place_box(m, "Mat_OldConcrete", fr, s_, 0.0, z_top - depth - 15.0, 22.0, 2 * half - 10.0, 34.0, origin)


def deck_slab(m, fr, origin, half, z_top, depth, mat="Mat_StructConcrete"):
    sweep(m, mat, fr, 0.0, fr.L, [(-half, z_top), (half, z_top), (half, z_top - depth), (-half, z_top - depth)], origin)


def abutments(m, fr, origin, half, deck_soffit, wall_depth=450.0, wing=350.0):
    """Abutment seats and splayed wing walls at both ends (extend below ground; buried part hidden)."""
    for s, sgn in ((0.0, -1), (fr.L, 1)):
        place_box(m, "Mat_StructConcrete", fr, s - sgn * 40.0, 0.0, deck_soffit - wall_depth / 2, 90.0, 2 * half + 60.0, wall_depth, origin)
        for side in (+1, -1):
            P, T, Lf = fr.at(s)
            ang = sgn * side * 0.6
            place_box(m, "Mat_StructConcrete", fr, s - sgn * 40.0 + sgn * wing * 0.4, side * (half + 15.0 + wing * 0.25), deck_soffit - wall_depth / 2 + 40.0,
                      wing, 30.0, wall_depth + 60.0, origin, yaw_extra=-ang)


def name_plates(m, fr, origin, half, z):
    for s in (120.0, fr.L - 120.0):
        place_box(m, "Mat_Galv", fr, s, half + 1.0, z, 70.0, 1.0, 22.0, origin)


# ------------------------------------------------------------------------------------------- bridge types
def build_road_bridge(rid, spec, pts, out_piers, dem):
    pts = [(p[0], p[1], p[2] + 23.0) for p in pts]
    # roads_engineered z is now the real deck (LiDAR DSM, roads agent 21:06); the carved 2 m terrain meets it at the
    # ends, so the ends keep the engineered level. Approach structures run level at the adjoining deck height.
    if spec.get("fixed_deck_z") is not None:
        pts = [(p[0], p[1], spec["fixed_deck_z"] + 23.0) for p in pts]
    fr = Frames(densify(pts, 150.0))
    origin = pts[0]
    m = Mesh()
    seal = float(spec["seal_half"])
    t = spec["type"]
    z_seal_edge = 2.0 - 0.03 * seal
    slab_d = {"steel_girder": 24.0, "psc_girder": 20.0, "arch": 30.0, "slab": 55.0, "stone_arch": 60.0}.get(t, 30.0)
    # sides: left (+1) / right (-1) relative to point order; Kawarau path on the east side
    path_side = 0
    if spec.get("path") == "east":
        P, T, Lf = fr.at(fr.L / 2)
        path_side = 1 if Lf[0] > 0 else -1
    edge = {}
    for side in (+1, -1):
        if side == path_side:
            edge[side] = ("path", float(spec.get("path_w", 250)))
        elif spec.get("footpaths"):
            edge[side] = ("footpath", 160.0)
        else:
            edge[side] = ("kerb", 45.0 if spec["lanes"] == 1 else 60.0)
    outer = {s: seal + edge[s][1] + (25.0 if edge[s][0] != "kerb" else 0.0) for s in (+1, -1)}
    half = max(outer.values())
    z_soffit = z_seal_edge - slab_d
    # deck slab under the seal (the seal mesh itself is the road actor's)
    sweep(m, "Mat_StructConcrete", fr, 0.0, fr.L, [(-seal, z_seal_edge - 3.0), (seal, z_seal_edge - 3.0), (seal, z_soffit), (-seal, z_soffit)], origin)
    for side in (+1, -1):
        kind, w = edge[side]
        if kind == "kerb":
            concrete_kerb_edge(m, fr, origin, side, seal, z_seal_edge + 25.0, w, z_soffit - 15.0)
            if t == "stone_arch":
                continue
            if spec["lanes"] == 1 and t in ("arch", "approach"):
                concrete_balustrade(m, fr, origin, side, seal + 8.0, z_seal_edge + 25.0)
            else:
                rail_post_and_rail(m, fr, origin, side, seal + 18.0, z_seal_edge + 25.0, 85.0, 200.0, (50.0, 78.0))
        elif kind == "footpath":
            concrete_kerb_edge(m, fr, origin, side, seal, z_seal_edge + 15.0, w + 25.0, z_soffit - 15.0)
            if t == "stone_arch":
                continue
            balustrade_mesh(m, fr, origin, side, seal + w + 5.0, z_seal_edge + 15.0, 110.0)
        else:   # Kawarau shared path: kerb, steel separation barrier, 3 m path, 1.4 m outer balustrade
            concrete_kerb_edge(m, fr, origin, side, seal, z_seal_edge + 15.0, w + 25.0, z_soffit - 25.0)
            # road/path separator as driven (KartaView 394242250, 2019): concrete barrier with a galvanised top rail
            y = seal + 5.0
            prof = [(side * y, z_seal_edge), (side * (y + 7.0), z_seal_edge + 25.0), (side * (y + 13.0), z_seal_edge + 80.0),
                    (side * (y + 38.0), z_seal_edge + 80.0), (side * (y + 38.0), z_seal_edge + 14.0)]
            sweep(m, "Mat_StructConcrete", fr, 0.0, fr.L, prof if side > 0 else list(reversed(prof)), origin)
            rail_post_and_rail(m, fr, origin, side, y + 14.0, z_seal_edge + 80.0, 28.0, 250.0, (24.0,))
            balustrade_mesh(m, fr, origin, side, seal + w + 5.0, z_seal_edge + 15.0, 140.0)
            sweep(m, "Mat_PathSurface", fr, 0.0, fr.L, [(side * (seal + 30.0), z_seal_edge + 15.4), (side * (seal + w), z_seal_edge + 15.4),
                                                      (side * (seal + w), z_seal_edge + 14.0), (side * (seal + 30.0), z_seal_edge + 14.0)], origin)
    # opposite traffic barrier on Kawarau: concrete F-shape style parapet with steel top rail
    if t == "steel_girder":
        side = -path_side
        y = seal + 10.0
        prof = [(side * y, z_seal_edge), (side * (y + 7.0), z_seal_edge + 25.0), (side * (y + 15.0), z_seal_edge + 85.0),
                (side * (y + 40.0), z_seal_edge + 85.0), (side * (y + 40.0), z_soffit - 25.0), (side * y, z_soffit - 25.0)]
        sweep(m, "Mat_StructConcrete", fr, 0.0, fr.L, prof if side > 0 else list(reversed(prof)), origin)
        rail_post_and_rail(m, fr, origin, side, y + 14.0, z_seal_edge + 85.0, 25.0, 250.0, (22.0,))
        outer[side] = y + 40.0
        half = max(half, y + 40.0)
    # superstructure
    spans = spec["spans"]
    tot = sum(spans)
    scale = fr.L / (tot * 100.0)
    bounds = [0.0]
    for sp in spans:
        bounds.append(bounds[-1] + sp * 100.0 * scale)
    if t in ("steel_girder", "psc_girder"):
        ng = spec["girders"]
        gd = float(spec["girder_depth"])
        span_w = 2 * seal + (edge[1][1] + edge[-1][1]) * 0.6
        mat = "Mat_Weathering" if t == "steel_girder" else "Mat_StructConcrete"
        for g in range(ng):
            y = -span_w / 2 + span_w * (g + 0.5) / ng
            zt = z_soffit
            if t == "steel_girder":
                tf, bw = 3.5, 55.0
                prof = [(y - bw / 2, zt), (y + bw / 2, zt), (y + bw / 2, zt - tf), (y + 1.2, zt - tf), (y + 1.2, zt - gd + 4.0), (y + 30.0, zt - gd + 4.0),
                        (y + 30.0, zt - gd), (y - 30.0, zt - gd), (y - 30.0, zt - gd + 4.0), (y - 1.2, zt - gd + 4.0), (y - 1.2, zt - tf), (y - bw / 2, zt - tf)]
            else:
                prof = [(y - 40, zt), (y + 40, zt), (y + 40, zt - 15), (y + 9, zt - 28), (y + 9, zt - gd + 22), (y + 30, zt - gd + 12),
                        (y + 30, zt - gd), (y - 30, zt - gd), (y - 30, zt - gd + 12), (y - 9, zt - gd + 22), (y - 9, zt - 28), (y - 40, zt - 15)]
            for k in range(len(bounds) - 1):
                sweep(m, mat, fr, bounds[k] + (2.0 if t == "psc_girder" else 0.0), bounds[k + 1] - (2.0 if t == "psc_girder" else 0.0), prof, origin, step=300.0)
            # steel cross frames / concrete diaphragms
        nd = int(fr.L / (750.0 if t == "steel_girder" else 1600.0))
        for k in range(1, nd):
            s = fr.L * k / nd
            place_box(m, mat if t == "steel_girder" else "Mat_StructConcrete", fr, s, 0.0, z_soffit - gd * 0.45, 2.5 if t == "steel_girder" else 25.0, span_w * 0.92, gd * 0.6, origin)
        for b in bounds:
            place_box(m, "Mat_StructConcrete", fr, min(fr.L - 30, max(30, b)), 0.0, z_soffit - gd * 0.5, 60.0, span_w + 20.0, gd * 0.9, origin)
        # expansion joints at the abutments: steel finger plates across the seal
        for s in (20.0, fr.L - 20.0):
            place_box(m, "Mat_Galv", fr, s, 0.0, z_seal_edge - 1.6 + seal * 0.03 * 0.5, 14.0, 2 * seal, 3.4, origin)
        soffit_low = z_soffit - gd
        for k in range(1, len(bounds) - 1):
            P, T, Lf = fr.at(bounds[k])
            out_piers.append({"x": round(P[0], 1), "y": round(P[1], 1), "top": round(P[2] + soffit_low, 1), "yaw": round(math.degrees(math.atan2(T[1], T[0])), 2),
                              "type": spec["pier"], "width": round(span_w, 1)})
        abutments(m, fr, origin, half, soffit_low, wall_depth=max(450.0, min(1200.0, float(spec.get("_real_clear_cm", 600.0)) - gd)))
    elif t == "approach":
        # Edith Cavell approaches (Commons 16935395687): Arthurs Point side = slender concrete trestle bents with
        # horizontal ties and diagonal bracing carrying the deck off the rock; Queenstown side = coursed schist
        # masonry abutment and wing wall for most of its length, with two bents between it and the arch.
        deck_edge_and_crossbeams(m, fr, origin, seal, half, z_seal_edge - 3.0)
        style = spec.get("style", "frames")
        bridge_at_end = spec.get("bridge_at_end", True)
        frames_len = fr.L if style == "frames" else 1200.0
        f0, f1 = (fr.L - frames_len, fr.L) if bridge_at_end else (0.0, frames_len)
        if style == "masonry":
            m0, m1 = (0.0, fr.L - frames_len) if bridge_at_end else (frames_len, fr.L)
            depth = 1500.0
            for side in (+1, -1):
                # battered coursed schist face (1:6) from the deck soffit down past the ground
                prof = [(side * (half + 10.0), z_soffit - 60.0), (side * (half + 10.0 + depth / 6.0), z_soffit - 60.0 - depth),
                        (side * (half - 120.0), z_soffit - 60.0 - depth), (side * (half - 120.0), z_soffit - 60.0)]
                sweep(m, "Mat_Schist", fr, m0, m1, prof if side > 0 else list(reversed(prof)), origin, step=300.0)
            # end face towards the arch and splayed wing walls at the far end
            sface = m1 if bridge_at_end else m0
            place_box(m, "Mat_Schist", fr, sface, 0.0, z_soffit - 60.0 - depth / 2, 120.0, 2 * half + 40.0, depth, origin)
            sfar = m0 if bridge_at_end else m1
            for side in (+1, -1):
                place_box(m, "Mat_Schist", fr, sfar + (300.0 if bridge_at_end else -300.0), side * (half + 220.0), z_soffit - 60.0 - 300.0, 700.0, 90.0, 900.0,
                          origin, yaw_extra=side * (0.5 if bridge_at_end else -0.5))
            # fill between the walls up to the deck (rubble/earth, hidden by the deck)
            sweep(m, "Mat_Schist", fr, m0, m1, [(-half + 120.0, z_soffit - 60.0), (half - 120.0, z_soffit - 60.0), (half - 120.0, z_soffit - 400.0),
                                                (-half + 120.0, z_soffit - 400.0)], origin, step=400.0)
        nb = max(2, int(round((f1 - f0) / 500.0)))
        for k in range(nb + 1):
            s_ = f0 + (f1 - f0) * k / nb
            if (bridge_at_end and k == nb) or (not bridge_at_end and k == 0):
                continue      # the arch skewback carries the deck end
            P, T, Lf = fr.at(s_)
            place_box(m, "Mat_OldConcrete", fr, s_, 0.0, z_soffit - 85.0, 35.0, 2 * half - 20.0, 40.0, origin)   # bent cap
            out_piers.append({"x": round(P[0], 1), "y": round(P[1], 1), "top": round(P[2] + z_soffit - 105.0, 1), "yaw": round(math.degrees(math.atan2(T[1], T[0])), 2),
                              "type": "trestle_bent", "width": round(2 * half - 40.0, 1)})
        # longitudinal ties and diagonal braces between bents in the upper storey (lower storeys come with the bents)
        for side in (+1, -1):
            yy = side * (half - 40.0)
            sweep(m, "Mat_OldConcrete", fr, f0, f1, [(yy - 12, z_soffit - 300.0), (yy + 12, z_soffit - 300.0), (yy + 12, z_soffit - 324.0), (yy - 12, z_soffit - 324.0)], origin)
            for k in range(nb):
                sa = f0 + (f1 - f0) * k / nb
                sb = f0 + (f1 - f0) * (k + 1) / nb
                place_tube(m, "Mat_OldConcrete", fr, sa, yy, z_soffit - 105.0, sb, yy, z_soffit - 300.0, 9.0, origin, 4)
    elif t == "slab":
        abutments(m, fr, origin, half, z_soffit, max(250.0, min(900.0, float(spec.get("_real_clear_cm", 350.0)))), 250.0)
        for k in range(1, len(bounds) - 1):
            P, T, Lf = fr.at(bounds[k])
            out_piers.append({"x": round(P[0], 1), "y": round(P[1], 1), "top": round(P[2] + z_soffit, 1), "yaw": round(math.degrees(math.atan2(T[1], T[0])), 2),
                              "type": "wall", "width": round(2 * half, 1)})
    elif t == "arch":
        # two separate parabolic ribs under the deck edges; springing ~ rise + 1.5 m below the deck
        # arch fitted to the real gorge (geography LiDAR check): springing on the rock walls ~13 m below the real
        # deck, never deeper than the real channel allows; parametric on the deck so it re-fits when decks move
        clear = float(spec.get("_real_clear_cm", 3000.0))
        # photo 16935395687: the ribs spring from the rock walls about half-way down the gorge
        spring_depth = min(1800.0, max(600.0, 0.55 * clear))
        spring = z_seal_edge - spring_depth
        crown = z_soffit - 40.0
        rise = crown - spring
        rib_w, rib_d = 75.0, 95.0
        deck_edge_and_crossbeams(m, fr, origin, seal, half, z_seal_edge - 3.0)
        for side in (+1, -1):
            yc = side * (seal + 20.0)
            def rib(s, yc=yc):
                u = (s / fr.L) * 2.0 - 1.0
                zc = spring + rise * (1.0 - u * u)
                d = rib_d * (1.0 + 0.35 * u * u)
                return [(yc - rib_w / 2, zc + d / 2), (yc + rib_w / 2, zc + d / 2), (yc + rib_w / 2, zc - d / 2), (yc - rib_w / 2, zc - d / 2)]
            sweep(m, "Mat_OldConcrete", fr, 0.0, fr.L, None, origin, step=120.0, prof_fn=rib)
            # spandrel struts every ~3 m between rib and deck, horizontal ties
            n = max(3, int(fr.L / 300.0))
            for k in range(1, n):
                s = fr.L * k / n
                u = (s / fr.L) * 2.0 - 1.0
                zc = spring + rise * (1.0 - u * u) + rib_d / 2
                h = z_soffit - zc
                if h > 25.0:
                    place_box(m, "Mat_OldConcrete", fr, s, yc, zc + h / 2, 35.0, 35.0, h, origin)
        # transverse bracing between ribs: horizontal ties along the crown and X-bracing at the ends
        n = max(3, int(fr.L / 300.0))
        for k in range(1, n):
            s = fr.L * k / n
            u = (s / fr.L) * 2.0 - 1.0
            zc = spring + rise * (1.0 - u * u)
            place_box(m, "Mat_OldConcrete", fr, s, 0.0, zc + 10.0, 30.0, 2 * (seal + 20.0), 30.0, origin)
        # deck beams under the slab along each edge
        for side in (+1, -1):
            sweep(m, "Mat_OldConcrete", fr, 0.0, fr.L, [(side * (seal + 5), z_soffit), (side * (seal + 45), z_soffit), (side * (seal + 45), z_soffit - 45), (side * (seal + 5), z_soffit - 45)], origin)
        # ribs spring from concrete skewbacks on the rock walls
        for s, sgn in ((0.0, -1), (fr.L, 1)):
            place_box(m, "Mat_OldConcrete", fr, s + sgn * -60.0, 0.0, spring - 40.0, 160.0, 2 * (seal + 60.0), 160.0, origin)
    elif t == "stone_arch":
        # coursed schist voussoir arch with solid stone parapet and coping
        rise = 250.0
        for k in range(24):
            s = fr.L * (k + 0.5) / 24
            u = (s / fr.L) * 2.0 - 1.0
            zi = z_soffit - 40.0 - rise * u * u
            place_box(m, "Mat_Schist", fr, s, 0.0, (zi + z_soffit - 10.0) / 2 - 20.0, fr.L / 24 + 1.0, 2 * half, max(30.0, z_soffit - zi + 30.0), origin)
        for side in (+1, -1):
            yy = half + 25.0
            sweep(m, "Mat_Schist", fr, -150.0, fr.L + 150.0, [(side * (yy - 45), z_soffit - 300), (side * yy, z_soffit - 300), (side * yy, z_seal_edge + 95),
                                                              (side * (yy - 45), z_seal_edge + 95)], origin)
            sweep(m, "Mat_OldConcrete", fr, -150.0, fr.L + 150.0, [(side * (yy - 50), z_seal_edge + 95), (side * (yy + 4), z_seal_edge + 95),
                                                                   (side * (yy + 4), z_seal_edge + 106), (side * (yy - 50), z_seal_edge + 106)], origin)
    name_plates(m, fr, origin, half, z_seal_edge + 60.0)
    return m, origin, half, fr


def build_path_bridge(key, spec, pts, out_piers, dem):
    """Non-road bridges: their own deck surface."""
    zs = [dem.z(p[0], p[1]) for p in pts]
    z0, z1 = zs[0] + 30.0, zs[-1] + 30.0
    pp = []
    acc = [0.0]
    for i in range(1, len(pts)):
        acc.append(acc[-1] + math.dist(pts[i - 1], pts[i]))
    for i, p in enumerate(pts):
        t = acc[i] / max(1.0, acc[-1])
        pp.append((p[0], p[1], z0 + (z1 - z0) * t))
    fr = Frames(densify(pp, 150.0))
    origin = pp[0]
    m = Mesh()
    w = float(spec["width"])
    hw = w / 2
    t = spec["type"]
    if t == "dam_bridge":
        # deck: concrete slab with refurbished galvanised handrails; piers 2.1 m thick x 15.5 m long; gate bays
        deck_slab(m, fr, origin, hw, 0.0, 45.0, "Mat_OldConcrete")
        sweep(m, "Mat_PathSurface", fr, 0.0, fr.L, [(-hw + 25, 0.6), (hw - 25, 0.6), (hw - 25, 0.0), (-hw + 25, 0.0)], origin)
        for side in (+1, -1):
            sweep(m, "Mat_OldConcrete", fr, 0.0, fr.L, [(side * (hw - 25), 0.0), (side * hw, 0.0), (side * hw, 30.0), (side * (hw - 25), 30.0)], origin)
            rail_post_and_rail(m, fr, origin, side, hw - 18.0, 30.0, 110.0, 200.0, (55.0, 105.0), "Mat_WhitePaint")
            balustrade_mesh(m, fr, origin, side, hw - 18.0, 30.0, 110.0)
        n_p = 11
        bay = (fr.L - n_p * 210.0) / (n_p - 1)
        for k in range(n_p):
            s = 105.0 + k * (210.0 + bay)
            P, T, Lf = fr.at(s)
            out_piers.append({"x": round(P[0], 1), "y": round(P[1], 1), "top": round(P[2] - 45.0, 1), "yaw": round(math.degrees(math.atan2(T[1], T[0])), 2), "type": "dam_pier", "width": 1550.0})
            # pier cap block under the deck (photo frankton_11)
            place_box(m, "Mat_OldConcrete", fr, s, 0.0, -45.0 - 30.0, 250.0, 2 * hw + 80.0, 60.0, origin)
        # Stoney roller gates hanging in the bays below the deck (2.3 m high steel plate gates, raised)
        for k in range(n_p - 1):
            s0 = 105.0 + k * (210.0 + bay) + 105.0
            sc = s0 + bay / 2
            # Stoney gates held raised just under the deck (photo frankton_11, Jocey K CC BY-SA 2.0): grey plate
            # panels spanning pier to pier, top ~0.4 m below the deck soffit, 2.3 m high
            zt = -45.0 - 70.0
            place_box(m, "Mat_GateSteel", fr, sc, 0.0, zt - 115.0, bay - 10.0, 12.0, 230.0, origin)          # skin plate
            for zz in (zt - 12.0, zt - 115.0, zt - 218.0):                                                  # horizontal girders
                place_box(m, "Mat_GateSteel", fr, sc, -22.0, zz, bay - 12.0, 34.0, 18.0, origin)
            nst = max(3, int(bay / 150.0))
            for j in range(1, nst):                                                                          # vertical stiffeners
                place_box(m, "Mat_GateSteel", fr, sc - bay / 2 + bay * j / nst, -14.0, zt - 115.0, 6.0, 22.0, 226.0, origin)
            for side_x in (-1, 1):                                                                           # lifting rods to the deck
                place_box(m, "Mat_Steel", fr, sc + side_x * (bay / 2 - 60.0), -20.0, (zt - 45.0) / 2, 5.0, 5.0, abs(zt + 45.0), origin)
        return m, origin, hw, fr
    if t == "deck_truss":
        deck_slab(m, fr, origin, hw, 0.0, 12.0, "Mat_DeckTimber")
        for side in (+1, -1):
            # timber kerb + timber/steel handrail (restored 2005)
            sweep(m, "Mat_DeckTimber", fr, 0.0, fr.L, [(side * (hw - 30), 0.0), (side * hw, 0.0), (side * hw, 20.0), (side * (hw - 30), 20.0)], origin)
            rail_post_and_rail(m, fr, origin, side, hw - 12.0, 20.0, 110.0, 240.0, (50.0, 105.0), "Mat_TrussTimber")
        # three 30.5 m Pratt deck trusses in the middle, shorter end spans; truss depth ~4 m below the deck
        L = fr.L
        tspan = min(3050.0, L / 5.0)
        mid0 = (L - 3 * tspan) / 2
        depth = 400.0
        for kspan in range(3):
            a = mid0 + kspan * tspan
            b = a + tspan
            for side in (+1, -1):
                y = side * (hw - 60.0)
                sweep(m, "Mat_TrussTimber", fr, a, b, [(y - 15, -12), (y + 15, -12), (y + 15, -52), (y - 15, -52)], origin)             # top chord (timber)
                sweep(m, "Mat_Steel", fr, a, b, [(y - 8, -depth), (y + 8, -depth), (y + 8, -depth - 14), (y - 8, -depth - 14)], origin)   # bottom chord (steel)
                npanel = 8
                for p in range(npanel + 1):
                    s = a + tspan * p / npanel
                    place_box(m, "Mat_TrussTimber", fr, s, y, -(depth + 52) / 2, 25.0, 25.0, depth - 52, origin)   # verticals (timber struts)
                    if p < npanel:
                        s2 = a + tspan * (p + 1) / npanel
                        # Pratt diagonals slope down towards the centre (steel rods)
                        if p < npanel / 2:
                            place_tube(m, "Mat_Steel", fr, s, y, -52.0, s2, y, -depth, 2.5, origin, 6)
                        else:
                            place_tube(m, "Mat_Steel", fr, s2, y, -52.0, s, y, -depth, 2.5, origin, 6)
            # pipeline along the lower chord
            sweep(m, "Mat_Steel", fr, a, b, [(hw - 30, -depth + 20), (hw - 10, -depth + 20), (hw - 10, -depth + 40), (hw - 30, -depth + 40)], origin)
        for kspan in range(4):
            s = mid0 + kspan * tspan
            P, T, Lf = fr.at(s)
            out_piers.append({"x": round(P[0], 1), "y": round(P[1], 1), "top": round(P[2] - depth - 14, 1), "yaw": round(math.degrees(math.atan2(T[1], T[0])), 2), "type": "masonry_pier", "width": w + 60.0})
        # end spans: timber stringers on timber trestles (six at the east end)
        for (a, b) in ((0.0, mid0), (mid0 + 3 * tspan, L)):
            for side in (+1, -1):
                sweep(m, "Mat_TrussTimber", fr, a, b, [(side * (hw - 70), -12), (side * (hw - 40), -12), (side * (hw - 40), -90), (side * (hw - 70), -90)], origin)
            n = max(1, int((b - a) / 650.0))
            for k in range(1, n + 1):
                s = a + (b - a) * k / (n + 1)
                P, T, Lf = fr.at(s)
                out_piers.append({"x": round(P[0], 1), "y": round(P[1], 1), "top": round(P[2] - 90.0, 1), "yaw": round(math.degrees(math.atan2(T[1], T[0])), 2), "type": "timber_trestle", "width": w})
        return m, origin, hw, fr
    if t == "suspension":
        deck_slab(m, fr, origin, hw, 0.0, 10.0, "Mat_DeckTimber")
        tower_h = 900.0
        for side in (+1, -1):
            # steel stiffening edge + mesh handrail
            sweep(m, "Mat_Steel", fr, 0.0, fr.L, [(side * (hw - 8), -10), (side * hw, -10), (side * hw, -40), (side * (hw - 8), -40)], origin)
            balustrade_mesh(m, fr, origin, side, hw - 6.0, 0.0, 130.0)
            # main cables: parabola from tower tops (at the ends) sagging to 1.2 m above the deck at midspan
            pts_c = []
            n = 24
            for k in range(n + 1):
                s = fr.L * k / n
                u = (s / fr.L) * 2.0 - 1.0
                z = 120.0 + (tower_h - 120.0) * u * u
                P, T, Lf = fr.at(s)
                pts_c.append((P[0] + Lf[0] * side * (hw + 15) - origin[0], P[1] + Lf[1] * side * (hw + 15) - origin[1], P[2] + z - origin[2]))
            m.polyline_tube("Mat_Steel", pts_c, 2.6, 6)
            for k in range(1, n):
                a = pts_c[k]
                s = fr.L * k / n
                P, T, Lf = fr.at(s)
                b = (P[0] + Lf[0] * side * (hw + 15) - origin[0], P[1] + Lf[1] * side * (hw + 15) - origin[1], P[2] - origin[2])
                m.tube("Mat_Steel", a, b, 0.8, sides=4, caps=False)
            for s in (0.0, fr.L):
                place_box(m, "Mat_Steel", fr, s, side * (hw + 15), tower_h / 2 - 150.0, 30.0, 30.0, tower_h + 300.0, origin)
        for s in (0.0, fr.L):
            place_box(m, "Mat_Steel", fr, s, 0.0, tower_h - 20.0, 25.0, 2 * hw + 60.0, 25.0, origin)
            place_box(m, "Mat_StructConcrete", fr, s, 0.0, -150.0, 250.0, 2 * hw + 120.0, 300.0, origin)
        return m, origin, hw, fr
    # small trail footbridges: timber deck on two steel/timber stringers, timber handrails
    deck_slab(m, fr, origin, hw, 0.0, 8.0, "Mat_DeckTimber")
    for side in (+1, -1):
        sweep(m, "Mat_TrussTimber", fr, 0.0, fr.L, [(side * (hw - 30), -8), (side * (hw - 10), -8), (side * (hw - 10), -60), (side * (hw - 30), -60)], origin)
        rail_post_and_rail(m, fr, origin, side, hw - 8.0, 0.0, 110.0, 180.0, (55.0, 105.0), "Mat_TrussTimber")
    for s in (0.0, fr.L):
        place_box(m, "Mat_StructConcrete", fr, s, 0.0, -80.0, 60.0, 2 * hw + 40.0, 120.0, origin)
    return m, origin, hw, fr


# ------------------------------------------------------------------------------------------- piers and the seal strip
def pier_meshes():
    """Unit piers: top at z=0, extend to z=-100 (scaled in Z to the probed depth). X along the deck."""
    m = Mesh()   # Kawarau: single circular column (D 2.0 m) - crosshead added as a separate unscaled mesh
    m.tube("Mat_StructConcrete", (0, 0, -100.0), (0, 0, 0.0), 100.0, sides=24)
    m.write(os.path.join(OUT_MESH, "SM_NZBridgePier_ColumnUnit.obj"))
    m = Mesh()
    m.oriented_box("Mat_StructConcrete", (0, 0, -90.0), (1, 0, 0), (0, 1, 0), (0, 0, 1), 180.0, 760.0, 180.0)   # hammerhead crosshead
    m.write(os.path.join(OUT_MESH, "SM_NZBridgePier_Hammerhead.obj"))
    m = Mesh()   # twin columns 1.2 m (unit width 100 = scaled by deck width/100 in Y)
    for y in (-30.0, 30.0):
        m.tube("Mat_StructConcrete", (0, y, -100.0), (0, y, 0.0), 0.6 * 100 / 100 * 1.0, sides=16)
    m.write(os.path.join(OUT_MESH, "SM_NZBridgePier_TwinUnit.obj"))
    m = Mesh()   # wall pier with rounded ends, 0.8 m thick, unit width 100 in Y
    m.oriented_box("Mat_StructConcrete", (0, 0, -50.0), (1, 0, 0), (0, 1, 0), (0, 0, 1), 80.0, 92.0, 100.0)
    m.tube("Mat_StructConcrete", (0, -46.0, -100.0), (0, -46.0, 0.0), 40.0, sides=12)
    m.tube("Mat_StructConcrete", (0, 46.0, -100.0), (0, 46.0, 0.0), 40.0, sides=12)
    m.write(os.path.join(OUT_MESH, "SM_NZBridgePier_WallUnit.obj"))
    m = Mesh()   # 1926 dam pier (ENZ: 2.1 m thick, 15.5 m long in the flow), unit Y = 100 (scaled to 15.5 m), unit Z
    m.oriented_box("Mat_OldConcrete", (0, 0, -50.0), (1, 0, 0), (0, 1, 0), (0, 0, 1), 210.0, 90.0, 100.0)
    for s in (-1, 1):   # rounded cutwater ends (small in unit Y)
        m.oriented_box("Mat_OldConcrete", (0, s * 47.5, -50.0), (1, 0, 0), (0, 1, 0), (0, 0, 1), 150.0, 5.0, 100.0)
    for sx in (-1, 1):  # bay faces: steel gate guide channels and darker stop-log slot liners
        for yy in (-8.0, 6.0):
            m.oriented_box("Mat_GateSteel", (sx * 108.0, yy, -50.0), (1, 0, 0), (0, 1, 0), (0, 0, 1), 8.0, 1.6, 100.0)
        m.oriented_box("Mat_PipeDark", (sx * 105.5, 22.0, -50.0), (1, 0, 0), (0, 1, 0), (0, 0, 1), 2.0, 2.4, 100.0)
    m.write(os.path.join(OUT_MESH, "SM_NZBridgePier_DamUnit.obj"))
    m = Mesh()   # Edith Cavell trestle bent, unit height 100 (scaled to depth) and unit width 100 (scaled to deck)
    for y in (-46.0, 46.0):
        m.oriented_box("Mat_OldConcrete", (0, y, -50.0), (1, 0, 0), (0, 1, 0), (0, 0, 1), 32.0, 6.0, 100.0)
    for z in (-33.0, -66.0):
        m.oriented_box("Mat_OldConcrete", (0, 0, z), (1, 0, 0), (0, 1, 0), (0, 0, 1), 22.0, 92.0, 3.0)
    for (za, zb_) in ((0.0, -33.0), (-33.0, -66.0), (-66.0, -100.0)):
        for sgn in (1, -1):
            dy, dz = 92.0 * sgn, zb_ - za
            Ld = math.hypot(dy, dz)
            ay = (0.0, dy / Ld, dz / Ld)
            az = (0.0, -dz / Ld, dy / Ld)
            m.oriented_box("Mat_OldConcrete", (0.0, 0.0, (za + zb_) / 2), (1, 0, 0), ay, az, 16.0, Ld, 2.2)
    m.write(os.path.join(OUT_MESH, "SM_NZBridgePier_TrestleBentUnit.obj"))
    m = Mesh()   # masonry/concrete truss pier, unit width
    m.oriented_box("Mat_OldConcrete", (0, 0, -50.0), (1, 0, 0), (0, 1, 0), (0, 0, 1), 220.0, 100.0, 100.0)
    m.write(os.path.join(OUT_MESH, "SM_NZBridgePier_MasonryUnit.obj"))
    m = Mesh()   # timber trestle bent: 4 piles + cap + X bracing, unit width
    for y in (-40.0, -14.0, 14.0, 40.0):
        m.tube("Mat_TrussTimber", (0, y, -100.0), (0, y, 0.0), 1.6, sides=8)
    m.oriented_box("Mat_TrussTimber", (0, 0, -2.0), (1, 0, 0), (0, 1, 0), (0, 0, 1), 30.0, 96.0, 4.0)
    m.write(os.path.join(OUT_MESH, "SM_NZBridgePier_TrestleUnit.obj"))


def seal_strip():
    """Seal-only bridge deck for the road actor: crowned 3 %, V = 0.5 + y / (2 * (H + 260)), slot Mat_RoadSurface."""
    H = SEAL_VAR_H
    ymax = H + DECK_OUTER
    m = Mesh()
    ys = [-H + k * (2 * H / 10) for k in range(11)]
    for i in range(10):
        y0, y1 = ys[i], ys[i + 1]
        z0, z1 = 2.0 - 0.03 * abs(y0), 2.0 - 0.03 * abs(y1)
        v0, v1 = 0.5 + y0 / (2 * ymax), 0.5 + y1 / (2 * ymax)
        for xa, xb, ua, ub in ((-50.0, 0.0, 0.0, 0.5), (0.0, 50.0, 0.5, 1.0)):
            m.quad("Mat_RoadSurface", (xa, y0, z0), (xb, y0, z0), (xb, y1, z1), (xa, y1, z1), n=(0, 0, 1),
                   uv=((ua, v0), (ub, v0), (ub, v1), (ua, v1)))
    for y in (-H, H):
        z = 2.0 - 0.03 * H
        m.quad("Mat_RoadSurface", (-50.0, y, z), (50.0, y, z), (50.0, y, z - 20.0), (-50.0, y, z - 20.0), n=(0, 1 if y > 0 else -1, 0),
               uv=((0, 0.5 + y / (2 * ymax)), (1, 0.5 + y / (2 * ymax)), (1, 0.5 + y / (2 * ymax)), (0, 0.5 + y / (2 * ymax))))
    m.write(os.path.join(OUT_MESH, "SM_NZBridgeSeal.obj"))


def split_mesh(mesh, fr, origin, max_len=18000.0):
    """Cut a bridge mesh into pieces of <= max_len along the alignment (streaming: one actor per <= 200 m)."""
    if fr.L <= max_len:
        return [mesh]
    n = int(math.ceil(fr.L / max_len))
    chunk = fr.L / n
    pts = fr.p
    parts = [Mesh() for _ in range(n)]
    maps = [dict() for _ in range(n)]
    for mat in mesh.order:
        for tri in mesh.groups[mat]:
            cx = sum(mesh.v[i - 1][0] for i in tri) / 3 + origin[0]
            cy = -sum(mesh.v[i - 1][1] for i in tri) / 3 + origin[1]
            best, bi = 1e18, 0
            for k in range(0, len(pts), 2):
                d = (pts[k][0] - cx) ** 2 + (pts[k][1] - cy) ** 2
                if d < best:
                    best, bi = d, k
            c = min(n - 1, int(fr.ch[bi] / chunk))
            P, mp = parts[c], maps[c]
            ids = []
            for i in tri:
                if i not in mp:
                    P.v.append(mesh.v[i - 1])
                    P.vt.append(mesh.vt[i - 1])
                    P.vn.append(mesh.vn[i - 1])
                    mp[i] = len(P.v)
                ids.append(mp[i])
            if mat not in P.groups:
                P.groups[mat] = []
                P.order.append(mat)
            P.groups[mat].append(tuple(ids))
    return [p for p in parts if p.v]


def write_pieces(mesh, fr, origin, name):
    names = []
    parts = split_mesh(mesh, fr, origin)
    ntri = 0
    for k, part in enumerate(parts):
        nm = name if len(parts) == 1 else f"{name}_P{k}"
        ntri += part.write(os.path.join(OUT_MESH, nm + ".obj"))
        names.append(nm)
    return names, ntri


def main():
    dem = DEM()
    raw = {r["id"]: r for r in json.load(open(os.path.join(NZDATA, "roads_ue5_raw.json")))}
    eng = {r["id"]: r for r in json.load(open(os.path.join(NZDATA, "roads_engineered.json")))["roads"]}
    osm = json.load(open(os.path.join(ROOT, "data/cache/osm/civil/civil_osm.json")))["elements"]
    m = json.load(open(os.path.join(NZDATA, "map_manifest.json")))
    c_lat, c_lon = m["center_lat"], m["center_lon"]

    from nz_civil_geo import ll2ue  # single frame conversion (NZ_FRAME=2 switches to frame v2)
    os.makedirs(OUT_MESH, exist_ok=True)
    pier_meshes()
    seal_strip()
    out = []
    try:
        chk = {int(c["road_id"]): c for c in json.load(open(os.path.join(ROOT, "data/work/geography/bridge_check.json"))) if c.get("road_id")}
    except Exception:
        chk = {}
    for rid, spec in ROAD.items():
        r = eng.get(rid) or raw.get(rid)
        if not r:
            continue
        c = chk.get(rid)
        if c and c.get("lidar_dsm_deck_median_m") and c.get("base2m_min_m"):
            spec["_real_clear_cm"] = (c["lidar_dsm_deck_median_m"] - c["base2m_min_m"]) * 100.0
            spec["_real_deck_m"] = c["lidar_dsm_deck_median_m"]
            spec["_game_minus_real_deck_m"] = c.get("road_deck_minus_lidar_dsm_deck_m")
        piers = []
        mesh, origin, half, fr = build_road_bridge(rid, spec, r["points_cm"], piers, dem)
        name = f"SM_NZBridge_{spec['key']}"
        names, ntri = write_pieces(mesh, fr, origin, name)
        out.append({"key": spec["key"], "road_id": rid, "name": r.get("name"), "type": spec["type"], "mesh": name, "meshes": names,
                    "origin_cm": [round(v, 1) for v in origin], "seal_half_cm": spec["seal_half"], "one_lane": spec["lanes"] == 1,
                    "length_m": round(fr.L / 100, 1), "spans_m": spec["spans"], "piers": piers, "evidence": spec["note"], "tris": ntri,
                    "real_deck_m": spec.get("_real_deck_m"), "real_clearance_m": round(spec.get("_real_clear_cm", 0) / 100.0, 2) or None,
                    "game_minus_real_deck_m": spec.get("_game_minus_real_deck_m"),
                    "built_road": rid in eng})
    # Edith Cavell approach structures (roads agent: LiDAR DSM 9-14 m above ground for ~30 m either side)
    ec = eng.get(24869147)
    for wid, at_end in ((1419052222, True), (1419052223, False)):
        r = eng.get(wid)
        if not ec or not r:
            continue
        p = r["points_cm"]
        acc = [0.0]
        for i in range(1, len(p)):
            acc.append(acc[-1] + math.dist(p[i - 1][:2], p[i][:2]))
        L = acc[-1]
        lo, hi = (max(0.0, L - 3000.0), L) if at_end else (0.0, min(L, 3000.0))
        seg = [q for q, c in zip(p, acc) if lo - 1 <= c <= hi + 1]
        if len(seg) < 2:
            continue
        deck_z = ec["points_cm"][0][2] if at_end else ec["points_cm"][-1][2]
        spec = dict(key=f"EdithCavellApproach{'W' if at_end else 'E'}", type="approach", spans=[round((hi - lo) / 100.0, 1)], seal_half=195, lanes=1,
                    style="masonry" if at_end else "frames", bridge_at_end=at_end,
                    fixed_deck_z=deck_z, note="Edith Cavell approach structure (roads agent LiDAR DSM vs DEM: 9-14 m of structure over the last ~30 m); deck on concrete frames, inferred")
        piers = []
        mesh, origin, half, fr = build_road_bridge(wid, spec, seg, piers, dem)
        name = f"SM_NZBridge_{spec['key']}"
        names, ntri = write_pieces(mesh, fr, origin, name)
        out.append({"key": spec["key"], "road_id": None, "approach_of": 24869147, "approach_way": wid, "chainage_cm": [round(lo, 1), round(hi, 1)],
                     "deck_z_cm": deck_z, "name": r.get("name"), "type": "approach", "mesh": name, "meshes": names, "origin_cm": [round(v, 1) for v in origin],
                     "length_m": round(fr.L / 100, 1), "piers": piers, "evidence": spec["note"], "tris": ntri})
    ways = {e["id"]: e for e in osm if e["type"] == "way"}
    trail_auto = []
    for e in osm:
        t = e.get("tags", {})
        if e["type"] == "way" and e["id"] not in PATH and t.get("bridge") not in (None, "no") and t.get("highway") in ("footway", "cycleway", "path") \
                and e["id"] != 1021548837:
            trail_auto.append(e["id"])
    for wid in list(PATH) + trail_auto:
        e = ways.get(wid)
        if not e or not e.get("geometry"):
            continue
        pts = [ll2ue(q["lat"], q["lon"]) for q in e["geometry"]]
        L = sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
        if L < 300.0:
            continue
        spec = PATH.get(wid) or dict(key=f"Foot{wid}", type="footbridge", width=200 if e["tags"].get("highway") != "cycleway" else 250,
                                     note=f"OSM {e['tags'].get('highway')} bridge {e['tags'].get('name', '')}: standard NZ trail footbridge (timber deck, timber rails), inferred")
        piers = []
        mesh, origin, half, fr = build_path_bridge(spec["key"], spec, pts, piers, dem)
        name = f"SM_NZBridge_{spec['key']}"
        names, ntri = write_pieces(mesh, fr, origin, name)
        out.append({"key": spec["key"], "osm_way": wid, "meshes": names, "name": e["tags"].get("name"), "type": spec["type"], "mesh": name,
                    "origin_cm": [round(v, 1) for v in origin], "length_m": round(fr.L / 100, 1), "piers": piers, "evidence": spec["note"], "tris": ntri})
    json.dump({"version": 1, "seal_mesh": "SM_NZBridgeSeal", "seal_mesh_half_cm": SEAL_VAR_H, "bridges": out}, open(OUT_JSON, "w"), indent=1)
    print(f"[NZBridges] {len(out)} bridges; piers {sum(len(b['piers']) for b in out)}")
    for b in out[:22]:
        print(f"  {b['key']:20s} {b['type']:12s} {b['length_m']:7.1f} m  piers {len(b['piers'])}  tris {b['tris']}")


if __name__ == "__main__":
    main()
