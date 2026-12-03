#!/usr/bin/env python3
"""Ground-cover control maps for the landscape material and landscape grass (4 m, pixel-centre grid over the extent).

  ground_a.png  R pasture   G lawn/turf   B dry grass + tussock   A scrub ground
  ground_b.png  R forest floor   G bare rock (incl. under cliff meshes)   B scree / gravel / riverbed   A bare soil / sealed
  ground_c.png  R distance to the no-growth edge (0..1 = 0..16 m)   G paddock tone (0 lush .. 1 straw-dry)
                B canopy cover (LiDAR CHM > 2.5 m)   A wet margin (near water)
Weights in a and b sum to 255. UV in the material: u = (X + HX) / 2HX, v = (Y + HY) / 2HY.

Rules on top of data/real/landcover (style guide section 5.1 overrides the raster where they disagree):
  - basin floor (slope < 9 deg, below 520 m): tussock/dry -> pasture, kept straw-dry in its paddock (tone)
  - green 'pasture' above 950 m, or above 750 m on slopes > 22 deg -> tussock grassland
  - built-up areas (sealed + buildings >= 12 % within ~90 m): pasture -> lawn
  - canopy classes and building footprints take the cover around them; only closed canopy becomes forest floor
  - slope > 40 deg -> rock unless forest; snow (summer) -> rock; water -> gravel bed
Light job (~1.2 GB peak).
"""
import json
import math
import os
import sys
import time
import resource


def mem(tag):
    print(f'  [{tag}] maxrss {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024:.0f} MB', flush=True)

import cv2
import numpy as np
import rasterio
from rasterio.windows import Window
from scipy import ndimage

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vegdata as V  # noqa: E402

W4, H4 = 4724, 3062          # ~4.0 m texels
OUT = V.NZDATA / "Vegetation"
OUT.mkdir(parents=True, exist_ok=True)
G4 = V.Grid(W4, H4)


