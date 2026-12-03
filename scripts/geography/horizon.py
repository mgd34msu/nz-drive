#!/usr/bin/env python3
"""Real skyline (elevation angle vs azimuth) seen from a point, from the far 8 m DEM + the 2 m base terrain.

Used to (1) find the heading of reference photographs (match their skyline) and (2) overlay the true skyline on
game captures. Earth curvature and standard refraction (k = 0.13) are included.
  horizon.py pano <lat> <lon> <eye_m_above_ground> <out.png>     360 deg labelled strip
  as module: skyline(x_cm, y_cm, eye_z_m, az_deg_array) -> elevation angles (deg)
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "real_data"))
import numpy as np
from scipy.ndimage import map_coordinates

from geo_common import FAR, TER, HX, HY, latlon_to_game_cm
import build_terrain as BT

R_EFF = 6371000.0 / (1 - 0.13)
_far = None
_base = None


def _load():
    global _far, _base
    if _far is None:
        info = json.loads((FAR / "far_dem8.json").read_text())
        _far = (np.load(FAR / "far_dem8.npy", mmap_mode="r"), info)
        _base = np.load(TER / "terrain_surface_2m.npy", mmap_mode="r")
    return _far, _base


def ground(x_cm, y_cm):
    (far, info), base = _load()
    if abs(x_cm) < HX - 500 and abs(y_cm) < HY - 500:
        i = (x_cm + HX) / BT.SXN; j = (y_cm + HY) / BT.SYN
        i0, j0 = int(i), int(j)
        blk = np.asarray(base[j0:j0 + 2, i0:i0 + 2], np.float64)
        return float(map_coordinates(blk, [[j - j0], [i - i0]], order=1)[0])
    c = (x_cm / 100 - info["x0_m"]) / info["res_m"] - 0.5
    r = (info["y0_north_m"] + y_cm / 100) / info["res_m"] - 0.5
    return float(map_coordinates(np.asarray(far[int(r) - 1:int(r) + 3, int(c) - 1:int(c) + 3], np.float64), [[r - int(r) + 1], [c - int(c) + 1]], order=1)[0])


def skyline(x_cm, y_cm, eye_z_m, az_deg, max_m=40000.0):
    (far, info), base = _load()
    farA = np.asarray(far)  # memmap view
    res = info["res_m"]
    d = np.concatenate([np.arange(5, 400, 2.0), np.arange(400, 3000, 6.0), np.arange(3000, max_m, 16.0)])
    out = np.full(len(az_deg), -90.0)
    for k, az in enumerate(az_deg):
        a = math.radians(az)  # 0 = north, clockwise; game +Y is south
        px = x_cm + np.sin(a) * d * 100
        py = y_cm - np.cos(a) * d * 100
        z = np.empty(len(d))
        inside = (np.abs(px) < HX - 300) & (np.abs(py) < HY - 300)
        if inside.any():
            fi = (px[inside] + HX) / BT.SXN; fj = (py[inside] + HY) / BT.SYN
            z[inside] = base[fj.astype(int), fi.astype(int)]
        if (~inside).any():
            c = ((px[~inside] / 100) - info["x0_m"]) / res
            r = (info["y0_north_m"] + py[~inside] / 100) / res
            ok = (c >= 0) & (c < farA.shape[1] - 1) & (r >= 0) & (r < farA.shape[0] - 1)
            zz = np.full(c.shape, -1e4)
            zz[ok] = farA[r[ok].astype(int), c[ok].astype(int)]
            z[~inside] = zz
        drop = d * d / (2 * R_EFF)
        ang = np.degrees(np.arctan2(z - drop - eye_z_m, d))
        out[k] = ang.max()
    return out


PEAKS = [("Remarkables", -45.0714, 168.8078), ("Cecil Pk", -45.1216, 168.6330), ("Walter Pk", -45.1286, 168.5598),
         ("Coronet Pk", -44.9158, 168.7396), ("Ben Lomond", -45.0062, 168.6157), ("Bowen Pk", -44.9963, 168.6395),
         ("Queenstown Hill", -45.0088, 168.6925), ("Peninsula Hill", -45.0408, 168.7252), ("Ferry Hill", -44.9941, 168.7440),
         ("Slope Hill", -44.9841, 168.7830), ("Morven Hill", -44.9914, 168.8262), ("Ben Cruachan", -45.0464, 168.8664),
         ("Mt Dewar", -44.9417, 168.6875), ("Mt Beetham", -44.9503, 168.8647), ("Double Cone", -45.0632, 168.8015)]


def pano(lat, lon, eye_h, out, step=0.25):
    from PIL import Image, ImageDraw
    x, y = (float(v) for v in latlon_to_game_cm(lat, lon))
    g = ground(x, y)
    az = np.arange(0, 360, step)
    el = skyline(x, y, g + eye_h, az)
    W, H = len(az), 400
    img = Image.new("RGB", (W, H), (150, 190, 235)); d = ImageDraw.Draw(img)
    e0 = -5.0; s = H / 30.0
    for i, e in enumerate(el):
        yy = H - (e - e0) * s
        d.line([(i, yy), (i, H)], fill=(90, 100, 80))
    for k in range(0, 360, 30):
        d.line([(k / step, 0), (k / step, 12)], fill=0); d.text((k / step + 2, 2), str(k), fill=0)
    for nm, la, lo in PEAKS:
        px, py = (float(v) for v in latlon_to_game_cm(la, lo))
        bz = math.degrees(math.atan2(px - x, -(py - y))) % 360
        dist = math.hypot(px - x, py - y) / 100
        i = bz / step
        d.line([(i, 20), (i, 60)], fill=(200, 0, 0)); d.text((i + 2, 22), f"{nm} {dist / 1000:.1f}km", fill=(160, 0, 0))
    img.save(out)
    return x, y, g


if __name__ == "__main__":
    if sys.argv[1] == "pano":
        print(pano(float(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4]), sys.argv[5]))
