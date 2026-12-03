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
GARAGE_JSON = os.path.join(ROOT, "ue5/NZDrive/Content/NZData/garage_cars.json")
HERO_CAR = "ferrari_458_spider"

# Queenstown town centre: Shotover Street ~45 m above the Camp Street junction, heading south-west down Shotover St
# towards Beach Street / Rees Street and the lakefront (v54 used a point on the Lake Esplanade continuation).
POSITIONS_JSON = os.path.join(ROOT, "ue5/NZDrive/Content/NZData/capture_positions.json")
with open(POSITIONS_JSON) as _f:
    POS = json.load(_f)  # every game-frame position lives here (convertible at the frame-v2 switch)
QT_CENTRE = POS["fixed"]["queenstown_centre"]["teleport"]


def garage_cars():
    try:
        with open(GARAGE_JSON) as f:
            return json.load(f).get("cars", [])
    except (OSError, ValueError):
        return [{"id": HERO_CAR, "make": "Ferrari", "model": "458 Spider"}]


def pick_showcase_cars(version_num):
    """Group d: the 458 plus two other garage cars chosen by the version seed; at least one Porsche once any exist."""
    cars = garage_cars()
    others = [c for c in cars if c["id"] != HERO_CAR]
    rng = random.Random(version_num * 7 + 3)
    porsches = [c for c in others if c.get("make", "").lower() == "porsche"]
    chosen = []
    if porsches:
        chosen.append(rng.choice(porsches))
    rest = [c for c in others if c not in chosen]
    rng.shuffle(rest)
    chosen += rest[: max(0, 2 - len(chosen))]
    return [HERO_CAR] + [c["id"] for c in chosen]


def car_tag(car_id):
    return "ferrari" if car_id == HERO_CAR else car_id

TOWN_ZONES = [tuple(z) for z in POS["town_zones_cm"]]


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
    def fixed_spec(name):
        e = {k: v for k, v in POS["fixed"][name].items() if not k.startswith("_")}
        e.setdefault("cam", 0)
        return (name, e)
    fixed_9_specs = [fixed_spec(n) for n in ("frankton_lake", "crown_range", "mcdonnell_alps", "showcase_34", "frankton_ysplit",
                                             "frankton_roundabout", "kawarau_bridge", "queenstown_city", "arrowtown_village")]
    qt_centre_spec = fixed_spec("queenstown_centre")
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

    def seat_then_chase(tag, entry):
        """GOAL 5: every group a/b position twice, driver's seat (cockpit camera) first, then chase; same place and time."""
        seat = dict(entry)
        seat["cam"] = 4
        seat["output"] = shot_path(f"{tag}_seat")
        chase = dict(entry)
        chase["output"] = shot_path(tag)
        return [seat, chase]

    # Batch 1: 10 fixed cameras in Showcase (driver's seat + chase)
    b1 = []
    for tag, spec in fixed_10_specs:
        e = dict(spec)
        e["quality"] = "Showcase"
        e["time"] = 16.55
        e["car"] = 0
        b1 += seat_then_chase(tag, e)
    batches["batch1_fixed_10.json"] = b1

    # Batch 2: 12 version-seeded random road-network chase shots in Showcase
    rand_picks = sample_road_positions(ver_num)
    b2 = []
    for idx, rp in enumerate(rand_picks, 1):
        tag = f"rand_{idx:02d}"
        b2 += seat_then_chase(tag, {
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
        # Driven by the in-game capture autopilot along the real road (rolling start lead_m before the point, left lane).
        dict(POS["motion"]["motion_highway"], output=shot_path("motion_highway"), cam=0, car=0, time=16.55, quality="Showcase"),
        dict(POS["motion"]["motion_town"], output=shot_path("motion_town"), cam=0, car=0, time=16.55, quality="Showcase"),
        # Crown Range Road summit sweepers (R 170-180 m): bends taken at >= 120 km/h
        dict(POS["motion"]["motion_mountain"], output=shot_path("motion_mountain"), cam=0, car=0, time=16.55, quality="Showcase"),
        # (e) frankton_lake & queenstown_centre at golden hour (17.4h) & dusk (19.8h)
        {"output": shot_path("frankton_lake_golden"),     "spawn": 0, "cam": 0, "car": 0, "time": 17.45, "quality": "Showcase"},
        {"output": shot_path("frankton_lake_dusk"),       "spawn": 0, "cam": 0, "car": 0, "time": 19.65, "quality": "Showcase"},
        {"output": shot_path("queenstown_centre_golden"), "teleport": QT_CENTRE, "lane_offset": 110, "cam": 0, "car": 0, "time": 17.45, "quality": "Showcase"},
        {"output": shot_path("queenstown_centre_dusk"),   "teleport": QT_CENTRE, "lane_offset": 110, "cam": 0, "car": 0, "time": 19.65, "quality": "Showcase"},
        # (f) Kawarau Falls Bridge seen from off the bridge (east riverbank looking across river at piers, girders & deck, car parked cleanly on bridge deck!)
        dict(POS["kawarau_bridge_side"], output=shot_path("kawarau_bridge_side"), cam=0, car=0, time=16.55, hide_hud=True, quality="Showcase"),
        # (g) Car partly in Lake Wakatipu, chase camera (clean shallow Frankton foreshore!)
        dict(POS["lake_submerged"], output=shot_path("lake_submerged"), cam=0, car=0, time=16.55, quality="Showcase"),
    ]
    batches["batch3_motion_tod_bridge_lake.json"] = b3

    # Batch 4: Section 3(d) - 458 Spider + two seeded garage cars (front 3/4, side, wheel close-up, cockpit)
    show_cars = pick_showcase_cars(ver_num)
    b4 = []
    car_tags = []
    for cid in show_cars:
        for view, cam in (("front34", 5), ("side", 6), ("wheel", 7), ("cockpit", 4)):
            tag = f"{car_tag(cid)}_{view}"
            car_tags.append(tag)
            b4.append({"output": shot_path(tag), "spawn": 2, "cam": cam, "car_id": cid, "time": 16.55, "quality": "Showcase"})
    batches["batch4_cars.json"] = b4

    for bname, items in batches.items():
        with open(os.path.join(args.out_dir, bname), "w") as f:
            json.dump(items, f, indent=2)

    # Deterministically pick 6 shots from groups (b-g) using version seed for ordinary-version Section 4 reviews
    bg_tags = (
        [f"rand_{i:02d}" for i in range(1, 13)]
        + ["motion_highway", "motion_town", "motion_mountain"]
        + car_tags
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
        "review_fixed_10_seat": [f"{t}_seat" for t, _ in fixed_10_specs],
        "review_seeded_6_from_bg": review_6,
        "showcase_cars": show_cars,
        "batches": list(batches.keys()),
    }
    man_path = os.path.join(args.shots_dir, f"ue5_{ver}_capture_manifest.json")
    with open(man_path, "w") as f:
        json.dump(manifest, f, indent=2)
    print(f"[CaptureBatches] Wrote {len(batches)} batch files for {ver} -> {args.out_dir}")
    print(f"[CaptureBatches] Seeded 6 review shots from (b-g): {review_6}")


if __name__ == "__main__":
    main()