def resample_to4(arr, vg_or_grid, order=0):
    """Sample a raster (pixel grid or vertex grid) at the 4 m texel centres."""
    xs, _ = G4.xy(np.arange(W4), np.zeros(W4))
    _, ys = G4.xy(np.zeros(H4), np.arange(H4))
    if isinstance(vg_or_grid, V.VertexGrid):
        fi, _ = vg_or_grid.fij(xs, np.zeros_like(xs))
        _, fj = vg_or_grid.fij(np.zeros_like(ys), ys)
    else:
        fi, _ = vg_or_grid.colrow(xs, np.zeros_like(xs))
        _, fj = vg_or_grid.colrow(np.zeros_like(ys), ys)
    if order == 0:
        ii = np.clip(np.round(fi), 0, arr.shape[1] - 1).astype(np.int64)
        jj = np.clip(np.round(fj), 0, arr.shape[0] - 1).astype(np.int64)
        return np.asarray(arr)[np.ix_(jj, ii)]
    mapx = np.broadcast_to(fi[None, :].astype(np.float32), (H4, W4))
    mapy = np.broadcast_to(fj[:, None].astype(np.float32), (H4, W4))
    return cv2.remap(np.ascontiguousarray(arr, dtype=np.float32), mapx, mapy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def main():
    t0 = time.time()
    lc, lg = V.landcover()
    # class fractions at 4 m (2x2 blocks of 2 m; lc grid 9447 x 6123 -> centre-crop resample)
    lc4 = resample_to4(lc, lg, 0)
    frac = {}
    for c in range(14):
        m = (lc == c).astype(np.uint8) * 255
        frac[c] = cv2.resize(m, (W4, H4), interpolation=cv2.INTER_AREA)   # uint8 fraction * 255

    def F(c):
        return frac[c].astype(np.float32) * (1.0 / 255.0)
    del m
    mem('x')
    print(f"fractions {time.time() - t0:.0f}s")

    # terrain slope / altitude (2 m base terrain -> 4 m)
    tb = np.load(V.REAL / "terrain/terrain_base_2m.npy", mmap_mode="r")
    vg = V.VertexGrid(tb.shape[1], tb.shape[0])
    alt = cv2.resize(np.ascontiguousarray(tb[::2, ::2], dtype=np.float32), (W4, H4), interpolation=cv2.INTER_LINEAR)
    gy, gx = np.gradient(alt, 4.0)
    slope = np.degrees(np.arctan(np.hypot(gx, gy))).astype(np.float32)
    del gx, gy
    basin = (cv2.GaussianBlur(slope, (0, 0), 3) < 9.0) & (alt < 520.0)
    del tb

    # built-up density ~90 m
    built = cv2.blur(F(12) + F(13), (23, 23))
    urban = built >= 0.12

    # canopy cover from the CHM (1 m) by strips
    # canopy cover from the CHM (1 m), strip by strip straight to the 4 m grid (strips of 1024 rows ~ 256 texel rows)
    parts = []
    with rasterio.open(V.REAL / "vegetation/chm_1m.tif") as src:
        step = 1024
        for r0 in range(0, src.height, step):
            n = min(step, src.height - r0)
            a = src.read(1, window=Window(0, r0, src.width, n))
            m1 = (np.nan_to_num(a, nan=0.0) > 2.5).astype(np.float32)
            del a
            parts.append(cv2.resize(m1, (W4, max(1, int(round(n * H4 / src.height)))), interpolation=cv2.INTER_AREA))
            del m1
    canopy = cv2.resize(np.concatenate(parts, 0), (W4, H4), interpolation=cv2.INTER_LINEAR)
    del parts
    mem('x')
    print(f"canopy {time.time() - t0:.0f}s")

    # background cover under isolated canopy / buildings: the non-canopy class around
    cover_classes = [1, 2, 3, 4, 7, 8, 9, 11, 12]   # land-cover water (10) is replaced: water comes from water_class_2m
    stack = np.stack([frac[c] for c in cover_classes], 0)  # uint8
    has = stack.sum(0, dtype=np.uint16) > 51
    dom = np.argmax(stack, 0).astype(np.uint8)
    del stack
    _, (ii, jj) = ndimage.distance_transform_edt(~has, return_indices=True)
    bg = np.asarray(cover_classes, dtype=np.uint8)[dom[ii, jj]]
    del ii, jj, dom
    mem('bg')
    closed = cv2.GaussianBlur(F(5) + F(6), (0, 0), 2.5)   # ~10 m
    forest_floor = np.clip((closed - 0.45) / 0.3, 0, 1)

    # layer weights from the cover classes (soft), using bg where the pixel is canopy/building
    L = {k: np.zeros((H4, W4), np.float32) for k in ("pasture", "lawn", "dry", "scrub", "forest", "rock", "gravel", "bare")}
    cls_w = {1: "pasture", 2: "lawn", 3: "dry", 4: "scrub", 7: "rock", 8: "gravel", 9: "gravel", 11: "rock", 12: "bare"}
    for c, k in cls_w.items():
        L[k] += F(c)
    canopy_frac = F(5) + F(6) + F(13) + F(10)
    for c, k in cls_w.items():
        L[k] += canopy_frac * (bg == c)
    for c in list(frac):
        if c not in (5, 6):
            del frac[c]
    tone_dry = np.zeros((H4, W4), np.float32)
    # style-guide overrides
    move = L["dry"] * basin
    L["pasture"] += move
    L["dry"] -= move
    tone_dry += np.clip(move, 0, 1)
    high = (alt > 950) | ((alt > 750) & (slope > 22))
    move = L["pasture"] * high
    L["dry"] += move
    L["pasture"] -= move
    move = L["pasture"] * urban
    L["lawn"] += move
    L["pasture"] -= move
    steep = np.clip((slope - 38.0) / 8.0, 0, 1)
    for k in ("pasture", "lawn", "dry", "scrub"):
        mv = L[k] * steep
        L["rock"] += mv
        L[k] -= mv
    rocky_scrub = np.clip((slope - 30.0) / 10.0, 0, 1) * 0.5
    mv = L["scrub"] * rocky_scrub
    L["rock"] += mv
    L["scrub"] -= mv
    # forest floor replaces the cover under closed canopy
    # water from the geography agent's water_class_2m (real outlines): gravel / cobble bed, nothing grows
    wc0, wvg0 = V.water_class()
    wmask = (resample_to4(wc0, wvg0, 0) > 0).astype(np.float32)
    for k in L:
        L[k] *= (1 - wmask)
    L["gravel"] += wmask
    del wc0, wmask
    # lots agent: lawn / garden bed / sealed areas inside lots (NZData/lots_planting.geojson)
    lots = np.zeros((H4, W4), np.uint8)
    lp = V.NZDATA / "lots_planting.geojson"
    if lp.exists():
        code = {"lawn": 1, "bed": 2, "sealed": 3}
        for f in V.load_geojson(lp):
            cval = code.get(f["properties"].get("class"))
            g = f.get("geometry") or {}
            if not cval or g.get("type") != "Polygon":
                continue
            ring = np.asarray(g["coordinates"][0], dtype=np.float64)[:, :2]
            c_, r_ = G4.colrow(ring[:, 0], ring[:, 1])
            cv2.fillPoly(lots, [np.round(np.c_[c_ + 0.5, r_ + 0.5] * 4).astype(np.int32)], int(cval), shift=2)
    for cval, layer in ((1, "lawn"), (2, "scrub"), (3, "bare")):
        msk = (lots == cval).astype(np.float32)
        for k in L:
            L[k] *= (1 - msk)
        L[layer] += msk
    del lots
    tot = sum(L.values()) + 1e-6
    for k in L:
        L[k] = L[k] / tot * (1 - forest_floor)
    L["forest"] = forest_floor
    # cliffs: ground hidden under real cliff meshes -> rock, no growth
    cs = np.load(V.REAL / "terrain/cliff_sink_delta_2m.npy", mmap_mode="r")
    cliff = (cv2.resize(np.ascontiguousarray(cs[::2, ::2], dtype=np.float32), (W4, H4), interpolation=cv2.INTER_LINEAR) > 0.2).astype(np.float32)
    del cs
    for k in L:
        L[k] *= (1 - cliff)
    L["rock"] += cliff
    for k in L:
        L[k] = cv2.GaussianBlur(L[k], (0, 0), 0.8)
    del alt, slope, built, urban, basin, closed, forest_floor, bg, canopy_frac, steep, rocky_scrub, move, mv, high, cliff, frac
    import gc; gc.collect()
    mem('layers')
    tot = sum(L.values()) + 1e-6

    def q(a):
        return np.clip(np.round(a * 255), 0, 255).astype(np.uint8)

    A = np.dstack([q(L["pasture"] / tot), q(L["lawn"] / tot), q(L["dry"] / tot), q(L["scrub"] / tot)])
    B = np.dstack([q(L["forest"] / tot), q(L["rock"] / tot), q(L["gravel"] / tot), q(L["bare"] / tot)])
    L_grass_mask = cv2.resize(((L["pasture"] + L["lawn"] + L["dry"]) / tot), (W4, H4)).astype(np.float32)
    del L, tot
    gc.collect()

    # distance to no-growth edge (2 m vertex grid EDT), 0..16 m
    gm, gvg = V.growth_mask()
    nog4 = resample_to4(gm, gvg, 0) == 0
    nog4 |= cv2.resize((gm == 0).astype(np.uint8), (W4, H4), interpolation=cv2.INTER_AREA) > 0
    dist4 = (ndimage.distance_transform_edt(~nog4).astype(np.float32) * 4.0 - 1.0).clip(0, None)
    del nog4
    mem('dist')
    # paddock tone: one value per parcel (fence-aligned patchwork). A parcel whose basin-floor ground the land cover
    # calls dry is a straw-dry unirrigated paddock as a whole; others are irrigated green with a small per-paddock shift.
    tone = 0.35 + 0.55 * tone_dry
    rng = np.random.default_rng(11)
    try:
        par = V.load_geojson(V.REAL / "vectors/qldc/parcels_all_game.geojson")
        ids = np.zeros((H4, W4), np.int32)
        n_id = 0
        for f in par:
            g = f.get("geometry") or {}
            polys = [g["coordinates"]] if g.get("type") == "Polygon" else (g.get("coordinates") or [] if g.get("type") == "MultiPolygon" else [])
            if not polys:
                continue
            n_id += 1
            for poly in polys:
                ring = np.asarray(poly[0], dtype=np.float64)[:, :2]
                c, r = G4.colrow(ring[:, 0], ring[:, 1])
                cv2.fillPoly(ids, [np.round(np.c_[c, r] * 4).astype(np.int32)], n_id, shift=2)
        del par
        cnt = np.bincount(ids.ravel(), minlength=n_id + 1).astype(np.float64)
        dsum = np.bincount(ids.ravel(), weights=tone_dry.ravel(), minlength=n_id + 1)
        frac_dry = dsum / np.maximum(cnt, 1)
        # late-summer (Feb-Mar 2026) greenness of the grass in each paddock, measured from the aerial mosaic
        # (analysis only; read at 4 m from its overview). chromaticity g = G / (R + G + B) over grass pixels.
        with rasterio.open(V.REAL / "aerial/aerial_1m.tif") as src:
            rgb = src.read(out_shape=(3, H4, W4), resampling=rasterio.enums.Resampling.average).astype(np.float32)
        chrom = rgb[1] / np.maximum(rgb.sum(0), 1.0)
        del rgb
        grassy = (L_grass_mask > 0.5) & (canopy < 0.2)
        gw = np.bincount(ids.ravel(), weights=grassy.ravel().astype(np.float64), minlength=n_id + 1)
        gs = np.bincount(ids.ravel(), weights=(chrom * grassy).ravel().astype(np.float64), minlength=n_id + 1)
        gmean = np.where(gw > 20, gs / np.maximum(gw, 1), np.nan)
        ok = np.isfinite(gmean[1:])
        print("parcel grass chromaticity g: p10 %.3f p50 %.3f p90 %.3f" % tuple(np.nanpercentile(gmean[1:], [10, 50, 90])))
        # relative: the browner part of the paddocks (below ~p37) reads straw-dry, the greener half lush
        p20, p55 = np.nanpercentile(gmean[1:], [5, 22])   # only the clearly browner paddocks read straw (early summer: mostly green)
        dry_g = np.clip((p55 - np.nan_to_num(gmean, nan=p55)) / max(1e-4, p55 - p20), 0, 1)
        dry_any = np.maximum(dry_g, (frac_dry > 0.35).astype(np.float64))
        val = np.where(dry_any > 0.5, 0.62 + 0.33 * dry_any, rng.beta(2.0, 5.0, n_id + 1) * 0.8)
        print(f"dry paddocks: {int((dry_any[1:] > 0.5).sum())} of {int(ok.sum())} grassed parcels")
        val[0] = -1
        pv = val[ids].astype(np.float32)
        tone = np.where(ids > 0, pv, tone)
        del ids, pv
    except Exception as ex:
        print("parcels skipped:", ex)
    tone = np.clip(tone, 0, 1)
    # wet margin
    wc, wvg = V.water_class()
    w4 = resample_to4(wc, wvg, 0) > 0
    dw = ndimage.distance_transform_edt(~w4) * 4.0
    wet = np.clip(1.0 - dw / 15.0, 0, 1)
    wet[w4] = 1.0
    C = np.dstack([q(np.clip(dist4 / 16.0, 0, 1)), q(tone), q(np.clip(canopy, 0, 1)), q(wet)])

    mem('channels')
    for nm, arr in (("ground_a", A), ("ground_b", B), ("ground_c", C)):
        cv2.imwrite(str(OUT / f"{nm}.png"), cv2.cvtColor(arr, cv2.COLOR_RGBA2BGRA))
    meta = {"width": W4, "height": H4, "uv": "u = (X_cm + 944692.56) / 1889385.12, v = (Y_cm + 612257.184) / 1224514.368 (pixel-centre grid)",
            "channels": {"ground_a": ["pasture", "lawn", "dry_grass_tussock", "scrub"],
                         "ground_b": ["forest_floor", "rock", "scree_gravel", "bare_sealed"],
                         "ground_c": ["dist_no_growth_0_16m", "paddock_tone_dry", "canopy_cover", "wet_margin"]},
            "landcover_mtime": os.path.getmtime(V.REAL / "landcover/landcover_2m.png"),
            "built": time.strftime("%Y-%m-%d %H:%M:%S")}
    with open(OUT / "ground_meta.json", "w") as f:
        json.dump(meta, f, indent=1)
    # preview (half resolution, from the 8-bit channels)
    lay = [(A, 0, (110, 160, 50)), (A, 1, (140, 190, 90)), (A, 2, (200, 180, 120)), (A, 3, (110, 105, 60)),
           (B, 0, (30, 45, 25)), (B, 1, (120, 115, 110)), (B, 2, (190, 185, 170)), (B, 3, (90, 90, 90))]
    hw, hh = W4 // 2, H4 // 2
    prev = np.zeros((hh, hw, 3), np.float32)
    for arr, ch, col in lay:
        w = cv2.resize(arr[..., ch], (hw, hh), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
        prev += w[..., None] * np.asarray(col, np.float32)
    cs_ = cv2.resize(C[..., 2], (hw, hh), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    prev *= (1 - 0.35 * cs_)[..., None]
    cv2.imwrite(str(V.WORK / "preview/ground_preview.jpg"), cv2.cvtColor(np.clip(prev, 0, 255).astype(np.uint8), cv2.COLOR_RGB2BGR))
    print(f"done {time.time() - t0:.0f}s; layer area shares:", {f"{nm}{i}": round(float(arr[..., i].mean() / 255.0), 3) for nm, arr in (("a", A), ("b", B)) for i in range(4)})


if __name__ == "__main__":
    main()
