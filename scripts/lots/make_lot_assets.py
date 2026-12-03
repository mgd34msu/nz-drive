#!/usr/bin/env python3
"""NZ-Drive lot assets: fences, walls, gates, letterboxes, bins, clotheslines, tanks, slabs (lots agent).

Pure-Python mesh generation (no Blender needed to build; Blender is used only for previews, under the lock).
Units: UE cm, +X along a fence bay (bays run x = 0 .. nominal length, scaled to the real bay at spawn),
+Z up, ground at z = 0 (posts and wall footings extend below ground so slopes never show a gap).
Point props face +X (the letterbox door faces the road). Faces wind counter-clockwise seen from outside in the
same raw frame as the civil agent's OBJ meshes (data/assets/civil/meshes), which import correctly.
Material slots are named Mat_Lot_*; nz_lots.py binds them.

Output: data/assets/lots/meshes/*.obj, data/assets/lots/textures/*.png, data/assets/lots/manifest.json
"""
from __future__ import annotations

import json
import math
import os
import random
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "data/assets/lots"
MESH = OUT / "meshes"
TEX = OUT / "textures"


class Mesh:
    def __init__(self, name):
        self.name = name
        self.v, self.t, self.n = [], [], []
        self.g = {}

    def quad(self, mat, p0, p1, p2, p3, uv=None, nrm=None):
        """p0..p3 counter-clockwise seen from outside."""
        if nrm is None:
            ax, ay, az = (p1[i] - p0[i] for i in range(3))
            bx, by, bz = (p2[i] - p0[i] for i in range(3))
            nx, ny, nz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
            ln = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
            nrm = (nx / ln, ny / ln, nz / ln)
        if uv is None:
            # planar UV in metres along the two largest axes of the face
            ax_ = max(range(3), key=lambda i: abs(nrm[i]))
            a, b = [i for i in range(3) if i != ax_]
            uv = [(p[a] / 100.0, p[b] / 100.0) for p in (p0, p1, p2, p3)]
            if ax_ == 2:
                uv = [(p[0] / 100.0, p[1] / 100.0) for p in (p0, p1, p2, p3)]
            else:
                h = 1 if ax_ == 0 else 0
                uv = [(p[h] / 100.0, p[2] / 100.0) for p in (p0, p1, p2, p3)]
        b0 = len(self.v) + 1
        for p, u in zip((p0, p1, p2, p3), uv):
            self.v.append(p)
            self.t.append(u)
            self.n.append(nrm)
        f = self.g.setdefault(mat, [])
        f.append((b0, b0 + 1, b0 + 2))
        f.append((b0, b0 + 2, b0 + 3))

    def tri(self, mat, p0, p1, p2):
        ax, ay, az = (p1[i] - p0[i] for i in range(3))
        bx, by, bz = (p2[i] - p0[i] for i in range(3))
        nx, ny, nz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
        ln = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        b0 = len(self.v) + 1
        for p in (p0, p1, p2):
            self.v.append(p)
            self.t.append((p[0] / 100.0 + p[1] / 100.0, p[2] / 100.0))
            self.n.append((nx / ln, ny / ln, nz / ln))
        self.g.setdefault(mat, []).append((b0, b0 + 1, b0 + 2))

    def box(self, mat, x0, y0, z0, x1, y1, z1, top=True, bottom=False):
        P = lambda x, y, z: (x, y, z)
        if top:
            self.quad(mat, P(x0, y0, z1), P(x1, y0, z1), P(x1, y1, z1), P(x0, y1, z1), nrm=(0, 0, 1))
        if bottom:
            self.quad(mat, P(x0, y1, z0), P(x1, y1, z0), P(x1, y0, z0), P(x0, y0, z0), nrm=(0, 0, -1))
        self.quad(mat, P(x0, y1, z0), P(x0, y1, z1), P(x1, y1, z1), P(x1, y1, z0), nrm=(0, 1, 0))
        self.quad(mat, P(x1, y0, z0), P(x1, y0, z1), P(x0, y0, z1), P(x0, y0, z0), nrm=(0, -1, 0))
        self.quad(mat, P(x1, y1, z0), P(x1, y1, z1), P(x1, y0, z1), P(x1, y0, z0), nrm=(1, 0, 0))
        self.quad(mat, P(x0, y0, z0), P(x0, y0, z1), P(x0, y1, z1), P(x0, y1, z0), nrm=(-1, 0, 0))

    def boxc(self, mat, cx, cy, cz, sx, sy, sz, **kw):
        self.box(mat, cx - sx / 2, cy - sy / 2, cz - sz / 2, cx + sx / 2, cy + sy / 2, cz + sz / 2, **kw)

    def cyl(self, mat, cx, cy, z0, z1, r, n=10, cap=True, r1=None):
        r1 = r if r1 is None else r1
        for i in range(n):
            a0, a1 = 2 * math.pi * i / n, 2 * math.pi * (i + 1) / n
            p0 = (cx + r * math.cos(a0), cy + r * math.sin(a0), z0)
            p1 = (cx + r * math.cos(a1), cy + r * math.sin(a1), z0)
            p2 = (cx + r1 * math.cos(a1), cy + r1 * math.sin(a1), z1)
            p3 = (cx + r1 * math.cos(a0), cy + r1 * math.sin(a0), z1)
            am = (a0 + a1) / 2
            self.quad(mat, p0, p1, p2, p3, uv=[(i / n * 2 * math.pi * r / 100, z0 / 100), ((i + 1) / n * 2 * math.pi * r / 100, z0 / 100),
                                                ((i + 1) / n * 2 * math.pi * r / 100, z1 / 100), (i / n * 2 * math.pi * r / 100, z1 / 100)],
                      nrm=(math.cos(am), math.sin(am), 0))
            if cap:
                self.tri(mat, (cx, cy, z1), p3, p2)

    def hcyl(self, mat, x0, x1, cy, cz, r, n=8):
        """cylinder along X (pipes, wires, rails)."""
        for i in range(n):
            a0, a1 = 2 * math.pi * i / n, 2 * math.pi * (i + 1) / n
            p0 = (x0, cy + r * math.cos(a0), cz + r * math.sin(a0))
            p1 = (x0, cy + r * math.cos(a1), cz + r * math.sin(a1))
            p2 = (x1, cy + r * math.cos(a1), cz + r * math.sin(a1))
            p3 = (x1, cy + r * math.cos(a0), cz + r * math.sin(a0))
            am = (a0 + a1) / 2
            self.quad(mat, p0, p3, p2, p1, nrm=(0, math.cos(am), math.sin(am)))

    def seg(self, mat, a, b, r, n=6):
        """thin round bar from a to b (any direction)."""
        ax, ay, az = a
        dx, dy, dz = b[0] - ax, b[1] - ay, b[2] - az
        L = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
        ux, uy, uz = dx / L, dy / L, dz / L
        # two perpendiculars
        if abs(uz) < 0.9:
            px, py, pz = uy * 1 - uz * 0, uz * 0 - ux * 1, 0.0
            px, py, pz = -uy, ux, 0.0
        else:
            px, py, pz = 1.0, 0.0, 0.0
        pl = math.sqrt(px * px + py * py + pz * pz)
        px, py, pz = px / pl, py / pl, pz / pl
        qx, qy, qz = uy * pz - uz * py, uz * px - ux * pz, ux * py - uy * px
        ring = []
        for i in range(n):
            t = 2 * math.pi * i / n
            ring.append((math.cos(t) * px + math.sin(t) * qx, math.cos(t) * py + math.sin(t) * qy, math.cos(t) * pz + math.sin(t) * qz))
        for i in range(n):
            o0, o1 = ring[i], ring[(i + 1) % n]
            p0 = (ax + o0[0] * r, ay + o0[1] * r, az + o0[2] * r)
            p1 = (ax + o1[0] * r, ay + o1[1] * r, az + o1[2] * r)
            p2 = (b[0] + o1[0] * r, b[1] + o1[1] * r, b[2] + o1[2] * r)
            p3 = (b[0] + o0[0] * r, b[1] + o0[1] * r, b[2] + o0[2] * r)
            m = ((o0[0] + o1[0]) / 2, (o0[1] + o1[1]) / 2, (o0[2] + o1[2]) / 2)
            self.quad(mat, p0, p1, p2, p3, uv=[(0, 0), (0.05, 0), (0.05, L / 100), (0, L / 100)], nrm=m)

    def ntris(self):
        return sum(len(f) for f in self.g.values())

    def write(self):
        MESH.mkdir(parents=True, exist_ok=True)
        with open(MESH / f"{self.name}.obj", "w") as f:
            f.write(f"# NZ-Drive lots asset {self.name} (scripts/lots/make_lot_assets.py)\n")
            for x, y, z in self.v:
                f.write(f"v {x:.3f} {y:.3f} {z:.3f}\n")
            for u, v in self.t:
                f.write(f"vt {u:.5f} {v:.5f}\n")
            for x, y, z in self.n:
                f.write(f"vn {x:.4f} {y:.4f} {z:.4f}\n")
            for mat, faces in self.g.items():
                f.write(f"usemtl {mat}\n")
                for a, b, c in faces:
                    f.write(f"f {a}/{a}/{a} {b}/{b}/{b} {c}/{c}/{c}\n")
        return self.ntris()


