"""Site evidence for one landmark (pure Python, no Blender; light job, < 1 GB).

  .venv/bin/python -I scripts/landmarks/lmgeo.py <key> [<key> ...]

Writes data/work/landmarks/site/<key>/:
  site.json   footprint(s) in the landmark's local frame (metres; x east, y north, z = metres above `z0`),
              origin in Unreal cm, ground heights at every footprint vertex from the GAME terrain
              (Queenstown_TerrainBase_2m, the 2 m LiDAR landscape), LiDAR facts, neighbours, nearby roads
  terrain.npz game terrain heights (m, relative to z0) on its native 2 m vertex grid around the site
  ndsm.npz    LiDAR surface minus terrain (1 m) over the footprint: real roof shape and heights
  plan.png    aerial (analysis only) with the footprint edges numbered, neighbours and roads, 1 px = 0.25 m
  ndsm.png    the nDSM as a height-coloured image with the footprint, for reading roof form, towers, parapets

Frames (GOAL.md scale rule): every coordinate in site.json / the .npz files is in the landmark's own true-scale
frame (lmframe.Local: transverse Mercator on GRS80, k = 1, centred on the footprint centroid; x east, y north,
metres), derived from lat/lon. z is metres above z0 (lowest game-terrain height under the footprint).
"placement" holds the game-frame origin, yaw and frame version; it is the only thing to regenerate when the game
frame changes (scripts/nz_frame.py). Rasters (terrain, LiDAR, aerial) are sampled in the game frame and their
axes converted to the landmark frame (separable; error < 1 cm over the site).
"""
import json
import math
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import find  # noqa: E402
import lmframe  # noqa: E402
import rank  # noqa: E402

REPO = find.REPO
NZDATA = os.path.join(REPO, "ue5", "NZDrive", "Content", "NZData")
OUT = os.path.join(REPO, "data", "work", "landmarks", "site")
TERR = os.path.join(REPO, "data", "real", "terrain", "terrain_base_2m.npy")
LIDAR = os.path.join(REPO, "data", "real", "cache", "lidar")
AER = os.path.join(REPO, "data", "real", "aerial", "tiles_1m")
G1 = dict(x0=-944692.56, y0=-612257.184, dx=99.99921244839632, dy=100.00117337688853)

with open(os.path.join(NZDATA, "map_manifest.json")) as f:
    TB = json.load(f)["terrain_base"]
HX, HY = 944692.56, 612257.184
SX, SY = TB["landscape_scale_x"], TB["landscape_scale_y"]

# landmarks whose footprint is not in the buildings agent's records: LINZ outline ids
EXTRA_OUTLINES = {"skyline": ["4733087"]}


def terrain_patch(x0, y0, x1, y1):
    """Game terrain (m) on its vertex grid covering local-metre box [x0..x1] x [y0..y1] (y north).
    Returns (Z, xs, ys) with Z[j, i] at (xs[i], ys[j]) in UE-metre coordinates (X east, Y south)."""
    T = np.load(TERR, mmap_mode="r")
    X0, X1 = x0 * 100, x1 * 100
    Y0, Y1 = -y1 * 100, -y0 * 100
    i0 = max(0, int(math.floor((X0 + HX) / SX)) - 1)
    i1 = min(T.shape[1] - 1, int(math.ceil((X1 + HX) / SX)) + 1)
    j0 = max(0, int(math.floor((Y0 + HY) / SY)) - 1)
    j1 = min(T.shape[0] - 1, int(math.ceil((Y1 + HY) / SY)) + 1)
    Z = np.array(T[j0:j1 + 1, i0:i1 + 1], dtype=np.float64)
    xs = (-HX + np.arange(i0, i1 + 1) * SX) / 100.0
    ys = (-HY + np.arange(j0, j1 + 1) * SY) / 100.0
    return Z, xs, ys


