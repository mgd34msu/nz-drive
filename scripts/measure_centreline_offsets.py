#!/usr/bin/env python3
"""Lateral offset between each game road centreline and the surveyed road centre.

Surveyed centre = the council RAMM carriageway centreline (data/real/vectors/qldc/carriageways_game.geojson, same road
name, within 15 m) where one exists, otherwise the centre of the road bench in the LiDAR 1 m DEM (the offset, within
+-4 m, at which a road-width window of the cross-section is best fitted by a plane).

Writes data/work/roads/centreline_offset.json: per road {id, name, class, engineered, method, n, mean_m, p95_m, max_m,
signed_mean_m} (signed: + = surveyed centre lies LEFT of the game centreline, relative to the point order) plus the
per-sample offsets used by build_road_network.py --centrelines surveyed.
Light: memory-mapped DEM, ~1 GB peak.
"""
import json
import math
import os
import sys

import numpy as np
from shapely import STRtree
from shapely.geometry import LineString, Point

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_road_network as B  # noqa: E402

DEM = os.path.join(ROOT, "data", "real", "cache", "lidar", "lidar_dem_1m.npy")
X0, Y0 = -944692.56, -612257.184
DX, DY = 99.999212, 100.001173
STEP = 1000.0


def dem_sample(dem, x, y):
    c = (np.asarray(x) - X0) / DX - 0.5
    r = (np.asarray(y) - Y0) / DY - 0.5
    c0 = np.clip(np.floor(c).astype(int), 0, dem.shape[1] - 2)
    r0 = np.clip(np.floor(r).astype(int), 0, dem.shape[0] - 2)
    tx, ty = np.clip(c - c0, 0, 1), np.clip(r - r0, 0, 1)
    z = lambda rr, cc: np.asarray(dem[rr, cc], dtype=np.float64)
    return (z(r0, c0) * (1 - tx) + z(r0, c0 + 1) * tx) * (1 - ty) + (z(r0 + 1, c0) * (1 - tx) + z(r0 + 1, c0 + 1) * tx) * ty


