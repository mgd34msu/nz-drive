#!/usr/bin/env python3
"""Base terrain (NO roads carved) for the game landscape, built from real data.  Owner: geography agent.

Sources
  1. LINZ LiDAR 1 m DEM (Queenstown 2021, Queenstown 2016, Otago 2016; fetch_lidar.py cache), box-filtered to the
     landscape vertex spacing.
  2. Where the LiDAR has holes (high mountains, ~5.9 % of the extent): the far-field 8 m DEM
     (scripts/geography/fetch_far_dem.py: national LiDAR mosaic overview, else LINZ/Geographx contour 8 m DEM),
     offset-corrected to the LiDAR along the hole boundary and cross-faded over SEAM_M.
  3. Water: lake and river beds lowered below the real (hydro-flattened) water surface inside the water mask
     (scripts/geography/build_water.py writes water_bed_delta_*.npy; applied when present).

Grid  (landscape vertices, the UE import convention: vertex (i, j) at X = -HX + i*sx, Y = -HY + j*sy, cm)
  W x H = 9399 x 6097 vertices = 37 x 24 components of 2 x 127 quads; sx = 2*HX/9398 ~ 201.0 cm, sy = 2*HY/6096 ~ 200.9 cm.
  The extent [-HX, HX] x [-HY, HY] is IDENTICAL to the old 2017 x 2017 landscape, so every game coordinate stays valid.
Z encoding (u16 PNG): Z_cm = ORIGIN_Z_NEW + (u16 - 32768) * SZ_NEW / 128 -> 250 m .. 2100 m, 2.8 cm per step.

Outputs
  ue5/NZDrive/Content/NZData/Queenstown_TerrainBase_2m.png   16-bit base terrain, no roads carved (published)
  ue5/NZDrive/Content/NZData/map_manifest.json -> "terrain_base" block (size, scales, origin, sources)
  ue5/NZDrive/Content/NZData/map_manifest_terrain2m.json      full manifest copy whose top-level landscape fields
                                                              describe the 2 m grid (pass to carve_roads_into_dem.py
                                                              --manifest until the main manifest is switched)
  data/real/terrain/terrain_base_2m.npy (float32 m, memmap), terrain_source_2m.png (0 none,1-3 LiDAR,4 far DEM)
Heavy-ish: peak ~1.5 GB; run with data/work/geography/run_small.sh (2 GB cap) or scripts/ue_lock.sh.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import warnings
warnings.filterwarnings("ignore")

import numpy as np
from PIL import Image
from scipy.ndimage import map_coordinates, uniform_filter, distance_transform_edt, gaussian_filter, median_filter

from common import REAL, NZDATA, CACHE, MANIFEST

# Extent from the manifest's world size, independent of the heightmap grid (the 2017 grid's HX/HY in common.py are
# derived from heightmap_size, which changes when the game switches to this terrain). Checked equal to v54: 944692.6 x 612257.2 cm.
_EXT = MANIFEST.get("streaming", {}).get("map_extent_cm") or [-MANIFEST["world_width_m"] * 50.0, -MANIFEST["world_depth_m"] * 50.0]
HX = -float(_EXT[0])
HY = -float(_EXT[1])

OUT = REAL / "terrain"
OUT.mkdir(parents=True, exist_ok=True)
LID = CACHE / "lidar"
FAR = OUT / "far"

NQX, NQY = 37 * 254, 24 * 254          # quads
W, H = NQX + 1, NQY + 1                # 9399 x 6097 vertices
SXN = 2 * HX / NQX                     # cm
SYN = 2 * HY / NQY
ZMIN_M, ZMAX_M = 250.0, 2100.0
ORIGIN_Z_NEW = (ZMIN_M + ZMAX_M) * 50.0          # cm, u16 32768
SZ_NEW = (ZMAX_M - ZMIN_M) * 100.0 / 65535.0 * 128.0
SEAM_M = 120.0
OFFSET_FALLOFF_M = 500.0
BASE_PNG = NZDATA / "Queenstown_TerrainBase_2m.png"


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def encode(z_m, dither=True):
    """16-bit landscape encoding. The 2.82 cm step at 2 m spacing would quantise gentle slopes into iso-height bands
    (visible as diagonal stripes in the landscape normals); a fixed-seed triangular dither of +-1 step breaks the
    banding into sub-centimetre noise (error stays within one step)."""
    v = (z_m * 100.0 - ORIGIN_Z_NEW) * 128.0 / SZ_NEW + 32768.0
    if dither:
        rng = np.random.default_rng(55)
        for r0 in range(0, v.shape[0], 512):
            v[r0:r0 + 512] += (rng.random(v[r0:r0 + 512].shape, dtype=np.float32) - rng.random(v[r0:r0 + 512].shape, dtype=np.float32))
    return np.clip(np.round(v), 0, 65535).astype(np.uint16)


def vx():
    return -HX + np.arange(W) * SXN


def vy():
    return -HY + np.arange(H) * SYN


def lidar_to_vertices(dem1, src1, strip=256):
    """2 x 2 box filter of the 1 m LiDAR (NaN-aware) sampled bilinearly at the vertices; plus survey id."""
    H1, W1 = dem1.shape
    d1x, d1y = 2 * HX / W1, 2 * HY / H1
    fc = (vx() + HX) / d1x          # uniform_filter(2) value at index k is centred at k - 0.5 -> pixel-centre coord + 0.5
    fr_all = (vy() + HY) / d1y
    out = np.full((H, W), np.nan, np.float32)
    src = np.zeros((H, W), np.uint8)
    ci = np.clip(np.round(fc - 0.5).astype(int), 0, W1 - 1)
    for r0 in range(0, H, strip):
        r1 = min(H, r0 + strip)
        fr = fr_all[r0:r1]
        lo = max(0, int(np.floor(fr[0])) - 3)
        hi = min(H1, int(np.ceil(fr[-1])) + 4)
        a = np.asarray(dem1[lo:hi], np.float32)
        v = np.isfinite(a)
        s = uniform_filter(np.where(v, a, 0), 2, mode="nearest")
        w = uniform_filter(v.astype(np.float32), 2, mode="nearest")
        RR, CC = np.meshgrid(fr - lo, fc, indexing="ij")
        o = map_coordinates(s, [RR, CC], order=1, mode="nearest")
        wo = map_coordinates(w, [RR, CC], order=1, mode="nearest")
        out[r0:r1] = np.where(wo >= 0.99, o / np.maximum(wo, 1e-6), np.nan)
        ri = np.clip(np.round(fr - 0.5).astype(int), 0, H1 - 1)
        src[r0:r1] = np.asarray(src1[ri])[:, ci]
    return out, src


def despike(z, valid, thresh_m=6.0, strip=512):
    """Replace isolated spikes / pits (|z - median5x5| > thresh and > 4x the local MAD) with the median."""
    n = 0
    for r0 in range(0, H, strip):
        r1 = min(H, r0 + strip)
        lo, hi = max(0, r0 - 3), min(H, r1 + 3)
        a = z[lo:hi]
        med = median_filter(np.nan_to_num(a, nan=0.0), size=5, mode="nearest")
        dev = np.abs(a - med)
        mad = median_filter(np.nan_to_num(dev, nan=0.0), size=7, mode="nearest")
        bad = valid[lo:hi] & (dev > thresh_m) & (dev > 4 * mad + 1.0)
        bad = bad[r0 - lo:r0 - lo + (r1 - r0)]
        n += int(bad.sum())
        seg = z[r0:r1]
        seg[bad] = med[r0 - lo:r0 - lo + (r1 - r0)][bad]
    return n


def far_to_vertices():
    info = json.loads((FAR / "far_dem8.json").read_text())
    far = np.load(FAR / "far_dem8.npy", mmap_mode="r")
    res, x0, y0n = info["res_m"], info["x0_m"], info["y0_north_m"]
    fc = ((vx() / 100.0) - x0) / res - 0.5
    out = np.empty((H, W), np.float32)
    for r0 in range(0, H, 512):
        r1 = min(H, r0 + 512)
        fr = (y0n - (-vy()[r0:r1] / 100.0)) / res - 0.5
        lo, hi = int(fr.min()) - 2, int(fr.max()) + 3
        blk = np.asarray(far[lo:hi, int(fc.min()) - 2:int(fc.max()) + 3], np.float32)
        RR, CC = np.meshgrid(fr - lo, fc - (int(fc.min()) - 2), indexing="ij")
        out[r0:r1] = map_coordinates(blk, [RR, CC], order=3, mode="nearest")
    return out


def main():
    log(f"grid {W} x {H} vertices, sx={SXN:.3f} cm sy={SYN:.3f} cm, Z {ZMIN_M}..{ZMAX_M} m sz={SZ_NEW:.4f}")
    dem1 = np.load(LID / "lidar_dem_1m.npy", mmap_mode="r")
    src1 = np.load(LID / "lidar_src_1m.npy", mmap_mode="r")
    z, src = lidar_to_vertices(dem1, src1)
    del dem1, src1
    cov = np.isfinite(z)
    log(f"LiDAR coverage {cov.mean() * 100:.2f}%")
    nsp = despike(z, cov)
    log(f"despiked {nsp} vertices")

    log("far DEM fill")
    f = far_to_vertices()
    # offset LiDAR - far along the coverage boundary, diffused into the holes on a 32 m grid, fading with distance
    k = 16
    zc, fcg, cc = z[::k, ::k], f[::k, ::k], cov[::k, ::k]
    d = np.where(cc, zc - fcg, 0.0).astype(np.float32)
    ring = cc & (distance_transform_edt(cc) * k * 2.0 < 200.0)  # LiDAR within 200 m of a hole
    num = gaussian_filter(np.where(ring, d, 0.0), 6)
    den = gaussian_filter(ring.astype(np.float32), 6)
    off_c = np.where(den > 1e-3, num / np.maximum(den, 1e-3), 0.0)
    dist_hole_c = distance_transform_edt(~cc) * k * 2.0
    off_c = off_c * np.exp(-dist_hole_c / OFFSET_FALLOFF_M)
    seam_stats = {"lidar_minus_far_on_overlap_m": {"mean": float(d[cc].mean()), "rms": float(np.sqrt((d[cc] ** 2).mean())),
                                                   "p95_abs": float(np.percentile(np.abs(d[cc]), 95))}}
    jj = np.arange(H) / k
    ii = np.arange(W) / k
    dist_in = None
    for r0 in range(0, H, 512):
        r1 = min(H, r0 + 512)
        RR, CC = np.meshgrid(jj[r0:r1], ii, indexing="ij")
        off = map_coordinates(off_c.astype(np.float32), [RR, CC], order=1, mode="nearest")
        f[r0:r1] += off
    del off_c
    log("seam blend")
    dist_in = distance_transform_edt(cov[::2, ::2]).astype(np.float32) * 2.0 * (SXN / 100.0)  # metres, 4 m grid
    for r0 in range(0, H, 512):
        r1 = min(H, r0 + 512)
        RR, CC = np.meshgrid(np.arange(r0, r1) / 2.0, np.arange(W) / 2.0, indexing="ij")
        dd = map_coordinates(dist_in, [RR, CC], order=1, mode="nearest") * cov[r0:r1]
        t = np.clip(dd / SEAM_M, 0, 1)
        w = t * t * (3 - 2 * t)
        z[r0:r1] = np.where(cov[r0:r1], w * np.nan_to_num(z[r0:r1]) + (1 - w) * f[r0:r1], f[r0:r1])
    del dist_in, f
    src[~cov] = 4
    # named summits that fall in LiDAR holes (filled from the 8 m DEM, which shaves sharp tops): raise the summit cone
    # to the official LINZ gazetteer / Topo50 height (OSM 'ele'), never lower
    raised = []
    try:
        osm = json.loads((REAL.parent / "cache/osm/geography/peaks_trig.json").read_text())["elements"]
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "geography"))
        from geo_common import latlon_to_game_cm
        for e in osm:
            t = e["tags"]
            if t.get("natural") != "peak" or not t.get("ele") or e.get("lat") is None:
                continue
            X, Y = (float(v) for v in latlon_to_game_cm(e["lat"], e["lon"]))
            i, j = int(round((X + HX) / SXN)), int(round((Y + HY) / SYN))
            if not (130 < i < W - 130 and 130 < j < H - 130) or cov[j, i]:
                continue
            k = 60
            jj0, ii0 = np.unravel_index(np.argmax(z[j - k:j + k + 1, i - k:i + k + 1]), (2 * k + 1, 2 * k + 1))
            j, i = j - k + jj0, i - k + ii0
            zmax = float(z[j, i]); add = float(t["ele"]) - zmax
            if add <= 1.0:
                continue
            R = 120
            win = z[j - R:j + R + 1, i - R:i + R + 1]
            Hc = max(120.0, 4.0 * add)
            gj, gi = np.mgrid[-R:R + 1, -R:R + 1]
            rm = np.hypot(gj, gi) * (SXN / 100.0)
            tt = np.clip((win - (zmax - Hc)) / Hc, 0, 1) ** 1.5 * np.clip(1.0 - rm / 240.0, 0, 1) * (~cov[j - R:j + R + 1, i - R:i + R + 1])
            win += (add * tt).astype(np.float32)
            raised.append({"name": t.get("name"), "dem_m": round(zmax, 2), "official_m": float(t["ele"]), "raised_m": round(add, 2)})
        log(f"summits in LiDAR holes raised: {raised}")
    except Exception as ex:  # noqa
        log(f"summit raise skipped: {ex}")

    # hydro-flattened real surface before any bed lowering (input of scripts/geography/build_water.py)
    np.save(OUT / "terrain_surface_2m.npy", z)
    # optional water-bed lowering (build_water.py)
    bed = OUT / "water_bed_delta_2m.npy"
    if bed.exists():
        dz = np.load(bed, mmap_mode="r")
        if dz.shape == z.shape:
            z -= np.asarray(dz)
            log(f"applied water bed lowering (max {float(np.nanmax(dz)):.1f} m)")

    # landscape sunk under the real 1 m cliff meshes (scripts/geography/build_cliffs.py)
    cl = OUT / "cliff_sink_delta_2m.npy"
    if cl.exists():
        dzc = np.load(cl, mmap_mode="r")
        if dzc.shape == z.shape:
            z -= np.asarray(dzc)
            log(f"applied cliff sink (max {float(np.max(dzc)):.1f} m)")
    np.save(OUT / "terrain_base_2m.npy", z)
    u16 = encode(z)
    Image.fromarray(u16).save(BASE_PNG, optimize=False)
    Image.fromarray(src).save(OUT / "terrain_source_2m.png")
    log(f"wrote {BASE_PNG} z {float(z.min()):.2f}..{float(z.max()):.2f} m")

    man_p = NZDATA / "map_manifest.json"
    man = json.loads(man_p.read_text())
    block = {
        "file": BASE_PNG.name, "width": W, "height": H,
        "landscape_scale_x": SXN, "landscape_scale_y": SYN, "landscape_scale_z": SZ_NEW,
        "landscape_origin_z_cm": ORIGIN_Z_NEW,
        "components": [NQX // 254, NQY // 254], "section_quads": 127, "subsections": 2,
        "extent_cm": [-HX, -HY, HX, HY],
        "georef": "vertex (i,j) at X_cm = -HX + i*landscape_scale_x, Y_cm = -HY + j*landscape_scale_y (same extent and "
                  "projection as the 2017 heightmap); Z_cm = landscape_origin_z_cm + (u16 - 32768) * landscape_scale_z / 128",
        "roads_carved": False,
        "water_beds_lowered": bed.exists(),
        "cliff_sink_applied": (OUT / "cliff_sink_delta_2m.npy").exists(),
        "z_min_m": float(z.min()), "z_max_m": float(z.max()),
        "lidar_coverage_pct": round(float(cov.mean() * 100), 2), "despiked_vertices": nsp, "seam": seam_stats,
        "summits_raised_in_lidar_holes": raised,
        "sources": ["LINZ LiDAR 1m DEM Queenstown 2021 / Queenstown 2016 / Otago 2016 (CC BY 4.0)",
                    "LINZ NZ LiDAR 1m DEM mosaic, 8 m overview (CC BY 4.0)",
                    "LINZ/Geographx NZ contour-interpolated 8m DEM (CC BY 4.0), LiDAR holes only"],
        "built": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    man["terrain_base"] = block
    man_p.write_text(json.dumps(man, indent=2))
    m2 = dict(man)
    m2.update({"heightmap_file": BASE_PNG.name, "heightmap_size": W, "heightmap_width": W, "heightmap_height": H,
               "landscape_scale_x": SXN, "landscape_scale_y": SYN, "landscape_scale_z": SZ_NEW,
               "landscape_origin_z_cm": ORIGIN_Z_NEW, "min_elev_m": float(z.min()), "max_elev_m": float(z.max())})
    (NZDATA / "map_manifest_terrain2m.json").write_text(json.dumps(m2, indent=2))
    (OUT / "terrain_base_stats.json").write_text(json.dumps(block, indent=1))
    log("done")


if __name__ == "__main__":
    main()
