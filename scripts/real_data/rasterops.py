"""Warp LINZ COG tiles (NZTM2000) into the game grid using HTTP range reads of internal overviews."""
from __future__ import annotations

import json
import math
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.warp import reproject, transform_bounds
from rasterio.windows import from_bounds, Window

from common import CACHE, game_crs, setup_gdal_env

setup_gdal_env()
STAC = CACHE / "stac"


def load_index(tag: str):
    return json.loads((STAC / f"index_{tag}.json").read_text())


def pick_overview(src, target_res: float, finer=True):
    """Return overview level index (or -1 for full res) whose res is the coarsest still <= target_res."""
    base = src.res[0]
    facs = src.overviews(1)
    lvl = -1
    for i, f in enumerate(facs):
        if base * f <= target_res * (1.0 if finer else 1.5):
            lvl = i
    return lvl


def dst_window_for(bounds_nztm, dst_transform, W, H, pad=4):
    crs = game_crs()
    b = transform_bounds("EPSG:2193", crs, *bounds_nztm, densify_pts=21)
    win = from_bounds(*b, transform=dst_transform)
    c0 = max(0, int(math.floor(win.col_off)) - pad)
    r0 = max(0, int(math.floor(win.row_off)) - pad)
    c1 = min(W, int(math.ceil(win.col_off + win.width)) + pad)
    r1 = min(H, int(math.ceil(win.row_off + win.height)) + pad)
    if c1 <= c0 or r1 <= r0:
        return None
    return Window(c0, r0, c1 - c0, r1 - r0)


def warp_tile(href, dst_transform, W, H, res, bands, resampling, src_nodata=None, max_src_res=None):
    """Warp one tile into its destination window. Returns (window, data[bands,h,w], valid mask) or None."""
    path = "/vsicurl/" + href
    with rasterio.open(path) as s0:
        lvl = pick_overview(s0, max_src_res or res)
        bounds = s0.bounds
        count = s0.count
        nod = s0.nodata if src_nodata is None else src_nodata
    win = dst_window_for(bounds, dst_transform, W, H)
    if win is None:
        return None
    kw = {} if lvl < 0 else {"overview_level": lvl}
    wt = rasterio.windows.transform(win, dst_transform)
    with rasterio.open(path, **kw) as s:
        out = np.zeros((len(bands), win.height, win.width), dtype=s.dtypes[0])
        if count == 4 and s.colorinterp[3].name == "alpha":
            buf = np.zeros((4, win.height, win.width), dtype=np.uint8)
            reproject(rasterio.band(s, [1, 2, 3, 4]), buf, dst_transform=wt, dst_crs=game_crs(),
                      resampling=resampling, src_alpha=4, dst_alpha=4, num_threads=2)
            out = buf[[b - 1 for b in bands]]
            valid = buf[3] > 0  # warper normalises RGB by alpha density, so partial pixels are clean
        else:
            fill = -9999.0 if nod is None else nod
            tmp = np.full((len(bands), win.height, win.width), fill, dtype=np.float32)
            for i, b in enumerate(bands):
                reproject(rasterio.band(s, b), tmp[i], dst_transform=wt, dst_crs=game_crs(),
                          resampling=resampling, src_nodata=nod, dst_nodata=fill, num_threads=2)
            valid = np.all(tmp != fill, axis=0) & np.all(np.isfinite(tmp), axis=0)
            out = tmp.astype(out.dtype)
    return win, out, valid


def mosaic(items, dst, filled, dst_transform, res, bands=(1, 2, 3), resampling=Resampling.cubic,
           src_id=None, src_map=None, workers=8, only_unfilled=True, log=print, max_src_res=None,
           erode_px=0):
    """Composite items into dst ([B,H,W]) where `filled` is False. Updates filled and src_map."""
    B, H, W = dst.shape
    lock = threading.Lock()
    done = [0]

    def job(it):
        try:
            r = warp_tile(it["href"], dst_transform, W, H, res, bands, resampling, max_src_res=max_src_res)
        except Exception as e:  # noqa
            log(f"   ! {it['id']}: {e}")
            return
        if r is None:
            return
        win, data, valid = r
        if erode_px:
            from scipy.ndimage import binary_erosion
            valid = binary_erosion(valid, iterations=erode_px)
        sl = (slice(win.row_off, win.row_off + win.height), slice(win.col_off, win.col_off + win.width))
        with lock:
            m = valid & (~filled[sl] if only_unfilled else True)
            for i in range(B):
                d = dst[i][sl]
                d[m] = data[i][m]
            filled[sl] |= m
            if src_map is not None and src_id is not None:
                src_map[sl][m] = src_id
            done[0] += 1
            if done[0] % 10 == 0:
                log(f"   {done[0]}/{len(items)} tiles")

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(job, items))


def write_geotiff(path, arr, transform, nodata=None, compress="deflate", photometric=None, predictor=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if arr.ndim == 2:
        arr = arr[None]
    prof = dict(driver="GTiff", width=arr.shape[2], height=arr.shape[1], count=arr.shape[0],
                dtype=arr.dtype, crs=game_crs(), transform=transform, tiled=True,
                blockxsize=512, blockysize=512, compress=compress, BIGTIFF="IF_SAFER")
    if nodata is not None:
        prof["nodata"] = nodata
    if photometric:
        prof["photometric"] = photometric
    if predictor:
        prof["predictor"] = predictor
    with rasterio.open(path, "w", **prof) as d:
        d.write(arr)
