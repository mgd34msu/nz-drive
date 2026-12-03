#!/usr/bin/env python3
"""Roof-form evidence check: buildings where QLDC Buildings_3D and the generator's LiDAR test disagree, shown on the
LINZ 0.1 m aerial (analysis only) with both labels, to judge which source to trust.
Output: data/work/buildings/roofform_check_<town>.jpg"""
import json
import os
import random
import sys

import cv2
import numpy as np

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
town = sys.argv[1] if len(sys.argv) > 1 else "queenstown_central"
TD = os.path.join(REPO, "data", "real", "aerial", "towns", town)
idx = json.load(open(os.path.join(TD, "index.json")))
recs = json.load(open(os.path.join(REPO, "data", "work", "buildings", "records.json")))["records"]
tiles = idx["tiles"]
cache = {}


def crop(xc, yc, half_cm):
    out = np.zeros((int(2 * half_cm / 10), int(2 * half_cm / 10), 3), np.uint8)
    for t in tiles:
        tx0, ty0 = t["x0_cm"], t["y0_cm"]
        tx1, ty1 = tx0 + idx["tile_px"] * 10, ty0 + idx["tile_px"] * 10
        if xc + half_cm < tx0 or xc - half_cm > tx1 or yc + half_cm < ty0 or yc - half_cm > ty1:
            continue
        if t["file"] not in cache:
            cache[t["file"]] = cv2.imread(os.path.join(TD, t["file"]))
        im = cache[t["file"]]
        if im is None:
            continue
        c0 = int((xc - half_cm - tx0) / 10)
        r0 = int((yc - half_cm - ty0) / 10)
        n = out.shape[0]
        for rr in range(n):
            pass
        sr0, sc0 = max(r0, 0), max(c0, 0)
        sr1, sc1 = min(r0 + n, im.shape[0]), min(c0 + n, im.shape[1])
        if sr1 > sr0 and sc1 > sc0:
            out[sr0 - r0:sr1 - r0, sc0 - c0:sc1 - c0] = im[sr0:sr1, sc0:sc1]
    return out


x_min = min(t["x0_cm"] for t in tiles)
y_min = min(t["y0_cm"] for t in tiles)
x_max = x_min + idx["tiles_x"] * idx["tile_px"] * 10
y_max = y_min + idx["tiles_y"] * idx["tile_px"] * 10
cand = []
for r in recs:
    X, Y = r["cx"] * 100, -r["cy"] * 100
    if not (x_min < X < x_max and y_min < Y < y_max) or r["area"] < 60:
        continue
    qf = (r.get("q3d") or {}).get("form")
    lf = (r.get("lidar") or {}).get("form")
    if qf and lf and qf != lf:
        cand.append(r)
random.seed(3)
pick = random.sample(cand, min(20, len(cand)))
cells = []
for r in pick:
    X, Y = r["cx"] * 100, -r["cy"] * 100
    half = max(1200.0, (max(abs(p[0] - r["cx"]) for p in r["poly"]) + 4) * 100)
    im = crop(X, Y, half)
    pts = np.array([[(p[0] * 100 - (X - half)) / 10, (-p[1] * 100 - (Y - half)) / 10] for p in r["poly"]], np.int32)
    cv2.polylines(im, [pts], True, (0, 255, 255), 1)
    im = cv2.resize(im, (360, 360))
    q = r["q3d"]
    lab = f"Q:{q['form']} rmse{(q.get('rmse') or 0):.1f}  L:{r['lidar']['form']} er{r['lidar'].get('end_ratio', -1)}  F:{(r.get('facts') or {}).get('roof_form')}"
    cv2.rectangle(im, (0, 0), (360, 20), (0, 0, 0), -1)
    cv2.putText(im, lab, (3, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (255, 255, 255), 1)
    cells.append(im)
while len(cells) % 5:
    cells.append(np.zeros_like(cells[0]))
rows = [np.concatenate(cells[i:i + 5], 1) for i in range(0, len(cells), 5)]
out = os.path.join(REPO, "data", "work", "buildings", f"roofform_check_{town}.jpg")
cv2.imwrite(out, np.concatenate(rows, 0))
print(len(cand), "disagreements;", out)
