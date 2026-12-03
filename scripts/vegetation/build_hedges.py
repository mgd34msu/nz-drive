#!/usr/bin/env python3
"""Hedges and shelterbelts as continuous lines of foliage modules, at real heights from the canopy model.

Sources: data/real/vegetation/hedges_shelterbelts.geojson (CHM-traced), corridor/hedges_council.geojson,
corridor/osm_fences_walls_hedges.geojson (barrier=hedge), vectors/qldc/tree_avenues (hawthorn hedge avenue).
Render rule per line:
  clipped  - hedges (CHM median < 4.5 m) in towns, along roads, or narrow; conifer shelter hedges <= 10 m
  natural  - other hedges (untrimmed farm hedges, hawthorn / briar field hedges)
  trees    - taller shelterbelts and tree rows: drawn by their own crowns from trees.csv (not modules)
Outputs:
  data/work/vegetation/hedge_lines.geojson         every line with render, height_m, depth_m, source
  ue5/NZDrive/Content/NZData/Vegetation/hedge_lines.geojson  same (published for the lots agent: no fence through these)
  data/work/vegetation/hedge_modules.npz           x, y, yaw, len (m), h (m), w (m), arch, seed, near_road
"""
import json
import math
import os
import sys

import numpy as np
import rasterio
from rasterio.windows import Window
from shapely.geometry import LineString, shape, mapping
from shapely import STRtree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vegdata as V  # noqa: E402
import species as S  # noqa: E402

MOD_LEN = {"clipped": 2.0, "natural": 2.5}


def chm_heights(src, line_cm, step_m=2.0):
    """Max canopy height within 1.5 m of the line, sampled every step_m (np.array, may hold NaN)."""
    L = LineString(line_cm)
    n = max(2, int(L.length / (step_m * 100)) + 1)
    pts = [L.interpolate(i / (n - 1), normalized=True) for i in range(n)]
    xs = np.array([p.x for p in pts]); ys = np.array([p.y for p in pts])
    cols = (xs + V.HX) / 99.999212 - 0.5
    rows = (ys + V.HY) / 100.001173 - 0.5
    c0, c1 = int(max(0, cols.min() - 3)), int(min(src.width - 1, cols.max() + 3))
    r0, r1 = int(max(0, rows.min() - 3)), int(min(src.height - 1, rows.max() + 3))
    win = src.read(1, window=Window(c0, r0, c1 - c0 + 1, r1 - r0 + 1))
    out = np.full(n, np.nan)
    for k in range(n):
        ci, ri = int(round(cols[k])) - c0, int(round(rows[k])) - r0
        w = win[max(0, ri - 1):ri + 2, max(0, ci - 1):ci + 2]
        if w.size and np.isfinite(w).any():
            out[k] = np.nanmax(w)
    return out


