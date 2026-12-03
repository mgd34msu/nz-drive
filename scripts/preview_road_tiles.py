#!/usr/bin/env python3
"""Offline previews of road-network tiles on the carved terrain (roads agent self-check before any in-game capture).
Top-down: hillshaded terrain, seal / kerb / berm / footpath triangles coloured by material, and every kerb / berm /
footpath vertex coloured by its height above the terrain (blue = buried > 3 cm, red = above > 3 cm at an edge).
Oblique: a perspective software render of terrain + meshes from a chosen eye.

Usage: preview_road_tiles.py NAME CX CY [HALF_M] [--eye ex,ey,ez --look lx,ly,lz]
Writes data/work/roads/previews/NAME_topdown.png (and NAME_oblique.png with --eye)."""
import argparse
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import check_road_corridor_meshes as CC  # noqa: E402
import check_road_formation as CRF  # noqa: E402

NZDATA = os.path.join(ROOT, "ue5", "NZDrive", "Content", "NZData")
COL = {"RoadSurface": (70, 72, 76), "Kerb": (225, 225, 220), "Berm": (90, 140, 60), "Footpath": (190, 186, 175)}


def gather(cx, cy, half):
    reg = json.load(open(os.path.join(NZDATA, "roadnet_stages.json")))["stages"]
    out = []
    for stage, info in reg.items():
        tj = os.path.join(ROOT, info["dir"], "tiles.json")
        if not os.path.exists(tj):
            continue
        for t in json.load(open(tj))["tiles"]:
            b = t["bounds_cm"]
            if b[2] < cx - half or b[0] > cx + half or b[3] < cy - half or b[1] > cy + half:
                continue
            for mat, V, I in CC.load_glb(os.path.join(ROOT, info["dir"], "tiles", t["name"] + ".glb"), t["origin_cm"]):
                out.append((mat, V, I))
    return out


def topdown(name, T, cx, cy, half, px=1600):
    s = px / (2 * half)
    xs = np.linspace(cx - half, cx + half, px)
    ys = np.linspace(cy - half, cy + half, px)
    X, Y = np.meshgrid(xs, ys)
    Z = T.sample(X.ravel(), Y.ravel()).reshape(X.shape)
    gy, gx = np.gradient(Z, ys, xs)
    shade = np.clip(0.55 + 0.45 * (-gx * 0.6 - gy * 0.6 + 1.0) / np.sqrt(gx * gx + gy * gy + 1.0) - 0.45, 0.15, 1.0)
    img = Image.fromarray((np.stack([shade * 150, shade * 160, shade * 120], -1)).astype(np.uint8))
    d = ImageDraw.Draw(img)
    meshes = gather(cx, cy, half)
    order = {"RoadSurface": 0, "Berm": 1, "Footpath": 2, "Kerb": 3}
    for mat, V, I in sorted(meshes, key=lambda m: order.get(next((k for k in COL if m[0].startswith(k)), "RoadSurface"), 0)):
        key = next((k for k in COL if mat.startswith(k)), None)
        if key is None:
            continue
        P = np.column_stack([(V[:, 0] - (cx - half)) * s, (V[:, 1] - (cy - half)) * s])
        for tri in I:
            d.polygon([tuple(P[k]) for k in tri], fill=COL[key])
    for mat, V, I in meshes:
        key = next((k for k in ("Kerb", "Berm", "Footpath") if mat.startswith(k)), None)
        if key is None:
            continue
        dz = V[:, 2] - T.sample(V[:, 0], V[:, 1])
        P = np.column_stack([(V[:, 0] - (cx - half)) * s, (V[:, 1] - (cy - half)) * s])
        for (u, v), q in zip(P, dz):
            if q < -3.0:
                d.ellipse([u - 2, v - 2, u + 2, v + 2], fill=(40, 80, 255))
            elif q > 35.0:
                d.ellipse([u - 2, v - 2, u + 2, v + 2], fill=(255, 40, 40))
    d.text((8, 8), f"{name}  {2 * half / 100:.0f} m  N up = -Y   blue: path/kerb/berm vertex > 3 cm under terrain   red: > 35 cm above",
           fill=(255, 255, 255))
    os.makedirs(os.path.join(ROOT, "data", "work", "roads", "previews"), exist_ok=True)
    p = os.path.join(ROOT, "data", "work", "roads", "previews", f"{name}_topdown.png")
    img.save(p)
    return p


