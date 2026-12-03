#!/usr/bin/env python3
"""Terrain and water under every bridge span (road_edges.json bridges[]) in the 2 m base terrain vs LiDAR / old map.

For each span, the deck alignment is densified at 1 m and, along it, we sample:
  deck Z (road data), LiDAR DEM (bare earth), LiDAR DSM (first return: shows the real deck), base terrain 2 m
  (with water beds), water surface (build_water), old v54 heightmap.
A span where the LiDAR DEM follows the DSM deck (no channel dip) would mean the DEM kept the deck as ground.
Output: data/work/geography/bridge_check.json (+ printed table)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "real_data"))
import numpy as np
from scipy.ndimage import map_coordinates

from geo_common import WORK, TER, NZDATA, HX, HY, SX, SY, lidar_1m, lidar_dsm_1m, load_game_hm, log
import build_terrain as BT


def samp_1m(a, x, y):
    H1, W1 = a.shape
    fi = (x + HX) / (2 * HX / W1) - 0.5
    fj = (y + HY) / (2 * HY / H1) - 0.5
    out = []
    for i, j in zip(fi, fj):
        i0, j0 = int(np.floor(i)), int(np.floor(j))
        blk = np.asarray(a[j0:j0 + 2, i0:i0 + 2], np.float64)
        out.append(np.nanmean(blk) if np.isfinite(blk).any() else np.nan)
    return np.array(out)


def samp_v(a, x, y, sx, sy):
    return map_coordinates(a, [(y + HY) / sy, (x + HX) / sx], order=1, mode="nearest")


def main():
    br = json.loads((NZDATA / "road_edges.json").read_text())["bridges"]
    dem, _ = lidar_1m()
    dsm = lidar_dsm_1m()
    base = np.load(TER / "terrain_base_2m.npy", mmap_mode="r")
    lvl = np.load(TER / "water_level_2m.npy", mmap_mode="r")
    old = load_game_hm()
    out = []
    for b in br:
        P = np.array(b["deck_alignment"], float)
        seg = np.hypot(np.diff(P[:, 0]), np.diff(P[:, 1])); s = np.r_[0, np.cumsum(seg)]
        ss = np.arange(0, s[-1], 100.0)
        x = np.interp(ss, s, P[:, 0]); y = np.interp(ss, s, P[:, 1]); dz = np.interp(ss, s, P[:, 2]) / 100
        # window of base / level around the bridge
        c0 = int((x.min() + HX) / BT.SXN) - 3; c1 = int((x.max() + HX) / BT.SXN) + 4
        r0 = int((y.min() + HY) / BT.SYN) - 3; r1 = int((y.max() + HY) / BT.SYN) + 4
        bw = np.asarray(base[r0:r1, c0:c1], np.float32); lw = np.asarray(lvl[r0:r1, c0:c1], np.float32)
        fi = (x + HX) / BT.SXN - c0; fj = (y + HY) / BT.SYN - r0
        bz = map_coordinates(bw, [fj, fi], order=1)
        wl = map_coordinates(np.nan_to_num(lw, nan=-1e4), [fj, fi], order=0)
        wl = np.where(wl > 0, wl, np.nan)
        lz = samp_1m(dem, x, y); sz = samp_1m(dsm, x, y)
        oz = samp_v(old, x, y, SX, SY)
        mid = slice(len(ss) // 5, len(ss) - len(ss) // 5) if len(ss) > 10 else slice(None)
        rec = {"name": b["name"], "road_id": b["road_id"], "span_m": round(float(s[-1] / 100), 1),
               "deck_z_road_data_m": [round(float(dz.min()), 2), round(float(dz.max()), 2)],
               "lidar_dsm_deck_median_m": round(float(np.nanmedian(sz[mid])), 2),
               "lidar_dem_min_m": round(float(np.nanmin(lz)), 2), "base2m_min_m": round(float(np.nanmin(bz)), 2),
               "water_surface_m": round(float(np.nanmedian(wl)), 2) if np.isfinite(wl).any() else None,
               "old_heightmap_min_m": round(float(np.min(oz)), 2),
               "clearance_deck_to_base2m_m": round(float(np.nanmax(dz - bz)), 2),
               "clearance_deck_to_water_m": round(float(np.nanmax(dz - wl)), 2) if np.isfinite(wl).any() else None,
               "clearance_dsm_deck_to_water_m": round(float(np.nanmedian(sz[mid]) - np.nanmedian(wl)), 2) if np.isfinite(wl).any() else None,
               "clearance_deck_to_old_heightmap_m": round(float(np.max(dz - oz)), 2),
               "road_deck_minus_lidar_dsm_deck_m": round(float(np.nanmedian(dz[mid] - sz[mid])), 2),
               "dem_keeps_deck": bool(np.nanmedian(np.abs(lz[mid] - sz[mid])) < 1.0)}
        out.append(rec)
        log(rec)
    (WORK / "bridge_check.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