ASSETS = {}


def asset(fn):
    ASSETS[fn.__name__] = fn
    return fn


# ------------------------------------------------------------------------------------------- fences
def paling(name, H, rng):
    m = Mesh(name)
    m.box("Mat_Lot_Timber", 0, 1.0, -25, 240, 4.0, 15)                 # gravel board, footing below ground
    for z in (45, H - 35):
        m.box("Mat_Lot_Timber", 0, 1.5, z, 240, 9.0, z + 7.5)          # rails (behind the palings)
    x = 0.0
    while x < 239.5:
        w = 15.0 if x + 15.0 <= 240 else 240 - x
        top = H + rng.uniform(-1.5, 1.5)
        m.box("Mat_Lot_Timber", x + 0.3, -1.0, 8, x + w - 0.3, 1.0, top)
        x += w
    m.box("Mat_Lot_Timber", 0, -2.0, H, 240, 9.0, H + 3.0)              # capping
    return m


@asset
def SM_Lot_FencePaling18():
    return paling("SM_Lot_FencePaling18", 180.0, random.Random(18))


@asset
def SM_Lot_FencePaling12():
    return paling("SM_Lot_FencePaling12", 120.0, random.Random(12))


def post(name, mat, w, H, below=45.0, cap=None):
    m = Mesh(name)
    m.box(mat, -w / 2, -w / 2 + 2.0, -below, w / 2, w / 2 + 2.0, H)
    if cap:
        m.box(cap, -w / 2 - 1.5, -w / 2 + 0.5, H, w / 2 + 1.5, w / 2 + 3.5, H + 3.0)
    return m


@asset
def SM_Lot_PostTimber18():
    return post("SM_Lot_PostTimber18", "Mat_Lot_Timber", 10.0, 183.0)


@asset
def SM_Lot_PostTimber12():
    return post("SM_Lot_PostTimber12", "Mat_Lot_Timber", 10.0, 123.0)


