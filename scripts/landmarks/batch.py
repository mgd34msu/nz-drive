"""Capture batch for landmark scratch tests (.venv, light): the car on the real road approaching each landmark,
chase (cam 0) and cockpit (cam 4) at Showcase quality.

  .venv/bin/python -I scripts/landmarks/batch.py <out.json> <name> <key>:<road>:<back_m>[:<side>] ...

For each spec: the point of <road> nearest the landmark origin is found, the car is placed <back_m> metres back
along the road (sign picks the direction), facing the landmark's stretch of road. Output files:
screenshots/wip/landmarks_<name>_<n>_<chase|cockpit>.png
"""
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import lmframe  # noqa: E402

REPO = lmframe.REPO
W = os.path.join(REPO, "data", "work", "landmarks", "site")


def gz_fn(key):
    d = np.load(os.path.join(W, key, "terrain.npz"))
    Z, xs, ys = d["z"], d["x"], d["y"]

    def gz(x, y):
        i = int(np.clip(np.searchsorted(xs, x), 1, len(xs) - 1))
        j = int(np.clip(np.searchsorted(-ys, -y), 1, len(ys) - 1))
        return float(Z[j, i])
    return gz


def place(key, road, back):
    S = json.load(open(os.path.join(W, key, "site.json")))
    LF = lmframe.Local(*S["origin_ll"])
    pts = None
    best = 1e9
    for r in S["roads"]:
        if r["name"] != road:
            continue
        for i in range(len(r["pts"]) - 1):
            a, b = r["pts"][i], r["pts"][i + 1]
            for t in np.linspace(0, 1, 20):
                p = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
                dd = math.hypot(*p)
                if dd < best:
                    best, pts = dd, (r["pts"], i, t)
    if pts is None:
        raise SystemExit(f"{key}: road {road} not in site")
    line, i, t = pts
    # walk `back` metres along the polyline from the nearest point (negative = the other way)
    seg = [(line[k], line[k + 1]) for k in range(len(line) - 1)]
    a, b = seg[i]
    pos = np.array([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t])
    step = -1 if back > 0 else 1
    remain = abs(back)
    k = i
    cur = pos.copy()
    direction = None
    while remain > 0 and 0 <= k < len(seg):
        a, b = map(np.array, seg[k])
        target = a if step < 0 else b
        dv = target - cur
        L = float(np.linalg.norm(dv))
        if L > 1e-6:
            direction = -dv / L        # car faces back toward the landmark
            if L >= remain:
                cur = cur + dv / L * remain
                remain = 0
                break
            cur = target.astype(float)
            remain -= L
        k += step
    if direction is None:
        a, b = map(np.array, seg[i])
        direction = (b - a) / np.linalg.norm(b - a) * (1 if back > 0 else -1)
    # face along the road, in the direction that points at the landmark
    to_lm = -cur / (np.linalg.norm(cur) + 1e-9)
    if float(np.dot(direction, to_lm)) < 0:
        direction = -direction
    gz = gz_fn(key)
    X, Y = LF.to_game_cm(float(cur[0]), float(cur[1]))
    Z = (S["z0_m"] + gz(float(cur[0]), float(cur[1]))) * 100.0 + 60.0
    yaw = math.degrees(math.atan2(-direction[1], direction[0])) + S["placement"]["yaw_deg"]
    return [round(X, 1), round(Y, 1), round(Z, 1), round(yaw, 1)]


def main(out, name, specs):
    shots = []
    for n, sp in enumerate(specs):
        parts = sp.split(":")
        key, road, back = parts[0], parts[1], float(parts[2])
        tp = place(key, road, back)
        for cam, tag in ((0, "chase"), (4, "cockpit")):
            shots.append({"teleport": tp, "lane_offset": 110, "cam": cam, "car": 0, "time": 14.5, "quality": "Showcase",
                          "output": f"{REPO}/screenshots/wip/landmarks_{name}_{n + 1}_{tag}.png"})
        print(key, road, back, tp)
    with open(out, "w") as f:
        json.dump(shots, f, indent=1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
