#!/usr/bin/env python3
"""Automated facing checks for every placed sign and edge marker post (civil agent).

Reads ue5/NZDrive/Content/NZData/civil_signs.json and civil_roadside.json, re-derives the traffic each face
serves from the road geometry (independently of how the placement script chose it) and writes
data/work/civil/sign_facing_report.json. Left-hand traffic: a single-faced sign must stand on the left of the
traffic it faces (face normal pointing back along that traffic), unless its placement flag says island,
back-to-back, one-way right-side or outside-of-curve.
"""
import collections
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "ue5/NZDrive/Content/Python"))
from extract_nz_signage import Net  # noqa: E402

NZ = os.path.join(ROOT, "ue5/NZDrive/Content/NZData")
ALLOWED_RIGHT = ("rule_snapped_from_across_island", "rule_island", "island", "back_to_back_assembly", "right_side_mount_oneway_or_island", "outside_of_curve_right_side",
                 "rule_minor_leg_right_side")


def main():
    raw = [r for r in json.load(open(os.path.join(NZ, "roads_ue5_raw.json"))) if len(r.get("points_cm", [])) >= 2]
    net = Net(raw, set())
    verts = collections.defaultdict(set)
    for ri, r in enumerate(raw):
        for q in r["points_cm"]:
            verts[(round(q[0]), round(q[1]))].add(ri)
    legs = collections.defaultdict(list)
    for ri, r in enumerate(raw):
        pts = r["points_cm"]
        for i, q in enumerate(pts):
            if len(verts[(round(q[0]), round(q[1]))]) < 2:
                continue
            for j in (i - 1, i + 1):
                if 0 <= j < len(pts):
                    dx, dy = pts[j][0] - q[0], pts[j][1] - q[1]
                    L = math.hypot(dx, dy)
                    if L > 1:
                        legs[(int(q[0] // 5000), int(q[1] // 5000))].append((q[0], q[1], dx / L, dy / L))

    def leg_check(x, y, n):
        """1: some junction leg within 60 m whose outward direction matches the face normal (within 30 deg) and the
        sign stands to the right of that outward ray (= on the arriving driver's left); 2: matches but on the other
        side; 0: no leg matches."""
        res = 0
        for cx in (int(x // 5000) - 1, int(x // 5000), int(x // 5000) + 1):
            for cy in (int(y // 5000) - 1, int(y // 5000), int(y // 5000) + 1):
                for (jx, jy, ox, oy) in legs.get((cx, cy), ()):
                    ax, ay = x - jx, y - jy
                    along = ax * ox + ay * oy
                    if along < -300 or along > 6000 or math.hypot(ax, ay) > 6500:
                        continue
                    if n[0] * ox + n[1] * oy < 0.866:
                        continue
                    lat = ax * (-oy) + ay * ox
                    if lat > 0:
                        return 1
                    res = 2
        return res

    sd = json.load(open(os.path.join(NZ, "civil_signs.json")))
    specs = [f["spec"] for f in sd["faces"]]
    c = collections.Counter()
    examples = collections.defaultdict(list)
    speed_posts = []
    for p in sd["posts"]:
        x, y = p["x"], p["y"]
        for pl in p["plates"]:
            kind = pl["kind"]
            spec = specs[pl["face"]]
            if pl.get("double") or kind == "blade":
                c["double_sided_exempt"] += 1
                continue
            a = math.radians(pl["yaw"])
            n = (math.cos(a), math.sin(a))
            if kind in ("give_way", "stop", "give_way_rb"):
                ok = leg_check(x, y, n)
                c["giveway_stop_faces_arriving_minor_leg_ok" if ok == 1 else ("giveway_stop_on_right_of_leg_flagged" if ok == 2 else "giveway_stop_NO_matching_leg")] += 1
                if ok == 0:
                    examples["giveway_stop_NO_matching_leg"].append((p["src"], pl.get("type") or kind, round(x), round(y), pl.get("flag")))
                continue
            hit = net.near(x, y, 3000.0)
            if not hit:
                c["no_road_within_30m"] += 1
                continue
            s = net.segs[hit[1]]
            d = (s[4], s[5])
            align = abs(n[0] * d[0] + n[1] * d[1])
            board = (kind in ("chevron", "chevron_split") and int(spec.get("n", 1)) >= 2) or any(
                k in (pl.get("type") or "") for k in ("FINGERBOARD", "Finger Board", "Position sign", "NO EXIT", "Feature name"))
            if align < 0.342 and not board and kind != "one_way":
                c["faces_across_road_90deg"] += 1
                examples["faces_across_road_90deg"].append((p["src"], pl.get("type") or kind, round(x), round(y)))
                continue
            if align < 0.5:
                c["oblique_30_60deg"] += 1
                continue
            t = (-n[0], -n[1])                     # traffic the face serves travels against the normal
            sg = 1.0 if t[0] * d[0] + t[1] * d[1] > 0 else -1.0
            left = ((x - hit[3]) * t[1] + (y - hit[4]) * -t[0]) > 0
            flag = pl.get("flag", "")
            if left:
                c["single_faced_on_left_ok"] += 1
            elif flag in ALLOWED_RIGHT or flag.endswith("_island") or flag.startswith("bridge_end_right") or p["src"].startswith("rule:curve_cam") or p["src"].startswith("rule:roundabout_island"):
                c["single_faced_on_right_flagged_ok"] += 1
            else:
                c["single_faced_on_right_UNFLAGGED"] += 1
                examples["single_faced_on_right_UNFLAGGED"].append((p["src"], pl.get("type") or kind, round(x), round(y), flag))
            if kind == "chevron" and int(spec.get("n", 1)) == 1:
                ri = s[7]
                ch = s[8] + s[6] * hit[2]
                dh = net.heading_change(ri, ch - sg * 2500.0, ch + sg * 2500.0) * sg
                if abs(dh) < 8.0:
                    c["chevron_on_straight"] += 1
                else:
                    turns_right = dh > 0
                    points_ok = (spec.get("dir") == "right") == turns_right
                    outside_ok = (left == turns_right)
                    c["chevron_points_with_turn_ok" if points_ok else "chevron_points_WRONG_way"] += 1
                    c["chevron_outside_of_curve_ok" if outside_ok else "chevron_on_INSIDE_of_curve"] += 1
            if kind in ("speed", "threshold"):
                speed_posts.append((x, y, pl["yaw"], left, p["src"]))
    # speed-limit pairs at thresholds: two signs within 40 m on opposite sides facing opposite ways
    used = set()
    for i, (x, y, yw, left, src) in enumerate(speed_posts):
        for j in range(i + 1, len(speed_posts)):
            x2, y2, yw2, left2, src2 = speed_posts[j]
            if math.hypot(x - x2, y - y2) < 4000.0:
                dd = abs((yw - yw2 + 180.0) % 360.0 - 180.0)
                c["speed_pair_opposite_ok" if dd > 150.0 else ("speed_pair_same_way_gated" if dd < 30.0 else "speed_pair_odd_angle")] += 1
                used.add(i)
                used.add(j)
    c["speed_sign_unpaired"] = len(speed_posts) - len(used)
    # edge marker posts: white (front, Type A) faces traffic with the post on its left; yellow/none on the back
    rd = json.load(open(os.path.join(NZ, "civil_roadside.json")))["groups"]
    for mesh in ("SM_NZEdgeMarker_B", "SM_NZEdgeMarker_C", "SM_NZEdgeMarker_Snow"):
        for it in rd.get(mesh, []):
            x, y, yaw = it[0], it[1], it[3]
            a = math.radians(yaw)
            t = (-math.cos(a), -math.sin(a))
            hit = net.near(x, y, 1500.0)
            if not hit:
                continue
            left = ((x - hit[3]) * t[1] + (y - hit[4]) * -t[0]) > 0
            c["emp_white_faces_left_side_traffic_ok" if left else "emp_white_on_RIGHT"] += 1
    rep = {"counts": dict(c), "examples": {k: v[:25] for k, v in examples.items()}}
    out = os.path.join(ROOT, "data/work/civil/sign_facing_report.json")
    json.dump(rep, open(out, "w"), indent=1)
    print(json.dumps(rep["counts"], indent=1))


if __name__ == "__main__":
    main()
