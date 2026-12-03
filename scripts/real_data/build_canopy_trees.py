#!/usr/bin/env python3
"""Product 3: canopy height model (DSM - DEM) at 1 m and a tree table derived from it.

Inputs : data/real/cache/lidar/lidar_{dem,dsm,src}_1m.npy (fetch_lidar.py), aerial_1m.tif (build_aerial.py),
         project OSM building footprints (data/cache/osm/queenstown_env.json) + QLDC/LINZ building outlines,
         project road bridges (roads_ue5.json), QLDC park/street trees with species (training labels).
Outputs (data/real/vegetation/):
  chm_1m.tif            float32 m above ground, buildings/bridges zeroed, NaN = no LiDAR (game grid 18894 x 12245)
  structure_mask_1m.png uint8 255 = building or bridge (excluded)
  trees.csv             one row per detected crown: id, x_cm, y_cm, ground_z_cm, height_m, crown_diam_m, type,
                        type_conf, imagery_green, lidar_survey, d_road_centre_m, d_road_edge_m (nearest way of the
                        project OSM road file, edge = centre - width/2), d_engineered_centre_m, road
Heavy job: NZ_MIN_AVAIL_GB=6 scripts/ue_lock.sh .venv/bin/python scripts/real_data/build_canopy_trees.py
  trees_summary.json    counts, classifier accuracy, comparison with QLDC Trees_3D
Types: conifer | columnar (Lombardy poplar and other fastigiate) | broadleaf (incl. willow) | shrub
"""
from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import rasterio
from PIL import Image
from rasterio.features import rasterize
from scipy.ndimage import gaussian_filter, maximum_filter
from scipy.spatial import cKDTree
from shapely.geometry import shape, LineString, mapping
from skimage.segmentation import watershed
from skimage.measure import regionprops

from common import CACHE, REAL, REPO, NZDATA, WORK, HX, HY, grid, game_crs, latlon_to_game_cm
from rasterio.windows import Window
from rasterops import write_geotiff

OUT = REAL / "vegetation"
OUT.mkdir(parents=True, exist_ok=True)
LID = CACHE / "lidar"
TILE = 2048
PAD = 48
MIN_H = 1.5
TYPES = ["conifer", "columnar", "broadleaf", "shrub"]


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def to_eqc(geom_game):
    def conv(c):
        if c and isinstance(c[0], (int, float)):
            return [c[0] / 100.0, -c[1] / 100.0]
        return [conv(cc) for cc in c]
    return {"type": geom_game["type"], "coordinates": conv(geom_game["coordinates"])}


def structure_mask(W, H, tr):
    shapes = []
    # project OSM buildings (lat/lon)
    env = json.loads((REPO / "data/cache/osm/queenstown_env.json").read_text())
    nb = 0
    for e in env["elements"]:
        if "building" in e.get("tags", {}) and len(e.get("geometry", [])) >= 4:
            xs, ys = latlon_to_game_cm(np.array([p["lat"] for p in e["geometry"]]), np.array([p["lon"] for p in e["geometry"]]))
            ring = [[float(x) / 100, -float(y) / 100] for x, y in zip(xs, ys)]
            shapes.append((shape({"type": "Polygon", "coordinates": [ring]}).buffer(1.0), 1))
            nb += 1
    # QLDC / LINZ building outlines
    f = REAL / "vectors/qldc/building_outlines_game.geojson"
    nq = 0
    if f.exists():
        for ft in json.loads(f.read_text())["features"]:
            if ft.get("geometry"):
                shapes.append((shape(to_eqc(ft["geometry"])).buffer(1.0), 1))
                nq += 1
    # bridges from the project road network
    roads = json.loads((NZDATA / "roads_ue5.json").read_text())
    nbr = 0
    for r in roads:
        if r.get("bridge") and len(r["points_cm"]) >= 2:
            ls = LineString([(p[0] / 100, -p[1] / 100) for p in r["points_cm"]])
            shapes.append((ls.buffer(r.get("width_cm", 800) / 200 + 3.0), 1))
            nbr += 1
    log(f"structure mask: {nb} OSM buildings, {nq} QLDC/LINZ outlines, {nbr} bridge segments")
    return rasterize(((mapping(g), v) for g, v in shapes), out_shape=(H, W), transform=tr, fill=0, dtype="uint8").astype(bool)