@asset
def SM_Lot_FencePicket():
    m = Mesh("SM_Lot_FencePicket")
    for z in (22, 78):
        m.box("Mat_Lot_WhitePaint", 0, 1.0, z, 240, 5.0, z + 7.0)
    x = 3.0
    while x + 7.0 <= 240:
        h = 92.0
        x0, x1, y0, y1 = x, x + 7.0, -1.0, 1.0
        m.box("Mat_Lot_WhitePaint", x0, y0, 4, x1, y1, h, top=False)
        apex = (x + 3.5, 0.0, h + 7.0)
        m.tri("Mat_Lot_WhitePaint", (x0, y0, h), (x1, y0, h), apex)
        m.tri("Mat_Lot_WhitePaint", (x1, y1, h), (x0, y1, h), apex)
        m.tri("Mat_Lot_WhitePaint", (x1, y0, h), (x1, y1, h), apex)
        m.tri("Mat_Lot_WhitePaint", (x0, y1, h), (x0, y0, h), apex)
        x += 12.0
    return m


@asset
def SM_Lot_PostPicket():
    m = post("SM_Lot_PostPicket", "Mat_Lot_WhitePaint", 9.0, 108.0)
    m.cyl("Mat_Lot_WhitePaint", 0, 2.0, 108, 114, 4.5, n=8, r1=1.0)
    return m


def slat(name, H):
    m = Mesh(name)
    z = 4.0
    while z + 14.0 <= H + 0.5:
        m.box("Mat_Lot_Stain", 0, -1.0, z, 240, 1.0, z + 14.0)
        z += 15.5
    m.box("Mat_Lot_Stain", 118, 1.0, 0, 122, 5.0, H)                 # mid stud
    m.box("Mat_Lot_Stain", 0, -1.5, H, 240, 3.0, H + 2.5)
    return m


@asset
def SM_Lot_FenceSlat12():
    return slat("SM_Lot_FenceSlat12", 120.0)


@asset
def SM_Lot_FenceSlat18():
    return slat("SM_Lot_FenceSlat18", 180.0)


@asset
def SM_Lot_PostSlat12():
    return post("SM_Lot_PostSlat12", "Mat_Lot_Stain", 10.0, 123.0)


@asset
def SM_Lot_PostSlat18():
    return post("SM_Lot_PostSlat18", "Mat_Lot_Stain", 10.0, 183.0)


@asset
def SM_Lot_FencePool():
    m = Mesh("SM_Lot_FencePool")
    for z in (8, 112):
        m.box("Mat_Lot_BlackAlu", 0, -1.5, z, 240, 1.5, z + 4.0)
    x = 5.0
    while x + 2.0 <= 238:
        m.box("Mat_Lot_BlackAlu", x, -1.0, 8, x + 2.0, 1.0, 116)
        x += 11.0
    return m


@asset
def SM_Lot_PostPool():
    m = Mesh("SM_Lot_PostPool")
    m.box("Mat_Lot_BlackAlu", -2.5, -2.5, -30, 2.5, 2.5, 120)
    m.box("Mat_Lot_Concrete", -9, -9, -2, 9, 9, 3)                    # mowing-strip footing
    return m


@asset
def SM_Lot_FencePostRail():
    m = Mesh("SM_Lot_FencePostRail")
    for z in (32, 62, 92):
        m.box("Mat_Lot_SilverTimber", 0, 5.0, z, 240, 10.0, z + 14.0)
    return m


@asset
def SM_Lot_PostRail():
    m = Mesh("SM_Lot_PostRail")
    m.box("Mat_Lot_SilverTimber", -7.5, -5.0, -50, 7.5, 5.0, 112)
    return m


@asset
def SM_Lot_FencePostWire():
    m = Mesh("SM_Lot_FencePostWire")
    for k, z in enumerate((18, 32, 46, 60, 74, 88, 102)):
        m.hcyl("Mat_Lot_Wire", 0, 400, 0.0, z, 0.25, n=4)
    for x in (100, 200, 300):
        m.box("Mat_Lot_Batten", x - 2.0, 0.4, 12, x + 2.0, 4.4, 108)
    return m


@asset
def SM_Lot_PostWire():
    m = Mesh("SM_Lot_PostWire")
    m.cyl("Mat_Lot_PinePost", 0, 0, -60, 112, 5.5, n=8)
    return m


@asset
def SM_Lot_FenceChain():
    m = Mesh("SM_Lot_FenceChain")
    m.hcyl("Mat_Lot_Galv", 0, 280, 0.0, 176, 2.1, n=8)
    m.hcyl("Mat_Lot_Galv", 0, 280, 0.0, 6, 0.4, n=4)
    # mesh panel: two quads (front, back) with the masked chain texture
    m.quad("Mat_Lot_ChainMesh", (0, 0.2, 4), (280, 0.2, 4), (280, 0.2, 176), (0, 0.2, 176), uv=[(0, 0), (2.8, 0), (2.8, 1.72), (0, 1.72)])
    m.quad("Mat_Lot_ChainMesh", (280, -0.2, 4), (0, -0.2, 4), (0, -0.2, 176), (280, -0.2, 176), uv=[(2.8, 0), (0, 0), (0, 1.72), (2.8, 1.72)])
    return m


@asset
def SM_Lot_PostChain():
    m = Mesh("SM_Lot_PostChain")
    m.cyl("Mat_Lot_Galv", 0, 0, -40, 182, 2.4, n=8)
    return m


@asset
def SM_Lot_FenceYard():
    m = Mesh("SM_Lot_FenceYard")
    for z in (28, 58, 88, 118):
        m.box("Mat_Lot_SilverTimber", 0, 7.5, z, 240, 12.5, z + 15.0)
    return m


@asset
def SM_Lot_PostYard():
    m = Mesh("SM_Lot_PostYard")
    m.box("Mat_Lot_SilverTimber", -8, -8, -60, 8, 8, 140)
    return m


@asset
def SM_Lot_WallBlock():
    m = Mesh("SM_Lot_WallBlock")
    m.box("Mat_Lot_Render", 0, -10, -40, 200, 10, 86)
    m.box("Mat_Lot_Concrete", 0, -12.5, 86, 200, 12.5, 92)
    return m