def oblique(name, T, cx, cy, half, eye, look, W=1600, H=900, fov=70.0):
    eye, look = np.array(eye, float), np.array(look, float)
    fwd = look - eye
    fwd /= np.linalg.norm(fwd)
    right = np.cross(fwd, [0, 0, 1.0])
    right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    f = (W / 2) / np.tan(np.radians(fov / 2))
    zbuf = np.full((H, W), np.inf)
    img = np.zeros((H, W, 3))
    img[:] = (170, 200, 230)
    light = np.array([0.4, -0.5, 0.75])
    light /= np.linalg.norm(light)

    def draw(V, I, col):
        rel = V - eye
        cz = rel @ fwd
        sx = W / 2 + f * (rel @ right) / np.maximum(cz, 1e-3)
        sy = H / 2 - f * (rel @ up) / np.maximum(cz, 1e-3)
        for tri in I:
            if (cz[tri] < 50).any():
                continue
            a, b, c = V[tri]
            n = np.cross(b - a, c - a)
            nn = np.linalg.norm(n)
            if nn < 1e-9:
                continue
            n /= nn
            if n[2] < 0:
                n = -n
            shade = 0.35 + 0.65 * max(0.0, float(n @ light))
            xs, ys, zs = sx[tri], sy[tri], cz[tri]
            x0, x1 = int(max(0, np.floor(xs.min()))), int(min(W - 1, np.ceil(xs.max())))
            y0, y1 = int(max(0, np.floor(ys.min()))), int(min(H - 1, np.ceil(ys.max())))
            if x1 < x0 or y1 < y0 or (x1 - x0) * (y1 - y0) > 400000:
                continue
            PX, PY = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
            den = (ys[1] - ys[2]) * (xs[0] - xs[2]) + (xs[2] - xs[1]) * (ys[0] - ys[2])
            if abs(den) < 1e-9:
                continue
            l0 = ((ys[1] - ys[2]) * (PX - xs[2]) + (xs[2] - xs[1]) * (PY - ys[2])) / den
            l1 = ((ys[2] - ys[0]) * (PX - xs[2]) + (xs[0] - xs[2]) * (PY - ys[2])) / den
            l2 = 1 - l0 - l1
            m = (l0 >= 0) & (l1 >= 0) & (l2 >= 0)
            if not m.any():
                continue
            depth = 1.0 / (l0 / zs[0] + l1 / zs[1] + l2 / zs[2])
            zb = zbuf[y0:y1 + 1, x0:x1 + 1]
            vis = m & (depth < zb - 0.5)
            zb[vis] = depth[vis]
            img[y0:y1 + 1, x0:x1 + 1][vis] = np.array(col) * shade

    # terrain grid at its own resolution around the window
    step = 201.0
    xs = np.arange(cx - half, cx + half, step)
    ys = np.arange(cy - half, cy + half, step)
    X, Y = np.meshgrid(xs, ys)
    Z = T.sample(X.ravel(), Y.ravel()).reshape(X.shape)
    V = np.column_stack([X.ravel(), Y.ravel(), Z.ravel()])
    nx_ = len(xs)
    I = []
    for j in range(len(ys) - 1):
        for i in range(nx_ - 1):
            a = j * nx_ + i
            I += [[a, a + 1, a + nx_ + 1], [a, a + nx_ + 1, a + nx_]]
    draw(V, np.array(I), (120, 135, 80))
    for mat, Vm, Im in gather(cx, cy, half):
        key = next((k for k in COL if mat.startswith(k)), "RoadSurface")
        draw(Vm, Im, COL[key])
    p = os.path.join(ROOT, "data", "work", "roads", "previews", f"{name}_oblique.png")
    Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).save(p)
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("cx", type=float)
    ap.add_argument("cy", type=float)
    ap.add_argument("half_m", type=float, nargs="?", default=100.0)
    ap.add_argument("--eye")
    ap.add_argument("--look")
    ap.add_argument("--manifest", default=os.path.join(NZDATA, "map_manifest_terrain2m_carved.json"))
    ap.add_argument("--heightmap")
    a = ap.parse_args()
    T = CRF.Terrain(a.manifest, a.heightmap)
    print(topdown(a.name, T, a.cx, a.cy, a.half_m * 100.0))
    if a.eye:
        print(oblique(a.name, T, a.cx, a.cy, a.half_m * 100.0, [float(v) for v in a.eye.split(",")], [float(v) for v in a.look.split(",")]))


if __name__ == "__main__":
    main()