def species_class(name: str | None):
    if not name:
        return None
    n = name.lower()
    if "italica" in n or "fastigiata" in n or "columnar" in n or "lombardy" in n:
        return "columnar"
    con = ("pinus", "pseudotsuga", "larix", "cupressus", "picea", "cedrus", "abies", "sequoia", "chamaecyparis",
           "thuja", "taxus", "juniperus", "araucaria", "metasequoia", "cryptomeria", "calocedrus", "cupressocyparis",
           "podocarpus", "prumnopitys", "dacrydium", "libocedrus", "tsuga", "sequoiadendron", "taxodium", "pine", "fir",
           "cypress", "cedar", "spruce", "larch", "redwood")
    if any(c in n for c in con):
        return "conifer"
    if n.startswith("other"):
        return None
    return "broadleaf"


def detect_tile(chm, struct):
    """Return list of (row, col, h, area_px, top_mask_pixels(rows, cols), mean_h) for crowns in a tile."""
    c = np.where(np.isfinite(chm) & ~struct, chm, 0).astype(np.float32)
    s = gaussian_filter(c, 0.8)
    # height-adaptive local maxima: window radius grows with height
    peaks = np.zeros(s.shape, bool)
    for lo, hi, r in ((MIN_H, 6, 1), (6, 12, 2), (12, 22, 3), (22, 200, 4)):
        mx = maximum_filter(s, size=2 * r + 1)
        peaks |= (s == mx) & (s >= lo) & (s < hi)
    pr, pc = np.nonzero(peaks)
    markers = np.zeros(s.shape, np.int32)
    markers[pr, pc] = np.arange(1, len(pr) + 1)
    mask = s >= MIN_H * 0.8
    lab = watershed(-s, markers, mask=mask)
    return c, s, lab, pr, pc


