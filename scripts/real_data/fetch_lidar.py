#!/usr/bin/env python3
"""Download LINZ 1 m LiDAR DEM/DSM tiles touching the game extent and warp them into the 1 m game grid.

Surveys in priority order (first valid pixel wins, DEM and DSM always taken from the SAME survey):
  1 = otago/queenstown_2021   (captured 2021-03-12..13)
  2 = otago/queenstown_2016   (captured 2016-02-29..04-20)
  3 = otago/otago_2016        (captured 2016-03-01..04-09)
Heights are NZVD2016 orthometric metres.

Outputs (data/real/cache/lidar/):
  tiles/<survey>/<dem|dsm>/<tile>.tiff    raw cached COGs (NZTM2000)
  lidar_dem_1m.npy, lidar_dsm_1m.npy      float32 game grid, NaN = no data
  lidar_src_1m.npy                        uint8 survey id per pixel (0 = none)
"""
from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.warp import reproject

from common import CACHE, grid, game_crs, session
from rasterops import load_index, dst_window_for

LID = CACHE / "lidar"
SURVEYS = [("queenstown_2021", 1), ("queenstown_2016", 2), ("otago_2016", 3)]


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def download(href, path: Path):
    if path.exists() and path.stat().st_size > 0:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    for attempt in range(4):
        try:
            with session().get(href, stream=True, timeout=300) as r:
                r.raise_for_status()
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
            tmp.rename(path)
            return path
        except Exception as e:  # noqa
            log("retry", href, e)
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(href)


def main():
    jobs = []
    for s, sid in SURVEYS:
        for kind in ("dem", "dsm"):
            idx = load_index(f"otago__{s}__{kind}_1m__2193")
            for it in idx["items"]:
                jobs.append((s, sid, kind, it))
    log(f"downloading {len(jobs)} tiles")
    with ThreadPoolExecutor(6) as ex:
        paths = list(ex.map(lambda j: download(j[3]["href"], LID / "tiles" / j[0] / j[2] / f"{j[3]['id']}.tiff"), jobs))
    log("downloads complete")

    W, H, tr = grid(1.0)
    out_dem = LID / "lidar_dem_1m.npy"
    if out_dem.exists():
        log("warped arrays exist; delete them to rebuild")
        return
    dem = np.full((H, W), np.nan, np.float32)
    dsm = np.full((H, W), np.nan, np.float32)
    src = np.zeros((H, W), np.uint8)
    crs = game_crs()
    for s, sid in SURVEYS:
        idx = load_index(f"otago__{s}__dem_1m__2193")
        for it in idx["items"]:
            p_dem = LID / "tiles" / s / "dem" / f"{it['id']}.tiff"
            p_dsm = LID / "tiles" / s / "dsm" / f"{it['id']}.tiff"
            if not p_dsm.exists():
                log("  no DSM for", s, it["id"])
                continue
            with rasterio.open(p_dem) as a:
                win = dst_window_for(a.bounds, tr, W, H, pad=2)
                if win is None:
                    continue
                wt = rasterio.windows.transform(win, tr)
                d1 = np.full((win.height, win.width), np.nan, np.float32)
                reproject(rasterio.band(a, 1), d1, dst_transform=wt, dst_crs=crs, src_nodata=a.nodata,
                          dst_nodata=np.nan, resampling=Resampling.bilinear, num_threads=8)
            with rasterio.open(p_dsm) as b:
                d2 = np.full((win.height, win.width), np.nan, np.float32)
                reproject(rasterio.band(b, 1), d2, dst_transform=wt, dst_crs=crs, src_nodata=b.nodata,
                          dst_nodata=np.nan, resampling=Resampling.bilinear, num_threads=8)
            sl = (slice(win.row_off, win.row_off + win.height), slice(win.col_off, win.col_off + win.width))
            m = np.isfinite(d1) & np.isfinite(d2) & (src[sl] == 0)
            dem[sl][m] = d1[m]
            dsm[sl][m] = d2[m]
            src[sl][m] = sid
            log(f"  {s} {it['id']}: +{m.sum()/1e6:.2f} Mpx")
    for sid_name, sid in SURVEYS:
        log(f"coverage {sid_name}: {(src == sid).mean()*100:.2f}%")
    log(f"total LiDAR coverage: {(src > 0).mean()*100:.2f}%")
    np.save(LID / "lidar_dsm_1m.npy", dsm)
    np.save(LID / "lidar_src_1m.npy", src)
    np.save(out_dem, dem)
    log("done")


if __name__ == "__main__":
    main()