def terrain_at(Z, xs, ys, X, Y):
    """Bilinear-ish sample matching the landscape triangulation (X east m, Y south m)."""
    fx = (X - xs[0]) / (xs[1] - xs[0])
    fy = (Y - ys[0]) / (ys[1] - ys[0])
    ix = np.clip(np.floor(fx).astype(int), 0, len(xs) - 2)
    iy = np.clip(np.floor(fy).astype(int), 0, len(ys) - 2)
    tx, ty = np.clip(fx - ix, 0, 1), np.clip(fy - iy, 0, 1)
    z00, z10, z01, z11 = Z[iy, ix], Z[iy, ix + 1], Z[iy + 1, ix], Z[iy + 1, ix + 1]
    upper = tx >= ty
    return np.where(upper, z00 + (z10 - z00) * tx + (z11 - z10) * ty, z00 + (z11 - z01) * tx + (z01 - z00) * ty)


def lidar_patch(name, X0, Y0, X1, Y1):
    """1 m LiDAR raster (DEM/DSM) over UE-metre box. Returns (A, col0, row0)."""
    A = np.load(os.path.join(LIDAR, name), mmap_mode="r")
    c0 = int(math.floor((X0 * 100 - G1["x0"]) / G1["dx"]))
    c1 = int(math.ceil((X1 * 100 - G1["x0"]) / G1["dx"]))
    r0 = int(math.floor((Y0 * 100 - G1["y0"]) / G1["dy"]))
    r1 = int(math.ceil((Y1 * 100 - G1["y0"]) / G1["dy"]))
    c0, r0 = max(c0, 0), max(r0, 0)
    return np.array(A[r0:r1 + 1, c0:c1 + 1], dtype=np.float32), c0, r0


def aerial_patch(X0, Y0, X1, Y1):
    with open(os.path.join(AER, "index.json")) as f:
        idx = json.load(f)
    c0 = int(math.floor((X0 * 100 - G1["x0"]) / G1["dx"]))
    c1 = int(math.ceil((X1 * 100 - G1["x0"]) / G1["dx"]))
    r0 = int(math.floor((Y0 * 100 - G1["y0"]) / G1["dy"]))
    r1 = int(math.ceil((Y1 * 100 - G1["y0"]) / G1["dy"]))
    out = np.zeros((r1 - r0 + 1, c1 - c0 + 1, 3), np.uint8)
    for t in idx["tiles"]:
        tr0, tc0 = t["row0"], t["col0"]
        if tr0 > r1 or tr0 + t["rows"] <= r0 or tc0 > c1 or tc0 + t["cols"] <= c0:
            continue
        im = cv2.imread(os.path.join(AER, t["file"]))
        a0, a1 = max(r0, tr0), min(r1 + 1, tr0 + t["rows"])
        b0, b1 = max(c0, tc0), min(c1 + 1, tc0 + t["cols"])
        out[a0 - r0:a1 - r0, b0 - c0:b1 - c0] = im[a0 - tr0:a1 - tr0, b0 - tc0:b1 - tc0]
    return out, c0, r0


def outline_poly(bid):
    with open(os.path.join(REPO, "data", "real", "vectors", "qldc", "building_outlines_game.geojson")) as f:
        d = json.load(f)
    for ft in d["features"]:
        if str(ft["properties"].get("building_id")) == str(bid):
            g = ft["geometry"]
            ring = g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"][0][0]
            return [[p[0] / 100.0, -p[1] / 100.0] for p in ring[:-1]]
    raise KeyError(bid)


