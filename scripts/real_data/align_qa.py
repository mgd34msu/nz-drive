#!/usr/bin/env python3
"""Quantitative alignment QA: game road centrelines vs the visible road in the aerial imagery.

The game road network is the fixed frame; this only MEASURES how far the imagery's visible road centre is from it.
Samples (default 300) are spread over roads_engineered.json (the 145 roads the game builds) with >= 250 m spacing,
plus 100 over the rest of the project's OSM ways (data/cache/osm/queenstown_roads.json).
At each sample a 60 x 60 m window of the native imagery (2026 0.1 m read at 0.2 m; 2017-19 0.3 m where 2026 is
absent) is warped into the game frame, 15 m of road is averaged into one cross-profile (0.2 m bins, +-14 m), and a
box of free width (0.6..1.6 x the game width) is fitted to an "asphalt-likeness" profile (grey, unsaturated, not
green). The fitted box centre minus the game centreline is the lateral offset (+ = to the road's left).
Low-contrast fits (trees, shadows, bridges, gravel roads) are rejected and counted.

Outputs: data/real/qa/alignment_offsets.csv, alignment_stats.json, qa/a_alignment_worst_cases.jpg
Light job: run via scripts/real_data/light.sh.
"""
from __future__ import annotations

import csv
import json
import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import warnings
warnings.filterwarnings("ignore")

import numpy as np
from affine import Affine
from PIL import Image, ImageDraw
from scipy.ndimage import map_coordinates, uniform_filter1d

from common import REPO, REAL, QA, NZDATA, HX, HY, latlon_to_game_cm, game_cm_to_latlon
from rasterops import load_index, mosaic, Resampling

RES = 0.2
HALF = 30.0  # m, window half size
PRIMARY = "otago__queenstown_2026_0.1m__rgb__2193"
FILL = "otago__otago_2017-2019_0.3m__rgb__2193"


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def roads():
    eng = json.loads((NZDATA / "roads_engineered.json").read_text())["roads"]
    ue5 = {r["id"]: r for r in json.loads((NZDATA / "roads_ue5.json").read_text())}
    osm = json.loads((REPO / "data/cache/osm/queenstown_roads.json").read_text())["elements"]
    # one-way ways are halves of divided roads / roundabouts: the visible "road" there is not centred on them
    eng_r = [{"name": r.get("name"), "kind": r.get("kind"), "w": r.get("width_cm", 700) / 100,
              "xy": np.array([[p[0], p[1]] for p in r["points_cm"]]) / 100.0, "bridge": r.get("bridge") or r.get("oneway"),
              "set": "engineered"} for r in eng]
    st = []
    for e in osm:
        g = e.get("geometry") or []
        if len(g) < 2:
            continue
        hw = e["tags"].get("highway")
        if hw in ("trunk", "secondary", "tertiary", "secondary_link", "tertiary_link") or hw == "track":
            continue  # main roads are covered by the engineered set; tracks are unsealed
        xs, ys = latlon_to_game_cm(np.array([p["lat"] for p in g]), np.array([p["lon"] for p in g]))
        st.append({"name": e["tags"].get("name") or hw, "kind": hw, "w": (ue5[e["id"]]["width_cm"] if e["id"] in ue5 else 580) / 100,
                   "xy": np.c_[xs, ys] / 100.0, "bridge": e["tags"].get("bridge") == "yes" or e["tags"].get("oneway") == "yes",
                   "set": "osm_street",
                   "surface": e["tags"].get("surface")})
    return eng_r, st