@asset
def SM_Lot_PierBlock():
    m = Mesh("SM_Lot_PierBlock")
    m.box("Mat_Lot_Render", -17, -17, -40, 17, 17, 100)
    m.box("Mat_Lot_Concrete", -20, -20, 100, 20, 20, 106)
    return m


@asset
def SM_Lot_WallSchist():
    m = Mesh("SM_Lot_WallSchist")
    rng = random.Random(7)
    # irregular dry-stone top: 5 segments with jittered heights, faces built per segment
    xs = [0, 40, 80, 120, 160, 200]
    hs = [60 + rng.uniform(-5, 5) for _ in xs]
    hs[0] = hs[-1] = 60.0
    for i in range(5):
        x0, x1, h0, h1 = xs[i], xs[i + 1], hs[i], hs[i + 1]
        m.quad("Mat_Lot_Schist", (x0, 20, -40), (x0, 18, h0), (x1, 18, h1), (x1, 20, -40), nrm=(0, 1, 0))
        m.quad("Mat_Lot_Schist", (x1, -20, -40), (x1, -18, h1), (x0, -18, h0), (x0, -20, -40), nrm=(0, -1, 0))
        m.quad("Mat_Lot_Schist", (x0, -18, h0), (x1, -18, h1), (x1, 18, h1), (x0, 18, h0), nrm=(0, 0, 1))
    m.quad("Mat_Lot_Schist", (200, 20, -40), (200, 18, 60), (200, -18, 60), (200, -20, -40), nrm=(1, 0, 0))
    m.quad("Mat_Lot_Schist", (0, -20, -40), (0, -18, 60), (0, 18, 60), (0, 20, -40), nrm=(-1, 0, 0))
    return m


# ------------------------------------------------------------------------------------------- retaining walls
def retain(name, mat, thick):
    """unit wall: 100 cm long (x 0..100), 100 cm tall (z 0..100) + 40 cm footing below, thickness `thick`
    behind the face at y = 0 (the face looks to -Y; the retained ground is at +Y). Scaled x = length, z = height
    at spawn; the material is box-mapped in world space so scaling never stretches it."""
    m = Mesh(name)
    m.box(mat, 0, 0, -40, 100, thick, 100)
    m.box(mat, -1, -2, 100, 101, thick + 2, 104)
    return m


@asset
def SM_Lot_RetainSchist():
    return retain("SM_Lot_RetainSchist", "Mat_Lot_SchistWorld", 35.0)


@asset
def SM_Lot_RetainBlock():
    return retain("SM_Lot_RetainBlock", "Mat_Lot_BlockWorld", 20.0)


@asset
def SM_Lot_RetainTimber():
    m = Mesh("SM_Lot_RetainTimber")
    m.box("Mat_Lot_SleeperWorld", 0, 0, -40, 100, 20, 100)
    for x in (0, 50, 100):
        m.box("Mat_Lot_SleeperWorld", x - 6, -6, -40, x + 6, 0, 102)     # H5 posts in front of the sleepers
    return m


@asset
def SM_Lot_RetainCrib():
    return retain("SM_Lot_RetainCrib", "Mat_Lot_CribWorld", 45.0)


# ------------------------------------------------------------------------------------------- gates
def gate_frame(m, mat, W, H, step, vertical=True, z0=6.0):
    m.box(mat, 2, -2, z0, W - 2, 2, z0 + 8)
    m.box(mat, 2, -2, H - 8, W - 2, 2, H)
    if vertical:
        x = 4.0
        while x + step * 0.6 < W - 4:
            m.box(mat, x, -1.2, z0 + 8, x + step * 0.6, 1.2, H - 8)
            x += step


@asset
def SM_Lot_GatePaling():
    m = Mesh("SM_Lot_GatePaling")
    gate_frame(m, "Mat_Lot_Timber", 100, 180, 15.0)
    m.box("Mat_Lot_Galv", 88, 1.5, 100, 95, 4, 106)          # latch
    return m


@asset
def SM_Lot_GatePicket():
    m = Mesh("SM_Lot_GatePicket")
    gate_frame(m, "Mat_Lot_WhitePaint", 100, 98, 12.0)
    return m


@asset
def SM_Lot_GateSlat():
    m = Mesh("SM_Lot_GateSlat")
    z = 6.0
    while z + 14 <= 120:
        m.box("Mat_Lot_Stain", 2, -1, z, 98, 1, z + 14)
        z += 15.5
    return m


@asset
def SM_Lot_GatePool():
    m = Mesh("SM_Lot_GatePool")
    gate_frame(m, "Mat_Lot_BlackAlu", 100, 118, 11.0)
    return m


@asset
def SM_Lot_GateTimber5():
    m = Mesh("SM_Lot_GateTimber5")
    W, H = 360.0, 112.0
    for k in range(5):
        z = 12 + k * 22
        m.box("Mat_Lot_SilverTimber", 8, -3, z, W - 8, 3, z + 9)
    m.box("Mat_Lot_SilverTimber", 8, -3, 10, 20, 3, H)
    m.box("Mat_Lot_SilverTimber", W - 20, -3, 10, W - 8, 3, H)
    m.seg("Mat_Lot_SilverTimber", (20, 0, 15), (W / 2, 0, H - 5), 4.0, n=4)
    for x in (-12, W + 12):                                  # strainer posts
        m.cyl("Mat_Lot_PinePost", x, 0, -80, 140, 11, n=10)
    return m


@asset
def SM_Lot_GateFarm():
    m = Mesh("SM_Lot_GateFarm")
    W = 420.0
    for z in (14, 38, 62, 86, 108):
        m.hcyl("Mat_Lot_Galv", 6, W - 6, 0, z, 2.1 if z in (14, 108) else 1.4, n=8)
    for x in (6, W - 6):
        m.seg("Mat_Lot_Galv", (x, 0, 10), (x, 0, 112), 2.4, n=8)
    for x in (110, 210, 310):
        m.seg("Mat_Lot_Galv", (x, 0, 14), (x, 0, 108), 1.0, n=4)
    m.seg("Mat_Lot_Galv", (8, 0, 20), (W / 2, 0, 104), 1.2, n=4)
    for x in (-14, W + 14):
        m.cyl("Mat_Lot_PinePost", x, 0, -90, 150, 12.5, n=10)
    return m


