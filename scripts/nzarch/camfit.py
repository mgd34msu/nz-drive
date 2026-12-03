"""Camera matching for archetype renders (.venv python, light).

  .venv/bin/python -I scripts/nzarch/camfit.py grid <photo> <out.jpg> [step]
  .venv/bin/python -I scripts/nzarch/camfit.py solve <spec_name>
      reads scripts/nzarch/specs/<spec_name>_pts.json: {"views": [{"name", "photo", "pts": [[u, v, x, y, z], ...]}]}
      (pixel <-> house-local metres), solves focal length + pose (OpenCV PnP, principal point at the centre),
      writes data/work/buildings/arch/<spec_name>/cams.json {view: {R, C, f, w, h, err}}
  .venv/bin/python -I scripts/nzarch/camfit.py overlay <spec_name> <view>   reprojection check image
"""
import json
import math
import os
import sys

import cv2
import numpy as np

REPO = "/home/buzzkill/Projects/nz-drive"
SPECS = os.path.join(REPO, "scripts", "nzarch", "specs")
ARCH = os.path.join(REPO, "data", "work", "buildings", "arch")


def grid(photo, out, step=100):
    im = cv2.imread(photo)
    h, w = im.shape[:2]
    for x in range(0, w, step):
        cv2.line(im, (x, 0), (x, h), (0, 255, 255) if x % (step * 5) == 0 else (0, 160, 255), 1)
        cv2.putText(im, str(x), (x + 2, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)
    for y in range(0, h, step):
        cv2.line(im, (0, y), (w, y), (0, 255, 255) if y % (step * 5) == 0 else (0, 160, 255), 1)
        cv2.putText(im, str(y), (2, y - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)
    cv2.imwrite(out, im, [cv2.IMWRITE_JPEG_QUALITY, 88])


def solve_view(v):
    im = cv2.imread(os.path.join(REPO, v["photo"]))
    h, w = im.shape[:2]
    P = np.array(v["pts"], np.float64)
    img = P[:, :2].copy()
    obj = P[:, 2:5].copy()
    best = None
    for f in np.linspace(0.45 * w, 4.0 * w, 400):
        K = np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]], np.float64)
        ok, rv, tv = cv2.solvePnP(obj, img, K, None, flags=cv2.SOLVEPNP_SQPNP)
        if not ok:
            continue
        ok, rv, tv = cv2.solvePnP(obj, img, K, None, rv, tv, True, cv2.SOLVEPNP_ITERATIVE)
        pr, _ = cv2.projectPoints(obj, rv, tv, K, None)
        err = float(np.sqrt(np.mean(np.sum((pr.reshape(-1, 2) - img) ** 2, axis=1))))
        R, _ = cv2.Rodrigues(rv)
        C = (-R.T @ tv).ravel()
        if best is None or err < best[0]:
            best = (err, f, R, C)
    err, f, R, C = best
    return dict(R=R.tolist(), C=C.tolist(), f=float(f), w=w, h=h, err=round(err, 2),
                lens35=round(f / w * 36.0, 1), hfov=round(math.degrees(2 * math.atan(w / 2 / f)), 1))


def solve(name):
    with open(os.path.join(SPECS, f"{name}_pts.json")) as fh:
        V = json.load(fh)
    out = {}
    for v in V["views"]:
        c = solve_view(v)
        out[v["name"]] = c
        print(f"{name}/{v['name']}: err {c['err']} px, lens {c['lens35']} mm (hfov {c['hfov']}), camera at "
              f"({c['C'][0]:.2f}, {c['C'][1]:.2f}, {c['C'][2]:.2f})")
    os.makedirs(os.path.join(ARCH, name), exist_ok=True)
    with open(os.path.join(ARCH, name, "cams.json"), "w") as fh:
        json.dump(out, fh, indent=1)


def overlay(name, view):
    with open(os.path.join(SPECS, f"{name}_pts.json")) as fh:
        V = json.load(fh)
    v = next(x for x in V["views"] if x["name"] == view)
    with open(os.path.join(ARCH, name, "cams.json")) as fh:
        c = json.load(fh)[view]
    im = cv2.imread(os.path.join(REPO, v["photo"]))
    K = np.array([[c["f"], 0, c["w"] / 2], [0, c["f"], c["h"] / 2], [0, 0, 1]])
    R = np.array(c["R"])
    C = np.array(c["C"])
    rv, _ = cv2.Rodrigues(R)
    tv = -R @ C
    P = np.array(v["pts"])
    pr, _ = cv2.projectPoints(P[:, 2:5], rv, tv, K, None)
    for (u, vv), q in zip(P[:, :2], pr.reshape(-1, 2)):
        cv2.circle(im, (int(u), int(vv)), 9, (0, 255, 0), 2)
        cv2.circle(im, (int(q[0]), int(q[1])), 4, (0, 0, 255), -1)
    for seg in v.get("lines", []):
        pts = np.array(seg, np.float64)
        pr, _ = cv2.projectPoints(pts, rv, tv, K, None)
        pr = pr.reshape(-1, 2).astype(int)
        for a, b in zip(pr[:-1], pr[1:]):
            cv2.line(im, tuple(a), tuple(b), (255, 0, 255), 2)
    out = os.path.join(ARCH, name, f"{view}_overlay.jpg")
    cv2.imwrite(out, im, [cv2.IMWRITE_JPEG_QUALITY, 85])
    print(out)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "grid":
        grid(sys.argv[2], sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 100)
    elif cmd == "solve":
        solve(sys.argv[2])
    elif cmd == "overlay":
        overlay(sys.argv[2], sys.argv[3])