def main():
    W, H, tr = grid(1.0)
    log("loading LiDAR")
    dem = np.load(LID / "lidar_dem_1m.npy", mmap_mode="r")
    dsm = np.load(LID / "lidar_dsm_1m.npy", mmap_mode="r")
    srcs = np.load(LID / "lidar_src_1m.npy", mmap_mode="r")
    struct = structure_mask(W, H, tr)
    Image.fromarray((struct * 255).astype(np.uint8)).save(OUT / "structure_mask_1m.png")

    log("CHM (memory-mapped, strips)")
    chm_path = WORK / "chm_1m.npy"
    tmp = WORK / "chm_1m.tmp.npy"
    chm = np.lib.format.open_memmap(tmp, mode="w+", dtype=np.float32, shape=(H, W))
    prof = dict(driver="GTiff", width=W, height=H, count=1, dtype="float32", crs=game_crs(), transform=tr, tiled=True,
                blockxsize=512, blockysize=512, compress="deflate", predictor=3, nodata=float("nan"), BIGTIFF="IF_SAFER")
    with rasterio.open(OUT / "chm_1m.tif", "w", **prof) as dch:
        for r0 in range(0, H, 512):
            r1 = min(H, r0 + 512)
            c = np.asarray(dsm[r0:r1]) - np.asarray(dem[r0:r1])
            c = np.clip(c, 0, 90)
            c[struct[r0:r1]] = 0
            chm[r0:r1] = c
            dch.write(c[None], window=Window(0, r0, W, r1 - r0))
    chm.flush(); del chm
    tmp.rename(chm_path)
    chm = np.load(chm_path, mmap_mode="r")
    aer = rasterio.open(REAL / "aerial/aerial_1m.tif")

    rows = []
    log("detecting crowns")
    for r0 in range(0, H, TILE):
        for c0 in range(0, W, TILE):
            R0, C0 = max(0, r0 - PAD), max(0, c0 - PAD)
            R1, C1 = min(H, r0 + TILE + PAD), min(W, c0 + TILE + PAD)
            sub = np.asarray(chm[R0:R1, C0:C1])
            if not np.isfinite(sub).any() or np.nanmax(sub) < MIN_H:
                continue
            craw, s, lab, pr, pc = detect_tile(sub, struct[R0:R1, C0:C1])
            del sub
            if len(pr) == 0:
                continue
            g = aer.read(window=Window(C0, R0, C1 - C0, R1 - R0)).astype(np.float32)
            st_sub = struct[R0:R1, C0:C1]
            tile_rows = []
            for rp in regionprops(lab, intensity_image=s):
                i = rp.label - 1
                rr, cc = pr[i], pc[i]
                gr, gc = rr + R0, cc + C0
                if not (r0 <= gr < r0 + TILE and c0 <= gc < c0 + TILE):
                    continue
                coords = rp.coords
                hv = craw[coords[:, 0], coords[:, 1]]   # unsmoothed CHM: smoothing lowers peaks ~1 m
                h = float(hv.max())
                top = coords[hv >= 0.6 * h]
                col = g[:, top[:, 0], top[:, 1]]
                m = col.mean(axis=1)
                bright = col.mean(axis=0)
                tot = m.sum() + 1e-3
                tile_rows.append((gc, gr, h, rp.area, float(hv.mean()), m[0], m[1], m[2], float(bright.std()),
                                  (2 * m[1] - m[0] - m[2]) / tot, int(srcs[gr, gc])))
            if tile_rows:
                rows.append(np.array(tile_rows, np.float64))
        log(f"  row {r0}: {sum(len(a) for a in rows)} crowns")
    A = np.concatenate(rows)
    del rows
    aer.close()
    log(f"{len(A)} crowns detected")

    # ---- features
    col, row, h, area, hmean = A[:, 0], A[:, 1], A[:, 2], A[:, 3], A[:, 4]
    R, G, B, tex, exg, surv = A[:, 5], A[:, 6], A[:, 7], A[:, 8], A[:, 9], A[:, 10]
    diam = 2 * np.sqrt(area / np.pi)
    dx, dy = 2 * HX / W, 2 * HY / H
    X = -HX + (col + 0.5) * dx
    Y = -HY + (row + 0.5) * dy
    gz = np.asarray(dem[row.astype(int), col.astype(int)]) * 100.0
    bright = (R + G + B) / 3
    feats = np.c_[h, diam, diam / np.maximum(h, 0.5), hmean / np.maximum(h, 0.5), R, G, B, bright,
                  G / (R + G + B + 1e-3), B / (R + G + B + 1e-3), tex, exg]

    # ---- labels from QLDC park/street trees with species (matched within 3 m)
    dom = json.loads((REAL / "vectors/qldc/park_trees_species_domain.json").read_text())
    pts = json.loads((REAL / "vectors/qldc/park_trees_game.geojson").read_text())["features"]
    lab_xy, lab_c = [], []
    for f in pts:
        g = f.get("geometry")
        if not g or g["type"] != "Point":
            continue
        k = species_class(dom.get(f["properties"].get("TREENME") or "", None))
        if k:
            lab_xy.append(g["coordinates"][:2]); lab_c.append(k)
    lab_xy = np.array(lab_xy)
    kd = cKDTree(np.c_[X, Y])
    dist, idx = kd.query(lab_xy, distance_upper_bound=300.0)
    ok = np.isfinite(dist) & (h[np.minimum(idx, len(h) - 1)] >= 4.0)
    tr_idx = idx[ok]
    tr_lab = np.array([TYPES.index(c) for c in np.array(lab_c)[ok]])
    # one label per crown
    _, first = np.unique(tr_idx, return_index=True)
    tr_idx, tr_lab = tr_idx[first], tr_lab[first]
    log(f"training crowns: {len(tr_idx)} " + str({TYPES[k]: int((tr_lab == k).sum()) for k in range(3)}))

    # add rural conifer / broadleaf examples from OSM leaf_type where present
    osmf = REAL / "vectors/osm/osm_features_game.geojson"
    extra = 0
    if osmf.exists():
        from shapely.prepared import prep
        from shapely.strtree import STRtree
        polys, cls = [], []
        for ft in json.loads(osmf.read_text())["features"]:
            p = ft["properties"]
            lt = p.get("leaf_type")
            if p.get("osm_kind") == "area" and lt in ("needleleaved", "broadleaved") and \
                    (p.get("natural") == "wood" or p.get("landuse") == "forest"):
                try:
                    polys.append(shape(ft["geometry"]).buffer(-500)); cls.append(0 if lt == "needleleaved" else 2)
                except Exception:  # noqa
                    pass
        if polys:
            import shapely
            tree = STRtree(polys)
            cand = np.nonzero(h >= 6)[0]
            pts_ = shapely.points(X[cand], Y[cand])
            pi, ti = tree.query(pts_, predicate="within")
            rng = np.random.default_rng(0)
            sel = rng.permutation(len(pi))[:6000]
            add_idx = cand[pi[sel]]
            add_lab = np.array(cls)[ti[sel]]
            keep = ~np.isin(add_idx, tr_idx)
            tr_idx = np.r_[tr_idx, add_idx[keep]]
            tr_lab = np.r_[tr_lab, add_lab[keep]]
            extra = int(keep.sum())
    log(f"OSM leaf_type examples added: {extra}")

    from sklearn.ensemble import RandomForestClassifier
    from sklearn.model_selection import cross_val_predict
    from sklearn.metrics import confusion_matrix
    clf = RandomForestClassifier(n_estimators=200, min_samples_leaf=3, class_weight="balanced", n_jobs=8, random_state=0)
    Xtr, ytr = feats[tr_idx], tr_lab
    pred_cv = cross_val_predict(clf, Xtr, ytr, cv=5)
    cm = confusion_matrix(ytr, pred_cv, labels=[0, 1, 2])
    acc = float((pred_cv == ytr).mean())
    log(f"cross-validated accuracy {acc:.3f}\n{cm}")
    clf.fit(Xtr, ytr)
    proba = clf.predict_proba(feats)
    cls_ = clf.classes_[proba.argmax(1)]
    conf = proba.max(1)
    types = np.array(TYPES)[cls_]
    types = np.where(h < 4.0, "shrub", types)
    conf = np.where(h < 4.0, 1.0, conf)
    green = exg > 0.02

    log("road distances")
    from roadframe import RoadFrame
    rf = RoadFrame()
    rd = rf.distances(X, Y)
    log("writing trees.csv")
    order = np.lexsort((X, Y))
    with open(OUT / "trees.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "x_cm", "y_cm", "ground_z_cm", "height_m", "crown_diam_m", "type", "type_conf",
                    "imagery_green", "lidar_survey", "d_road_centre_m", "d_road_edge_m", "d_engineered_centre_m", "road"])
        for n, i in enumerate(order):
            w.writerow([n, f"{X[i]:.0f}", f"{Y[i]:.0f}", f"{gz[i]:.0f}", f"{h[i]:.2f}", f"{diam[i]:.1f}", types[i],
                        f"{conf[i]:.2f}", int(green[i]), int(surv[i]), f"{rd['d_street_centre'][i]:.1f}",
                        f"{rd['d_street_edge'][i]:.1f}", f"{rd['d_eng_centre'][i]:.1f}", rf.sname[rd['street_idx'][i]]])
    near = rd["d_street_edge"]

    # ---- compare with QLDC Trees_3D (LiDAR-derived, Wakatipu 2021)
    cmp = {}
    t3 = REAL / "vectors/qldc/trees_3d_game.geojson"
    if t3.exists():
        F = json.loads(t3.read_text())["features"]
        P = np.array([f["geometry"]["coordinates"][:2] for f in F if f.get("geometry")])
        Hh = np.array([f["properties"].get("height") or 0 for f in F if f.get("geometry")])
        tall = h >= 4
        kd2 = cKDTree(np.c_[X[tall], Y[tall]])
        d2, i2 = kd2.query(P, distance_upper_bound=300.0)
        m2 = np.isfinite(d2)
        hh = h[tall][i2[m2]]
        cmp = {"qldc_trees3d_points": int(len(P)), "matched_within_3m_pct": float(m2.mean() * 100),
               "height_diff_ours_minus_qldc_mean_m": float((hh - Hh[m2]).mean()),
               "height_diff_rms_m": float(np.sqrt(((hh - Hh[m2]) ** 2).mean())),
               "our_trees_ge4m": int(tall.sum())}
        log(cmp)
    summ = {"crowns": int(len(A)), "by_type": {t: int((types == t).sum()) for t in TYPES},
            "within_30m_of_road_edge": int((near <= 30).sum()), "within_300m_of_road_edge": int((near <= 300).sum()),
            "by_type_within_30m": {t: int(((types == t) & (near <= 30)).sum()) for t in TYPES},
            "imagery_not_green_pct": float((~green).mean() * 100),
            "classifier": {"model": "RandomForest(200), features: height, crown diam, diam/height, mean/max height, "
                                    "crown-top RGB, brightness, chromaticity, texture, excess green",
                           "training_crowns": int(len(tr_idx)), "osm_leaf_type_examples": extra,
                           "cv_accuracy": acc, "confusion_rows_true_cols_pred": cm.tolist(),
                           "labels": TYPES[:3]},
            "qldc_trees3d_comparison": cmp,
            "min_height_m": MIN_H, "shrub_below_m": 4.0}
    (OUT / "trees_summary.json").write_text(json.dumps(summ, indent=1))
    log("done", json.dumps(summ["by_type"]))


if __name__ == "__main__":
    main()