@asset
def SM_Lot_CattleStop():
    m = Mesh("SM_Lot_CattleStop")
    W, D = 380.0, 250.0                       # across the drive (x), along the drive (y)
    m.box("Mat_Lot_Concrete", -10, -D / 2 - 15, -40, 0, D / 2 + 15, 4)
    m.box("Mat_Lot_Concrete", W, -D / 2 - 15, -40, W + 10, D / 2 + 15, 4)
    m.box("Mat_Lot_Dark", 0, -D / 2, -45, W, D / 2, -40)       # pit floor
    y = -D / 2 + 6
    while y < D / 2 - 4:
        m.hcyl("Mat_Lot_Galv", 0, W, y, 0.0, 3.0, n=6)
        y += 15.0
    for x in (-25, W + 25):                    # wing posts
        m.cyl("Mat_Lot_PinePost", x, 0, -60, 110, 9, n=8)
    return m


# ------------------------------------------------------------------------------------------- letterboxes
LB_COLOURS = ["Mat_Lot_LB_Red", "Mat_Lot_LB_Green", "Mat_Lot_LB_Black", "Mat_Lot_LB_White", "Mat_Lot_LB_Yellow", "Mat_Lot_LB_Blue"]


def lb_box(m, mat, cx, cz, depth, width, h):
    """classic NZ letterbox: box with a half-round top, door facing +X."""
    x0, x1 = cx - depth / 2, cx + depth / 2
    y0, y1 = -width / 2, width / 2
    m.box(mat, x0, y0, cz, x1, y1, cz + h, top=False, bottom=True)
    n = 6
    r = width / 2
    for i in range(n):
        a0, a1 = math.pi * i / n, math.pi * (i + 1) / n
        p = lambda a, x: (x, -r * math.cos(a), cz + h + r * math.sin(a) * 0.8)
        m.quad(mat, p(a0, x0), p(a0, x1), p(a1, x1), p(a1, x0))
        m.tri(mat, (x1, 0, cz + h), p(a1, x1), p(a0, x1))
        m.tri(mat, (x0, 0, cz + h), p(a0, x0), p(a1, x0))
    m.box("Mat_Lot_Dark", x1, -width * 0.3, cz + h * 0.55, x1 + 0.6, width * 0.3, cz + h * 0.75)   # slot


for _i, _c in enumerate(LB_COLOURS):
    def _mk(i=_i, c=_c):
        m = Mesh(f"SM_Lot_LetterboxPost_{i}")
        m.box("Mat_Lot_Timber", -4.5, -4.5, -40, 4.5, 4.5, 98)
        m.box("Mat_Lot_Timber", -12, -10, 96, 12, 10, 99)
        lb_box(m, c, 0.0, 99.0, 42.0, 26.0, 22.0)
        return m
    ASSETS[f"SM_Lot_LetterboxPost_{_i}"] = _mk

    def _mkr(i=_i, c=_c):
        m = Mesh(f"SM_Lot_LetterboxRural_{i}")
        m.cyl("Mat_Lot_PinePost", 0, 0, -50, 108, 6.0, n=8)
        m.box("Mat_Lot_SilverTimber", -16, -12, 106, 16, 12, 110)
        lb_box(m, c, 0.0, 110.0, 48.0, 30.0, 26.0)
        return m
    ASSETS[f"SM_Lot_LetterboxRural_{_i}"] = _mkr


@asset
def SM_Lot_LetterboxModern():
    m = Mesh("SM_Lot_LetterboxModern")
    m.box("Mat_Lot_Charcoal", -3, -3, -40, 3, 3, 80)
    m.box("Mat_Lot_Charcoal", -18, -16, 80, 18, 16, 122)
    m.box("Mat_Lot_Dark", 18, -11, 108, 18.6, 11, 112)
    m.box("Mat_Lot_Steel", 18, -6, 90, 18.4, 6, 96)      # number plate
    return m


@asset
def SM_Lot_LetterboxPillarBlock():
    m = Mesh("SM_Lot_LetterboxPillarBlock")
    m.box("Mat_Lot_Render", -22, -22, -30, 22, 22, 112)
    m.box("Mat_Lot_Concrete", -25, -25, 112, 25, 25, 118)
    m.box("Mat_Lot_Dark", 22, -12, 82, 22.6, 12, 86)
    m.box("Mat_Lot_Steel", 22, -8, 60, 22.5, 8, 72)
    return m


@asset
def SM_Lot_LetterboxPillarSchist():
    m = Mesh("SM_Lot_LetterboxPillarSchist")
    m.box("Mat_Lot_Schist", -25, -25, -30, 25, 25, 110)
    m.box("Mat_Lot_Concrete", -28, -28, 110, 28, 28, 115)
    m.box("Mat_Lot_Steel", 25, -14, 70, 26.5, 14, 92)
    m.box("Mat_Lot_Dark", 26.5, -10, 86, 27, 10, 89)
    return m


@asset
def SM_Lot_LetterboxRowRail():
    m = Mesh("SM_Lot_LetterboxRowRail")       # unit 100 cm, centred, scaled in x to the row length
    m.box("Mat_Lot_SilverTimber", -50, -6, 94, 50, 6, 99)
    for x in (-48, 48):
        m.box("Mat_Lot_SilverTimber", x - 5, -5, -50, x + 5, 5, 94)
    return m


