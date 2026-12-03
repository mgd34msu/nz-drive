#!/usr/bin/env python3
"""Capture batch for the buildings work: driver's seat (cam 4) and chase camera (cam 0) at road positions
taken from the current roads_engineered.json, outputs screenshots/wip/bld_<name>_<cockpit|chase>.png.

  generate_building_capture_batch.py --set district|map --out data/work/buildings/bld_batch.json [--playable]
Positions are named road + a nearby target point (UE cm); the shot is placed on the nearest centreline point of
that road, heading along the road (optionally reversed).
"""
import argparse
import json
import math
import os

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ROADS = os.path.join(REPO, "ue5", "NZDrive", "Content", "NZData", "roads_engineered.json")
SHOTS = os.path.join(REPO, "screenshots", "wip")

DISTRICT = [
    # name, road name (substring), target x, y (UE cm), reverse heading
    ("hallenstein", "Hallenstein Street", -850034, 402947, False),
    ("shotover_st", "Shotover Street", -872072, 415701, False),
    ("stanley_st", "Stanley Street", -862413, 421381, False),
    ("qt_centre", None, -874914, 418618, False),
    ("frankton_rd_qthill", "Frankton Road", -814231, 453064, True),
    ("panorama_tce", "Panorama Terrace", -744387, 444705, False),
    ("stanley_upper", "Stanley Street", -838649, 445567, True),
]
MAP = DISTRICT + [
    ("arrowtown_buckingham", "Buckingham Street", 482000, -556000, False),
    ("arrowtown_berkshire", "Berkshire Street", 446633, -581391, False),
    ("frankton_roundabout", None, -322400, 252500, False),
    ("frankton_rd_kelvin", "Frankton Road", -375466, 257047, False),
    ("lake_hayes_estate", None, 135000, 155000, False),
    ("ladies_mile", "Lake Hayes Arrow Junction Highway", 202050, 11464, False),
    ("arthurs_point", "Gorge Road", -782169, 9018, False),
    ("speargrass", "Malaghans Road", -137982, -465599, False),
]


def road_pose(roads, name, x, y, reverse):
    best = None
    for r in roads:
        if name and name.lower() not in (r.get("name") or "").lower():
            continue
        P = r["points_cm"]
        for i in range(len(P) - 1):
            ax, ay, az = P[i]
            bx, by, bz = P[i + 1]
            vx, vy = bx - ax, by - ay
            l2 = vx * vx + vy * vy
            if l2 < 1:
                continue
            t = max(0.0, min(1.0, ((x - ax) * vx + (y - ay) * vy) / l2))
            px, py = ax + vx * t, ay + vy * t
            d = math.hypot(px - x, py - y)
            if best is None or d < best[0]:
                yaw = math.degrees(math.atan2(vy, vx)) + (180.0 if reverse else 0.0)
                best = (d, px, py, az + (bz - az) * t, yaw, r.get("name"))
    return best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="district")
    ap.add_argument("--out", default=os.path.join(REPO, "data", "work", "buildings", "bld_batch.json"))
    ap.add_argument("--playable", action="store_true", help="add Playable-preset perf shots")
    a = ap.parse_args()
    with open(ROADS) as f:
        roads = json.load(f)["roads"]
    spots = DISTRICT if a.set == "district" else MAP
    shots = []
    for name, rd, x, y, rev in spots:
        p = road_pose(roads, rd, x, y, rev)
        if p is None or p[0] > 15000:
            p = road_pose(roads, None, x, y, rev)
        if p is None:
            print("no road for", name)
            continue
        d, px, py, pz, yaw, rname = p
        print(f"{name}: {rname} ({d / 100:.0f} m from target) -> {px:.0f},{py:.0f},{pz:.0f} yaw {yaw:.1f}")
        for tag, cam in (("cockpit", 4), ("chase", 0)):
            shots.append({"teleport": [round(px), round(py), round(pz + 40), round(yaw, 1)], "lane_offset": 150, "cam": cam,
                          "output": os.path.join(SHOTS, f"bld_{name}_{tag}.png"), "quality": "Showcase", "time": 11.5, "car": 0})
        if a.playable:
            shots.append({"teleport": [round(px), round(py), round(pz + 40), round(yaw, 1)], "lane_offset": 150, "cam": 4,
                          "output": os.path.join(SHOTS, f"bld_{name}_playable.png"), "quality": "Playable", "time": 11.5, "car": 0})
    with open(a.out, "w") as f:
        json.dump(shots, f, indent=1)
    print(len(shots), "shots ->", a.out)


if __name__ == "__main__":
    main()
