"""Camera tools for matching renders to reference photographs (.venv python, light).

  grid  <photo> <out.jpg> [step]          photo with a labelled pixel grid (to read point coordinates)
  solve <key>                              solve every view in data/work/landmarks/views/<key>.json that has
                                           "pts": [[u, v, x, y, z], ...] (pixel <-> local metres) with an unknown
                                           focal length (scanned), writes "cam": {R, C, f, w, h, err}
  overlay <key> <view>                     draws the model's key points reprojected on the photo (check)

Views file: {"views": [{"name", "photo", "pts"?, "cam"?, "pos"?, "look"?, "lens"?, "sun": [elev, azim]}]}
"""
import json
import math
import os
import sys

import cv2
import numpy as np

REPO = "/home/buzzkill/Projects/nz-drive"
VIEWS = os.path.join(REPO, "data", "work", "landmarks", "views")


def grid(photo, out, step=100):
    im = cv2.imread(photo)
    h, w = im.shape[:2]
    for x in range(0, w, step):
        cv2.line(im, (x, 0), (x, h), (0, 255, 255) if x % (step * 5) == 0 else (0, 160, 255), 1)
        cv2.putText(im, str(x), (x + 2, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)
        cv2.putText(im, str(x), (x + 2, h - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)
    for y in range(0, h, step):
        cv2.line(im, (0, y), (w, y), (0, 255, 255) if y % (step * 5) == 0 else (0, 160, 255), 1)
        cv2.putText(im, str(y), (2, y - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)
        cv2.putText(im, str(y), (w - 40, y - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)
    cv2.imwrite(out, im, [cv2.IMWRITE_JPEG_QUALITY, 88])


def solve_view(v, photo_path):
    im = cv2.imread(photo_path)
    h, w = im.shape[:2]
    P = np.array(v["pts"], np.float64)
    img = P[:, :2].copy()
    obj = P[:, 2:5].copy()
    best = None
    for f in np.linspace(0.45 * w, 3.5 * w, 300):
        K = np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]], np.float64)
        ok, rv, tv = cv2.solvePnP(obj, img, K, None, flags=cv2.SOLVEPNP_SQPNP if len(P) >= 3 else cv2.SOLVEPNP_ITERATIVE)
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


def solve(key):
    p = os.path.join(VIEWS, f"{key}.json")
    with open(p) as fh:
        V = json.load(fh)
    for v in V["views"]:
        if "pts" in v and len(v["pts"]) >= 4:
            photo = os.path.join(REPO, v["photo"])
            v["cam"] = solve_view(v, photo)
            c = v["cam"]
            print(f"{key}/{v['name']}: err {c['err']} px, lens {c['lens35']} mm (hfov {c['hfov']}), camera at "
                  f"({c['C'][0]:.1f}, {c['C'][1]:.1f}, {c['C'][2]:.1f})")
    with open(p, "w") as fh:
        json.dump(V, fh, indent=1)


def overlay(key, name):
    with open(os.path.join(VIEWS, f"{key}.json")) as fh:
        V = json.load(fh)
    v = next(x for x in V["views"] if x["name"] == name)
    im = cv2.imread(os.path.join(REPO, v["photo"]))
    c = v["cam"]
    K = np.array([[c["f"], 0, c["w"] / 2], [0, c["f"], c["h"] / 2], [0, 0, 1]])
    R = np.array(c["R"])
    C = np.array(c["C"])
    tv = -R @ C
    rv, _ = cv2.Rodrigues(R)
    P = np.array(v["pts"])
    pr, _ = cv2.projectPoints(P[:, 2:5], rv, tv, K, None)
    for (u, vv), q in zip(P[:, :2], pr.reshape(-1, 2)):
        cv2.circle(im, (int(u), int(vv)), 8, (0, 255, 0), 2)
        cv2.circle(im, (int(q[0]), int(q[1])), 4, (0, 0, 255), -1)
    # footprint outline at z = 0 and at the given top heights
    with open(os.path.join(REPO, "data", "work", "landmarks", "site", key, "site.json")) as fh:
        S = json.load(fh)
    for fp in S["footprints"]:
        for z in v.get("outline_z", [0.0]):
            pts = np.array([[x, y, z] for x, y in fp["poly"]] + [[fp["poly"][0][0], fp["poly"][0][1], z]], np.float64)
            pr, _ = cv2.projectPoints(pts, rv, tv, K, None)
            pr = pr.reshape(-1, 2)
            for i in range(len(pr) - 1):
                a, b = pr[i], pr[i + 1]
                # skip segments behind the camera
                pa, pb = R @ (pts[i] - C), R @ (pts[i + 1] - C)
                if pa[2] > 0.5 and pb[2] > 0.5:
                    cv2.line(im, (int(a[0]), int(a[1])), (int(b[0]), int(b[1])), (255, 0, 255), 2)
    out = os.path.join(REPO, "data", "work", "landmarks", "views", f"{key}_{name}_overlay.jpg")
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


def _cam_from_view(v, gz):
    """OpenCV (R, C, f, w, h) from a pos/yaw/lens/shift view (as bl_run.view_camera builds it)."""
    w = 1920
    h = int(round(w / v.get("aspect", 1.5)))
    f = v.get("lens", 28.0) / 36.0 * w
    x, y, hh = v["pos"]
    C = np.array([x, y, gz(x, y) + hh if v.get("pos_above_ground", True) else hh])
    if "yaw_deg" in v:
        a = math.radians(v["yaw_deg"])
        p = math.radians(v.get("pitch_deg", 0.0))
        fwd = np.array([math.cos(a) * math.cos(p), math.sin(a) * math.cos(p), math.sin(p)])
    else:
        fwd = np.array(v["look"]) - C
        fwd /= np.linalg.norm(fwd)
    right = np.cross(fwd, [0, 0, 1.0])
    right /= np.linalg.norm(right)
    down = np.cross(fwd, right)
    R = np.vstack([right, down, fwd])
    cx = w / 2 - v.get("shift_x", 0.0) * w
    cy = h / 2 + v.get("shift_y", 0.0) * w
    return R, C, f, w, h, cx, cy


def overlay_all(key, name, out=None):
    """Project the site footprint(s) and every neighbour (ground and LiDAR top) with ids onto the photo."""
    sys.path.insert(0, os.path.join(REPO, "scripts", "landmarks"))
    with open(os.path.join(VIEWS, f"{key}.json")) as fh:
        V = json.load(fh)
    v = next(x for x in V["views"] if x["name"] == name)
    with open(os.path.join(REPO, "data", "work", "landmarks", "site", key, "site.json")) as fh:
        S = json.load(fh)
    d = np.load(os.path.join(REPO, "data", "work", "landmarks", "site", key, "terrain.npz"))
    Z, xs, ys = d["z"], d["x"], d["y"]

    def gz(x, y):
        i = int(np.clip(np.searchsorted(xs, x), 1, len(xs) - 1))
        j = int(np.clip(np.searchsorted(-ys, -y), 1, len(ys) - 1))
        return float(Z[j, i])
    R, C, f, w, h, cx, cy = _cam_from_view(v, gz)
    im = cv2.imread(os.path.join(REPO, v["photo"]))
    im = cv2.resize(im, (w, h))
    only = set(v.get("overlay_ids", []))

    def proj(p):
        q = R @ (np.array(p) - C)
        if q[2] < 0.5:
            return None
        return (int(cx + f * q[0] / q[2]), int(cy + f * q[1] / q[2]))
    def eave(fp):
        r = fp.get("record") or {}
        f = r.get("facts") or {}
        g = (sum(fp["ground_game_m"]) / len(fp["ground_game_m"]) - S["z0_m"]) if fp.get("ground_game_m") else 0.0
        return g + float(f.get("eave_h_m") or r.get("EAVE") or 7.0)
    items = [(fp["id"], fp["poly"], 0.0, eave(fp), (0, 0, 255)) for fp in S["footprints"]]
    items += [(n["id"], n["poly"], n["zmin"], n["h"] + n["zmin"], (255, 0, 255)) for n in S["neighbours"]]
    for bid, poly, z0, z1, col in items:
        if only and bid not in only:
            continue
        for z, th in ((z0, 1), (z1, 2)):
            pts = [proj((x, y, z)) for x, y in poly] + [proj((poly[0][0], poly[0][1], z))]
            for a, b in zip(pts[:-1], pts[1:]):
                if a and b and max(abs(a[0]), abs(b[0])) < 5 * w:
                    cv2.line(im, a, b, col, th)
        cxp = sum(p[0] for p in poly) / len(poly)
        cyp = sum(p[1] for p in poly) / len(poly)
        c = proj((cxp, cyp, z1))
        if c and 0 <= c[0] < w and 0 <= c[1] < h:
            cv2.putText(im, f"{bid} {z1:.0f}m", c, cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 3)
            cv2.putText(im, f"{bid} {z1:.0f}m", c, cv2.FONT_HERSHEY_SIMPLEX, 0.6, col, 1)
    out = out or os.path.join(VIEWS, f"{key}_{name}_ids.jpg")
    cv2.imwrite(out, im, [cv2.IMWRITE_JPEG_QUALITY, 85])
    print(out)


if __name__ == "__main__" and sys.argv[1] == "ids":
    overlay_all(sys.argv[2], sys.argv[3])