# ------------------------------------------------------------------------------------------- yard props
def wheelie(name, lid):
    m = Mesh(name)
    # 240 L wheelie bin: tapered body 58 x 73 (bottom 50 x 62), 100 tall; front (+X) faces the street
    b0 = (-31, -25, 4)
    w0, d0, w1, d1 = 50.0, 62.0, 58.0, 73.0
    z0, z1 = 4.0, 98.0
    pts0 = [(-d0 / 2, -w0 / 2, z0), (d0 / 2, -w0 / 2, z0), (d0 / 2, w0 / 2, z0), (-d0 / 2, w0 / 2, z0)]
    pts1 = [(-d1 / 2, -w1 / 2, z1), (d1 / 2, -w1 / 2, z1), (d1 / 2, w1 / 2, z1), (-d1 / 2, w1 / 2, z1)]
    for i in range(4):
        a, b = pts0[i], pts0[(i + 1) % 4]
        c, d = pts1[(i + 1) % 4], pts1[i]
        m.quad("Mat_Lot_BinBody", a, b, c, d)
    m.quad("Mat_Lot_BinBody", pts0[3], pts0[2], pts0[1], pts0[0], nrm=(0, 0, -1))
    m.box(lid, -d1 / 2 - 2, -w1 / 2 - 1, z1, d1 / 2 + 3, w1 / 2 + 1, z1 + 4)
    m.box(lid, d1 / 2 - 2, -w1 / 2 - 1, z1 - 6, d1 / 2 + 3, w1 / 2 + 1, z1)
    m.hcyl("Mat_Lot_BinBody", 0, 0, 0, 0, 0)  # no-op keeps the slot order stable
    m.box("Mat_Lot_BinBody", -d1 / 2 - 4, -w1 / 2 + 6, z1 - 3, -d1 / 2, w1 / 2 - 6, z1 + 1)   # handle
    for y in (-w0 / 2 - 3, w0 / 2 + 3):
        m.seg("Mat_Lot_Dark", (-d0 / 2 + 2, y - 3 if y > 0 else y + 3, 10), (-d0 / 2 + 2, y, 10), 10.0, n=8)
    return m


@asset
def SM_Lot_BinRed():
    return wheelie("SM_Lot_BinRed", "Mat_Lot_LidRed")


@asset
def SM_Lot_BinYellow():
    return wheelie("SM_Lot_BinYellow", "Mat_Lot_LidYellow")


@asset
def SM_Lot_Clothesline():
    m = Mesh("SM_Lot_Clothesline")
    m.cyl("Mat_Lot_Galv", 0, 0, -40, 182, 2.4, n=8)
    m.cyl("Mat_Lot_Galv", 0, 0, 160, 176, 4.0, n=8)
    arms = []
    for k in range(4):
        a = math.pi / 2 * k + math.pi / 4
        tip = (math.cos(a) * 150, math.sin(a) * 150, 188)
        m.seg("Mat_Lot_Galv", (0, 0, 174), tip, 1.4, n=5)
        m.seg("Mat_Lot_Galv", (0, 0, 150), (math.cos(a) * 60, math.sin(a) * 60, 176), 0.9, n=4)
        arms.append(a)
    for rr in (60, 95, 130):
        for k in range(4):
            a0, a1 = arms[k], arms[(k + 1) % 4]
            z = 174 + (188 - 174) * rr / 150
            m.seg("Mat_Lot_Line", (math.cos(a0) * rr, math.sin(a0) * rr, z), (math.cos(a1) * rr, math.sin(a1) * rr, z), 0.25, n=3)
    return m


@asset
def SM_Lot_WaterTank():
    m = Mesh("SM_Lot_WaterTank")
    m.cyl("Mat_Lot_TankGreen", 0, 0, -10, 225, 175, n=24, cap=False)
    m.cyl("Mat_Lot_TankGreen", 0, 0, 225, 245, 175, n=24, cap=False, r1=150)
    m.cyl("Mat_Lot_TankGreen", 0, 0, 245, 262, 150, n=24, cap=True, r1=30)
    m.cyl("Mat_Lot_TankGreen", 0, 0, 262, 270, 30, n=12, cap=True)
    for z in (55, 110, 165):
        m.cyl("Mat_Lot_TankGreen", 0, 0, z, z + 6, 178, n=24, cap=False)
    m.seg("Mat_Lot_Galv", (170, 0, 20), (230, 0, 20), 2.0, n=6)       # outlet + tap
    m.box("Mat_Lot_Concrete", -190, -190, -15, 190, 190, 2)            # pad
    return m


@asset
def SM_Lot_Slab():
    """unit paving slab: 100 x 100 cm, top at z = 0, 18 cm thick with a 2 cm chamfered edge; x 0..100 along the
    drive, y -50..50 across. Scaled per segment at spawn; the surface material is world-mapped."""
    m = Mesh("SM_Lot_Slab")
    m.quad("Mat_Lot_Surface", (0, -49, 0), (100, -49, 0), (100, 49, 0), (0, 49, 0), nrm=(0, 0, 1))
    m.quad("Mat_Lot_Surface", (0, 49, 0), (100, 49, 0), (100, 50, -2), (0, 50, -2))
    m.quad("Mat_Lot_Surface", (100, -49, 0), (0, -49, 0), (0, -50, -2), (100, -50, -2))
    m.quad("Mat_Lot_Surface", (0, 50, -2), (100, 50, -2), (100, 50, -18), (0, 50, -18), nrm=(0, 1, 0))
    m.quad("Mat_Lot_Surface", (100, -50, -2), (0, -50, -2), (0, -50, -18), (100, -50, -18), nrm=(0, -1, 0))
    return m