def sample_points(rs, n, spacing, rng):
    cands = []
    for ri, r in enumerate(rs):
        if r.get("bridge") or r.get("surface") in ("unpaved", "gravel", "dirt", "compacted", "fine_gravel", "ground"):
            continue
        xy = r["xy"]
        seg = np.hypot(*np.diff(xy, axis=0).T)
        cum = np.r_[0, np.cumsum(seg)]
        L = cum[-1]
        if L < 60:
            continue
        for s in np.arange(30, L - 30, 50.0):
            i = min(len(seg) - 1, int(np.searchsorted(cum, s) - 1))
            t = (s - cum[i]) / max(seg[i], 1e-6)
            p = xy[i] + t * (xy[i + 1] - xy[i])
            # tangent from +-7.5 m
            def at(ss):
                ss = min(max(ss, 0), L)
                k = min(len(seg) - 1, int(np.searchsorted(cum, ss) - 1))
                tt = (ss - cum[k]) / max(seg[k], 1e-6)
                return xy[k] + tt * (xy[k + 1] - xy[k])
            a, b = at(s - 7.5), at(s + 7.5)
            tv = b - a
            # reject bends: tangent change over +-15 m
            a2, b2 = at(s - 15), at(s + 15)
            if np.linalg.norm(tv) < 1e-3:
                continue
            t1 = (at(s) - a2); t2 = (b2 - at(s))
            ang = abs(math.degrees(math.atan2(t1[0] * t2[1] - t1[1] * t2[0], t1 @ t2)))
            if ang > 12:
                continue
            if abs(p[0]) > HX / 100 - HALF or abs(p[1]) > HY / 100 - HALF:
                continue
            cands.append((ri, s, p, tv / np.linalg.norm(tv)))
    rng.shuffle(cands)
    chosen = []
    for c in cands:
        if all(np.hypot(*(c[2] - q[2])) >= spacing for q in chosen):
            chosen.append(c)
        if len(chosen) >= n:
            break
    return chosen


_IDX = {}


def window_rgb(cx, cy):
    """60x60 m window around game metres (cx, cy) at 0.2 m, axis-aligned in the game frame."""
    tr = Affine(RES, 0, cx - HALF, 0, -RES, -(cy - HALF))  # eqc metres: x = X, y = -Y
    N = int(2 * HALF / RES)
    for tag in (PRIMARY, FILL):
        if tag not in _IDX:
            _IDX[tag] = load_index(tag)
        la0, lo0 = game_cm_to_latlon((cx - HALF) * 100, (cy + HALF) * 100)
        la1, lo1 = game_cm_to_latlon((cx + HALF) * 100, (cy - HALF) * 100)
        its = [it for it in _IDX[tag]["items"] if not (it["bbox"][2] < lo0 or it["bbox"][0] > lo1 or
                                                     it["bbox"][3] < la0 or it["bbox"][1] > la1)]
        if not its:
            continue
        dst = np.zeros((3, N, N), np.uint8)
        filled = np.zeros((N, N), bool)
        mosaic(its, dst, filled, tr, RES, resampling=Resampling.average, workers=2, max_src_res=0.2, log=lambda *a: None)
        if filled.mean() > 0.95:
            return dst, tag
    return None, None


