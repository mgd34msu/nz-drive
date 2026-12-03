#!/usr/bin/env python3
"""Audit (a-offset), (b) named landforms and (c) water bodies of the CURRENT game (v54 heightmap + flat water planes).

Real reference: LiDAR 2 m (lidar_2m.npy) inside the extent, far-field 8 m DEM outside it / in LiDAR holes.
Outputs data/work/geography/audit/{offset.json, landforms.json, water.json}
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
from scipy.ndimage import map_coordinates, binary_erosion

from geo_common import (WORK, FAR, HX, HY, SX, SY, lidar_2m, load_game_hm, centres, water_polygons, waterway_lines,
                        latlon_to_game_cm, game_cm_to_latlon, log, qldc)

OUT = WORK / "audit"
# v54 water: two flat Plane actors (setup_nz_world.py), centre +- scale*50 cm
GAME_WATER = [
    {"name": "Lake_Wakatipu_Water", "x": (-520000 - 420000, -520000 + 420000), "y": (380000 - 220000, 380000 + 220000), "z": 31050.0},
    {"name": "Lake_Hayes_Water", "x": (305000 - 110000, 305000 + 110000), "y": (-110000 - 180000, -110000 + 180000), "z": 33000.0},
]

LANDFORMS = [  # name, approx lat, lon, official height (m, LINZ/OSM), search radius (m)
    ("The Remarkables (Single Cone)", -45.071, 168.815, 2319, 2500),
    ("Cecil Peak", -45.115, 168.640, 1978, 2500),
    ("Walter Peak", -45.118, 168.530, 1800, 3000),
    ("Coronet Peak", -44.927, 168.737, 1651, 1500),
    ("Ben Lomond", -45.006, 168.616, 1748, 1500),
    ("Bowen Peak", -45.017, 168.632, 1631, 900),
    ("Queenstown Hill", -45.00867, 168.69242, 907, 400),
    ("Peninsula Hill", -45.04061, 168.72340, 834, 400),
    ("Ferry Hill", -44.99410, 168.74402, 694, 400),
    ("Slope Hill", -44.98414, 168.78266, 625, 400),
    ("Morven Hill", -44.99121, 168.82617, 750, 400),
    ("Sugar Loaf", -44.99681, 168.70181, 911, 400),
    ("Mount Dewar", -44.94175, 168.68738, 1310, 500),
    ("Mount Beetham", -44.95028, 168.86471, 929, 500),
    ("Ben Cruachan", -45.04639, 168.86635, 1895, 600),
    ("Crown Range (highest point in extent, NE)", -44.945, 168.880, None, 1500),
]
AREAS = {  # name: bbox lat/lon for face / terrace RMS
    "Crown Terrace": (-44.985, 168.845, -44.955, 168.885),
    "Remarkables north face (in extent)": (-45.048, 168.79, -45.025, 168.86),
    "Kawarau Gorge (in extent)": (-45.03, 168.86, -45.005, 168.891),
    "Shotover gorge at Arthurs Point": (-44.99, 168.66, -44.96, 168.69),
    "Arrow gorge / Arrowtown": (-44.95, 168.82, -44.935, 168.85),
    "Frankton terraces": (-45.025, 168.72, -45.005, 168.76),
}


def far():
    info = json.loads((FAR / "far_dem8.json").read_text())
    return np.load(FAR / "far_dem8.npy", mmap_mode="r"), info


def far_window(fd, info, xc, yc, r):
    """Window (x_cm, y_cm, z) of the far DEM around game cm point."""
    res = info["res_m"]
    c = int(((xc / 100) - info["x0_m"]) / res); rr = int((info["y0_north_m"] + yc / 100) / res)
    k = int(r / res) + 1
    a = np.asarray(fd[max(0, rr - k):rr + k + 1, max(0, c - k):c + k + 1], np.float32)
    ys = (-(info["y0_north_m"] - (np.arange(max(0, rr - k), max(0, rr - k) + a.shape[0]) + 0.5) * res)) * 100
    xs = (info["x0_m"] + (np.arange(max(0, c - k), max(0, c - k) + a.shape[1]) + 0.5) * res) * 100
    return xs, ys, a


def lid_window(lid, xc, yc, r):
    H2, W2 = lid.shape
    dx, dy = 2 * HX / W2, 2 * HY / H2
    c = int((xc + HX) / dx); rr = int((yc + HY) / dy); k = int(r * 100 / dx) + 1
    r0, c0 = max(0, rr - k), max(0, c - k)
    a = np.asarray(lid[r0:rr + k + 1, c0:c + k + 1], np.float32)
    xs = -HX + (np.arange(c0, c0 + a.shape[1]) + 0.5) * dx
    ys = -HY + (np.arange(r0, r0 + a.shape[0]) + 0.5) * dy
    return xs, ys, a


def in_extent(x, y, m=0):
    return -HX + m < x < HX - m and -HY + m < y < HY - m


def game_sample(hm, x, y):
    return map_coordinates(hm, [np.atleast_1d((np.asarray(y) + HY) / SY), np.atleast_1d((np.asarray(x) + HX) / SX)], order=1, mode="nearest")


def offset_search(lid, hm):
    """Best rigid shift (dx, dy, dz) of the game heightmap against LiDAR on slopes (8 m sample)."""
    H2, W2 = lid.shape
    X2, Y2 = centres(W2, H2)
    L = np.asarray(lid[2::4, 2::4], np.float32)
    xs, ys = X2[2::4], Y2[2::4]
    gy, gx = np.gradient(np.nan_to_num(L), 8, 8)
    sl = np.hypot(gx, gy)
    m = np.isfinite(L) & (sl > 0.15) & (L > 330)
    jj, ii = np.nonzero(m)
    rng = np.random.default_rng(0)
    pick = rng.choice(len(jj), min(400000, len(jj)), replace=False)
    jj, ii = jj[pick], ii[pick]
    px, py, pz = xs[ii], ys[jj], L[jj, ii]

    def rms(dx, dy, sub=None):
        g = game_sample(hm, px - dx * 100, py - dy * 100)
        d = pz - g
        return float(np.sqrt(((d - d.mean()) ** 2).mean())), float(d.mean())
    best = (1e9, 0, 0, 0)
    for dx in np.arange(-30, 31, 3.0):
        for dy in np.arange(-30, 31, 3.0):
            r, mz = rms(dx, dy)
            if r < best[0]:
                best = (r, dx, dy, mz)
    r0, dx0, dy0, _ = best
    for dx in np.arange(dx0 - 3, dx0 + 3.01, 0.5):
        for dy in np.arange(dy0 - 3, dy0 + 3.01, 0.5):
            r, mz = rms(dx, dy)
            if r < best[0]:
                best = (r, dx, dy, mz)
    r00, mz00 = rms(0, 0)
    # per-region (3 x 3 tiles)
    regions = []
    for a in range(3):
        for b in range(3):
            sel = (px > -HX + a * 2 * HX / 3) & (px < -HX + (a + 1) * 2 * HX / 3) & (py > -HY + b * 2 * HY / 3) & (py < -HY + (b + 1) * 2 * HY / 3)
            if sel.sum() < 2000:
                continue
            bb = (1e9, 0, 0)
            for dx in np.arange(-30, 31, 3.0):
                for dy in np.arange(-30, 31, 3.0):
                    g = game_sample(hm, px[sel] - dx * 100, py[sel] - dy * 100)
                    d = pz[sel] - g
                    rr = float(np.sqrt(((d - d.mean()) ** 2).mean()))
                    if rr < bb[0]:
                        bb = (rr, dx, dy)
            regions.append({"tile_col_row": [a, b], "n": int(sel.sum()), "best_dx_m": bb[1], "best_dy_m": bb[2], "rms_m": round(bb[0], 2)})
    return {"samples": int(len(px)), "rms_at_zero_shift_m": round(r00, 3), "mean_dz_at_zero_m": round(mz00, 3),
            "best_dx_east_m": best[1], "best_dy_south_m": best[2], "best_rms_m": round(best[0], 3), "mean_dz_at_best_m": round(best[3], 3),
            "convention": "LiDAR(x, y) ~ game(x - dx, y - dy) + dz; +dx = game features lie west of the real ones",
            "per_tile_3x3": regions}


def landforms(lid, hm, fd, info):
    out = []
    for name, lat, lon, ele, rad in LANDFORMS:
        xc, yc = (float(v) for v in latlon_to_game_cm(lat, lon))
        cand = []
        xs, ys, a = far_window(fd, info, xc, yc, rad)
        YY, XX = np.meshgrid(ys, xs, indexing="ij")
        mm = np.hypot(XX - xc, YY - yc) <= rad * 100
        if np.isfinite(a[mm]).any():
            k = np.nanargmax(np.where(mm, a, -1e9)); cand.append(("far8m", float(a.flat[k]), float(XX.flat[k]), float(YY.flat[k])))
        if in_extent(xc, yc):
            xs, ys, a = lid_window(lid, xc, yc, rad)
            YY, XX = np.meshgrid(ys, xs, indexing="ij")
            mm = (np.hypot(XX - xc, YY - yc) <= rad * 100) & np.isfinite(a)
            if mm.any():
                k = np.nanargmax(np.where(mm, a, -1e9)); cand.append(("lidar1m", float(a.flat[k]), float(XX.flat[k]), float(YY.flat[k])))
        lid_c = [c for c in cand if c[0] == "lidar1m"]
        src, zr, xr, yr = max(cand, key=lambda c: c[1]) if not lid_c else lid_c[0]
        if lid_c and cand[0][1] > lid_c[0][1] + 5:  # summit inside a LiDAR hole
            src, zr, xr, yr = cand[0]
        la, lo = game_cm_to_latlon(xr, yr)
        rec = {"name": name, "real_summit_latlon": [round(float(la), 5), round(float(lo), 5)], "real_summit_game_cm": [round(xr), round(yr)],
               "real_height_dem_m": round(zr, 1), "official_height_m": ele, "real_source": src,
               "inside_game_extent": bool(in_extent(xr, yr))}
        if in_extent(xr, yr, 2000):
            pass
        if in_extent(xr, yr):
            # game summit: max of game heightmap within 600 m
            n = 60
            gx = np.linspace(xr - 60000, xr + 60000, 2 * n + 1); gyy = np.linspace(yr - 60000, yr + 60000, 2 * n + 1)
            GY, GX = np.meshgrid(gyy, gx, indexing="ij")
            ok = (np.abs(GX) < HX) & (np.abs(GY) < HY) & (np.hypot(GX - xr, GY - yr) < 60000)
            g = game_sample(hm, GX[ok], GY[ok])
            k = int(np.argmax(g))
            rec.update({"game_summit_height_m": round(float(g[k]), 1), "game_summit_offset_m": round(float(np.hypot(GX[ok][k] - xr, GY[ok][k] - yr) / 100), 1),
                        "game_minus_real_height_m": round(float(g[k] - zr), 1),
                        "game_height_at_real_summit_m": round(float(game_sample(hm, xr, yr)[0]), 1)})
            # face RMS within 1 km (LiDAR only)
            xs, ys, a = lid_window(lid, xr, yr, 1000)
            YY, XX = np.meshgrid(ys, xs, indexing="ij")
            mm = (np.hypot(XX - xr, YY - yr) <= 100000) & np.isfinite(a)
            if mm.sum() > 1000:
                d = a[mm][::7] - game_sample(hm, XX[mm][::7], YY[mm][::7])
                rec["rms_within_1km_m"] = round(float(np.sqrt((d ** 2).mean())), 2)
                rec["p95_abs_within_1km_m"] = round(float(np.percentile(np.abs(d), 95)), 2)
        else:
            dmin = max(abs(xr) - HX, abs(yr) - HY) / 100
            rec["distance_outside_extent_m"] = round(float(dmin), 0)
            rec["game"] = "ABSENT: outside the 18.9 x 12.2 km landscape; nothing is rendered there (no far terrain)"
        out.append(rec)
        log(rec)
    areas = []
    for nm, (la0, lo0, la1, lo1) in AREAS.items():
        x0, y1 = latlon_to_game_cm(la0, lo0); x1, y0 = latlon_to_game_cm(la1, lo1)
        x0, x1 = max(-HX, float(x0)), min(HX, float(x1)); y0, y1 = max(-HY, float(y0)), min(HY, float(y1))
        H2, W2 = lid.shape
        c0, c1 = int((x0 + HX) / (2 * HX / W2)), int((x1 + HX) / (2 * HX / W2))
        r0, r1 = int((y0 + HY) / (2 * HY / H2)), int((y1 + HY) / (2 * HY / H2))
        a = np.asarray(lid[r0:r1:3, c0:c1:3], np.float32)
        X2, Y2 = centres(W2, H2)
        YY, XX = np.meshgrid(Y2[r0:r1:3], X2[c0:c1:3], indexing="ij")
        m = np.isfinite(a)
        d = a[m] - game_sample(hm, XX[m], YY[m])
        areas.append({"area": nm, "n": int(m.sum()), "mean_m": round(float(d.mean()), 2), "rms_m": round(float(np.sqrt((d ** 2).mean())), 2),
                      "p95_abs_m": round(float(np.percentile(np.abs(d), 95)), 2)})
        log(areas[-1])
    return out, areas


def water(lid, hm):
    from rasterio.features import rasterize
    from affine import Affine
    from shapely.geometry import shape, box
    H2, W2 = lid.shape
    X2, Y2 = centres(W2, H2)
    tr = Affine(2 * HX / W2, 0, -HX, 0, 2 * HY / H2, -HY)
    polys = [w for w in water_polygons() if w["geom"].area > 1500e4 * 0 + 1500 * 1e4 / 1e4 * 0 + 1500 * 1e4]  # > 1500 m2
    for f in qldc("waterbody_features"):
        if f["properties"].get("Type") in ("Lake", "River") or f["properties"].get("Name") in ("Shotover River", "Kawarau River", "Lake Hayes"):
            polys.append({"name": f["properties"]["Name"] + " (QLDC)", "kind": f["properties"].get("Type"), "geom": shape(f["geometry"]), "source": "QLDC waterbody_features"})
    # game water mask (2 m)
    out = []
    ext = box(-HX, -HY, HX, HY)
    allw = np.zeros((H2, W2), bool)
    for w in polys:
        g = w["geom"].intersection(ext)
        if g.is_empty:
            continue
        b = g.bounds
        c0, c1 = max(0, int((b[0] + HX) / (2 * HX / W2)) - 2), min(W2, int((b[2] + HX) / (2 * HX / W2)) + 3)
        r0, r1 = max(0, int((b[1] + HY) / (2 * HY / H2)) - 2), min(H2, int((b[3] + HY) / (2 * HY / H2)) + 3)
        wt = Affine(2 * HX / W2, 0, -HX + c0 * 2 * HX / W2, 0, 2 * HY / H2, -HY + r0 * 2 * HY / H2)
        m = rasterize([(g, 1)], out_shape=(r1 - r0, c1 - c0), transform=wt, fill=0, dtype="uint8").astype(bool)
        if "(QLDC)" not in (w["name"] or ""):
            allw[r0:r1, c0:c1] |= m
        mi = binary_erosion(m, iterations=2)
        if mi.sum() < 20:
            mi = m
        L = np.asarray(lid[r0:r1, c0:c1], np.float32)
        lv = L[mi & np.isfinite(L)]
        YY, XX = np.meshgrid(Y2[r0:r1], X2[c0:c1], indexing="ij")
        G = game_sample(hm, XX[m], YY[m])
        gw = np.zeros(m.sum(), bool); gz = np.full(m.sum(), np.nan)
        for pl in GAME_WATER:
            inr = (XX[m] > pl["x"][0]) & (XX[m] < pl["x"][1]) & (YY[m] > pl["y"][0]) & (YY[m] < pl["y"][1]) & (G * 100 < pl["z"])
            gw |= inr; gz[inr] = pl["z"] / 100
        cx, cy = g.representative_point().x, g.representative_point().y
        la, lo = game_cm_to_latlon(cx, cy)
        rec = {"name": w["name"], "kind": w["kind"], "source": w["source"], "area_m2_in_extent": round(g.area / 1e4),
               "point_latlon": [round(float(la), 5), round(float(lo), 5)],
               "real_level_lidar_median_m": round(float(np.median(lv)), 2) if lv.size else None,
               "real_level_p10_p90_m": [round(float(np.percentile(lv, 10)), 2), round(float(np.percentile(lv, 90)), 2)] if lv.size else None,
               "lidar_cover_pct": round(float(np.isfinite(L[m]).mean() * 100), 1),
               "game_water_cover_pct": round(float(gw.mean() * 100), 1),
               "game_water_level_m": (float(np.nanmedian(gz)) if gw.any() else None),
               "game_terrain_median_m": round(float(np.median(G)), 2)}
        out.append(rec)
    # false water: game shows water where no real water polygon
    false_area = 0.0
    for r0 in range(0, H2, 512):
        r1 = min(H2, r0 + 512)
        YY, XX = np.meshgrid(Y2[r0:r1], X2, indexing="ij")
        G = np.empty(XX.shape, np.float32)
        G[:] = game_sample(hm, XX.ravel(), YY.ravel()).reshape(XX.shape)
        gw = np.zeros(XX.shape, bool)
        for pl in GAME_WATER:
            gw |= (XX > pl["x"][0]) & (XX < pl["x"][1]) & (YY > pl["y"][0]) & (YY < pl["y"][1]) & (G * 100 < pl["z"])
        false_area += float((gw & ~allw[r0:r1]).sum()) * (2 * HX / W2 / 100) * (2 * HY / H2 / 100)
    rivers = []
    for l in waterway_lines():
        if l["kind"] != "river" and not (l["name"] and l["geom"].length > 200000):
            continue
        g = l["geom"].intersection(ext)
        if g.is_empty:
            continue
        geoms = list(g.geoms) if hasattr(g, "geoms") else [g]
        for gg in geoms:
            n = max(2, int(gg.length / 5000))
            pts = [gg.interpolate(t, normalized=True) for t in np.linspace(0, 1, n)]
            px = np.array([p.x for p in pts]); py = np.array([p.y for p in pts])
            fi = (px + HX) / (2 * HX / W2) - 0.5; fj = (py + HY) / (2 * HY / H2) - 0.5
            lz = map_coordinates(np.asarray(lid, np.float32), [fj, fi], order=1, mode="nearest", cval=np.nan) if False else \
                np.array([float(lid[int(np.clip(j, 0, H2 - 1)), int(np.clip(i, 0, W2 - 1))]) for i, j in zip(fi, fj)])
            gz = game_sample(hm, px, py)
            gw = np.zeros(len(px), bool)
            for pl in GAME_WATER:
                gw |= (px > pl["x"][0]) & (px < pl["x"][1]) & (py > pl["y"][0]) & (py < pl["y"][1]) & (gz * 100 < pl["z"])
            fin = np.isfinite(lz)
            rivers.append({"name": l["name"], "kind": l["kind"], "length_in_extent_m": round(gg.length / 100),
                           "lidar_level_start_end_m": [round(float(lz[fin][0]), 2), round(float(lz[fin][-1]), 2)] if fin.any() else None,
                           "lidar_level_min_max_m": [round(float(np.nanmin(lz)), 2), round(float(np.nanmax(lz)), 2)] if fin.any() else None,
                           "game_water_along_pct": round(float(gw.mean() * 100), 1),
                           "game_terrain_minus_lidar_mean_m": round(float(np.nanmean(gz - lz)), 2) if fin.any() else None})
            log(rivers[-1])
    return {"bodies": out, "false_water_area_m2": round(false_area), "rivers": rivers}


def main():
    lid = lidar_2m()
    hm = load_game_hm()
    fd, info = far()
    off = offset_search(lid, hm)
    log(off)
    (OUT / "offset.json").write_text(json.dumps(off, indent=1))
    lf, areas = landforms(lid, hm, fd, info)
    (OUT / "landforms.json").write_text(json.dumps({"summits": lf, "areas": areas}, indent=1))
    w = water(lid, hm)
    (OUT / "water.json").write_text(json.dumps(w, indent=1))


if __name__ == "__main__":
    main()
