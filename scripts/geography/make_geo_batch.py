#!/usr/bin/env python3
"""Geography verification viewpoints on real roads -> -NZBatchShots JSON.

Each viewpoint = a point on a real road (roads_engineered.json, nearest to a target lat/lon) facing along the road
in the direction closest to a real landmark. Three shots per viewpoint: cockpit (cam 4), chase (cam 0) and a clean
free camera at driver eye height (1.15 m above the LiDAR road surface) aimed at the landmark (for photo matching).
Usage: make_geo_batch.py <tag> [--quality Showcase|Playable] [--terrain base|old]
Output: data/work/geography/geo_batch_<tag>.json, viewpoints.json; images screenshots/wip/geo_<tag>_<view>_<cam>.png
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "real_data"))
import numpy as np
from scipy.ndimage import map_coordinates

from geo_common import WORK, TER, NZDATA, REPO, HX, HY, SX, SY, latlon_to_game_cm, load_game_hm
import build_terrain as BT

VIEWS = [  # name, road, near (lat, lon), look-at (lat, lon), note
    ("frankton_rd_remarkables", "Frankton Road", (-45.0262, 168.7005), (-45.0714, 168.8078), "Frankton Road over Frankton Arm to the Remarkables"),
    ("frankton_rd_cecil", "Frankton Road", (-45.0322, 168.6785), (-45.1216, 168.6330), "Frankton Road across the lake to Cecil Peak"),
    ("sh6_lake_hayes", "Frankton Ladies Mile Highway", (-44.9935, 168.8050), (-45.0714, 168.8078), "SH6 at Lake Hayes looking south"),
    ("crown_range_zigzag", "Crown Range Road", (-44.9665, 168.8810), (-44.9850, 168.7700), "Crown Range zigzag over the basin"),
    ("arthurs_point_shotover", "Arthurs Point Road", (-44.9878, 168.6722), (-44.9790, 168.6780), "Edith Cavell bridge, Shotover gorge"),
    ("kawarau_falls_bridge", "Kawarau Falls Bridge", (-45.0290, 168.7333), (-45.0200, 168.7600), "Kawarau Falls bridge, outlet"),
    ("gorge_road_qhill", "Gorge Road", (-45.0200, 168.6640), (-45.0087, 168.6924), "Gorge Road under Queenstown Hill"),
    ("malaghans_coronet", "Malaghans Road", (-44.9560, 168.7300), (-44.9158, 168.7396), "Malaghans Road under Coronet Peak"),
    ("ladies_mile_slope_hill", "Frankton Ladies Mile Highway", (-45.0000, 168.7700), (-44.9841, 168.7830), "Ladies Mile, Slope Hill"),
    ("lower_shotover_bridge", "Frankton Ladies Mile Highway", (-45.0013, 168.7582), (-45.0150, 168.7600), "Lower Shotover bridge, braided river"),
    ("peninsula_rd_ben_lomond", "Peninsula Road", (-45.0330, 168.7050), (-45.0062, 168.6157), "Kelvin Peninsula to Queenstown & Ben Lomond"),
    ("queenstown_bay_walter", "Shotover Street", (-45.0330, 168.6600), (-45.1286, 168.5598), "Queenstown Bay to Walter Peak"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tag")
    ap.add_argument("--quality", default="Showcase")
    ap.add_argument("--terrain", default="base", choices=("base", "old"))
    ap.add_argument("--views", default="")
    ap.add_argument("--cams", default="driver,chase,eye")
    a = ap.parse_args()
    roads = json.loads((NZDATA / "roads_engineered.json").read_text())["roads"]
    if a.terrain == "base":
        z = np.load(TER / "terrain_surface_2m.npy", mmap_mode="r")
        zs = lambda x, y: float(map_coordinates(np.asarray(z[int((y + HY) / BT.SYN) - 2:int((y + HY) / BT.SYN) + 3, int((x + HX) / BT.SXN) - 2:int((x + HX) / BT.SXN) + 3], np.float32),
                                                [[(y + HY) / BT.SYN - (int((y + HY) / BT.SYN) - 2)], [(x + HX) / BT.SXN - (int((x + HX) / BT.SXN) - 2)]], order=1)[0])
    else:
        hm = load_game_hm()
        zs = lambda x, y: float(map_coordinates(hm, [[(y + HY) / SY], [(x + HX) / SX]], order=1)[0])
    items, vps = [], []
    sel = set(a.views.split(",")) if a.views else None
    for name, road, near, look, note in VIEWS:
        if sel and name not in sel:
            continue
        nx_, ny_ = (float(v) for v in latlon_to_game_cm(*near))
        lx, ly = (float(v) for v in latlon_to_game_cm(*look))
        best = None
        for r in roads:
            if r["name"] != road:
                continue
            P = np.array(r["points_cm"], float)
            d = np.hypot(P[:, 0] - nx_, P[:, 1] - ny_)
            k = int(np.argmin(d))
            if best is None or d[k] < best[0]:
                best = (d[k], P, k, r)
        if best is None:
            print("no road", road); continue
        _, P, k, r = best
        k0, k1 = max(0, k - 2), min(len(P) - 1, k + 2)
        tx, ty = P[k1, 0] - P[k0, 0], P[k1, 1] - P[k0, 1]
        yaw = math.degrees(math.atan2(ty, tx))
        bear = math.degrees(math.atan2(ly - P[k, 1], lx - P[k, 0]))
        if abs((yaw - bear + 180) % 360 - 180) > 90:
            yaw = (yaw + 180) % 360
        x, y = float(P[k, 0]), float(P[k, 1])
        ground = zs(x, y) * 100 if not r.get("bridge") else float(P[k, 2])
        dist = math.hypot(lx - x, ly - y)
        pitch = 1.5
        vps.append({"name": name, "note": note, "road": road, "road_id": r["id"], "x": x, "y": y, "ground_z_cm": round(ground, 1),
                    "yaw": round(yaw, 1), "look_bearing": round(bear, 1), "look_dist_m": round(dist / 100)})
        out = lambda cam: str(REPO / f"screenshots/wip/geo_{a.tag}_{name}_{cam}.png")
        base = {"quality": a.quality, "time": 14.5, "car": 0}
        if "driver" in a.cams:
            items.append({**base, "teleport": [x, y, ground + 60, yaw], "lane_offset": 0, "cam": 4, "output": out("driver")})
        if "chase" in a.cams:
            items.append({**base, "teleport": [x, y, ground + 60, yaw], "lane_offset": 0, "cam": 0, "output": out("chase")})
        if "eye" in a.cams:
            bx, by = x - math.cos(math.radians(bear)) * 6000, y - math.sin(math.radians(bear)) * 6000  # car 60 m behind the camera
            items.append({**base, "teleport": [bx, by, zs(bx, by) * 100 + 80 if a.terrain == "base" else ground + 300, yaw], "lane_offset": 0,
                          "cam": 0, "hide_hud": True, "free_cam": [x, y, ground + 115, pitch, bear, 60.0], "output": out("eye")})
    (WORK / f"geo_batch_{a.tag}.json").write_text(json.dumps(items, indent=1))
    (WORK / "viewpoints.json").write_text(json.dumps(vps, indent=1))
    print(len(items), "shots ->", WORK / f"geo_batch_{a.tag}.json")


if __name__ == "__main__":
    main()
