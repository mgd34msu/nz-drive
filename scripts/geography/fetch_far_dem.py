#!/usr/bin/env python3
"""Far-field DEM around (and under) the game extent, 8 m, in the game projection.

Needed because the game extent (18.9 x 12.2 km) leaves out most of the real skyline: the Remarkables crest, Cecil Peak,
Walter Peak, Ben Lomond, Bowen Peak and the summit of Coronet Peak all lie outside it, and the LiDAR surveys have holes
in the high mountains inside it.

Sources (both LINZ, public nz-elevation bucket, CC BY 4.0), first valid wins:
  1 = new-zealand/new-zealand/dem_1m   national LiDAR 1 m DEM mosaic, read through its 8 m internal overview (average)
  2 = new-zealand/new-zealand-contour/dem_8m   contour-interpolated 8 m DEM (Geographx / LINZ), fills the rest

Output (data/real/terrain/far/):
  far_dem8.npy (float32, memory-mapped), far_src8.npy (uint8), far_dem8.json (grid georeferencing)
Grid: game eqc metres, X (east) in [-FAR_X, FAR_X], Y_game (south) in [-FAR_Y, FAR_Y]; row 0 = north.
Re-runnable; Topo50 sheet COGs are read remotely (HTTP range reads), item JSONs cached under data/real/cache/nzdem/.
Memory: < 1.5 GB (arrays are memory-mapped, sheets are warped one at a time).
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "real_data"))
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import rasterio
from affine import Affine
from rasterio.enums import Resampling
from rasterio.warp import reproject, transform_bounds

from common import CACHE, REAL, ELEV_BUCKET, cached_json, setup_gdal_env
sys.path.insert(0, str(Path(__file__).resolve().parent))
from geo_common import game_crs, HX, HY  # the single frame switch point

setup_gdal_env()
OUT = REAL / "terrain" / "far"
OUT.mkdir(parents=True, exist_ok=True)
NZC = CACHE / "nzdem"
RES = 8.0
FAR_X = 45000.0  # m, half width (east-west)
FAR_Y = 40000.0  # m, half height (north-south)
COLLS = [("new-zealand/new-zealand/dem_1m/2193", 1, 2), ("new-zealand/new-zealand-contour/dem_8m/2193", 2, -1)]
SHEETS = [f"C{r}{c:02d}" for r in "ABCD" for c in range(9, 15)] + [f"B{r}{c:02d}" for r in "Z" for c in range(9, 15)]


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def grid():
    W = int(round(2 * FAR_X / RES))
    H = int(round(2 * FAR_Y / RES))
    tr = Affine(RES, 0, -FAR_X, 0, -RES, FAR_Y)  # eqc metres: x east, y north (= -Y_game)
    return W, H, tr


def main():
    W, H, tr = grid()
    crs = game_crs()
    dem_p, src_p = OUT / "far_dem8.npy", OUT / "far_src8.npy"
    dem = np.lib.format.open_memmap(dem_p, mode="w+", dtype=np.float32, shape=(H, W))
    src = np.lib.format.open_memmap(src_p, mode="w+", dtype=np.uint8, shape=(H, W))
    dem[:] = np.nan
    src[:] = 0
    # far box in lon/lat for sheet selection
    fb = transform_bounds(crs, "EPSG:4326", -FAR_X, -FAR_Y, FAR_X, FAR_Y, densify_pts=21)
    for coll, sid, ovl in COLLS:
        base = f"{ELEV_BUCKET}/{coll}"
        tag = coll.replace("/", "__")
        for sh in SHEETS:
            try:
                it = cached_json(f"{base}/{sh}.json", NZC / tag / f"{sh}.json")
            except Exception:
                continue
            b = it["bbox"]
            if b[2] < fb[0] or b[0] > fb[2] or b[3] < fb[1] or b[1] > fb[3]:
                continue
            href = f"{base}/{sh}.tiff"
            kw = {} if ovl < 0 else {"overview_level": ovl}
            try:
                with rasterio.open("/vsicurl/" + href, **kw) as s:
                    sb = transform_bounds("EPSG:2193", crs, *s.bounds, densify_pts=21)
                    c0 = max(0, int((sb[0] + FAR_X) / RES) - 2); c1 = min(W, int((sb[2] + FAR_X) / RES) + 3)
                    r0 = max(0, int((FAR_Y - sb[3]) / RES) - 2); r1 = min(H, int((FAR_Y - sb[1]) / RES) + 3)
                    if c1 <= c0 or r1 <= r0:
                        continue
                    wt = Affine(RES, 0, -FAR_X + c0 * RES, 0, -RES, FAR_Y - r0 * RES)
                    buf = np.full((r1 - r0, c1 - c0), np.nan, np.float32)
                    reproject(rasterio.band(s, 1), buf, dst_transform=wt, dst_crs=crs, src_nodata=s.nodata,
                              dst_nodata=np.nan, resampling=Resampling.average if ovl >= 0 else Resampling.bilinear,
                              num_threads=4)
                    buf[buf < -100] = np.nan
                    cur = np.asarray(dem[r0:r1, c0:c1])
                    m = np.isfinite(buf) & np.isnan(cur)
                    cur[m] = buf[m]
                    dem[r0:r1, c0:c1] = cur
                    sc = np.asarray(src[r0:r1, c0:c1]); sc[m] = sid; src[r0:r1, c0:c1] = sc
                    log(f"{tag} {sh}: res {s.res} +{m.sum() / 1e6:.2f} Mpx")
            except Exception as e:  # noqa
                log(f"! {sh} {e}")
    dem.flush(); src.flush()
    info = {"res_m": RES, "width": W, "height": H, "x0_m": -FAR_X, "y0_north_m": FAR_Y, "far_x_m": FAR_X,
            "far_y_m": FAR_Y, "note": "eqc metres in game projection; X_cm = x*100, Y_cm = -y*100; row 0 north",
            "sources": {"1": "LINZ NZ LiDAR 1m DEM mosaic (8 m overview, average)",
                        "2": "LINZ/Geographx NZ contour-interpolated 8m DEM"},
            "coverage_pct": {k: float((np.asarray(src[::4, ::4]) == int(k)).mean() * 100) for k in ("1", "2")}}
    (OUT / "far_dem8.json").write_text(json.dumps(info, indent=1))
    log(json.dumps(info["coverage_pct"]))


if __name__ == "__main__":
    main()