# ------------------------------------------------------------------------------------------- street furniture
@asset
def SM_Lot_Bench():
    m = Mesh("SM_Lot_Bench")          # 1.8 m timber-slat bench on two steel frames; sitter faces +X
    for x in (-75, 75):
        m.box("Mat_Lot_Charcoal", x - 3, -25, 0, x + 3, 25, 6)
        m.box("Mat_Lot_Charcoal", x - 2.5, -22, 6, x + 2.5, -18, 44)
        m.box("Mat_Lot_Charcoal", x - 2.5, 18, 6, x + 2.5, 22, 44)
        m.box("Mat_Lot_Charcoal", x - 2.5, -24, 40, x + 2.5, 24, 44)
        m.box("Mat_Lot_Charcoal", x - 2.5, -26, 44, x + 2.5, -22, 82)
    for k in range(4):
        y = 18 - k * 11
        m.box("Mat_Lot_Timber", -90, y - 4.5, 44, 90, y + 4.5, 47.5)
    for k in range(3):
        z = 56 + k * 10
        m.box("Mat_Lot_Timber", -90, -28, z, 90, -25, z + 8)
    return m


@asset
def SM_Lot_PicnicTable():
    m = Mesh("SM_Lot_PicnicTable")
    for k in range(5):
        m.box("Mat_Lot_Timber", -90, -40 + k * 16, 72, 90, -27 + k * 16, 76)
    for y in (-62, 62):
        m.box("Mat_Lot_Timber", -90, y - 12, 44, 90, y + 12, 47)
    for x in (-70, 70):
        m.seg("Mat_Lot_Timber", (x, -60, 0), (x, 0, 72), 4.0, n=4)
        m.seg("Mat_Lot_Timber", (x, 60, 0), (x, 0, 72), 4.0, n=4)
        m.box("Mat_Lot_Timber", x - 3, -75, 40, x + 3, 75, 44)
    return m


@asset
def SM_Lot_LitterBin():
    m = Mesh("SM_Lot_LitterBin")      # QLDC town-centre bin: oxblood body with a domed cap (matches the bollards)
    m.cyl("Mat_Lot_Oxblood", 0, 0, 0, 95, 28, n=14, cap=False)
    m.cyl("Mat_Lot_Oxblood", 0, 0, 95, 108, 30, n=14, r1=18)
    m.cyl("Mat_Lot_Oxblood", 0, 0, 108, 112, 18, n=14)
    m.box("Mat_Lot_Dark", 27.5, -12, 70, 29, 12, 88)
    return m


@asset
def SM_Lot_Bollard():
    m = Mesh("SM_Lot_Bollard")        # ~1 m oxblood domed bollard (Beach St / Rees St shared zone)
    m.cyl("Mat_Lot_Oxblood", 0, 0, -20, 85, 9, n=12, cap=False)
    m.cyl("Mat_Lot_Oxblood", 0, 0, 85, 98, 9, n=12, r1=4)
    m.cyl("Mat_Lot_Oxblood", 0, 0, 98, 100, 4, n=12, r1=0.5)
    m.cyl("Mat_Lot_Steel", 0, 0, 70, 73, 9.4, n=12, cap=False)
    return m


@asset
def SM_Lot_CycleStand():
    m = Mesh("SM_Lot_CycleStand")     # galvanised inverted-U hoop, 80 cm wide, 80 cm tall, in the X-Z plane
    pts = [(-40, 0, -10), (-40, 0, 62)] + [(-40 + 40 * (1 - math.cos(a)), 0, 62 + 18 * math.sin(a)) for a in [k * math.pi / 6 for k in range(1, 6)]] + [(40, 0, 62), (40, 0, -10)]
    for a, b in zip(pts[:-1], pts[1:]):
        m.seg("Mat_Lot_Galv", a, b, 2.4, n=6)
    return m


@asset
def SM_Lot_PostBox():
    m = Mesh("SM_Lot_PostBox")        # NZ Post box: red-orange pillar
    m.box("Mat_Lot_PostRed", -22, -22, 0, 22, 22, 115)
    m.box("Mat_Lot_PostRed", -25, -25, 115, 25, 25, 122)
    m.box("Mat_Lot_Dark", 22, -14, 92, 22.8, 14, 97)
    return m


@asset
def SM_Lot_PayMachine():
    m = Mesh("SM_Lot_PayMachine")
    m.box("Mat_Lot_Charcoal", -14, -20, 0, 14, 20, 150)
    m.box("Mat_Lot_Dark", 14, -14, 100, 14.6, 14, 135)
    m.box("Mat_Lot_Steel", -16, -24, 150, 18, 24, 160)
    m.quad("Mat_Lot_Dark", (-6, -22, 160), (18, -22, 160), (18, 22, 172), (-6, 22, 172))   # solar panel
    return m


@asset
def SM_Lot_BusShelter():
    m = Mesh("SM_Lot_BusShelter")     # 3.6 m steel and glass shelter, open side faces +X (the road)
    W, D, H = 360.0, 140.0, 245.0
    for x in (-W / 2, W / 2):
        for y in (-D / 2, D / 2 - 10):
            m.box("Mat_Lot_Charcoal", x - 4, y, 0, x + 4, y + 8, H)
    m.box("Mat_Lot_Charcoal", -W / 2 - 20, -D / 2 - 15, H, W / 2 + 20, D / 2 + 25, H + 12)
    m.box("Mat_Lot_ShelterGlass", -W / 2, -D / 2 + 1, 12, W / 2, -D / 2 + 3, H - 10)
    for x in (-W / 2, W / 2):
        m.box("Mat_Lot_ShelterGlass", x - 1, -D / 2 + 8, 12, x + 1, D / 2 - 20, H - 10)
    m.box("Mat_Lot_Timber", -W / 2 + 30, -D / 2 + 10, 44, W / 2 - 30, -D / 2 + 45, 48)
    for x in (-100, 100):
        m.box("Mat_Lot_Charcoal", x - 3, -D / 2 + 15, 0, x + 3, -D / 2 + 40, 44)
    return m


@asset
def SM_Lot_BistroTable():
    m = Mesh("SM_Lot_BistroTable")
    m.cyl("Mat_Lot_Charcoal", 0, 0, 0, 2, 25, n=12)
    m.cyl("Mat_Lot_Charcoal", 0, 0, 2, 72, 2.5, n=8, cap=False)
    m.cyl("Mat_Lot_Steel", 0, 0, 72, 75, 35, n=16)
    return m


