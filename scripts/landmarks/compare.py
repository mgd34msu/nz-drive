"""Side-by-side comparison sheets: reference photo | render from the matched camera (.venv, light).

  .venv/bin/python -I scripts/landmarks/compare.py <key> [--note "text"]
Writes data/work/landmarks/compare_<key>.jpg: one row per view that has a photo, plus a strip of the
views without photos (model overviews). Each row is labelled with the photo source and the camera.
"""
import csv
import json
import os
import sys

import cv2
import numpy as np

REPO = "/home/buzzkill/Projects/nz-drive"
W = os.path.join(REPO, "data", "work", "landmarks")
RH = 620


def fit(im, h):
    s = h / im.shape[0]
    return cv2.resize(im, (int(im.shape[1] * s), h), interpolation=cv2.INTER_AREA)


def label(im, txt, y=26, scale=0.6):
    (tw, th), _ = cv2.getTextSize(txt, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
    cv2.rectangle(im, (6, y - th - 8), (18 + tw, y + 8), (20, 20, 20), -1)
    cv2.putText(im, txt, (12, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 1, cv2.LINE_AA)


def credit(photo):
    d = os.path.dirname(os.path.join(REPO, photo))
    src = os.path.join(d, "sources.csv")
    if os.path.exists(src):
        for r in csv.DictReader(open(src)):
            if r.get("file") == os.path.basename(photo):
                return f"{r.get('author', '')[:40]} / {r.get('licence', '')}"
    return ""


def main(key, note=""):
    with open(os.path.join(W, "views", f"{key}.json")) as f:
        V = json.load(f)["views"]
    rows, extras = [], []
    for v in V:
        rp = os.path.join(W, "renders", key, f"{v['name']}.png")
        if not os.path.exists(rp):
            continue
        r = cv2.imread(rp)
        if v.get("photo"):
            p = cv2.imread(os.path.join(REPO, v["photo"]))
            p, r = fit(p, RH), fit(r, RH)
            label(p, f"PHOTO {os.path.basename(v['photo'])[:60]}")
            label(p, credit(v["photo"]), y=RH - 14, scale=0.5)
            label(r, f"MODEL render, view '{v['name']}' (matched camera)")
            rows.append(np.hstack([p, np.full((RH, 8, 3), 255, np.uint8), r]))
        else:
            r = fit(r, RH // 2 + 80)
            label(r, f"model: {v['name']}")
            extras.append(r)
    if not rows and not extras:
        print("no renders for", key)
        return
    width = max([x.shape[1] for x in rows] + [sum(x.shape[1] for x in extras) + 8 * len(extras)])
    out = []
    head = np.full((60, width, 3), 30, np.uint8)
    S = json.load(open(os.path.join(W, "site", key, "site.json")))
    cv2.putText(head, f"{S['name']}  -  landmark comparison ({key})  {note}", (12, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.0,
                (255, 255, 255), 2, cv2.LINE_AA)
    out.append(head)
    for r in rows:
        out.append(np.pad(r, ((0, 8), (0, width - r.shape[1]), (0, 0)), constant_values=255))
    if extras:
        strip = np.hstack([np.pad(x, ((0, 0), (0, 8), (0, 0)), constant_values=255) for x in extras])
        out.append(np.pad(strip, ((0, 0), (0, width - strip.shape[1]), (0, 0)), constant_values=255))
    sheet = np.vstack(out)
    dst = os.path.join(W, f"compare_{key}.jpg")
    cv2.imwrite(dst, sheet, [cv2.IMWRITE_JPEG_QUALITY, 88])
    print(dst)


if __name__ == "__main__":
    note = ""
    if "--note" in sys.argv:
        note = sys.argv[sys.argv.index("--note") + 1]
    main(sys.argv[1], note)
