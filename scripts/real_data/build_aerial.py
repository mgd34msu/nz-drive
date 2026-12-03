#!/usr/bin/env python3
"""Product 1a: 1 m/px aerial mosaic over the whole game extent, in the game grid.

Primary : LINZ Queenstown 0.1m Urban Aerial Photos (2026), captured 2026-02-12..2026-03-02 (summer, short shadows).
Fill    : LINZ Otago 0.3m Rural Aerial Photos (2017-2019) (summer captures), colour-matched to the primary
          by per-channel histogram matching on the overlap, cross-faded over FEATHER_M metres.
Rejected: Otago 0.15m Ancillary (2025-2026) - long low-sun shadows; Queenstown 0.1m (2021) - hazy, 60 % cover;
          Otago 0.3m (2019-2021) and 0.2m (2025) - partial cover only.

Outputs (data/real/aerial/):
  aerial_1m.tif            GeoTIFF (JPEG/YCbCr, tiled, overviews), game-grid CRS (see MANIFEST.md)
  tiles_1m/aerial_1m_rRR_cCC.jpg  2048x2048 tiles (last row/col smaller), index in tiles_1m/index.json
  aerial_8k.jpg / aerial_4k.jpg   whole-extent downsamples (8192x5309, 4096x2655)
Memory: layers are memory-mapped .npy files, compositing runs in 512-row strips (peak well under 4 GB).
Run via: NZ_MIN_AVAIL_GB=6 scripts/ue_lock.sh .venv/bin/python scripts/real_data/build_aerial.py
  aerial_source_4m.png     source id per 4 m pixel (1 = 2026 0.1 m, 2 = 2017-2019 0.3 m, 0 = none)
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
from scipy.ndimage import distance_transform_edt, binary_erosion

from common import REAL, CACHE, grid, grid_info
from rasterops import load_index, mosaic, dst_window_for, Resampling, write_geotiff

Image.MAX_IMAGE_PIXELS = None
OUT = REAL / "aerial"
OUT.mkdir(parents=True, exist_ok=True)
RES = 1.0
FEATHER_M = 150.0
PRIMARY = "otago__queenstown_2026_0.1m__rgb__2193"
FILL = "otago__otago_2017-2019_0.3m__rgb__2193"
WORK = CACHE / "aerial_work"
WORK.mkdir(parents=True, exist_ok=True)


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def build_layer(tag, W, H, tr, only_items=None):
    f_img = WORK / f"{tag}_1m.npy"
    f_msk = WORK / f"{tag}_1m_mask.npy"
    if f_img.exists() and f_msk.exists():
        return np.load(f_img, mmap_mode="r"), np.load(f_msk, mmap_mode="r")
    idx = load_index(tag)
    items = idx["items"] if only_items is None else only_items(idx["items"])
    log(f"{tag}: warping {len(items)} tiles")
    t_img, t_msk = f_img.with_suffix(".tmp.npy"), f_msk.with_suffix(".tmp.npy")
    dst = np.lib.format.open_memmap(t_img, mode="w+", dtype=np.uint8, shape=(3, H, W))
    filled = np.lib.format.open_memmap(t_msk, mode="w+", dtype=bool, shape=(H, W))
    mosaic(items, dst, filled, tr, RES, resampling=Resampling.average, max_src_res=0.6,
           workers=4, log=log, erode_px=0)
    dst.flush(); filled.flush()
    del dst, filled
    t_img.rename(f_img); t_msk.rename(f_msk)
    return np.load(f_img, mmap_mode="r"), np.load(f_msk, mmap_mode="r")


def hist_match_lut(src_vals, ref_vals):
    """256-entry LUT mapping src distribution onto ref distribution."""
    s_hist = np.bincount(src_vals, minlength=256).astype(np.float64)
    r_hist = np.bincount(ref_vals, minlength=256).astype(np.float64)
    s_cdf = np.cumsum(s_hist) / s_hist.sum()
    r_cdf = np.cumsum(r_hist) / r_hist.sum()
    lut = np.interp(s_cdf, r_cdf, np.arange(256))
    return np.clip(np.round(lut), 0, 255).astype(np.uint8)


def main():
    W, H, tr = grid(RES)
    A, MA = build_layer(PRIMARY, W, H, tr)

    # distance (px) inside primary coverage from its edge -> feather weight
    log("distance transform (4 m)")
    MA4 = np.ascontiguousarray(MA[2::4, 2::4])
    dist4 = (distance_transform_edt(MA4) * 4.0 * RES).astype(np.float32)   # metres inside primary coverage
    need4 = dist4 < (FEATHER_M + 50)

    def dist_rows(r0, r1):
        rr = (np.arange(r0, r1) - 2) / 4.0
        cc = (np.arange(W) - 2) / 4.0
        RR, CC = np.meshgrid(rr, cc, indexing="ij")
        from scipy.ndimage import map_coordinates as _mc
        return _mc(dist4, [RR, CC], order=1, mode="nearest") * np.asarray(MA[r0:r1])

    def fill_filter(items):
        keep = []
        for it in items:
            from rasterio.coords import BoundingBox  # noqa
            import rasterio
            win = None
            # quick bbox -> window via the item lon/lat bbox
            from common import latlon_to_game_cm, HX, HY
            x0, y1 = latlon_to_game_cm(it["bbox"][1], it["bbox"][0])
            x1, y0 = latlon_to_game_cm(it["bbox"][3], it["bbox"][2])
            c0 = int(max(0, (x0 + HX) / 100 / RES)); c1 = int(min(W, (x1 + HX) / 100 / RES + 1))
            r0 = int(max(0, (y0 + HY) / 100 / RES)); r1 = int(min(H, (y1 + HY) / 100 / RES + 1))
            if c1 > c0 and r1 > r0 and need4[r0 // 4:r1 // 4 + 1, c0 // 4:c1 // 4 + 1].any():
                keep.append(it)
        return keep

    B, MB = build_layer(FILL, W, H, tr, only_items=fill_filter)

    # colour-match B -> A on the overlap band near the seam (and everywhere overlapping, subsampled)
    log("colour matching")
    ov_s = np.asarray(MA[::4, ::4]) & np.asarray(MB[::4, ::4])
    luts = []
    for c in range(3):
        a = np.asarray(A[c, ::4, ::4])[ov_s]
        b = np.asarray(B[c, ::4, ::4])[ov_s]
        luts.append(hist_match_lut(b, a))
    stats = {"overlap_px_sampled": int(ov_s.sum())}

    # low-frequency per-channel gain field (64 m blocks) so the fill matches the primary locally near the
    # seam; extrapolated away from the overlap with normalised Gaussian convolution.
    from scipy.ndimage import gaussian_filter, map_coordinates
    BS = 16  # blocks of 16 samples of the ::4 subsample = 64 m
    hs, ws = ov_s.shape[0] // BS, ov_s.shape[1] // BS
    def blocks(x):
        return x[:hs * BS, :ws * BS].reshape(hs, BS, ws, BS).sum(axis=(1, 3))
    cnt = blocks(ov_s.astype(np.float32))
    known = cnt > BS * BS * 0.3
    gains = []
    for c in range(3):
        a = np.asarray(A[c, ::4, ::4]).astype(np.float32) * ov_s
        b = luts[c][np.asarray(B[c, ::4, ::4])].astype(np.float32) * ov_s
        g = np.where(known, (blocks(a) + 1) / (blocks(b) + 1), 1.0)
        g = np.clip(g, 0.6, 1.6)
        k = known.astype(np.float32)
        near = (gaussian_filter(g * k, 2) + 1e-3) / (gaussian_filter(k, 2) + 1e-3)
        far = (gaussian_filter(g * k, 12) + 0.02) / (gaussian_filter(k, 12) + 0.02)  # -> 1.0 far from overlap
        wk = np.clip(gaussian_filter(k, 2) * 3, 0, 1)
        gains.append((wk * near + (1 - wk) * far).astype(np.float32))
    stats["gain_field_block_m"] = BS * 4 * RES

    log("compositing + writing GeoTIFF in strips")
    import rasterio
    from common import game_crs
    src4 = np.zeros(((H + 3) // 4, (W + 3) // 4), np.uint8)
    counts = np.zeros(3, np.int64)
    prof = dict(driver="GTiff", width=W, height=H, count=3, dtype="uint8", crs=game_crs(), transform=tr,
                tiled=True, blockxsize=512, blockysize=512, compress="jpeg", photometric="ycbcr", BIGTIFF="IF_SAFER")
    tmp_tif = OUT / "aerial_1m.tmp.tif"
    step = 512
    with rasterio.open(tmp_tif, "w", **prof) as dsto:
        for r0 in range(0, H, step):
            r1 = min(H, r0 + step)
            ma = np.asarray(MA[r0:r1]); mb = np.asarray(MB[r0:r1])
            w = np.clip(dist_rows(r0, r1) / FEATHER_M, 0, 1)
            w = np.where(mb, w, np.where(ma, 1.0, 0.0)).astype(np.float32)
            out = np.zeros((3, r1 - r0, W), np.uint8)
            for c in range(3):
                a = np.asarray(A[c, r0:r1]).astype(np.float32)
                rr = (np.arange(r0, r1) / 4.0 - (BS - 1) / 2.0) / BS
                cc = (np.arange(W) / 4.0 - (BS - 1) / 2.0) / BS
                RR, CC = np.meshgrid(rr, cc, indexing="ij")
                gfield = map_coordinates(gains[c], [RR, CC], order=1, mode="nearest")
                b = luts[c][np.asarray(B[c, r0:r1])].astype(np.float32) * gfield
                out[c] = np.clip(a * w + b * (1 - w) + 0.5, 0, 255).astype(np.uint8)
            dsto.write(out, window=rasterio.windows.Window(0, r0, W, r1 - r0))
            sm = np.zeros(w.shape, np.uint8)
            sm[mb] = 2
            sm[(w >= 0.5) & ma] = 1
            for k in range(3):
                counts[k] += int((sm == k).sum())
            # 4 m source map: sample rows/cols 2 mod 4
            rows4 = [r for r in range(r0, r1) if r % 4 == 2]
            if rows4:
                src4[rows4[0] // 4: rows4[-1] // 4 + 1] = sm[np.array(rows4) - r0][:, 2::4][:, :src4.shape[1]]
    with rasterio.open(tmp_tif, "r+") as d:
        d.build_overviews([2, 4, 8, 16], rasterio.enums.Resampling.average)
    tmp_tif.rename(OUT / "aerial_1m.tif")
    stats["primary_pct"] = float(counts[1] / (H * W) * 100)
    stats["fill_pct"] = float(counts[2] / (H * W) * 100)
    stats["none_pct"] = float(counts[0] / (H * W) * 100)
    log("coverage", stats)

    log("writing tiles")
    tdir = OUT / "tiles_1m"
    tdir.mkdir(exist_ok=True)
    T = 2048
    tiles = []
    with rasterio.open(OUT / "aerial_1m.tif") as d:
        for ti, r0 in enumerate(range(0, H, T)):
            for tj, c0 in enumerate(range(0, W, T)):
                r1, c1 = min(H, r0 + T), min(W, c0 + T)
                name = f"aerial_1m_r{ti:02d}_c{tj:02d}.jpg"
                blk = d.read(window=rasterio.windows.Window(c0, r0, c1 - c0, r1 - r0))
                Image.fromarray(np.ascontiguousarray(np.moveaxis(blk, 0, -1))).save(tdir / name, quality=92)
                tiles.append({"file": name, "row0": r0, "col0": c0, "rows": r1 - r0, "cols": c1 - c0})
        gi = grid_info(W, H)
        (tdir / "index.json").write_text(json.dumps({"grid": gi, "tile_size": T, "tiles": tiles}, indent=1))
        log("downsamples")
        for name, w8 in (("aerial_8k.jpg", 8192), ("aerial_4k.jpg", 4096)):
            h8 = int(round(w8 * H / W))
            arr = d.read(out_shape=(3, h8, w8), resampling=rasterio.enums.Resampling.average)
            Image.fromarray(np.ascontiguousarray(np.moveaxis(arr, 0, -1))).save(OUT / name, quality=93)
    Image.fromarray(src4 * 100).save(OUT / "aerial_source_4m_preview.png")
    Image.fromarray(src4).save(OUT / "aerial_source_4m.png")
    (OUT / "aerial_build.json").write_text(json.dumps({
        "grid_1m": gi, "primary": PRIMARY, "fill": FILL, "feather_m": FEATHER_M,
        "luts": [l.tolist() for l in luts], **stats}, indent=1))
    log("done")


if __name__ == "__main__":
    main()