def site(key):
    recs = {r["id"]: r for r in find.load()}
    if key in EXTRA_OUTLINES:
        polys = [(i, outline_poly(i), None) for i in EXTRA_OUTLINES[key]]
    else:
        ids = rank.C[key][1]
        polys = [(i, recs[i]["poly"], recs[i]) for i in ids]
    allp = np.array([p for _, poly, _ in polys for p in poly])       # game metres (E, N)
    ge, gn = float(allp[:, 0].mean()), float(allp[:, 1].mean())
    lat0, lon0 = lmframe.game_m_to_ll(ge, gn)
    LF = lmframe.Local(lat0, lon0)

    def to_local(e, n):
        x, y = LF.from_game_m(e, n)
        return x, y
    xmin, ymin = allp.min(0)
    xmax, ymax = allp.max(0)
    M = 60.0
    Z, xs, ys = terrain_patch(xmin - M, ymin - M, xmax + M, ymax + M)
    fps = []
    zs = []
    for bid, poly, r in polys:
        P = np.array(poly)
        gz = terrain_at(Z, xs, ys, P[:, 0], -P[:, 1])
        zs.extend(gz.tolist())
        loc = [to_local(x, y) for x, y in poly]
        fps.append(dict(id=bid, poly=[[round(x, 3), round(y, 3)] for x, y in loc],
                        ll=[[round(v, 8) for v in lmframe.game_m_to_ll(x, y)] for x, y in poly],
                        ground_game_m=gz.round(3).tolist(),
                        record={k: r.get(k) for k in ("H", "EAVE", "FORM", "lidar", "facts", "gz", "area", "type", "osm", "lot", "addr",
                                                          "front_road", "roof_rgb")} if r else None))
    z0 = round(float(min(zs)), 2)
    os.makedirs(os.path.join(OUT, key), exist_ok=True)
    # LiDAR (1 m): DEM and DSM over the footprint bbox + 8 m, same survey per pixel; axes -> landmark frame
    B = 8.0
    X0, X1 = xmin - B, xmax + B
    Y0, Y1 = -(ymax + B), -(ymin - B)
    dem, c0, r0 = lidar_patch("lidar_dem_1m.npy", X0, Y0, X1, Y1)
    dsm, _, _ = lidar_patch("lidar_dsm_1m.npy", X0, Y0, X1, Y1)
    ndsm = dsm - dem
    gxe = (G1["x0"] + (c0 + np.arange(ndsm.shape[1]) + 0.5) * G1["dx"]) / 100.0
    gyn = -((G1["y0"] + (r0 + np.arange(ndsm.shape[0]) + 0.5) * G1["dy"]) / 100.0)
    gx = np.array([to_local(e, gn)[0] for e in gxe])
    gy = np.array([to_local(ge, n)[1] for n in gyn])
    np.savez_compressed(os.path.join(OUT, key, "ndsm.npz"), ndsm=ndsm, dem=dem - z0, x=gx, y=gy)
    tx = np.array([to_local(e, gn)[0] for e in xs / 1.0])
    ty = np.array([to_local(ge, -Y)[1] for Y in ys])
    np.savez_compressed(os.path.join(OUT, key, "terrain.npz"), z=Z - z0, x=tx, y=ty)
    # neighbours and roads (converted vertex by vertex)
    neigh = []
    for r in recs.values():
        if r["id"] in [p[0] for p in polys]:
            continue
        if abs(r["cx"] - ge) < 110 and abs(r["cy"] - gn) < 110:
            P = np.array(r["poly"])
            g = terrain_at(Z, xs, ys, np.clip(P[:, 0], xs[0], xs[-1]), np.clip(-P[:, 1], ys[0], ys[-1]))
            neigh.append(dict(id=r["id"], poly=[[round(v, 2) for v in to_local(x, y)] for x, y in r["poly"]],
                              h=float(r.get("H") or 4), eave=float(r.get("EAVE") or 3), form=r.get("FORM"),
                              zmin=round(float(g.min()) - z0, 2)))
    eng, osm = rank.load_roads()
    roads = []
    for src, lst in (("main", eng), ("street", osm)):
        for name, kind, w, pts in lst:
            if any(abs(x - ge) < 150 and abs(y - gn) < 150 for x, y in pts):
                q = [to_local(x, y) for x, y in pts]
                roads.append(dict(src=src, name=name, kind=kind, width=w, pts=[[round(x, 2), round(y, 2)] for x, y in q]))
    pl = LF.placement()
    pl["z0_cm"] = round(z0 * 100.0, 1)
    pl["origin_ll"] = [round(lat0, 8), round(lon0, 8)]
    S = dict(key=key, name=rank.C[key][0] if key in rank.C else key, placement=pl, origin_ll=[lat0, lon0],
             z0_m=z0, footprints=fps, neighbours=neigh, roads=roads,
             frames="poly/neighbours/roads/terrain/ndsm in the landmark frame (lmframe.Local, true metres); "
                    "placement in the game frame " + lmframe.FRAME_VERSION,
             terrain_note="terrain.npz z is the game landscape (Queenstown_TerrainBase_2m) minus z0")
    with open(os.path.join(OUT, key, "site.json"), "w") as f:
        json.dump(S, f, indent=1)
    plan(key, S, ndsm, gx, gy)
    return S


