#!/usr/bin/env python3
"""Reference render of the REAL terrain (LiDAR 2 m inside the extent, 8 m DEM outside, real water levels) from a
camera pose, with a column ray-march (voxel-space) renderer: hillshade by slope, distance haze, water where the
real water surface is above ground. Used beside game captures where no photograph exists, and to check the game
skyline independently of the engine.
  dem_view.py <x_cm> <y_cm> <z_cm> <compass_heading_deg> <pitch_deg> <hfov_deg> <out.png> [W H]
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "real_data"))
import numpy as np
from PIL import Image

from geo_common import FAR, TER, HX, HY
import build_terrain as BT

R_EFF = 6371000.0 / (1 - 0.13)


def render(x, y, z_m, heading, pitch, hfov, W=960, H=540, max_m=40000.0):
    info = json.loads((FAR / "far_dem8.json").read_text())
    far = np.load(FAR / "far_dem8.npy", mmap_mode="r")
    base = np.load(TER / "terrain_surface_2m.npy", mmap_mode="r")
    lvl = np.load(TER / "water_level_2m.npy", mmap_mode="r")
    f = (W / 2) / math.tan(math.radians(hfov / 2))
    cols = np.arange(W)
    az = np.radians(heading + np.degrees(np.arctan((cols - W / 2) / f)))
    sa, ca = np.sin(az), np.cos(az)
    img = np.zeros((H, W, 3), np.float32)
    ymax = np.full(W, H, np.int32)  # lowest row still empty (rows above are filled from the bottom up)
    d = np.concatenate([np.arange(3, 300, 0.75), np.arange(300, 2000, 3.0), np.arange(2000, max_m, 12.0)])
    sun = np.array([0.45, -0.55, 0.70]); sun /= np.linalg.norm(sun)
    res = info["res_m"]
    for k in range(len(d) - 1):
        dd = d[k]
        step = d[k + 1] - dd
        px = x + sa * dd * 100; py = y - ca * dd * 100
        inside = (np.abs(px) < HX - 400) & (np.abs(py) < HY - 400)
        zz = np.empty(W); wz = np.full(W, np.nan); nx = np.zeros(W); ny = np.zeros(W)
        if inside.any():
            fi = (px[inside] + HX) / BT.SXN; fj = (py[inside] + HY) / BT.SYN
            i0, j0 = fi.astype(int), fj.astype(int)
            z00 = base[j0, i0]; z10 = base[j0, i0 + 1]; z01 = base[j0 + 1, i0]
            zz[inside] = z00
            nx[inside] = -(z10 - z00) / (BT.SXN / 100); ny[inside] = -(z01 - z00) / (BT.SYN / 100)
            wz[inside] = lvl[j0, i0]
        if (~inside).any():
            c = ((px[~inside] / 100) - info["x0_m"]) / res; r = (info["y0_north_m"] + py[~inside] / 100) / res
            ok = (c >= 0) & (c < far.shape[1] - 2) & (r >= 0) & (r < far.shape[0] - 2)
            z0 = np.full(c.shape, -1e4); zx = z0.copy(); zy = z0.copy()
            ci, ri = c[ok].astype(int), r[ok].astype(int)
            z0[ok] = far[ri, ci]; zx[ok] = far[ri, ci + 1]; zy[ok] = far[ri + 1, ci]
            zz[~inside] = z0
            nx[~inside] = -(zx - z0) / res; ny[~inside] = (zy - z0) / res * -1.0
            w = np.where((z0 > 300) & (z0 < 309.5) & (np.abs(zx - z0) < 0.05) & (np.abs(zy - z0) < 0.05), 309.35, np.nan)
            wz[~inside] = w
        water = np.isfinite(wz) & (wz >= zz - 0.05)
        top = np.where(water, wz, zz)
        drop = dd * dd / (2 * R_EFF)
        el = np.degrees(np.arctan2(top - drop - z_m, dd)) - pitch
        row = np.clip((H / 2 - f * np.tan(np.radians(el))).astype(np.int32), 0, H)
        nrm = np.stack([nx, -ny, np.ones(W)], 1)  # (east, north, up)
        nrm /= np.linalg.norm(nrm, axis=1, keepdims=True)
        lam = np.clip(nrm @ sun, 0, 1) * 0.75 + 0.25
        slope = np.degrees(np.arccos(np.clip(nrm[:, 2], -1, 1)))
        base_col = np.where((slope > 38)[:, None], np.array([0.42, 0.40, 0.37]), np.array([0.55, 0.50, 0.33]))
        base_col = np.where((top > 1900)[:, None] & (slope < 35)[:, None], np.array([0.85, 0.86, 0.9]), base_col)
        col = base_col * lam[:, None]
        col = np.where(water[:, None], np.array([0.16, 0.30, 0.48]), col)
        haze = 1 - np.exp(-dd / 25000.0)
        col = col * (1 - haze) + np.array([0.70, 0.78, 0.88]) * haze
        for cidx in np.nonzero(row < ymax)[0]:
            img[row[cidx]:ymax[cidx], cidx] = col[cidx]
        ymax = np.minimum(ymax, row)
    sky = np.linspace(0.55, 0.85, H)[:, None, None] * np.array([0.75, 0.85, 1.0])
    filled = np.arange(H)[:, None] >= ymax[None, :]
    img = np.where(filled[..., None], img, sky)
    return Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8))


if __name__ == "__main__":
    a = sys.argv[1:]
    W, H = (int(a[7]), int(a[8])) if len(a) > 8 else (960, 540)
    render(float(a[0]), float(a[1]), float(a[2]) / 100, float(a[3]), float(a[4]), float(a[5]), W, H).save(a[6])
