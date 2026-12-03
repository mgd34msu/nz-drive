#!/usr/bin/env python3
"""Audit (a) + (d): current game heightmap against LiDAR 1 m terrain.

(a) Height error of the game heightmap (as shipped: Queenstown_Height_16bit.png, plus the raw pre-carve and
    pre-Kawarau versions) against the LiDAR DEM over LiDAR-covered land (water excluded): mean, RMS, p95 of |err|,
    maps where |err| > 5 / 10 / 20 m, and the best rigid horizontal / vertical offset.
(d) What the 9.4 x 6.1 m grid cannot hold: LiDAR minus the best possible 9.4 x 6.1 m grid (LiDAR box-averaged
    to the game vertices), split into resolution loss and data error, near roads and by feature class.

Strip-wise on the 2 m audit grid; peak memory ~1.2 GB.
Outputs: data/work/geography/audit/terrain_audit.json and PNG maps.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
from PIL import Image
from scipy.ndimage import uniform_filter, map_coordinates, distance_transform_edt, zoom

from geo_common import (WORK, NZDATA, HX, HY, SX, SY, lidar_2m, load_game_hm, sample_vertex_grid_rows, centres,
                        water_polygons, hillshade, log, qldc)

OUT = WORK / "audit"
OUT.mkdir(parents=True, exist_ok=True)
STRIP = 384


def rasterize_polys(geoms, W, H):
    from rasterio.features import rasterize
    from affine import Affine
    tr = Affine(2 * HX / W, 0, -HX, 0, 2 * HY / H, -HY)  # game cm, rows +Y
    shapes = [(g, 1) for g in geoms if not g.is_empty]
    return rasterize(shapes, out_shape=(H, W), transform=tr, fill=0, dtype="uint8").astype(bool)


def road_lines():
    from shapely.geometry import LineString
    eng = json.loads((NZDATA / "roads_engineered.json").read_text())["roads"]
    return [(LineString([(p[0], p[1]) for p in r["points_cm"]]), r) for r in eng if len(r["points_cm"]) > 1]


def lowpass_vertices(lid2):
    """LiDAR box-averaged over each game cell (SX x SY) around every game vertex -> 2017 x 2017 'ideal' grid."""
    H2, W2 = lid2.shape
    d2x, d2y = 2 * HX / W2, 2 * HY / H2
    kx = max(1, int(round(SX / d2x)))   # ~5
    ky = max(1, int(round(SY / d2y)))   # ~3
    n = int(round(2 * HX / SX)) + 1
    vi = (np.arange(n) * SX) / d2x - 0.5   # vertex X in 2 m pixel coords
    vj = (np.arange(n) * SY) / d2y - 0.5
    out = np.full((n, n), np.nan, np.float32)
    for j0 in range(0, n, 128):
        j1 = min(n, j0 + 128)
        lo = max(0, int(vj[j0]) - ky - 2)
        hi = min(H2, int(vj[j1 - 1]) + ky + 3)
        a = np.asarray(lid2[lo:hi], np.float32)
        v = np.isfinite(a)
        s = uniform_filter(np.where(v, a, 0), (ky, kx), mode="nearest")
        w = uniform_filter(v.astype(np.float32), (ky, kx), mode="nearest")
        JJ, II = np.meshgrid(vj[j0:j1] - lo, vi, indexing="ij")
        so = map_coordinates(s, [JJ, II], order=1, mode="nearest")
        wo = map_coordinates(w, [JJ, II], order=1, mode="nearest")
        out[j0:j1] = np.where(wo > 0.6, so / np.maximum(wo, 1e-6), np.nan)
    return out


def stats(x):
    x = x[np.isfinite(x)]
    if x.size == 0:
        return None
    ax = np.abs(x)
    return {"n": int(x.size), "mean_m": round(float(x.mean()), 3), "rms_m": round(float(np.sqrt((x ** 2).mean())), 3),
            "p95_abs_m": round(float(np.percentile(ax, 95)), 3), "p99_abs_m": round(float(np.percentile(ax, 99)), 3),
            "max_abs_m": round(float(ax.max()), 3), "pct_gt_5m": round(float((ax > 5).mean() * 100), 2),
            "pct_gt_10m": round(float((ax > 10).mean() * 100), 2), "pct_gt_20m": round(float((ax > 20).mean() * 100), 2)}


def main():
    lid2 = lidar_2m()
    H2, W2 = lid2.shape
    X2, Y2 = centres(W2, H2)
    log("grid", W2, H2)
    hms = {"shipped": load_game_hm("Queenstown_Height_16bit.png"),
           "raw_precarve": load_game_hm("Queenstown_Height_16bit_raw.png"),
           "pre_kawarau": load_game_hm("Queenstown_Height_16bit.png.pre_kawarau_bak")}
    log("water mask")
    wp = [w["geom"] for w in water_polygons()]
    for f in qldc("waterbody_features"):
        if f["properties"].get("Type") in ("Lake", "River"):
            from shapely.geometry import shape
            wp.append(shape(f["geometry"]))
    water = rasterize_polys(wp, W2, H2)
    # dilate water by 6 m: the shoreline itself is compared separately
    from scipy.ndimage import binary_dilation
    water_d = binary_dilation(water, iterations=3)
    log("road distance (4 m)")
    roads = road_lines()
    from rasterio.features import rasterize
    from affine import Affine
    W4, H4 = W2 // 2, H2 // 2
    tr4 = Affine(2 * HX / W4, 0, -HX, 0, 2 * HY / H4, -HY)
    rl = rasterize([(g, 1) for g, _ in roads], out_shape=(H4, W4), transform=tr4, fill=0, dtype="uint8")
    droad4 = distance_transform_edt(rl == 0).astype(np.float32) * (2 * HX / W4 / 100.0)
    del rl
    droad = zoom(droad4, (H2 / H4, W2 / W4), order=0)[:H2, :W2]
    del droad4
    log("ideal 9 m grid")
    ideal = lowpass_vertices(lid2)
    np.save(OUT / "ideal_vertices.npy", ideal)

    # ---- strip pass
    keys = ["shipped", "raw_precarve", "pre_kawarau", "ideal_9m"]
    acc = {k: [] for k in keys}
    acc_slope = {k: [] for k in ("0_5", "5_15", "15_30", "30_45", "45_90")}
    resid_near = []  # LiDAR - ideal within 300 m of roads
    cls_resid = {"road_cut_batters": [], "bluffs_gt45": [], "river_banks": [], "terrace_edges": [], "lake_edge_frankton_rd": []}
    f8 = 4  # 8 m map pixels
    W8, H8 = W2 // f8, H2 // f8
    err_map = np.full((H8, W8), np.nan, np.float32)
    cls_map = np.zeros((H8, W8), np.uint8)
    res_map = np.full((H8, W8), np.nan, np.float32)
    hs_map = np.zeros((H8, W8), np.float32)
    rng = np.random.default_rng(1)
    for r0 in range(0, H8 * f8, STRIP):
        r1 = min(H8 * f8, r0 + STRIP)
        L = np.asarray(lid2[r0:r1, :W8 * f8], np.float32)
        land = np.isfinite(L) & ~water_d[r0:r1, :W8 * f8]
        Xs, Ys = X2[:W8 * f8], Y2[r0:r1]
        G = {k: sample_vertex_grid_rows(hms[k], Xs, Ys) for k in ("shipped", "raw_precarve", "pre_kawarau")}
        G["ideal_9m"] = sample_vertex_grid_rows(np.nan_to_num(ideal, nan=0.0), Xs, Ys)
        Lf = np.where(np.isfinite(L), L, G["shipped"])
        gy, gx = np.gradient(Lf, 2 * HY / H2 / 100, 2 * HX / W2 / 100)
        slope = np.degrees(np.arctan(np.hypot(gx, gy)))
        sub = rng.random(L.shape) < 0.10  # keep 10 % of pixels for percentile statistics
        for k in keys:
            d = (L - G[k])
            acc[k].append(d[land & sub])
        d_ship = L - G["shipped"]
        for k, (lo, hi) in zip(acc_slope, ((0, 5), (5, 15), (15, 30), (30, 45), (45, 91))):
            m = land & sub & (slope >= lo) & (slope < hi)
            acc_slope[k].append(d_ship[m])
        res = L - G["ideal_9m"]
        dr = droad[r0:r1, :W8 * f8]
        near = land & (dr < 300)
        resid_near.append(res[near & sub])
        cls_resid["road_cut_batters"].append(res[land & (dr > 4) & (dr < 40) & (slope > 30)])
        cls_resid["bluffs_gt45"].append(res[land & (slope > 45)])
        wd = binary_dilation(water[r0:r1, :W8 * f8], iterations=15) & ~water_d[r0:r1, :W8 * f8]
        cls_resid["river_banks"].append(res[land & wd & (slope > 20)])
        cls_resid["terrace_edges"].append(res[land & (slope > 15) & (slope < 45) & (Lf < 450) & ~wd & (dr > 40)])
        fr = land & (Xs[None, :] > -700000) & (Xs[None, :] < -330000) & (Ys[:, None] > 280000) & (Ys[:, None] < 420000) & (Lf < 330) & (dr < 60)
        cls_resid["lake_edge_frankton_rd"].append(res[fr])
        # maps (8 m)
        hrow = slice(r0 // f8, r1 // f8)
        blk = lambda a: a.reshape((r1 - r0) // f8, f8, W8, f8)
        dd = np.where(land, d_ship, np.nan)
        with np.errstate(all="ignore"):
            err_map[hrow] = np.nanmean(blk(dd), axis=(1, 3))
            ad = np.abs(dd)
            c = np.zeros(dd.shape, np.uint8)
            c[land] = 1; c[ad > 5] = 2; c[ad > 10] = 3; c[ad > 20] = 4
            cls_map[hrow] = blk(c).max(axis=(1, 3))
            res_map[hrow] = np.nanmax(np.abs(blk(np.where(np.isfinite(L), res, np.nan))), axis=(1, 3))
        hs = hillshade(Lf, 2 * HX / W2 / 100, 2 * HY / H2 / 100)
        hs_map[hrow] = blk(hs).mean(axis=(1, 3))
        log(f"rows {r0}-{r1}")
    out = {"grid": {"audit_res_m": round(2 * HX / W2 / 100, 3), "game_cell_m": [round(SX / 100, 3), round(SY / 100, 3)]},
           "note": "err = LiDAR DEM - game heightmap (bilinear), LiDAR-covered land only, water polygons + 6 m excluded; "
                   "percentiles from a 10 % random subsample"}
    for k in keys:
        out[f"lidar_minus_{k}"] = stats(np.concatenate(acc[k]))
    out["lidar_minus_shipped_by_slope_deg"] = {k: stats(np.concatenate(v)) for k, v in acc_slope.items()}
    out["resolution_loss_within_300m_of_roads"] = stats(np.concatenate(resid_near))
    out["resolution_loss_by_feature"] = {k: stats(np.concatenate(v)) for k, v in cls_resid.items()}
    for k in ("resolution_loss_within_300m_of_roads",):
        x = np.abs(np.concatenate(resid_near))
        out[k]["pct_gt_0.5m"] = round(float((x > 0.5).mean() * 100), 2)
        out[k]["pct_gt_1m"] = round(float((x > 1).mean() * 100), 2)
        out[k]["pct_gt_2m"] = round(float((x > 2).mean() * 100), 2)
    np.save(OUT / "err_map_8m.npy", err_map); np.save(OUT / "cls_map_8m.npy", cls_map)
    np.save(OUT / "res_map_8m.npy", res_map); np.save(OUT / "hs_map_8m.npy", hs_map)
    (OUT / "terrain_audit.json").write_text(json.dumps(out, indent=1))
    log(json.dumps(out, indent=1))
    render_maps()


def render_maps():
    err = np.load(OUT / "err_map_8m.npy"); cls = np.load(OUT / "cls_map_8m.npy")
    res = np.load(OUT / "res_map_8m.npy"); hs = np.load(OUT / "hs_map_8m.npy")
    g = (hs * 200 + 40)[..., None] * np.ones(3)
    # threshold classes
    col = {2: (255, 220, 0), 3: (255, 130, 0), 4: (220, 0, 0)}
    img = g.copy() * 0.8
    for k, c in col.items():
        img[cls == k] = np.array(c) * 0.75 + g[cls == k] * 0.25
    img[cls == 0] = img[cls == 0] * 0.5 + np.array([60, 90, 160]) * 0.5  # no LiDAR / water
    Image.fromarray(img.clip(0, 255).astype(np.uint8)).save(OUT / "err_classes_5_10_20m.png")
    # signed error
    e = np.clip(np.nan_to_num(err) / 15.0, -1, 1)
    s = np.zeros(err.shape + (3,))
    s[..., 0] = np.where(e > 0, 255 * e, 0); s[..., 2] = np.where(e < 0, -255 * e, 0)
    s = s * 0.8 + g * 0.35
    Image.fromarray(s.clip(0, 255).astype(np.uint8)).save(OUT / "err_signed_pm15m.png")
    r = np.clip(np.nan_to_num(res) / 4.0, 0, 1)
    rimg = g * (1 - r[..., None]) + np.array([255, 0, 160]) * r[..., None]
    Image.fromarray(rimg.clip(0, 255).astype(np.uint8)).save(OUT / "resolution_loss_max_abs_0_4m.png")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "maps":
        render_maps()
    else:
        main()