def plan(key, S, ndsm, gx, gy):
    allp = np.array([p for fp in S["footprints"] for p in fp["poly"]])
    M = 35.0
    x0, y0 = allp.min(0) - M
    x1, y1 = allp.max(0) + M
    LF = lmframe.Local(*S["origin_ll"])
    Xa, Ya = LF.to_game_cm(x0, y1)
    Xb, Yb = LF.to_game_cm(x1, y0)
    img, c0, r0 = aerial_patch(min(Xa, Xb) / 100.0, min(Ya, Yb) / 100.0, max(Xa, Xb) / 100.0, max(Ya, Yb) / 100.0)
    sc = 4.0
    img = cv2.resize(img, None, fx=sc, fy=sc, interpolation=cv2.INTER_CUBIC)

    def px(x, y):
        X, Y = LF.to_game_cm(x, y)
        return (int(((X - G1["x0"]) / G1["dx"] - c0) * sc), int(((Y - G1["y0"]) / G1["dy"] - r0) * sc))

    for r in S["roads"]:
        pts = np.array([px(*p) for p in r["pts"]], np.int32)
        cv2.polylines(img, [pts], False, (0, 200, 255) if r["src"] == "main" else (0, 140, 0), 2)
        mid = pts[len(pts) // 2]
        cv2.putText(img, r["name"][:24], (int(mid[0]), int(mid[1])), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
    for n in S["neighbours"]:
        cv2.polylines(img, [np.array([px(*p) for p in n["poly"]], np.int32)], True, (180, 180, 180), 1)
    for fp in S["footprints"]:
        P = fp["poly"]
        cv2.polylines(img, [np.array([px(*p) for p in P], np.int32)], True, (0, 0, 255), 2)
        for i in range(len(P)):
            a, b = P[i], P[(i + 1) % len(P)]
            L = math.dist(a, b)
            m = px((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            cv2.putText(img, f"{i}:{L:.1f}", m, cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)
            cv2.circle(img, px(*a), 4, (255, 0, 255), -1)
            cv2.putText(img, f"v{i} {fp['ground_game_m'][i] - S['z0_m']:+.1f}", (px(*a)[0] + 5, px(*a)[1] - 5),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 0, 255), 1)
    cv2.arrowedLine(img, (40, 90), (40, 30), (255, 255, 255), 3)
    cv2.putText(img, "N", (30, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    cv2.imwrite(os.path.join(OUT, key, "plan.png"), img)
    # nDSM image
    v = np.nan_to_num(ndsm, nan=0.0)
    vmax = max(3.0, float(np.nanpercentile(v, 99.5)))
    n8 = np.clip(v / vmax * 255, 0, 255).astype(np.uint8)
    col = cv2.applyColorMap(n8, cv2.COLORMAP_TURBO)
    s2 = 8
    col = cv2.resize(col, None, fx=s2, fy=s2, interpolation=cv2.INTER_NEAREST)
    for fp in S["footprints"]:
        P = fp["poly"]
        pts = np.array([[int((x - gx[0] + 0.5) * s2), int((gy[0] - y + 0.5) * s2)] for x, y in P], np.int32)
        cv2.polylines(col, [pts], True, (255, 255, 255), 1)
    # contour labels every 1 m
    for yy in range(0, v.shape[0], 4):
        for xx in range(0, v.shape[1], 4):
            if v[yy, xx] > 2.0:
                cv2.putText(col, f"{v[yy, xx]:.1f}", (xx * s2, yy * s2 + 6), cv2.FONT_HERSHEY_PLAIN, 0.7, (255, 255, 255), 1)
    cv2.putText(col, f"nDSM 0..{vmax:.1f} m, 1 px = {1 / s2:.3f} m", (5, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
    cv2.imwrite(os.path.join(OUT, key, "ndsm.png"), col)


if __name__ == "__main__":
    for k in sys.argv[1:]:
        S = site(k)
        fp = S["footprints"][0]
        print(k, "z0", S["z0_m"], "ground span", round(max(fp["ground_game_m"]) - min(fp["ground_game_m"]), 2), "neighbours", len(S["neighbours"]),
              "roads", sorted({r["name"] for r in S["roads"]}))