def main():
    lc, lcg = V.landcover()
    gm = V.growth_mask()
    lines = []   # dict(geom, render, h, depth, source, near_road)

    # council + OSM + avenue hedges first (they win over CHM traces that overlap them)
    for f in V.load_geojson(V.REAL / "corridor/hedges_council.geojson"):
        g = f["geometry"]
        geoms = [g["coordinates"]] if g["type"] == "LineString" else (g["coordinates"] if g["type"] == "MultiLineString" else [])
        for c in geoms:
            lines.append(dict(coords=[p[:2] for p in c], render="clipped", h=float(f["properties"].get("HEIGHTM") or 0) or None,
                              depth=1.2, source="qldc_hedges", species=f["properties"].get("SPECIES"),
                              near_road=float(f["properties"].get("d_street_edge_m", 99)) <= 30))
    for f in V.load_geojson(V.REAL / "corridor/osm_fences_walls_hedges.geojson"):
        if f["properties"].get("barrier") != "hedge" or f["geometry"]["type"] != "LineString":
            continue
        lines.append(dict(coords=[p[:2] for p in f["geometry"]["coordinates"]], render="clipped", h=None, depth=1.2,
                          source="osm_hedge", species=None, near_road=float(f["properties"].get("d_street_edge_m", 99)) <= 30))
    for f in V.load_geojson(V.REAL / "vectors/qldc/tree_avenues_game.geojson"):
        if "hedge" in f["properties"].get("Name", "").lower() and f["geometry"]["type"] == "LineString":
            lines.append(dict(coords=[p[:2] for p in f["geometry"]["coordinates"]], render="natural", h=None, depth=2.5,
                              source="qldc_avenue_hawthorn", species="hawthorn", near_road=True))
    lp = V.NZDATA / "lots_planting.geojson"
    if lp.exists():
        for f in V.load_geojson(lp):
            if f["properties"].get("class") != "hedge_request" or f["geometry"]["type"] != "LineString":
                continue
            lines.append(dict(coords=[p[:2] for p in f["geometry"]["coordinates"]], render="clipped",
                              h=float(f["properties"].get("height_m") or 0) or None, depth=1.0, source="lots_hedge_request",
                              species=None, near_road=True))
    n_auth = len(lines)
    auth_tree = STRtree([LineString(l["coords"]).buffer(400.0) for l in lines]) if lines else None

    fu_cache = {}
    for f in V.load_geojson(V.REAL / "vegetation/hedges_shelterbelts.geojson"):
        p = f["properties"]
        geom = shape(f["geometry"])
        if auth_tree is not None and len(auth_tree.query(geom, predicate="within")):
            continue
        cx, cy = geom.centroid.x, geom.centroid.y
        lcv = V.sample_nearest((lc, lcg), np.array([cx]), np.array([cy]))[0]
        dom = p.get("dominant_crown_type")
        hmed = float(p.get("height_median_m") or 2.5)
        if p["class"] == "hedge":
            town = lcv in (2, 12, 13)
            render = "clipped" if (town or p.get("along_road") or (p.get("width_median_m") or 9) <= 4.5 or dom == "conifer") else "natural"
        else:
            render = "clipped" if (dom == "conifer" and hmed <= 10.0) else "trees"
        depth = float(np.clip(0.42 * float(p.get("width_median_m") or 3.0), 1.0, 3.5 if render == "clipped" else 5.0))
        coords = [c[:2] for c in (geom.coords if geom.geom_type == "LineString" else list(geom.geoms)[0].coords)]
        lines.append(dict(coords=coords, render=render, h=hmed, depth=depth, source="chm_" + p["class"],
                          species=dom, near_road=float(p.get("d_road_edge_min_m", 99)) <= 30, h_p90=p.get("height_p90_m")))
    print(f"lines: {len(lines)} ({n_auth} council/OSM)")

    mods = {k: [] for k in ("x", "y", "yaw", "len", "h", "w", "arch", "seed", "near_road")}
    feats = []
    rng = np.random.default_rng(7)
    with rasterio.open(V.REAL / "vegetation/chm_1m.tif") as src:
        for li, l in enumerate(lines):
            L = LineString(l["coords"])
            if L.length < 150:
                continue
            hs = chm_heights(src, l["coords"])
            hmed = l["h"] if l["h"] else (float(np.nanmedian(hs)) if np.isfinite(hs).any() else 2.0)
            hmed = float(np.clip(hmed, 0.9, 14.0))
            feats.append({"type": "Feature", "geometry": mapping(L), "properties": {
                "render": l["render"], "height_m": round(hmed, 2), "depth_m": round(l["depth"], 2), "source": l["source"],
                "species_hint": l["species"], "length_m": round(L.length / 100, 1), "near_road": bool(l["near_road"])}})
            if l["render"] == "trees":
                continue
            ml = MOD_LEN[l["render"]] * 100.0
            nmod = max(1, int(round(L.length / ml)))
            seg = L.length / nmod
            for k in range(nmod):
                a = L.interpolate(k * seg)
                b = L.interpolate((k + 1) * seg)
                mx, my = 0.5 * (a.x + b.x), 0.5 * (a.y + b.y)
                # height: CHM along the line, held near the line median (clipped hedges are even)
                t = (k + 0.5) / nmod
                hk = hs[min(len(hs) - 1, int(t * len(hs)))] if len(hs) else np.nan
                if not np.isfinite(hk):
                    hk = hmed
                lo, hi = (0.85, 1.15) if l["render"] == "clipped" else (0.6, 1.35)
                hk = float(np.clip(hk, hmed * lo, hmed * hi))
                if V.sample_nearest(gm, np.array([mx]), np.array([my]))[0] == 0:
                    continue
                # keep the hedge body off seal / kerb / footpath: test both faces, shift away or thin it
                dx, dy = b.x - a.x, b.y - a.y
                dl = max(1e-6, math.hypot(dx, dy))
                nx_, ny_ = -dy / dl, dx / dl
                depth = l["depth"]
                for _ in range(4):
                    half = 50.0 * depth
                    pts_x = np.array([mx + nx_ * half, mx - nx_ * half, a.x + nx_ * half, a.x - nx_ * half, b.x + nx_ * half, b.x - nx_ * half])
                    pts_y = np.array([my + ny_ * half, my - ny_ * half, a.y + ny_ * half, a.y - ny_ * half, b.y + ny_ * half, b.y - ny_ * half])
                    bad = V.sample_nearest(gm, pts_x, pts_y) == 0
                    if not bad.any():
                        break
                    side = 1.0 if bad[1::2].any() and not bad[0::2].any() else (-1.0 if bad[0::2].any() and not bad[1::2].any() else 0.0)
                    if side != 0.0:
                        mx += nx_ * side * 40.0; my += ny_ * side * 40.0
                    else:
                        depth *= 0.7
                else:
                    continue
                mods["x"].append(mx); mods["y"].append(my)
                mods["yaw"].append(math.degrees(math.atan2(b.y - a.y, b.x - a.x)))
                mods["len"].append(seg / 100.0)
                mods["h"].append(hk)
                mods["w"].append(depth * float(rng.uniform(0.92, 1.0)))
                mods["arch"].append(S.ARCH["HEDGE_CLIPPED"] if l["render"] == "clipped" else S.ARCH["HEDGE_NATURAL"])
                mods["seed"].append(int(rng.integers(0, 256)))
                mods["near_road"].append(1 if l["near_road"] else 0)
    fc = {"type": "FeatureCollection", "crs_note": "UE world cm (x east, y south)",
          "note": "Hedges and shelterbelts drawn by the vegetation agent. render: clipped / natural = continuous hedge modules on this line; trees = a row of individual trees. Do not put fences through these lines.",
          "features": feats}
    for p in (V.WORK / "hedge_lines.geojson", V.NZDATA / "Vegetation/hedge_lines.geojson"):
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w") as f:
            json.dump(fc, f)
    np.savez(V.WORK / "hedge_modules.npz", **{k: np.asarray(v, dtype=np.float32 if k not in ("arch", "seed", "near_road") else np.uint8) for k, v in mods.items()})
    from collections import Counter
    km = Counter()
    for ft in feats:
        km[ft["properties"]["render"]] += ft["properties"]["length_m"] / 1000
    print("km by render:", {k: round(v, 1) for k, v in km.items()}, "modules:", len(mods["x"]))


if __name__ == "__main__":
    main()
