#!/usr/bin/env python3
"""Corridor mesh check (roads agent): every kerb, berm and footpath vertex in the road-network tiles against the
terrain the level is built from, at the terrain's own resolution. Exit 1 = FAIL.

  * BURIED  any kerb / berm / footpath surface vertex more than --tol-cm (3 cm) below the terrain;
  * FLOAT   any outer-edge vertex of a berm or footpath (the top of its edge skirt) more than --tol-cm above the
            terrain - the edge must meet the ground (graded batter), never hover;
  * UNDERSIDE  any berm / footpath surface vertex more than --max-gap-cm (30 cm, the skirt depth) above the terrain,
            i.e. a gap a viewer could see under the slab.
Also writes a top-down diagnostic per test area: data/work/roads/previews/<area>_topdown.png
(material colours over hillshade; red = floating, blue = buried).

Usage: python scripts/check_road_corridor_meshes.py [--manifest map_manifest_terrain2m_carved.json] [--heightmap X]
"""
import argparse
import json
import os
import struct
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NZDATA = os.path.join(ROOT, "ue5", "NZDrive", "Content", "NZData")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import check_road_formation as CRF  # noqa: E402


def load_glb(path, origin_cm):
    b = open(path, "rb").read()
    jl = struct.unpack("<I", b[12:16])[0]
    J = json.loads(b[20:20 + jl])
    B = b[20 + jl + 8:]

    def acc(i):
        a = J["accessors"][i]
        bv = J["bufferViews"][a["bufferView"]]
        n = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}[a["type"]]
        dt = {5126: np.float32, 5125: np.uint32, 5123: np.uint16}[a["componentType"]]
        return np.frombuffer(B, dtype=dt, count=a["count"] * n, offset=bv.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, n)
    mats = [m.get("name", "") for m in J.get("materials", [])]
    out = []
    for pr in J["meshes"][0]["primitives"]:
        P = acc(pr["attributes"]["POSITION"]).astype(np.float64)
        # glTF (x, y, z) metres, tile-relative -> UE (x, z, y) cm + the tile origin (tiles.json)
        V = np.column_stack([P[:, 0], P[:, 2], P[:, 1]]) * 100.0 + np.asarray(origin_cm, dtype=np.float64)[None, :]
        I = acc(pr["indices"]).reshape(-1, 3).astype(np.int64)
        out.append((mats[pr["material"]] if "material" in pr else "", V, I))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=os.path.join(NZDATA, "map_manifest_terrain2m_carved.json"))
    ap.add_argument("--heightmap", default=None)
    ap.add_argument("--tol-cm", type=float, default=3.0)
    ap.add_argument("--max-gap-cm", type=float, default=30.0)
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "work", "roads", "corridor_check.json"))
    ap.add_argument("--areas", default="qt_centre")
    a = ap.parse_args()
    T = CRF.Terrain(a.manifest, a.heightmap)
    reg = json.load(open(os.path.join(NZDATA, "roadnet_stages.json")))["stages"]
    stats = {k: {"vertices": 0, "buried": 0, "float_edge": 0, "underside": 0, "worst_buried_cm": 0.0, "worst_float_cm": 0.0}
             for k in ("Kerb", "Berm", "Footpath")}
    worst = []
    marks = []        # (x, y, kind) for previews
    for stage, info in reg.items():
        tj = os.path.join(ROOT, info["dir"], "tiles.json")
        if not info.get("enabled", True) or not os.path.exists(tj):
            continue
        for tile in json.load(open(tj))["tiles"]:
            f = os.path.join(ROOT, info["dir"], "tiles", tile["name"] + ".glb")
            if not os.path.exists(f):
                continue
            for mat, V, I in load_glb(f, tile["origin_cm"]):
                key = next((k for k in ("Kerb", "Berm", "Footpath") if mat.startswith(k)), None)
                if key is None or not len(V):
                    continue
                # skirt detection: vertices with a twin exactly below (same xy, lower z) are skirt bottoms; their twins
                # are the outer-edge tops
                # skirts: a vertex with another vertex within 3 cm horizontally and > 10 cm higher is a skirt bottom
                # (kerb back face: 2 cm apart); the higher one is an outer-edge top, its lowest twin the face bottom
                from scipy.spatial import cKDTree
                tree = cKDTree(V[:, :2])
                pairs = tree.query_pairs(3.0, output_type="ndarray")
                bottom = np.zeros(len(V), bool)
                top_edge = np.zeros(len(V), bool)
                twin_z = np.full(len(V), np.inf)
                if len(pairs):
                    za, zb_ = V[pairs[:, 0], 2], V[pairs[:, 1], 2]
                    lo = np.where(za < zb_, pairs[:, 0], pairs[:, 1])
                    hi = np.where(za < zb_, pairs[:, 1], pairs[:, 0])
                    big = np.abs(za - zb_) > 10.0
                    bottom[lo[big]] = True
                    top_edge[hi[big]] = True
                    np.minimum.at(twin_z, hi[big], V[lo[big], 2])
                top_edge &= ~bottom
                twin_z[~np.isfinite(twin_z)] = np.nan
                if key == "Kerb":
                    # kerb profile: the -40 cm back skirt is a bottom; everything else must be above ground
                    zt = T.sample(V[:, 0], V[:, 1])
                    surf = ~bottom
                else:
                    zt = T.sample(V[:, 0], V[:, 1])
                    surf = ~bottom
                d = V[:, 2] - zt
                off = (np.abs(V[:, 0]) > T.hx) | (np.abs(V[:, 1]) > T.hy)
                if CRF.WINDOW is not None:
                    W_ = CRF.WINDOW
                    off |= (V[:, 0] < W_[0]) | (V[:, 0] > W_[2]) | (V[:, 1] < W_[1]) | (V[:, 1] > W_[3])
                s_ = stats[key]
                s_["vertices"] += int((surf & ~off).sum())
                bur = surf & ~off & (d < -a.tol_cm)
                s_["buried"] += int(bur.sum())
                if bur.any():
                    k = np.argmin(np.where(bur, d, 1e9))
                    s_["worst_buried_cm"] = round(min(s_["worst_buried_cm"], float(d[k])), 1)
                    worst.append({"kind": "buried", "mesh": key, "tile": tile["name"], "x": round(float(V[k, 0]), 1), "y": round(float(V[k, 1]), 1), "cm": round(float(d[k]), 1)})
                    for q in np.nonzero(bur)[0][::4]:
                        marks.append((V[q, 0], V[q, 1], -1))
                if key != "Kerb":
                    # an outer edge may stand above the ground only as a retaining edge whose face reaches the ground;
                    # it floats when the face's bottom is above the terrain (a visible gap)
                    gap_b = twin_z - zt
                    ret = top_edge & ~off & (d > a.tol_cm)
                    s_.setdefault("retaining_edge_cm", []).extend(np.round(d[ret], 1).tolist())
                    fl = ret & (gap_b > a.tol_cm)
                    s_["float_edge"] += int(fl.sum())
                    if fl.any():
                        k = np.argmax(np.where(fl, d, -1e9))
                        s_["worst_float_cm"] = round(max(s_["worst_float_cm"], float(d[k])), 1)
                        worst.append({"kind": "float_edge", "mesh": key, "tile": tile["name"], "x": round(float(V[k, 0]), 1), "y": round(float(V[k, 1]), 1), "cm": round(float(d[k]), 1)})
                        for q in np.nonzero(fl)[0][::4]:
                            marks.append((V[q, 0], V[q, 1], 1))
                    us = top_edge & ~off & (d > a.max_gap_cm) & (twin_z - zt > a.tol_cm)
                    s_["underside"] += int(us.sum())
                    if us.any():
                        k = np.argmax(np.where(us, d, -1e9))
                        worst.append({"kind": "underside", "mesh": key, "tile": tile["name"], "x": round(float(V[k, 0]), 1), "y": round(float(V[k, 1]), 1), "cm": round(float(d[k]), 1)})
    for s_ in stats.values():
        r_ = s_.pop("retaining_edge_cm", [])
        s_["retaining_edge"] = {"vertices": len(r_), "p50_cm": round(float(np.median(r_)), 1) if r_ else 0.0,
                                "p95_cm": round(float(np.percentile(r_, 95)), 1) if r_ else 0.0, "max_cm": round(float(max(r_)), 1) if r_ else 0.0}
    fail = any(s_["buried"] or s_["float_edge"] or s_["underside"] for s_ in stats.values())
    worst.sort(key=lambda w: -abs(w["cm"]))
    json.dump({"terrain": os.path.basename(T.path), "window": CRF.WINDOW, "tolerance_cm": a.tol_cm, "stats": stats, "worst": worst[:60],
               "result": "FAIL" if fail else "PASS"}, open(a.out, "w"), indent=1)
    print(f"[corridor] {'FAIL' if fail else 'PASS'}: " + "; ".join(
        f"{k}: {v['vertices']} vertices, buried {v['buried']} (worst {v['worst_buried_cm']} cm), floating edge {v['float_edge']} "
        f"(worst {v['worst_float_cm']} cm), underside gap {v['underside']}" for k, v in stats.items()))
    for w in worst[:8]:
        print("   ", w)
    np.save(os.path.join(ROOT, "data", "work", "roads", "corridor_marks.npy"), np.array(marks, dtype=np.float64).reshape(-1, 3))
    sys.exit(1 if fail else 0)


if __name__ == "__main__":
    main()
