#!/usr/bin/env python3
"""Every measured crown -> species, model archetype, trunk position on the ground, scale; per 200 m cell.

Inputs (through vegdata): trees.csv, land cover, terrain (the heightmap the game imports), growth mask, structure
mask, water class, cliff sink, council species records, hedge lines (data/work/vegetation/hedge_lines.geojson
from build_hedges.py; crowns inside clipped-hedge lines are replaced by hedge modules).

Outputs:
  data/work/vegetation/placements.npz                    all columns, for previews and statistics
  ue5/NZDrive/Content/NZData/Vegetation/veg_instances.bin  records (see FORMAT), sorted by cell
  ue5/NZDrive/Content/NZData/Vegetation/veg_index.json     cells -> [offset, count], archetypes, species, terrain stamp
  data/work/vegetation/placement_stats.json

Light job: peak ~1.5 GB.  Usage: build_placements.py [--terrain game|base]
"""
import argparse
import json
import math
import os
import sys
import time
from collections import Counter

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vegdata as V  # noqa: E402
import species as S  # noqa: E402

OUT_DIR = V.NZDATA / "Vegetation"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# record: x, y, z (cm, on the manifest heightmap), z2 (cm, on terrain_base 2 m), yaw (deg), height (m), crown (m), arch, variant seed, flags, species  (little endian)
REC = np.dtype([("x", "<f4"), ("y", "<f4"), ("z", "<f4"), ("z2", "<f4"), ("yaw", "<f4"), ("h", "<f4"), ("cd", "<f4"),
                ("arch", "u1"), ("seed", "u1"), ("flags", "u1"), ("sp", "u1")])
FLAG_NEAR_ROAD = 1      # trunk within 30 m of a road edge
FLAG_MOVED = 2          # trunk moved off seal / building / water
FLAG_COUNCIL = 4        # species from a council record
FLAG_HEDGE_MODULE = 8   # hedge module (h = module height, cd = depth, length in yaw record is not used; see hedges)


def hash_u(ids, k):
    """Deterministic uniform [0,1) per id and stream k (splitmix64)."""
    with np.errstate(over="ignore"):
        return _hash_u(ids, k)


