#!/usr/bin/env python3
"""
Generate reproducible Section 3 (a-g) capture batch JSONs for NZ-Drive UE5.9.
Uses the numeric version (e.g. 53 for v53) as the exact random seed for:
  - Section 3(b): 12 road-network chase cameras (>= 4 strictly inside Queenstown, Frankton, Arrowtown)
  - Section 4:    6 shots chosen from groups (b-g) to review alongside the 10 fixed cameras.
"""
import argparse
import json
import math
import os
import random

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROADS_JSON = os.path.join(ROOT, "ue5/NZDrive/Content/NZData/roads_ue5.json")

TOWN_ZONES = [
    ("Queenstown", -855000.0,  435000.0, 95000.0),
    ("Frankton",   -305000.0,  260000.0, 75000.0),
    ("Arrowtown",   510000.0, -565000.0, 75000.0),
]


def in_town(x, y):
    for name, cx, cy, r in TOWN_ZONES:
        if (x - cx) ** 2 + (y - cy) ** 2 <= r * r:
            return name
    return None


def sample_road_positions(version_num):
    with open(ROADS_JSON, "r") as f:
        roads = json.load(f)

    rng = random.Random(version_num)
    town_cands = {"Queenstown": [], "Frankton": [], "Arrowtown": []}
    open_cands = []

    for r in roads:
        kind = r.get("kind", "")
        if kind not in ("Highway", "Secondary", "Tertiary"):
            continue
        pts = r.get("points_cm", [])
        if len(pts) < 6:
            continue
        # Sample interior points away from dead ends
        for idx in range(2, len(pts) - 2, max(2, len(pts) // 6)):
            p0 = pts[idx]
            p1 = pts[idx + 1]
            dx, dy = p1[0] - p0[0], p1[1] - p0[1]
            if dx * dx + dy * dy < 100.0:
                continue
            yaw = math.degrees(math.atan2(dy, dx))
            # Stay inside heightmap safe margin & above Lake Wakatipu
            if abs(p0[0]) > 890000 or abs(p0[1]) > 580000 or p0[2] < 31120:
                continue
            item = {
                "road_name": r.get("name", kind),
                "kind": kind,
                "teleport": [round(p0[0], 1), round(p0[1], 1), round(p0[2], 1), round(yaw, 1)],
            }
            tz = in_town(p0[0], p0[1])
            if tz is not None:
                town_cands[tz].append(item)
            elif kind in ("Highway", "Secondary", "Tertiary"):
                open_cands.append(item)

    chosen = []
    # Guarantee >= 5 town shots (at least 1 each from Queenstown, Frankton, Arrowtown + 2 more town streets)
    for tname in ("Queenstown", "Frankton", "Arrowtown"):
        pool = town_cands[tname]
        rng.shuffle(pool)
        if pool:
            pick = dict(pool[0])
            pick["zone"] = tname
            chosen.append(pick)
    all_town = []
    for tname, pool in town_cands.items():
        for p in pool[1:]:
            q = dict(p)
            q["zone"] = tname
            all_town.append(q)
    rng.shuffle(all_town)
    for p in all_town:
        if len(chosen) >= 5:
            break
        if all((p["teleport"][0] - c["teleport"][0])**2 + (p["teleport"][1] - c["teleport"][1])**2 > 18000**2 for c in chosen):
            chosen.append(p)

    # Fill remaining 7 shots across open highway / mountain / rural network with spatial spread
    rng.shuffle(open_cands)
    for p in open_cands:
        if len(chosen) >= 12:
            break
        if all((p["teleport"][0] - c["teleport"][0])**2 + (p["teleport"][1] - c["teleport"][1])**2 > 45000**2 for c in chosen):
            q = dict(p)
            q["zone"] = "OpenRoad"
            chosen.append(q)
    return chosen


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", required=True, help="e.g. v53")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--shots-dir", required=True)
    ap.add_argument("--include-playable", action="store_true")
    args = ap.parse_args()

    ver = args.version
    ver_num = int("".join(ch for ch in ver if ch.isdigit()) or "53")
    os.makedirs(args.out_dir, exist_ok=True)
    os.makedirs(args.shots_dir, exist_ok=True)

    def shot_path(tag):
        return os.path.join(args.shots_dir, f"ue5_{ver}_{tag}.png")

    # Section 3(a): 9 unchanged fixed cameras + 10th fixed camera queenstown_centre (Camp Street, central Queenstown CBD)
    fixed_9_specs = [
        ("frankton_lake",       {"spawn": 0, "cam": 0}),
        ("crown_range",         {"spawn": 1, "cam": 0}),
        ("mcdonnell_alps",      {"spawn": 2, "cam": 0}),
        ("showcase_34",         {"spawn": 2, "cam": 3}),
        ("frankton_ysplit",     {"teleport": [-327500, 253300, 35520, -6.0],   "lane_offset": 110,  "cam": 0}),
        ("frankton_roundabout", {"teleport": [-322400, 252500, 35540, -12.0],  "lane_offset": -155, "cam": 0}),
        ("kawarau_bridge",      {"teleport": [-300820, 389600, 32120, 89.0],   "lane_offset": 110,  "cam": 0}),
        ("queenstown_city",     {"teleport": [-812292, 452037, 34588, -50.3],  "lane_offset": 110,  "cam": 0}),
        ("arrowtown_village",   {"teleport": [533244, -535760, 40733, -102.7], "lane_offset": 110,  "cam": 0}),
    ]
    qt_centre_spec = ("queenstown_centre", {"teleport": [-885975, 429540, 31556, 134.7], "lane_offset": 110, "cam": 0})
    fixed_10_specs = fixed_9_specs + [qt_centre_spec]

    batches = {}

    if args.include_playable:
        b0 = []
        for tag, spec in fixed_9_specs:
            e = dict(spec)
            e["output"] = shot_path(f"playable_{tag}")
            e["quality"] = "Playable"
            e["time"] = 16.55
            e["car"] = 0
            b0.append(e)
        batches["batch0_playable_9.json"] = b0

    # Batch 1: 10 fixed cameras in Showcase
    b1 = []
    for tag, spec in fixed_10_specs:
        e = dict(spec)
        e["output"] = shot_path(tag)
        e["quality"] = "Showcase"
        e["time"] = 16.55
        e["car"] = 0
        b1.append(e)
    batches["batch1_fixed_10.json"] = b1

    # Batch 2: 12 version-seeded random road-network chase shots in Showcase
    rand_picks = sample_road_positions(ver_num)
    b2 = []
    for idx, rp in enumerate(rand_picks, 1):
        tag = f"rand_{idx:02d}"
        b2.append({
            "output": shot_path(tag),
            "teleport": rp["teleport"],
            "lane_offset": 110,
            "cam": 0,
            "car": 0,
            "time": 16.55,
            "quality": "Showcase",
        })
    batches["batch2_random_12.json"] = b2

    # Batch 3: 3 motion shots (>=120 km/h) + 4 golden/dusk + 1 Kawarau off-bridge + 1 lake chase (9 shots)
    b3 = [
        # (c) 3 shots in motion >= 120 km/h
        {"output": shot_path("motion_highway"),  "spawn": 3, "cam": 0, "car": 0, "time": 16.55, "cruise_kph": 144.0, "quality": "Showcase"},
        {"output": shot_path("motion_town"),     "teleport": [-535000, 315000, 32600, -14.0], "lane_offset": 110, "cam": 0, "car": 0, "time": 16.55, "cruise_kph": 140.0, "quality": "Showcase"},
        {"output": shot_path("motion_mountain"), "spawn": 1, "cam": 0, "car": 0, "time": 16.55, "cruise_kph": 144.0, "quality": "Showcase"},
        # (e) frankton_lake & queenstown_centre at golden hour (17.4h) & dusk (19.8h)
        {"output": shot_path("frankton_lake_golden"),     "spawn": 0, "cam": 0, "car": 0, "time": 17.45, "quality": "Showcase"},
        {"output": shot_path("frankton_lake_dusk"),       "spawn": 0, "cam": 0, "car": 0, "time": 19.65, "quality": "Showcase"},
        {"output": shot_path("queenstown_centre_golden"), "teleport": [-885975, 429540, 31556, 134.7], "lane_offset": 110, "cam": 0, "car": 0, "time": 17.45, "quality": "Showcase"},
        {"output": shot_path("queenstown_centre_dusk"),   "teleport": [-885975, 429540, 31556, 134.7], "lane_offset": 110, "cam": 0, "car": 0, "time": 19.65, "quality": "Showcase"},
        # (f) Kawarau Falls Bridge seen from off the bridge (east riverbank looking across river at piers, girders & deck, car parked cleanly on bridge deck!)
        {"output": shot_path("kawarau_bridge_side"),      "teleport": [-304263, 401340, 32120, 89.0], "lane_offset": 110, "cam": 0, "car": 0, "time": 16.55,
         "free_cam": [-294800, 397200, 31820, -2.5, 168.0, 56.0], "hide_hud": True, "quality": "Showcase"},
        # (g) Car partly in Lake Wakatipu, chase camera (clean shallow Frankton foreshore!)
        {"output": shot_path("lake_submerged"),           "teleport": [-510468, 309160, 31020, 25.0], "lane_offset": 0, "cam": 0, "car": 0, "time": 16.55, "quality": "Showcase"},
    ]
    batches["batch3_motion_tod_bridge_lake.json"] = b3

    # Batch 4: Section 3(d) — 458 Spider + Lamborghini Aventador LP700-4 (front 3/4, side, wheel close-up, cockpit)
    b4 = [
        {"output": shot_path("ferrari_front34"),   "spawn": 2, "cam": 5, "car": 0, "time": 16.55, "quality": "Showcase"},
        {"output": shot_path("ferrari_side"),      "spawn": 2, "cam": 6, "car": 0, "time": 16.55, "quality": "Showcase"},
        {"output": shot_path("ferrari_wheel"),     "spawn": 2, "cam": 7, "car": 0, "time": 16.55, "quality": "Showcase"},
        {"output": shot_path("ferrari_cockpit"),   "spawn": 2, "cam": 4, "car": 0, "time": 16.55, "quality": "Showcase"},
        {"output": shot_path("aventador_front34"), "spawn": 2, "cam": 5, "car": 1, "time": 16.55, "quality": "Showcase"},
        {"output": shot_path("aventador_side"),    "spawn": 2, "cam": 6, "car": 1, "time": 16.55, "quality": "Showcase"},
        {"output": shot_path("aventador_wheel"),   "spawn": 2, "cam": 7, "car": 1, "time": 16.55, "quality": "Showcase"},
        {"output": shot_path("aventador_cockpit"), "spawn": 2, "cam": 4, "car": 1, "time": 16.55, "quality": "Showcase"},
    ]
    batches["batch4_cars_8.json"] = b4

    for bname, items in batches.items():
        with open(os.path.join(args.out_dir, bname), "w") as f:
            json.dump(items, f, indent=2)

    # Deterministically pick 6 shots from groups (b-g) using version seed for ordinary-version Section 4 reviews
    bg_tags = (
        [f"rand_{i:02d}" for i in range(1, 13)]
        + ["motion_highway", "motion_town", "motion_mountain"]
        + ["ferrari_front34", "ferrari_side", "ferrari_wheel", "ferrari_cockpit",
           "aventador_front34", "aventador_side", "aventador_wheel", "aventador_cockpit"]
        + ["frankton_lake_golden", "frankton_lake_dusk", "queenstown_centre_golden", "queenstown_centre_dusk"]
        + ["kawarau_bridge_side", "lake_submerged"]
    )
    rev_rng = random.Random(ver_num * 101)
    review_6 = rev_rng.sample(bg_tags, 6)

    manifest = {
        "version": ver,
        "seed": ver_num,
        "random_12": rand_picks,
        "review_fixed_10": [t for t, _ in fixed_10_specs],
        "review_seeded_6_from_bg": review_6,
        "batches": list(batches.keys()),
    }
    man_path = os.path.join(args.shots_dir, f"ue5_{ver}_capture_manifest.json")
    with open(man_path, "w") as f:
        json.dump(manifest, f, indent=2)
    print(f"[CaptureBatches] Wrote {len(batches)} batch files for {ver} -> {args.out_dir}")
    print(f"[CaptureBatches] Seeded 6 review shots from (b-g): {review_6}")


if __name__ == "__main__":
    main()