@asset
def SM_Lot_BistroChair():
    m = Mesh("SM_Lot_BistroChair")    # sitter faces +X
    for x in (-18, 18):
        for y in (-18, 18):
            m.seg("Mat_Lot_Charcoal", (x, y, 0), (x * 0.9, y * 0.9, 45), 1.2, n=4)
    m.box("Mat_Lot_Timber", -21, -21, 45, 21, 21, 48)
    for y in (-18, 18):
        m.seg("Mat_Lot_Charcoal", (-19, y, 45), (-23, y, 85), 1.2, n=4)
    m.box("Mat_Lot_Timber", -25, -20, 68, -21, 20, 84)
    return m


@asset
def SM_Lot_SandwichBoard():
    m = Mesh("SM_Lot_SandwichBoard")
    m.quad("Mat_Lot_Chalk", (12, -30, 0), (12, 30, 0), (2, 30, 95), (2, -30, 95))
    m.quad("Mat_Lot_Chalk", (-12, 30, 0), (-12, -30, 0), (-2, -30, 95), (-2, 30, 95))
    m.quad("Mat_Lot_Timber", (2, -30, 95), (2, 30, 95), (-2, 30, 95), (-2, -30, 95))
    return m


@asset
def SM_Lot_TrolleyShelter():
    m = Mesh("SM_Lot_TrolleyShelter")    # supermarket trolley bay: galvanised frame, curved roof sheet, 4 x 1.6 m
    for x in (-200, 0, 200):
        for y in (-80, 80):
            m.cyl("Mat_Lot_Galv", x, y, 0, 215, 3.0, n=8, cap=False)
    for y in (-80, 80):
        m.hcyl("Mat_Lot_Galv", -205, 205, y, 215, 3.0, n=8)
    for k in range(6):
        a0, a1 = math.pi * k / 6, math.pi * (k + 1) / 6
        p = lambda a, x: (x, -88 * math.cos(a), 215 + 25 * math.sin(a))
        m.quad("Mat_Lot_Charcoal", p(a0, -210), p(a0, 210), p(a1, 210), p(a1, -210))
    for y in (-30, 30):
        m.hcyl("Mat_Lot_Galv", -200, 200, y, 90, 2.5, n=6)
    return m


# ------------------------------------------------------------------------------------------- textures
def make_textures():
    from PIL import Image, ImageDraw, ImageFilter
    TEX.mkdir(parents=True, exist_ok=True)
    # chain-link mesh (masked): RGBA, 50 mm diamonds, 512 px = 1 m
    S = 512
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    step = 26
    for k in range(-S, 2 * S, step):
        d.line([(k, 0), (k + S, S)], fill=(150, 155, 158, 255), width=3)
        d.line([(k, S), (k + S, 0)], fill=(150, 155, 158, 255), width=3)
    im.save(TEX / "T_Lot_ChainLink.png")
    # concrete pavers 400 x 200 stretcher bond, charcoal-grey with joints; 1024 px = 2 m
    rnd = random.Random(3)
    S = 1024
    im = Image.new("RGB", (S, S), (70, 70, 70))
    nm = Image.new("RGB", (S, S), (128, 128, 255))
    d = ImageDraw.Draw(im)
    dn = ImageDraw.Draw(nm)
    ph, pw = 102, 204
    for r in range(S // ph + 1):
        off = (pw // 2) * (r % 2)
        for c in range(-1, S // pw + 2):
            x0, y0 = c * pw + off, r * ph
            g = rnd.randint(-10, 10)
            base = (96 + g, 94 + g, 90 + g)
            d.rectangle([x0 + 3, y0 + 3, x0 + pw - 3, y0 + ph - 3], fill=base)
            dn.rectangle([x0, y0, x0 + 3, y0 + ph], fill=(60, 128, 230))
            dn.rectangle([x0 + pw - 3, y0, x0 + pw, y0 + ph], fill=(196, 128, 230))
            dn.rectangle([x0, y0, x0 + pw, y0 + 3], fill=(128, 196, 230))
            dn.rectangle([x0, y0 + ph - 3, x0 + pw, y0 + ph], fill=(128, 60, 230))
    im = im.filter(ImageFilter.GaussianBlur(0.7))
    im.save(TEX / "T_Lot_Pavers_diff.png")
    nm.save(TEX / "T_Lot_Pavers_nor.png")
    # schist flagstones (path): irregular grey slabs, 1024 = 2 m
    im = Image.new("RGB", (S, S), (80, 78, 72))
    d = ImageDraw.Draw(im)
    for _ in range(90):
        cx, cy = rnd.randint(0, S), rnd.randint(0, S)
        rr = rnd.randint(60, 140)
        pts = [(cx + rr * math.cos(a) * rnd.uniform(0.7, 1.1), cy + rr * math.sin(a) * rnd.uniform(0.7, 1.1)) for a in [k * math.pi / 3 for k in range(6)]]
        g = rnd.randint(-14, 14)
        d.polygon(pts, fill=(146 + g, 146 + g, 150 + g), outline=(70, 68, 64))
    im.filter(ImageFilter.GaussianBlur(0.8)).save(TEX / "T_Lot_Flagstone_diff.png")


def main():
    MESH.mkdir(parents=True, exist_ok=True)
    man = {}
    for name, fn in ASSETS.items():
        m = fn()
        n = m.write()
        man[name] = {"tris": n, "materials": list(m.g.keys())}
    make_textures()
    json.dump(man, open(OUT / "manifest.json", "w"), indent=1)
    print(f"{len(man)} meshes, {sum(v['tris'] for v in man.values())} tris total")
    for k, v in man.items():
        print(f"  {k:36s} {v['tris']:6d}  {','.join(v['materials'])}")


if __name__ == "__main__":
    main()