def fit(rgb, tdir, w_game):
    """Profile across the road through the window centre. Returns (offset_m, width_m, contrast, profile)."""
    N = rgb.shape[1]
    R, G, B = [c.astype(np.float32) for c in rgb]
    S = R + G + B + 1e-3
    lum = S / 3
    mx = np.maximum(np.maximum(R, G), B); mn = np.minimum(np.minimum(R, G), B)
    sat = (mx - mn) / (mx + 1e-3)
    exg = (2 * G - R - B) / S
    f = np.clip(1 - sat / 0.25, 0, 1) * (exg < 0.04) * ((lum > 35) & (lum < 210))   # grey, unsaturated, not green
    # sample along (t) and across (n) the road; t in image coords: (col, row) = (x east, y south)
    t = np.array([tdir[0], tdir[1]])
    nrm = np.array([-t[1], t[0]])  # rotated +90 deg in image coords
    a = np.arange(-7.5, 7.5 + 1e-6, RES)
    b = np.arange(-14, 14 + 1e-6, RES)
    A, Bm = np.meshgrid(a, b, indexing="ij")
    cc = N / 2 + (A * t[0] + Bm * nrm[0]) / RES
    rr = N / 2 + (A * t[1] + Bm * nrm[1]) / RES
    prof = map_coordinates(f, [rr, cc], order=1).mean(0)
    # painted centre-line marking (white or yellow), averaged along 15 m: the most precise road-centre evidence
    yellow = (R > 150) & (G > 130) & (B < 0.75 * G)
    white = (lum > 185) & (sat < 0.15)
    mk = map_coordinates((white | yellow).astype(np.float32), [rr, cc], order=1).mean(0)
    best = (-1, 0, 0)
    for w in np.arange(max(3.0, 0.75 * w_game), 1.35 * w_game + 1e-6, 0.2):
        for c in np.arange(-5, 5 + 1e-6, RES):
            inn = (b >= c - w / 2) & (b <= c + w / 2)
            fl = ((b >= c - w / 2 - 2.5) & (b < c - w / 2)) | ((b > c + w / 2) & (b <= c + w / 2 + 2.5))
            if inn.sum() < 5 or fl.sum() < 5:
                continue
            sc = prof[inn].mean() - prof[fl].mean()
            if sc > best[0] and prof[inn].mean() >= 0.4:
                best = (sc, c, w)
    # nrm in image coords (x east, y south) -> which side is "left of travel" for a driver
    # left-of-travel in game coords is the vector with cross(t, v) < 0  ->  v = (t_y, -t_x) = -nrm
    off_left = -best[1]
    # painted lines: local maxima of the marking profile within +-6 m that stand out from their surroundings
    mark = None
    from scipy.signal import find_peaks
    pk, _ = find_peaks(mk, height=0.12, prominence=0.08, distance=int(0.8 / RES))
    pos = []
    for k in pk:
        dd = 0.0
        if 0 < k < len(mk) - 1:
            y0, y1, y2 = mk[k - 1], mk[k], mk[k + 1]
            dd = 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2 + 1e-9)
        pos.append(b[k] + dd * RES)
    pos = [q for q in pos if abs(q) <= 6.5]
    # 1) edge-line pair: two lines whose separation is 0.75..1.4 x the game width -> centre = their midpoint
    pairs = [(abs((q2 - q1) - w_game), (q1 + q2) / 2) for i, q1 in enumerate(pos) for q2 in pos[i + 1:]
             if 0.75 * w_game <= (q2 - q1) <= 1.4 * w_game]
    if pairs:
        mark = -min(pairs)[1]
    else:
        # 2) a single centre line within +-2 m of the game centreline
        cen = [q for q in pos if abs(q) <= 2.0]
        if cen:
            mark = -min(cen, key=abs)
    return off_left, best[2], best[0], prof, nrm, mark


