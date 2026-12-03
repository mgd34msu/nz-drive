#!/usr/bin/env python3
"""Find the camera heading, horizontal FOV and pitch of a reference photograph by matching its skyline to the real
DEM skyline from the photo's GPS position (horizon.py). Writes data/work/geography/ref/match.json.

Photo skyline: per column, the first non-sky pixel below the top (sky = blue-dominant or bright low-saturation,
connected to the top edge). Fit: elevation(col) = atan((cy - row) / f_px) + pitch, compared with DEM skyline at
azimuth heading + atan((col - cx) / f_px); robust cost = median |diff| over columns.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
from PIL import Image

import horizon
from geo_common import WORK, latlon_to_game_cm

REF = WORK / "ref"


def photo_skyline(path, ncol=240):
    im = Image.open(path).convert("RGB")
    W0, H0 = im.size
    s = 480.0 / H0
    im = im.resize((int(W0 * s), 480))
    a = np.asarray(im, np.float32)
    R, G, B = a[..., 0], a[..., 1], a[..., 2]
    mx = a.max(-1); mn = a.min(-1); sat = (mx - mn) / (mx + 1)
    sky = ((B > R + 12) & (B > 110)) | ((mx > 185) & (sat < 0.18))
    H, W = sky.shape
    cols = np.linspace(0, W - 1, ncol).astype(int)
    rows = np.full(ncol, np.nan)
    for k, c in enumerate(cols):
        col = sky[:, c]
        if not col[0]:
            continue
        nz = np.nonzero(~col)[0]
        if len(nz):
            rows[k] = nz[0]
    return cols, rows, W, H


def fit(path, lat, lon, eye_z=None, eye_h=1.6):
    x, y = (float(v) for v in latlon_to_game_cm(lat, lon))
    g = horizon.ground(x, y)
    ez = eye_z if eye_z is not None else g + eye_h
    az = np.arange(0, 360, 0.25)
    el = horizon.skyline(x, y, ez, az)
    cols, rows, W, H = photo_skyline(path)
    ok = np.isfinite(rows)
    best = (1e9,)
    for fov in np.arange(38, 78, 2.0):
        fpx = (W / 2) / math.tan(math.radians(fov / 2))
        azoff = np.degrees(np.arctan((cols[ok] - W / 2) / fpx))
        pel = np.degrees(np.arctan((H / 2 - rows[ok]) / fpx))
        for hd in np.arange(0, 360, 0.5):
            dem = np.interp((hd + azoff) % 360, az, el, period=360)
            dd = pel - dem
            pitch = float(np.clip(-np.median(dd), -4.0, 4.0))
            cost = np.median(np.abs(dd + pitch))
            if cost < best[0]:
                best = (cost, hd, fov, pitch)
    return {"cost_deg": round(float(best[0]), 3), "heading": float(best[1]), "hfov": float(best[2]), "pitch": round(float(best[3]), 2),
            "x": x, "y": y, "eye_z_m": round(ez, 2), "sky_cols_pct": round(float(ok.mean() * 100), 1)}


if __name__ == "__main__":
    refs = json.loads((REF / "refs.json").read_text())
    eyez = {4: 374.6 + 1.6, 7: 318.8 + 1.6, 8: 318.8 + 1.6, 9: 318.8 + 1.6, 10: 323.2 + 1.6, 11: 323.2 + 1.6, 3: None}
    sel = [int(a) for a in sys.argv[1:]] or [0, 2, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 16]
    out = json.loads((REF / "match.json").read_text()) if (REF / "match.json").exists() else {}
    for i in sel:
        r = refs[i]
        m = fit(r["file"], float(r["lat"]), float(r["lon"]), eyez.get(i))
        m.update({"title": r["title"], "file": r["file"], "license": r["license"], "page": r["page"]})
        out[str(i)] = m
        print(i, m)
    (REF / "match.json").write_text(json.dumps(out, indent=1))