def main():
    manifest = json.load(open(os.path.join(B.NZDATA, "map_manifest.json")))
    roads = B.build_roads(manifest, None)
    rep = {}
    B.apply_council_widths(roads, rep)
    if hasattr(B, "apply_measured_widths"):
        B.apply_measured_widths(roads, rep)
    kc = json.load(open(os.path.join(B.QLDC, "kerb_channel_game.geojson")))["features"]
    kerbs = [LineString(f["geometry"]["coordinates"]) for f in kc if f["geometry"] and f["geometry"]["type"] == "LineString"
             and "kerb" in str(f["properties"].get("road_channel_type", "")).lower()]
    ktree = STRtree(kerbs)
    cw = json.load(open(os.path.join(B.QLDC, "carriageways_game.geojson")))["features"]
    secs = [(B.norm_name(f["properties"].get("road_id")), LineString(f["geometry"]["coordinates"]))
            for f in cw if f["geometry"] and f["geometry"]["type"] == "LineString"]
    tree = STRtree([s[1] for s in secs])
    dem = np.load(DEM, mmap_mode="r")
    out = []
    for r in roads:
        pts = r.pts[:, :2]
        ls = LineString(pts if not r.closed else np.vstack([pts, pts[:1]]))
        L = ls.length
        if L < 50.0:
            continue
        s = np.arange(0.0, L, STEP) + min(STEP * 0.5, L * 0.5)
        P = [ls.interpolate(v) for v in s]
        nm = B.norm_name(r.name)
        offs, method = [], "kerb"
        reach = max(r.half, 300.0) + 500.0
        for v, p in zip(s, P):
            q = ls.interpolate(min(L, v + 100.0))
            q0 = ls.interpolate(max(0.0, v - 100.0))
            dx, dy = q.x - q0.x, q.y - q0.y
            ln = math.hypot(dx, dy) or 1.0
            lx, ly = dy / ln, -dx / ln
            probe = LineString([(p.x - lx * reach, p.y - ly * reach), (p.x + lx * reach, p.y + ly * reach)])
            tl, tr = None, None
            for k in ktree.query(probe, predicate="intersects"):
                g = kerbs[k].intersection(probe)
                for gp in (g.geoms if hasattr(g, "geoms") else [g]):
                    if gp.geom_type != "Point":
                        continue
                    t = (gp.x - p.x) * lx + (gp.y - p.y) * ly
                    if t >= 0 and (tl is None or t < tl):
                        tl = t
                    if t < 0 and (tr is None or -t < tr):
                        tr = -t
            best = None
            exp = 2.0 * max(r.half, 280.0)
            if tl is not None and tr is not None and 0.75 * exp <= tl + tr <= 1.45 * exp + 150.0 and min(tl, tr) >= 150.0:
                best = (tl - tr) / 200.0
            offs.append(best)
        if sum(o is not None for o in offs) < 0.5 * len(offs):
            method = "lidar_bench"
            # Bench = the pair of slope breaks (formation edges) one road width apart: centre between them.
            # Flat ground without clear breaks is inconclusive (None), never a forced guess.
            hw = max(250.0, r.half)
            ts = np.arange(-hw - 450.0, hw + 451.0, 25.0)
            offs = []
            for v, p in zip(s, P):
                q = ls.interpolate(min(L, v + 100.0))
                q0 = ls.interpolate(max(0.0, v - 100.0))
                dx, dy = q.x - q0.x, q.y - q0.y
                ln = math.hypot(dx, dy) or 1.0
                lx, ly = dy / ln, -dx / ln
                z = dem_sample(dem, p.x + lx * ts, p.y + ly * ts)
                if np.isnan(z).any():
                    offs.append(None)
                    continue
                zs = np.convolve(z, np.ones(5) / 5.0, mode="same")
                d2 = np.abs(np.convolve(zs, [1.0, -2.0, 1.0], mode="same"))
                d2[:4] = 0.0
                d2[-4:] = 0.0
                base = np.median(d2[4:-4]) + 1e-3
                best, bo = 0.0, None
                for o in np.arange(-350.0, 351.0, 25.0):
                    def peak(t):
                        m = np.abs(ts - t) <= 50.0
                        return float(d2[m].max()) if m.any() else 0.0
                    sc = min(peak(o - hw), peak(o + hw)) / base
                    if sc > best:
                        best, bo = sc, o
                offs.append(bo / 100.0 if (bo is not None and best >= 6.0) else None)
        vals = np.array([o for o in offs if o is not None])
        if len(vals) == 0:
            continue
        out.append({"id": int(r.rid), "name": r.name, "class": r.cls, "engineered": bool(r.engineered), "method": method,
                    "n": int(len(vals)), "mean_m": round(float(np.mean(np.abs(vals))), 2),
                    "p95_m": round(float(np.percentile(np.abs(vals), 95)), 2), "max_m": round(float(np.max(np.abs(vals))), 2),
                    "signed_mean_m": round(float(np.mean(vals)), 2),
                    "samples": [[round(float(v) / 100.0, 1), (round(o, 2) if o is not None else None)] for v, o in zip(s, offs)]})
    out.sort(key=lambda q: -q["p95_m"])
    allv = np.concatenate([[abs(x[1]) for x in q["samples"] if x[1] is not None] for q in out]) if out else np.zeros(1)
    summary = {"roads": len(out), "samples": int(len(allv)), "mean_m": round(float(allv.mean()), 2),
               "p95_m": round(float(np.percentile(allv, 95)), 2), "max_m": round(float(allv.max()), 2),
               "by_method": {m: sum(1 for q in out if q["method"] == m) for m in ("kerb", "lidar_bench")},
               "sample_step_m": STEP / 100.0,
               "note": "kerb = centre between the two council kerb lines (RAMM kerb and channel) on a perpendicular; lidar_bench = centre between the two formation-edge slope breaks one road width apart in the 1 m LiDAR DEM (inconclusive samples left empty)"}
    json.dump({"summary": summary, "roads": out}, open(os.path.join(ROOT, "data", "work", "roads", "centreline_offset.json"), "w"))
    print(json.dumps(summary))
    for q in out[:12]:
        print(f"{q['p95_m']:6.2f} {q['max_m']:6.2f} {q['method']:11s} {q['name']} ({q['id']}, {q['class']})")


if __name__ == "__main__":
    main()