def main():
    n_eng = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    rng = np.random.default_rng(55)
    eng, st = roads()
    S = [(eng, c) for c in sample_points(eng, n_eng, 250.0, rng)] + [(st, c) for c in sample_points(st, 100, 250.0, rng)]
    log(f"{len(S)} samples")
    rows, thumbs = [], []
    for k, (rs, (ri, s, p, tv)) in enumerate(S):
        r = rs[ri]
        rgb, tag = window_rgb(p[0], p[1])
        if rgb is None:
            continue
        off_box, w, con, prof, nrm, mark = fit(rgb, tv, r["w"])
        off = mark if mark is not None else off_box
        la, lo = game_cm_to_latlon(p[0] * 100, p[1] * 100)
        # offset vector in metres east / north
        vx, vy = -nrm * off  # left-of-travel direction is -nrm
        ok = (mark is not None) or con >= 0.25
        rows.append({"set": r["set"], "road": r["name"], "kind": r["kind"], "x_cm": round(p[0] * 100), "y_cm": round(p[1] * 100),
                     "lat": round(float(la), 6), "lon": round(float(lo), 6), "offset_left_m": round(float(off), 2),
                     "offset_east_m": round(float(vx), 2), "offset_north_m": round(float(-vy), 2),
                     "method": "centre_marking" if mark is not None else "asphalt_box_fit",
                     "offset_box_fit_m": round(float(off_box), 2),
                     "fitted_width_m": round(float(w), 1), "game_width_m": r["w"], "contrast": round(float(con), 3),
                     "accepted": bool(ok), "imagery": "2026_0.1m" if tag == PRIMARY else "2017-2019_0.3m"})
        thumbs.append((rgb, tv, nrm, off, r, rows[-1]))
        if k % 10 == 0:
            log(f"  {k}/{len(S)}")
    acc = [r for r in rows if r["accepted"]]
    def stats(rr):
        if not rr:
            return None
        a = np.abs([r["offset_left_m"] for r in rr])
        return {"n": len(rr), "mean_abs_m": round(float(a.mean()), 2), "median_abs_m": round(float(np.median(a)), 2),
                "p95_abs_m": round(float(np.percentile(a, 95)), 2), "max_abs_m": round(float(a.max()), 2),
                "mean_east_m": round(float(np.mean([r["offset_east_m"] for r in rr])), 2),
                "mean_north_m": round(float(np.mean([r["offset_north_m"] for r in rr])), 2),
                "mean_width_diff_m": round(float(np.mean([r["fitted_width_m"] - r["game_width_m"] for r in rr])), 2)}
    out = {"samples": len(rows), "accepted": len(acc), "rejected_low_contrast": len(rows) - len(acc),
           "all_accepted": stats(acc), "engineered": stats([r for r in acc if r["set"] == "engineered"]),
           "osm_street": stats([r for r in acc if r["set"] == "osm_street"]),
           "by_imagery": {k: stats([r for r in acc if r["imagery"] == k]) for k in ("2026_0.1m", "2017-2019_0.3m")},
           "by_method": {k: stats([r for r in acc if r["method"] == k]) for k in ("centre_marking", "asphalt_box_fit")},
           "worst": sorted(acc, key=lambda r: -abs(r["offset_left_m"]))[:12],
           "method": __doc__.strip().splitlines()[3:9]}
    (QA / "alignment_stats.json").write_text(json.dumps(out, indent=1))
    with open(QA / "alignment_offsets.csv", "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        wr.writeheader(); wr.writerows(rows)
    # worst-case montage (game centreline red, fitted road centre cyan, fitted edges yellow)
    worst = sorted([t for t in thumbs if t[5]["accepted"]], key=lambda t: -abs(t[3]))[:12]
    tiles = []
    for rgb, tv, nrm, off, r, row in worst:
        im = Image.fromarray(np.moveaxis(rgb, 0, -1)).resize((300, 300), Image.LANCZOS)
        d = ImageDraw.Draw(im)
        c = np.array([150, 150]); sc = 300 / (2 * HALF)
        for o, col in ((0, (255, 0, 0)), (-off, (0, 255, 255))):  # -off: back into +nrm units
            p0 = c + (np.array(tv) * -25 + nrm * o) * sc; p1 = c + (np.array(tv) * 25 + nrm * o) * sc
            d.line([tuple(p0), tuple(p1)], fill=col, width=2)
        d.rectangle([0, 0, 300, 30], fill=(0, 0, 0))
        d.text((4, 2), f"{row['road'][:28]}\n{row['offset_left_m']:+.2f} m  {row['lat']:.5f},{row['lon']:.5f}", fill="white")
        tiles.append(im)
    if tiles:
        mont = Image.new("RGB", (300 * 4, 300 * ((len(tiles) + 3) // 4)), "white")
        for i, im in enumerate(tiles):
            mont.paste(im, ((i % 4) * 300, (i // 4) * 300))
        mont.save(QA / "a_alignment_worst_cases.jpg", quality=92)
    # typical cases: 12 random accepted samples
    rnd = [t for t in thumbs if t[5]["accepted"]]
    np.random.default_rng(1).shuffle(rnd)
    mont = Image.new("RGB", (1200, 900), "white")
    for i, (rgb, tv, nrm, off, r, row) in enumerate(rnd[:12]):
        im = Image.fromarray(np.moveaxis(rgb, 0, -1)).resize((300, 300), Image.LANCZOS)
        d = ImageDraw.Draw(im)
        c = np.array([150, 150]); sc = 300 / (2 * HALF)
        for o, col in ((0, (255, 0, 0)), (-off, (0, 255, 255))):
            p0 = c + (np.array(tv) * -25 + nrm * o) * sc; p1 = c + (np.array(tv) * 25 + nrm * o) * sc
            d.line([tuple(p0), tuple(p1)], fill=col, width=2)
        d.rectangle([0, 0, 300, 30], fill=(0, 0, 0))
        d.text((4, 2), f"{row['road'][:28]}\n{row['offset_left_m']:+.2f} m  {row['lat']:.5f},{row['lon']:.5f}", fill="white")
        mont.paste(im, ((i % 4) * 300, (i // 4) * 300))
    mont.save(QA / "a_alignment_random_cases.jpg", quality=92)
    log(json.dumps(out["all_accepted"]), json.dumps(out["engineered"]), json.dumps(out["osm_street"]))


if __name__ == "__main__":
    main()
