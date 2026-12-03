#!/usr/bin/env python3
"""Hedges, shelterbelts and tree rows as vectors, traced from the 1 m LiDAR canopy height model.

Linear canopy objects (CHM >= 1 m, buildings/bridges excluded) are skeletonised per tile; components that are long
and narrow (length >= 15 m, mean width <= 14 m, length/width >= 4) are traced into polylines (Unreal cm).
Per line: length, median and p90 canopy height, mean width, class (hedge < 4.5 m median height <= shelterbelt),
dominant crown type from trees.csv (conifer / columnar / broadleaf / shrub), distance to the nearest road
(project OSM road file) and whether it runs along that road (within 30 m and parallel within 25 deg).

Outputs: data/real/vegetation/hedges_shelterbelts.geojson, hedges_summary.json
Lines are cut at 2 km tile edges (core of each padded tile kept), so long belts can be split into pieces there.
Light-to-medium job (< 2 GB, memory-mapped CHM): run via scripts/real_data/light.sh.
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
import shapely
from shapely.geometry import LineString, box, mapping
from scipy.ndimage import label, binary_opening, binary_closing, distance_transform_edt
from scipy.spatial import cKDTree
from skimage.morphology import skeletonize

from common import REAL, WORK, HX, HY, grid
from roadframe import RoadFrame

OUT = REAL / "vegetation"
TILE, PAD = 2048, 96


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


NB = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def trace(skel):
    """Trace a skeleton (bool array) into pixel paths between endpoints/junctions."""
    pts = set(zip(*np.nonzero(skel)))
    def nbrs(p):
        return [(p[0] + a, p[1] + b) for a, b in NB if (p[0] + a, p[1] + b) in pts]
    deg = {p: len(nbrs(p)) for p in pts}
    nodes = {p for p, d in deg.items() if d != 2}
    seen_edges = set()
    paths = []
    for n in nodes:
        for nb in nbrs(n):
            e = (n, nb)
            if e in seen_edges:
                continue
            path = [n, nb]
            seen_edges.add((n, nb)); seen_edges.add((nb, n))
            prev, cur = n, nb
            while cur not in nodes:
                nxt = [q for q in nbrs(cur) if q != prev and (cur, q) not in seen_edges]
                if not nxt:
                    break
                q = nxt[0]
                seen_edges.add((cur, q)); seen_edges.add((q, cur))
                path.append(q)
                prev, cur = cur, q
            paths.append(path)
    if not nodes and pts:  # closed loop
        p0 = next(iter(pts))
        path, prev, cur = [p0], None, p0
        while True:
            nxt = [q for q in nbrs(cur) if q != prev and q not in path[-3:]]
            if not nxt or nxt[0] == p0:
                break
            prev, cur = cur, nxt[0]
            path.append(cur)
            if len(path) > len(pts):
                break
        paths.append(path)
    return paths


def main():
    W, H, tr = grid(1.0)
    dx, dy = 2 * HX / W, 2 * HY / H
    chm = np.load(WORK / "chm_1m.npy", mmap_mode="r")
    # crown types for labelling
    tx, ty, tt = [], [], []
    with open(OUT / "trees.csv") as f:
        for r in csv.DictReader(f):
            tx.append(float(r["x_cm"])); ty.append(float(r["y_cm"])); tt.append(r["type"])
    tkd = cKDTree(np.c_[tx, ty]); tt = np.array(tt)
    del tx, ty
    lines = []
    for r0 in range(0, H, TILE):
        for c0 in range(0, W, TILE):
            R0, C0 = max(0, r0 - PAD), max(0, c0 - PAD)
            R1, C1 = min(H, r0 + TILE + PAD), min(W, c0 + TILE + PAD)
            c = np.nan_to_num(np.asarray(chm[R0:R1, C0:C1]), nan=0.0)
            m = (c >= 1.0)
            if m.sum() < 50:
                continue
            m = binary_closing(binary_opening(m, iterations=1), iterations=1)
            lab, n = label(m, structure=np.ones((3, 3)))
            if n == 0:
                continue
            dist = distance_transform_edt(m)
            sk = skeletonize(m)
            core = box(-HX + c0 * dx, -HY + r0 * dy, -HX + min(W, c0 + TILE) * dx, -HY + min(H, r0 + TILE) * dy)
            areas = np.bincount(lab.ravel())
            sklen = np.bincount(lab[sk], minlength=n + 1)
            for k in range(1, n + 1):
                L = sklen[k]
                if L < 15:
                    continue
                width = areas[k] / max(L, 1)
                if width > 14 or L / max(width, 1) < 4:
                    continue
                rr, cc = np.nonzero(lab == k)
                rmin, rmax, cmin, cmax = rr.min(), rr.max() + 1, cc.min(), cc.max() + 1
                skk = sk[rmin:rmax, cmin:cmax] & (lab[rmin:rmax, cmin:cmax] == k)
                for path in trace(skk):
                    if len(path) < 10:
                        continue
                    pr = np.array([p[0] for p in path]) + rmin
                    pc = np.array([p[1] for p in path]) + cmin
                    hs = c[pr, pc]
                    wd = 2 * dist[pr, pc]
                    xs = -HX + (pc + C0 + 0.5) * dx
                    ys = -HY + (pr + R0 + 0.5) * dy
                    ln = LineString(np.c_[xs, ys]).simplify(100.0)
                    ln = ln.intersection(core)
                    if ln.is_empty or ln.length < 1000:
                        continue
                    for part in (ln.geoms if hasattr(ln, "geoms") else [ln]):
                        if part.geom_type != "LineString" or part.length < 1000:
                            continue
                        lines.append((part, float(np.median(hs)), float(np.percentile(hs, 90)), float(np.median(wd))))
        log(f"  row {r0}: {len(lines)} lines")
    log(f"{len(lines)} linear canopy features")
    rf = RoadFrame()
    mids = np.array([[l[0].interpolate(0.5, normalized=True).x, l[0].interpolate(0.5, normalized=True).y] for l in lines])
    rd = rf.distances(mids[:, 0], mids[:, 1])
    feats = []
    for i, (ln, hmed, h90, wmed) in enumerate(lines):
        # dominant crown type along the line
        sp = np.array([[ln.interpolate(d).x, ln.interpolate(d).y] for d in np.arange(0, ln.length, 300.0)])
        idx = tkd.query_ball_point(sp, 300.0)
        types = [tt[j] for ids in idx for j in ids]
        dom = max(set(types), key=types.count) if types else None
        mix = {t: round(types.count(t) / len(types), 2) for t in set(types)} if types else {}
        # along-road test: line direction vs nearest road direction
        si = int(rd["street_idx"][i])
        road = rf.sl[si]
        p = shapely.Point(mids[i])
        s = road.project(p)
        a, b = road.interpolate(max(0, s - 500)), road.interpolate(min(road.length, s + 500))
        rv = np.array([b.x - a.x, b.y - a.y]); rv /= (np.linalg.norm(rv) + 1e-9)
        c0_, c1_ = np.array(ln.coords[0]), np.array(ln.coords[-1])
        lv = c1_ - c0_; lv /= (np.linalg.norm(lv) + 1e-9)
        ang = math.degrees(math.acos(min(1.0, abs(float(rv @ lv)))))
        cls = "hedge" if hmed < 4.5 else "shelterbelt_or_tree_row"
        feats.append({"type": "Feature", "geometry": mapping(ln), "properties": {
            "class": cls, "length_m": round(ln.length / 100, 1), "height_median_m": round(hmed, 1),
            "height_p90_m": round(h90, 1), "width_median_m": round(wmed, 1), "dominant_crown_type": dom,
            "crown_type_mix": mix, "d_road_centre_m": round(float(rd["d_street_centre"][i]), 1),
            "d_road_edge_m": round(float(rd["d_street_edge"][i]), 1), "road": rf.sname[si],
            "along_road": bool(rd["d_street_edge"][i] <= 30 and ang <= 25), "angle_to_road_deg": round(ang, 1)}})
    (WORK / "hedges_raw.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
    refine()


def refine():
    """Keep straight, narrow pieces and join collinear neighbours into continuous hedges / belts.
    Raw skeleton pieces (every branch between junctions) are in data/work/real_data/hedges_raw.geojson."""
    from shapely.geometry import shape
    raw = json.loads((WORK / "hedges_raw.geojson").read_text())["features"]
    keep = []
    for f in raw:
        p = f["properties"]
        c = np.array(f["geometry"]["coordinates"])
        if len(c) < 2:
            continue
        straight = np.linalg.norm(c[-1] - c[0]) / 100 / max(p["length_m"], 0.1)
        if straight >= 0.85 and p["length_m"] >= 12 and p["width_median_m"] <= 10:
            keep.append(f)
    # join: endpoints within 8 m, directions within 15 deg, and the gap roughly in line
    n = len(keep)
    coords = [np.array(f["geometry"]["coordinates"], float) for f in keep]
    dirs = [(c[-1] - c[0]) / (np.linalg.norm(c[-1] - c[0]) + 1e-9) for c in coords]
    ends = np.array([c[0] for c in coords] + [c[-1] for c in coords])
    kd = cKDTree(ends)
    parent = list(range(n))
    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]; a = parent[a]
        return a
    for i, j in kd.query_pairs(800.0):
        a, b = i % n, j % n
        if a == b:
            continue
        if abs(float(dirs[a] @ dirs[b])) < math.cos(math.radians(15)):
            continue
        gap = ends[j] - ends[i]
        g = np.linalg.norm(gap)
        if g > 1 and abs(float(gap @ dirs[a])) / g < math.cos(math.radians(25)):
            continue
        parent[find(a)] = find(b)
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    rf = RoadFrame()
    feats = []
    for members in groups.values():
        pts = np.concatenate([coords[i] for i in members])
        d0 = dirs[members[0]]
        if len(members) > 1:
            # order points along the principal direction and fit a polyline through member midpoints
            u, s_, vt = np.linalg.svd(pts - pts.mean(0), full_matrices=False)
            d0 = vt[0]
        t = (pts - pts.mean(0)) @ d0
        order = np.argsort(t)
        line = LineString(pts[order]).simplify(150.0) if len(members) > 1 else LineString(coords[members[0]])
        L = line.length / 100
        if L < 25:
            continue
        P = [keep[i]["properties"] for i in members]
        wts = np.array([q["length_m"] for q in P])
        hmed = float(np.average([q["height_median_m"] for q in P], weights=wts))
        mix = {}
        for q, wv in zip(P, wts):
            for k, v in (q.get("crown_type_mix") or {}).items():
                mix[k] = mix.get(k, 0) + v * wv
        tot = sum(mix.values()) or 1
        mix = {k: round(v / tot, 2) for k, v in sorted(mix.items(), key=lambda kv: -kv[1])}
        feats.append({"type": "Feature", "geometry": mapping(line), "properties": {
            "class": "hedge" if hmed < 4.5 else "shelterbelt_or_tree_row", "length_m": round(L, 1),
            "height_median_m": round(hmed, 1), "height_p90_m": round(float(max(q["height_p90_m"] for q in P)), 1),
            "width_median_m": round(float(np.average([q["width_median_m"] for q in P], weights=wts)), 1),
            "dominant_crown_type": next(iter(mix), None), "crown_type_mix": mix, "pieces": len(members)}})
    mids = np.array([[shape(f["geometry"]).interpolate(0.5, normalized=True).x, shape(f["geometry"]).interpolate(0.5, normalized=True).y] for f in feats])
    rd = rf.distances(mids[:, 0], mids[:, 1])
    for i, f in enumerate(feats):
        si = int(rd["street_idx"][i])
        road = rf.sl[si]
        ln = shape(f["geometry"])
        sp = road.project(shapely.Point(mids[i]))
        a, b = road.interpolate(max(0, sp - 500)), road.interpolate(min(road.length, sp + 500))
        rv = np.array([b.x - a.x, b.y - a.y]); rv /= (np.linalg.norm(rv) + 1e-9)
        c = np.array(ln.coords); lv = c[-1] - c[0]; lv /= (np.linalg.norm(lv) + 1e-9)
        ang = math.degrees(math.acos(min(1.0, abs(float(rv @ lv)))))
        # distance of the whole line (closest point) to the road
        dmin = ln.distance(road) / 100 - rf.sw[si] / 200
        f["properties"].update({"d_road_centre_m": round(float(rd["d_street_centre"][i]), 1),
                                "d_road_edge_m": round(float(rd["d_street_edge"][i]), 1),
                                "d_road_edge_min_m": round(float(dmin), 1), "road": rf.sname[si],
                                "along_road": bool(dmin <= 30 and ang <= 25), "angle_to_road_deg": round(ang, 1)})
    (OUT / "hedges_shelterbelts.geojson").write_text(json.dumps({
        "type": "FeatureCollection", "name": "hedges_shelterbelts",
        "crs_note": "Unreal world cm (X east, Y south); traced from LiDAR CHM (2021, 2016 where absent)", "features": feats}))
    P = [f["properties"] for f in feats]
    summ = {"lines": len(P), "total_km": round(sum(p["length_m"] for p in P) / 1000, 1),
            "by_class_km": {c: round(sum(p["length_m"] for p in P if p["class"] == c) / 1000, 1) for c in ("hedge", "shelterbelt_or_tree_row")},
            "along_road_km": round(sum(p["length_m"] for p in P if p["along_road"]) / 1000, 1),
            "within_30m_of_road_km": round(sum(p["length_m"] for p in P if p["d_road_edge_min_m"] <= 30) / 1000, 1),
            "within_300m_of_road_km": round(sum(p["length_m"] for p in P if p["d_road_edge_min_m"] <= 300) / 1000, 1),
            "by_dominant_type_km": {t: round(sum(p["length_m"] for p in P if p["dominant_crown_type"] == t) / 1000, 1)
                                    for t in ("conifer", "columnar", "broadleaf", "shrub")}}
    (OUT / "hedges_summary.json").write_text(json.dumps(summ, indent=1))
    log(json.dumps(summ))


if __name__ == "__main__":
    if sys.argv[1:] == ["refine"]:
        refine()
    else:
        main()