def _hash_u(ids, k):
    z = (ids.astype(np.uint64) * np.uint64(0x9E3779B97F4A7C15) + np.uint64((k * 0xBF58476D1CE4E5B9 + 0x632BE59BD9B4E5) & 0xFFFFFFFFFFFFFFFF)) & np.uint64(0xFFFFFFFFFFFFFFFF)
    z = (z ^ (z >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
    z = (z ^ (z >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
    z = z ^ (z >> np.uint64(31))
    return (z >> np.uint64(11)).astype(np.float64) / float(1 << 53)


def pick(u, table):
    """table = [(p, species), ...] (p need not sum to 1) -> species index per u."""
    ps = np.array([p for p, _ in table], dtype=np.float64)
    cs = np.cumsum(ps / ps.sum())
    idx = np.searchsorted(cs, u, side="right").clip(0, len(table) - 1)
    codes = np.array([S.SP[s] for _, s in table])
    return codes[idx]


def block_fractions(lc, classes, block=5):
    """Fraction of `classes` in block x block pixel blocks (2 m pixels -> 10 m blocks)."""
    h, w = lc.shape
    hh, ww = h // block * block, w // block * block
    m = np.isin(lc[:hh, :ww], classes).reshape(hh // block, block, ww // block, block)
    return m.mean(axis=(1, 3)).astype(np.float32)


def sample_block(frac, x, y, block_m=10.0):
    col = ((x + V.HX) / (block_m * 100.0)).astype(np.int64).clip(0, frac.shape[1] - 1)
    row = ((y + V.HY) / (block_m * 100.0)).astype(np.int64).clip(0, frac.shape[0] - 1)
    return frac[row, col]


def council_trees():
    pts, sps = [], []
    for f in (V.REAL / "vectors/qldc/park_trees_game.geojson", V.REAL / "corridor/street_trees_council.geojson"):
        dom = json.load(open(V.REAL / "vectors/qldc/park_trees_species_domain.json"))
        for ft in V.load_geojson(f):
            g = ft.get("geometry") or {}
            if g.get("type") != "Point":
                continue
            sp = S.council_species(dom.get(str(ft["properties"].get("TREENME")), ""))
            if sp is None:
                continue
            pts.append(g["coordinates"][:2])
            sps.append(S.SP[sp])
    pts = np.asarray(pts, dtype=np.float64)
    sps = np.asarray(sps, dtype=np.int16)
    # dedupe (park layer and corridor copy overlap)
    key = np.round(pts / 50.0).astype(np.int64)
    _, keep = np.unique(key[:, 0] * 10_000_000 + key[:, 1], return_index=True)
    return pts[keep], sps[keep]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--terrain", default="game", choices=["game", "base"])
    args = ap.parse_args()
    t0 = time.time()
    T = V.load_trees()
    n = len(T["x"])
    ids = T["id"]
    x, y = T["x"].copy(), T["y"].copy()
    h = T["h"].astype(np.float64)
    cd = T["cd"].astype(np.float64)
    typ = T["type"]
    print(f"crowns {n}")

    terr = V.Terrain(args.terrain)
    terrains = {"game": V.Terrain("game"), "base": V.Terrain("base")}
    lc, lcg = V.landcover()
    alt = terr.z_cm(x, y) / 100.0
    slope = terr.slope_deg(x, y, 400.0)

    # neighbourhood fractions (10 m blocks, smoothed)
    f_con = ndimage.uniform_filter(block_fractions(lc, [5]), 5)            # ~50 m
    f_con_wide = ndimage.uniform_filter(block_fractions(lc, [5]), 21)      # ~200 m
    f_broad = ndimage.uniform_filter(block_fractions(lc, [6]), 5)
    f_urb = ndimage.uniform_filter(block_fractions(lc, [12, 13]), 9)        # ~90 m built density
    f_scrub = ndimage.uniform_filter(block_fractions(lc, [4]), 5)
    fc, fcw, fb, fu, fs = (sample_block(a, x, y) for a in (f_con, f_con_wide, f_broad, f_urb, f_scrub))
    lc_pt = V.sample_nearest((lc, lcg), x, y)

    # water distance (4 m)
    wc, wg = V.water_class()
    w4 = wc[::2, ::2] > 0
    dist_w = ndimage.distance_transform_edt(~w4).astype(np.float32) * (2 * wg.sx / 100.0)
    del w4
    wi = ((x + V.HX) / (2 * wg.sx)).astype(np.int64).clip(0, dist_w.shape[1] - 1)
    wj = ((y + V.HY) / (2 * wg.sy)).astype(np.int64).clip(0, dist_w.shape[0] - 1)
    dwater = dist_w[wj, wi]
    del dist_w
    print(f"rasters sampled {time.time() - t0:.0f}s")

    urban = fu >= 0.06
    town = fu >= 0.12
    wet = dwater <= 25.0
    forest = (fc >= 0.45) & (alt > 340)
    hill = (slope >= 12.0) | (alt >= 560.0)
    basin = ~hill
    west = x < -780000.0   # Fernhill / Bobs Cove side: mountain beech remnants

    sp = np.full(n, -1, dtype=np.int16)
    flags = np.zeros(n, dtype=np.uint8)
    u1, u2, u3 = hash_u(ids, 1), hash_u(ids, 2), hash_u(ids, 3)

    # ---- 1. council records (nearest within 3.5 m, compatible broad type) ----
    cpts, csp = council_trees()
    kd = cKDTree(cpts)
    dd, ii = kd.query(np.c_[x, y], k=1, distance_upper_bound=350.0)
    hit = np.isfinite(dd)
    cand = np.where(hit, csp[np.minimum(ii, len(csp) - 1)], -1)
    btype = {i: SPECIES_B for i, SPECIES_B in enumerate(S.SPECIES[s][2] for s in S.SPECIES_LIST)}
    btype_arr = np.array([btype[i] for i in range(len(S.SPECIES_LIST))])
    compatible = np.zeros(n, dtype=bool)
    hv = np.where(hit)[0]
    tn = np.array(["conifer", "columnar", "broadleaf", "shrub"])[typ[hv]]
    cb = btype_arr[cand[hv]]
    compatible[hv] = (tn == cb) | ((tn == "shrub") & (cb != "conifer")) | ((tn == "columnar") & (cb == "broadleaf")) | ((tn == "broadleaf") & (cb == "columnar"))
    sp[compatible] = cand[compatible]
    flags[compatible] |= FLAG_COUNCIL
    print(f"council species matched: {compatible.sum()} of {len(cpts)} council trees")

    # local council composition for town broadleaf without a direct match
    broad_codes = np.array([S.SP[s] for s in S.SPECIES_LIST if S.SPECIES[s][2] in ("broadleaf",) and S.SPECIES[s][0] not in ("CABBAGE", "SHRUB_GREEN")])
    is_bl = np.isin(csp, broad_codes)
    kd_bl = cKDTree(cpts[is_bl])
    csp_bl = csp[is_bl]
    maxh = np.array([S.SPECIES[s][1] for s in S.SPECIES_LIST], dtype=np.float64)

    free = sp < 0
    C, COL, BL, SH = 0, 1, 2, 3

    # ---- 2. conifers ----
    m = free & (typ == C)
    sel = m & (h < 6.5) & ~urban
    sp[sel] = S.SP["wilding_conifer_young"]
    sel = m & (h >= 6.5) & forest
    sp[sel] = pick(u1[sel], [(0.84, "douglas_fir"), (0.08, "european_larch"), (0.08, "corsican_pine")])
    sel = m & (h >= 6.5) & ~forest & urban
    sp[sel] = pick(u1[sel], [(0.35, "leyland_cypress"), (0.2, "garden_conifer"), (0.25, "macrocarpa"), (0.12, "radiata_pine"), (0.08, "douglas_fir")])
    sel = m & (h >= 6.5) & ~forest & ~urban & basin
    big = sel & (h >= 13)
    sp[big] = pick(u1[big], [(0.55, "radiata_pine"), (0.3, "macrocarpa"), (0.15, "douglas_fir")])
    sm = sel & (h < 13)
    sp[sm] = pick(u1[sm], [(0.45, "macrocarpa"), (0.25, "leyland_cypress"), (0.3, "radiata_pine")])
    sel = m & (h >= 6.5) & ~forest & ~urban & hill
    sp[sel] = pick(u1[sel], [(0.5, "douglas_fir"), (0.25, "corsican_pine"), (0.12, "lodgepole_pine"), (0.13, "european_larch")])
    sel = m & (sp < 0)
    sp[sel] = S.SP["garden_conifer"]

    # ---- 3. columnar ----
    m = free & (typ == COL)
    sp[m] = np.where(town[m] & (h[m] < 9) & (u1[m] < 0.4), S.SP["fastigiate_oak"], S.SP["lombardy_poplar"])

    # ---- 4. broadleaf ----
    m = free & (typ == BL)
    sel = m & wet & ~town
    sp[sel] = pick(u1[sel], [(0.72, "crack_willow"), (0.18, "black_poplar"), (0.1, "silver_birch")])
    # towns: local council composition (25 nearest broadleaf records within 400 m), height compatible
    sel = np.where(m & (sp < 0) & urban)[0]
    if len(sel):
        dk, ik = kd_bl.query(np.c_[x[sel], y[sel]], k=25, distance_upper_bound=40000.0)
        for row, tidx in enumerate(sel):
            ok = np.isfinite(dk[row])
            if not ok.any():
                continue
            cands = csp_bl[ik[row][ok]]
            fit = cands[maxh[cands] >= 0.8 * h[tidx]]
            if len(fit) == 0:
                continue
            sp[tidx] = fit[int(u2[tidx] * len(fit)) % len(fit)]
    sel = m & (sp < 0) & urban
    sp[sel] = np.where(h[sel] >= 14, pick(u1[sel], [(0.3, "sycamore"), (0.25, "english_oak"), (0.2, "ash"), (0.15, "black_poplar"), (0.1, "eucalyptus")]),
                       pick(u1[sel], [(0.3, "silver_birch"), (0.25, "garden_tree"), (0.2, "rowan"), (0.15, "cherry"), (0.1, "maple")]))
    # hills
    sel = m & (sp < 0) & hill
    gully_beech = sel & west & (alt > 420)
    sp[gully_beech] = pick(u1[gully_beech], [(0.65, "mountain_beech"), (0.2, "kanuka"), (0.15, "sycamore")])
    rest = sel & ~gully_beech
    sp[rest] = np.where(h[rest] >= 10, pick(u1[rest], [(0.5, "sycamore"), (0.15, "crack_willow"), (0.15, "black_poplar"), (0.2, "hawthorn")]),
                        pick(u1[rest], [(0.32, "kanuka"), (0.28, "hawthorn"), (0.2, "sycamore"), (0.08, "crack_willow"), (0.12, "rowan")]))
    # basin rural
    sel = m & (sp < 0)
    big = sel & (h >= 15)
    sp[big] = pick(u1[big], [(0.32, "black_poplar"), (0.2, "crack_willow"), (0.15, "english_oak"), (0.12, "sycamore"), (0.15, "eucalyptus"), (0.06, "ash")])
    mid = sel & (h >= 8) & (h < 15)
    sp[mid] = pick(u1[mid], [(0.28, "crack_willow"), (0.2, "silver_birch"), (0.18, "garden_tree"), (0.14, "hawthorn"), (0.12, "english_oak"), (0.08, "black_poplar")])
    small = sel & (h < 8)
    sp[small] = pick(u1[small], [(0.32, "hawthorn"), (0.2, "fruit_tree"), (0.25, "crack_willow"), (0.23, "rowan")])

    # ---- 5. shrubs (< 4 m) ----
    m = free & (typ == SH)
    sel = m & urban
    sp[sel] = pick(u1[sel], [(0.82, "garden_shrub"), (0.1, "flax"), (0.08, "cabbage_tree")])
    sp[sel & (sp == S.SP["cabbage_tree"]) & (h < 2.5)] = S.SP["flax"]
    sel = m & (sp < 0) & wet
    sp[sel] = pick(u1[sel], [(0.3, "flax"), (0.3, "manuka"), (0.25, "broom"), (0.15, "crack_willow")])
    sel = m & (sp < 0) & ((fc >= 0.3) | (fcw >= 0.15)) & hill
    sp[sel] = pick(u1[sel], [(0.6, "wilding_conifer_young"), (0.25, "broom"), (0.15, "sweet_briar")])
    sel = m & (sp < 0) & hill & (alt >= 800)
    sp[sel] = pick(u1[sel], [(0.5, "matagouri"), (0.2, "sweet_briar"), (0.3, "manuka")])
    sel = m & (sp < 0) & hill
    scrubby = sel & (fs >= 0.4)
    sp[scrubby] = pick(u1[scrubby], [(0.42, "broom"), (0.25, "kanuka"), (0.18, "sweet_briar"), (0.15, "matagouri")])
    rest = sel & ~scrubby
    sp[rest] = pick(u1[rest], [(0.25, "matagouri"), (0.3, "sweet_briar"), (0.45, "broom")])
    sel = m & (sp < 0)
    sp[sel] = pick(u1[sel], [(0.3, "sweet_briar"), (0.28, "broom"), (0.2, "hawthorn"), (0.22, "garden_shrub")])
    sp[(sp == S.SP["crack_willow"]) & (typ == SH)] = S.SP["manuka"]
    sp[(sp == S.SP["kanuka"]) & (h < 2.5)] = S.SP["manuka"]
    assert (sp >= 0).all()

    # ---- 6. hedge lines replace their crowns ----
    hedge_rm = np.zeros(n, dtype=bool)
    hl = V.WORK / "hedge_lines.geojson"
    if hl.exists():
        from shapely import STRtree, points
        from shapely.geometry import shape
        geoms = []
        for f in V.load_geojson(hl):
            p = f["properties"]
            if p.get("render") in ("clipped", "natural"):
                geoms.append(shape(f["geometry"]).buffer(max(0.6, 0.5 * p.get("width_m", 1.5) + 0.4) * 100.0))
        if geoms:
            tree = STRtree(geoms)
            near = (typ != C) | (h < 14)
            idx = np.where(near)[0]
            res = tree.query(points(x[idx], y[idx]), predicate="within")
            hedge_rm[idx[np.unique(res[0])]] = True
    print(f"crowns replaced by hedge modules: {hedge_rm.sum()}")

    # ---- 6b. shelterbelts and tree rows: one species per belt (planted rows), crowns widened to close the row ----
    belt_n = 0
    if hl.exists():
        from shapely import STRtree, points
        from shapely.geometry import shape
        belts = [(shape(f["geometry"]), f["properties"]) for f in V.load_geojson(hl) if f["properties"].get("render") == "trees"]
        if belts:
            polys = [g.buffer(max(1.5, 0.5 * p.get("depth_m", 3.0) / 0.42 * 0.5 + 1.0) * 100.0) for g, p in belts]
            tree_b = STRtree(polys)
            cand = np.where(~hedge_rm & (typ != SH) & ((flags & FLAG_COUNCIL) == 0))[0]
            pi, bi = tree_b.query(points(x[cand], y[cand]), predicate="within")
            from collections import defaultdict
            members = defaultdict(list)
            for a_, b_ in zip(pi, bi):
                members[int(b_)].append(int(cand[a_]))
            for b_, idx in members.items():
                idx = np.unique(np.asarray(idx))
                if len(idx) < 3:
                    continue
                vals, cnt = np.unique(sp[idx], return_counts=True)
                sp[idx] = vals[np.argmax(cnt)]
                if len(idx) >= 2:
                    kd2 = cKDTree(np.c_[x[idx], y[idx]])
                    dnn, _ = kd2.query(np.c_[x[idx], y[idx]], k=2)
                    nn_m = dnn[:, 1] / 100.0
                    width = belts[b_][1].get("depth_m", 3.0) / 0.42
                    cd[idx] = np.clip(np.maximum(cd[idx], 1.25 * nn_m), cd[idx], np.maximum(cd[idx], width * 1.1))
                belt_n += len(idx)
    print(f"crowns in shelterbelts / tree rows unified: {belt_n}")

    # ---- 7. trunk on allowed ground ----
    gm = V.growth_mask()
    stm = V.structure_mask()
    wcl = V.water_class()
    cls = V.cliff_sink()

    def bad_at(px, py, willow):
        b = (V.sample_nearest(gm, px, py) == 0) | (V.sample_nearest(stm, px, py) > 0)
        w = V.sample_nearest(wcl, px, py) > 0
        b |= w & ~willow
        b |= np.asarray(V.sample_nearest(cls, px, py)) > 0.3
        return b

    willow = np.isin(sp, [S.SP["crack_willow"], S.SP["flax"]])
    bad = bad_at(x, y, willow)
    drop = np.zeros(n, dtype=bool)
    bi = np.where(bad)[0]
    print(f"trunks on seal/building/water/cliff: {len(bi)}")
    fixed = np.zeros(len(bi), dtype=bool)
    for r_m in (0.7, 1.2, 2.0, 3.0, 4.5):
        todo = ~fixed & (0.5 * cd[bi] + 0.6 >= r_m)
        if not todo.any():
            continue
        for k in range(12):
            a = k * math.pi / 6 + 0.3
            tx = x[bi] + math.cos(a) * r_m * 100
            ty = y[bi] + math.sin(a) * r_m * 100
            ok = todo & ~fixed & ~bad_at(tx, ty, willow[bi])
            x[bi[ok]] = tx[ok]
            y[bi[ok]] = ty[ok]
            fixed |= ok
    drop[bi[~fixed]] = True
    flags[bi[fixed]] |= FLAG_MOVED
    drop |= hedge_rm
    # tiny crowns that are really grass tussock/rock noise in open pasture: keep (they are real 1.5 m+ shrubs)
    print(f"moved {fixed.sum()}, dropped (no room) {(~fixed).sum()}")

    # ---- 8. ground Z, yaw, scales ----
    trunk_r = np.clip(h * 0.012 + 0.08, 0.1, 0.6) * 100.0
    sink = 6.0 + np.tan(np.radians(np.minimum(slope, 50))) * trunk_r * 0.5 + np.where(typ == SH, 4.0, 10.0)
    zz = {}
    for nm, tr in terrains.items():
        zz[nm] = np.minimum(tr.z_cm(x, y), tr.z_min_cm(x, y, trunk_r)) - sink
    z = zz["game"]
    yaw = hash_u(ids, 4) * 360.0
    seed = (hash_u(ids, 5) * 256).astype(np.uint8)
    near_road = T["d_edge"] <= 30.0
    flags[near_road] |= FLAG_NEAR_ROAD

    arch_of_sp = np.array([S.ARCH[S.SPECIES[s][0]] for s in S.SPECIES_LIST], dtype=np.uint8)
    arch = arch_of_sp[sp]

    keep = ~drop
    np.savez_compressed(V.WORK / "placements.npz", id=ids, x=x, y=y, z=z, h=h, cd=cd, typ=typ, sp=sp, arch=arch, flags=flags,
                        keep=keep, alt=alt, slope=slope, near_road=near_road)

    # ---- 9. hedge modules ----
    hm = None
    hmf = V.WORK / "hedge_modules.npz"
    if hmf.exists():
        hm = np.load(hmf)
        print(f"hedge modules: {len(hm['x'])}")

    # ---- 10. binary per cell ----
    k = np.where(keep)[0]
    recs = np.zeros(len(k) + (len(hm["x"]) if hm is not None else 0), dtype=REC)
    recs["x"][:len(k)] = x[k]; recs["y"][:len(k)] = y[k]; recs["z"][:len(k)] = zz["game"][k]; recs["z2"][:len(k)] = zz["base"][k]
    recs["yaw"][:len(k)] = yaw[k]; recs["h"][:len(k)] = h[k]; recs["cd"][:len(k)] = cd[k]
    recs["arch"][:len(k)] = arch[k]; recs["seed"][:len(k)] = seed[k]; recs["flags"][:len(k)] = flags[k]; recs["sp"][:len(k)] = sp[k]
    if hm is not None:
        o = len(k)
        for nm, col in (("game", "z"), ("base", "z2")):
            recs[col][o:] = terrains[nm].z_min_cm(hm["x"], hm["y"], np.full(len(hm["x"]), 60.0)) - 12.0
        recs["x"][o:] = hm["x"]; recs["y"][o:] = hm["y"]
        recs["yaw"][o:] = hm["yaw"]; recs["h"][o:] = hm["h"]; recs["cd"][o:] = hm["w"]
        recs["arch"][o:] = hm["arch"]; recs["seed"][o:] = hm["seed"]; recs["flags"][o:] = FLAG_HEDGE_MODULE | hm["near_road"]
        recs["sp"][o:] = 255
        hm_len = hm["len"]
    cx, cy = V.cell_of(recs["x"], recs["y"])
    order = np.lexsort((recs["arch"], cy, cx))
    recs = recs[order]
    cx, cy = cx[order], cy[order]
    extra_len = None
    if hm is not None:
        # hedge module lengths go in a parallel float array (same order, 0 for trees)
        el = np.zeros(len(order), dtype="<f4")
        el[len(k):] = hm_len
        extra_len = el[order]
    recs.tofile(OUT_DIR / "veg_instances.bin")
    if extra_len is not None:
        extra_len.tofile(OUT_DIR / "veg_module_len.bin")
    cells = {}
    key = cx * 100000 + cy
    bounds = np.r_[0, np.where(np.diff(key) != 0)[0] + 1, len(key)]
    for a, b in zip(bounds[:-1], bounds[1:]):
        cells[f"{int(cx[a])},{int(cy[a])}"] = [int(a), int(b - a)]
    index = {
        "format": "veg_instances.bin: little-endian records of " + ", ".join(f"{nm}:{REC.fields[nm][0].str}" for nm in REC.names),
        "record_bytes": REC.itemsize, "count": int(len(recs)), "cell_cm": 20000,
        "flags": {"near_road": FLAG_NEAR_ROAD, "moved": FLAG_MOVED, "council": FLAG_COUNCIL, "hedge_module": FLAG_HEDGE_MODULE},
        "archetypes": {str(k2): v[0] for k2, v in S.ARCHETYPES.items()},
        "species": S.SPECIES_LIST,
        "terrain": {"z": {"file": os.path.basename(terrains["game"].file), "width": terrains["game"].vg.w, "mtime": terrains["game"].mtime},
                    "z2": {"file": os.path.basename(terrains["base"].file), "width": terrains["base"].vg.w, "mtime": terrains["base"].mtime}},
        "module_len_file": "veg_module_len.bin" if extra_len is not None else None,
        "cells": cells,
    }
    with open(OUT_DIR / "veg_index.json", "w") as f:
        json.dump(index, f)

    # ---- 11. statistics ----
    stats = {"crowns_in_table": int(n), "placed_trees_shrubs": int(keep.sum()), "dropped_no_room": int((drop & ~hedge_rm).sum()),
             "replaced_by_hedge": int(hedge_rm.sum()), "moved_off_seal_building_water": int((flags & FLAG_MOVED > 0).sum()),
             "council_species": int(compatible.sum()), "hedge_modules": int(len(hm["x"])) if hm is not None else 0,
             "cells": len(cells)}
    tn = ["conifer", "columnar", "broadleaf", "shrub"]
    stats["by_measured_type"] = {tn[t]: {"table": int((typ == t).sum()), "placed": int((keep & (typ == t)).sum()),
                                         "table_within_30m": int(((typ == t) & near_road).sum()),
                                         "placed_within_30m": int((keep & (typ == t) & near_road).sum())} for t in range(4)}
    stats["by_species"] = {S.SPECIES_LIST[s]: int(c) for s, c in sorted(Counter(sp[keep].tolist()).items(), key=lambda kv: -kv[1])}
    stats["by_archetype"] = {S.ARCHETYPES[int(a)][0]: int(c) for a, c in sorted(Counter(arch[keep].tolist()).items())}
    per_cell = np.array([c for _, c in cells.values()])
    stats["instances_per_cell"] = {"median": float(np.median(per_cell)), "p95": float(np.percentile(per_cell, 95)), "max": int(per_cell.max())}
    stats["terrain"] = index["terrain"]
    with open(V.WORK / "placement_stats.json", "w") as f:
        json.dump(stats, f, indent=1)
    print(json.dumps({k3: v for k3, v in stats.items() if k3 != "by_species"}, indent=1))
    print("species:", stats["by_species"])
    print(f"done {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
