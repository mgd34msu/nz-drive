#!/usr/bin/env python3
"""Formation check (roads agent). Runs after every carve and every network build; exit code 1 = FAIL.

For every road (the 145 engineered spline roads and the road-network stages), sample the terrain the level is built
from, at the terrain's own resolution, under the whole formation, and compare it with the road surface the game
draws there:
  * BURIED   terrain above the road surface anywhere inside the seal or shoulder (tolerance --tol-cm, default 2 cm);
  * FLOATING terrain more than --gap-cm (default 25 cm) below the formation edge (outer edge of the shoulder, or the
             seal edge on kerbed roads) - an edge the deck skirt cannot hide;
  * CLIFF    a geography cliff mesh vertex inside the seal + shoulder above the road surface (if cliff meshes exist).
Bridges and the civil agent's approach structures are excluded.

The surface model matches NZRoadSplineActor / M_NZ_RoadSurface: centreline = landscape + 16 cm at the road's points
with the actor's 2-pass vertical smoothing (network roads: build_road_network.py design profiles), +2 cm crown with 3 %
crossfall to the seal edge, superelevation (the actor's roll rule: curvature x 950, max 0.096 rad, tapered near
junctions and ends, none on rings, bridges, kerbed or short roads), 3 cm edge lip then 10 % shoulder fall.

Usage: python scripts/check_road_formation.py [--manifest map_manifest_terrain2m_carved.json] [--stage qtown ...]
Writes data/work/roads/formation_check.json (per road + worst cases with coordinates).
"""
import argparse
import glob
import json
import math
import os
import sys

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NZDATA = os.path.join(ROOT, "ue5", "NZDrive", "Content", "NZData")
sys.path.insert(0, os.path.join(ROOT, "ue5", "NZDrive", "Content", "Python"))
import nz_road_xsection as xsec  # noqa: E402


WINDOW = tuple(float(v) for v in os.environ["NZ_CHECK_WINDOW"].split(",")) if os.environ.get("NZ_CHECK_WINDOW") else None


class Terrain:
    def __init__(self, manifest_path, heightmap=None):
        m = json.load(open(manifest_path))
        self.path = heightmap or os.path.join(NZDATA, m["heightmap_file"])
        a = np.array(Image.open(self.path), dtype=np.float64)
        self.h, self.w = a.shape
        self.sx, self.sy = m["landscape_scale_x"], m["landscape_scale_y"]
        self.z = m["landscape_origin_z_cm"] + (a - 32768.0) * m["landscape_scale_z"] / 128.0
        self.hx, self.hy = (self.w - 1) * self.sx * 0.5, (self.h - 1) * self.sy * 0.5

    def sample(self, x, y):
        fx = np.clip((np.asarray(x) + self.hx) / self.sx, 0, self.w - 1.001)
        fy = np.clip((np.asarray(y) + self.hy) / self.sy, 0, self.h - 1.001)
        ix, iy = np.floor(fx).astype(np.int64), np.floor(fy).astype(np.int64)
        tx, ty = fx - ix, fy - iy
        z = self.z
        z00, z10, z01, z11 = z[iy, ix], z[iy, ix + 1], z[iy + 1, ix], z[iy + 1, ix + 1]
        up = tx >= ty
        return np.where(up, z00 + tx * (z10 - z00) + ty * (z11 - z10), z00 + ty * (z01 - z00) + tx * (z11 - z01))


def roll_profile(P, S, junctions, closed, bridge, kerbed):
    """Superelevation roll (rad) per point, the NZRoadSplineActor rule."""
    n = len(P)
    roll = np.zeros(n)
    if closed or bridge or kerbed or S[-1] < 3500.0 or n < 3:
        return roll
    look = 900.0
    for i in range(n):
        d = S[i]

        def dirat(s):
            s = min(max(s, 0.0), S[-1])
            j = int(np.clip(np.searchsorted(S, s), 1, n - 1))
            v = P[j, :2] - P[j - 1, :2]
            return v / (np.linalg.norm(v) + 1e-9)
        a, b = dirat(d - look), dirat(d + look)
        cross = a[0] * b[1] - a[1] * b[0]
        jd = np.min(np.hypot(junctions[:, 0] - P[i, 0], junctions[:, 1] - P[i, 1])) if len(junctions) else 1e9
        taper = np.clip((min(jd, d, S[-1] - d) - 1400.0) / 1400.0, 0.0, 1.0)
        roll[i] = np.clip(cross / (2 * look) * 950.0, -0.096, 0.096) * taper
    for _ in range(4):
        roll[1:-1] = 0.25 * roll[:-2] + 0.5 * roll[1:-1] + 0.25 * roll[2:]
    return roll


def check_road(T, name, rid, P, zc, half, shoulder_cm, kerbed, roll, tol, gap, step=None, jmask=None, depth=16.0):
    """P: (n,2) centreline; zc: (n,) centreline road surface z (cm). Returns violations."""
    step = step or min(T.sx, T.sy)
    S = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(P[:, 0]), np.diff(P[:, 1])))])
    if S[-1] < 1.0:
        return None
    sd = np.arange(0.0, S[-1], step)
    X, Y = np.interp(sd, S, P[:, 0]), np.interp(sd, S, P[:, 1])
    Z = np.interp(sd, S, zc)
    R = np.interp(sd, S, roll)
    dx, dy = np.gradient(X), np.gradient(Y)
    ln = np.hypot(dx, dy) + 1e-9
    rx, ry = -dy / ln, dx / ln                      # UE right of travel
    outer = half + shoulder_cm
    lat = np.arange(-outer, outer + 1.0, step * 0.5)
    LX = X[:, None] + rx[:, None] * lat[None, :]
    LY = Y[:, None] + ry[:, None] * lat[None, :]
    a = np.abs(lat)[None, :]
    z_edge = Z[:, None] + 2.0 - 0.03 * half
    surf = np.where(a <= half, Z[:, None] + 2.0 - 0.03 * a, z_edge - 3.0 - 0.10 * (a - half))
    surf = surf - R[:, None] * lat[None, :]
    t = T.sample(LX, LY)
    over = t - surf                                  # > 0 : terrain above the drawn surface
    buried = over > tol
    # floating: terrain far below the formation edge (outermost lateral samples)
    edge_gap = surf[:, [0, -1]] - t[:, [0, -1]]
    floating = edge_gap > (gap + depth)
    # samples beyond the terrain's extent are not on the map (the road continues off the playable area); with
    # NZ_CHECK_WINDOW=x0,y0,x1,y1 only samples inside that window count (capture-window gate)
    off = (np.abs(LX) > T.hx) | (np.abs(LY) > T.hy)
    if WINDOW is not None:
        off |= (LX < WINDOW[0]) | (LX > WINDOW[2]) | (LY < WINDOW[1]) | (LY > WINDOW[3])
    buried = buried & ~off
    floating = floating & ~off[:, [0, -1]]
    over = np.where(off, -1e9, over)
    edge_gap = np.where(off[:, [0, -1]], -1e9, edge_gap)
    nj_b = nj_f = 0
    if jmask is not None:                            # samples inside another road's formation = junction zone
        J = jmask(LX, LY)
        nj_b, nj_f = int((buried & J).sum()), int((floating & J[:, [0, -1]]).sum())
        buried = buried & ~J
        floating = floating & ~J[:, [0, -1]]
        over = np.where(J, -1e9, over)
        edge_gap = np.where(J[:, [0, -1]], -1e9, edge_gap)
    if WINDOW is not None and off.all():
        return None
    res = {"road": name, "id": rid, "length_m": round(S[-1] / 100.0, 1), "samples": int((~off).sum()),
           "buried_n": int(buried.sum()), "floating_n": int(floating.sum()),
           "buried_frac": round(float(buried.mean()), 4), "buried_max_cm": round(float(over.max()), 1),
           "floating_frac": round(float(floating.mean()), 4), "floating_max_cm": round(float(edge_gap.max() - depth), 1),
           "junction_buried_samples": nj_b, "junction_floating_samples": nj_f}
    if buried.any():
        k = np.unravel_index(np.argmax(over), over.shape)
        res["buried_worst_at"] = [round(float(LX[k]), 1), round(float(LY[k]), 1), round(float(sd[k[0]] / 100.0), 1), round(float(lat[k[1]] / 100.0), 2)]
    if floating.any():
        k = np.unravel_index(np.argmax(edge_gap), edge_gap.shape)
        res["floating_worst_at"] = [round(float(X[k[0]]), 1), round(float(Y[k[0]]), 1), round(float(sd[k[0]] / 100.0), 1)]
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=os.path.join(NZDATA, "map_manifest_terrain2m_carved.json"))
    ap.add_argument("--heightmap", default=None, help="override the manifest's heightmap file (e.g. a candidate carve)")
    ap.add_argument("--tol-cm", type=float, default=2.0)
    ap.add_argument("--gap-cm", type=float, default=25.0)
    ap.add_argument("--max-buried-frac", type=float, default=0.0)
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "work", "roads", "formation_check.json"))
    a = ap.parse_args()
    T = Terrain(a.manifest, a.heightmap)
    eng = json.load(open(os.path.join(NZDATA, "roads_engineered.json")))
    junc = np.array([(ap_["x"], ap_["y"]) for ap_ in eng.get("aprons", [])] + [(i["x"], i["y"]) for i in eng.get("roundabout_islands", [])])
    out = []
    jobs = []   # (name, id, P(n,2), z surface, half, shoulder, kerbed, roll, source)
    designed = {}
    reg_p = os.path.join(NZDATA, "roadnet_stages.json")
    if os.path.exists(reg_p):
        for stage, info in json.load(open(reg_p)).get("stages", {}).items():
            f = os.path.join(ROOT, info["dir"], "profiles.json")
            if info.get("enabled", True) and os.path.exists(f):
                for pr in json.load(open(f))["roads"]:
                    designed[pr["id"]] = (stage, pr)
    # 1. engineered spline roads not drawn by a network stage (refit roads: published formation z + 16 cm)
    for r in eng["roads"]:
        if r.get("bridge") or r["id"] in designed:
            continue
        xs = xsec.cross_section(r)
        P = np.array([[p[0], p[1]] for p in r["points_cm"]], dtype=np.float64)
        if r.get("closed_loop"):
            P = np.vstack([P, P[:1]])
        if r.get("z_source"):
            z = np.array([float(p[2]) for p in r["points_cm"]] + ([float(r["points_cm"][0][2])] if r.get("closed_loop") else [])) + 16.0
        else:
            z = T.sample(P[:, 0], P[:, 1]) + 16.0
            for _ in range(2):
                if len(z) >= 4:
                    z[1:-1] = 0.2 * z[:-2] + 0.6 * z[1:-1] + 0.2 * z[2:]
        kerbed = bool(xs["kerb_left"] or xs["kerb_right"])
        S = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(P[:, 0]), np.diff(P[:, 1])))])
        roll = roll_profile(P, S, junc, bool(r.get("closed_loop")), False, kerbed)
        jobs.append((r["name"], r["id"], P, z, float(xs["seal_half_m"]) * 100.0, 145.0 if xs["gravel_shoulder"] else 0.0, kerbed, roll, "spline"))
    # 2. road-network stages (designed profiles)
    for rid, (stage, pr) in designed.items():
        if pr["bridge"]:
            continue
        C = np.array(pr["centreline_surface"], dtype=np.float64)
        if pr["closed_loop"]:
            C = np.vstack([C, C[:1]])
        nm = next((r["name"] for r in eng["roads"] if r["id"] == rid), str(rid))
        jobs.append((nm, rid, C[:, :2], C[:, 2], float(pr["half_cm"]), 0.0, True, np.zeros(len(C)), f"network:{stage}"))
    # junction zones: inside another road's formation (+1 m)
    from shapely.geometry import LineString
    from shapely import STRtree, contains_xy
    from shapely.ops import unary_union
    # another road's zone = its formation + the carve's one-grid-diagonal margin (the carve gives overlaps to the
    # lower road; a higher road's edge there is a retaining-wall location, data/work/roads/retaining_walls_needed.json)
    polys = [LineString(jb[2]).buffer(jb[4] + jb[5] + math.hypot(T.sx, T.sy) + 50.0) if len(jb[2]) >= 2 else None for jb in jobs]
    keep = [k for k, g in enumerate(polys) if g is not None]
    tree = STRtree([polys[k] for k in keep])
    # bridge spans and abutment margins are structures (never carved): same buffers as carve_roads_into_dem.py
    edges = json.load(open(os.path.join(NZDATA, "road_edges.json")))
    sp_ = []
    for br in edges.get("bridges", []):
        c = [(q[0], q[1]) for q in br["deck_alignment"]]
        if len(c) < 2:
            continue
        ext = 800.0
        (x0, y0), (x1, y1), (xa, ya), (xb, yb) = c[0], c[1], c[-2], c[-1]
        d0 = math.hypot(x1 - x0, y1 - y0) or 1.0
        d1 = math.hypot(xb - xa, yb - ya) or 1.0
        c = [(x0 - (x1 - x0) / d0 * ext, y0 - (y1 - y0) / d0 * ext)] + c + [(xb + (xb - xa) / d1 * ext, yb + (yb - ya) / d1 * ext)]
        sp_.append(LineString(c).buffer(float(br.get("carriageway_width_cm", 900.0)) * 0.5 + 300.0, cap_style="flat"))
    structures = unary_union(sp_) if sp_ else None
    from shapely.geometry import Point as _Pt
    apr = [_Pt(q["x"], q["y"]).buffer(float(q.get("radius_cm", 400.0)) + 300.0) for q in eng.get("aprons", []) + eng.get("roundabout_islands", [])]
    aprons = unary_union(apr) if apr else None
    for k, jb in enumerate(jobs):
        if polys[k] is None:
            continue
        nb = [polys[keep[q]] for q in tree.query(polys[k]) if keep[q] != k]
        if structures is not None and structures.intersects(polys[k]):
            nb.append(structures)
        if aprons is not None and jb[8] == "spline" and aprons.intersects(polys[k]):
            nb.append(aprons)
        U = unary_union(nb) if nb else None
        jm = (lambda X, Y, U=U: contains_xy(U, X, Y)) if U is not None else None
        res = check_road(T, jb[0], jb[1], jb[2], jb[3], jb[4], jb[5], jb[6], jb[7], a.tol_cm, a.gap_cm, jmask=jm,
                         depth=16.0 if jb[8] == "spline" else 5.0)
        if res:
            res["source"] = jb[8]
            out.append(res)
    # 3. geography cliff meshes (1 m LiDAR, UE = (x, -y, z) + location; frame verified against the base terrain):
    #    any vertex inside a road's seal + shoulder that stands above the road surface buries the road
    cliff_dir = os.path.join(ROOT, "data", "work", "geography", "cliff_meshes")
    summary_cliff = None
    cj = os.path.join(cliff_dir, "cliff_meshes.json")
    if os.path.exists(cj):
        from shapely.geometry import Point
        lines = [LineString(jb[2]) if len(jb[2]) >= 2 else None for jb in jobs]
        seal_polys = [lines[k].buffer(jb[4] + jb[5]) if lines[k] is not None else None for k, jb in enumerate(jobs)]
        ok_k = [k for k in range(len(jobs)) if seal_polys[k] is not None]
        stree = STRtree([seal_polys[k] for k in ok_k])
        n_v = n_in = 0
        hits = []
        for mm in json.load(open(cj))["meshes"]:
            f = os.path.join(cliff_dir, mm["name"] + ".obj")
            if not os.path.exists(f):
                continue
            V = np.array([[float(t) for t in l.split()[1:4]] for l in open(f) if l.startswith("v ")])
            if not len(V):
                continue
            L = mm["location_cm"]
            X, Y, Z = V[:, 0] + L[0], -V[:, 1] + L[1], V[:, 2] + L[2]
            n_v += len(V)
            from shapely.geometry import MultiPoint
            env = MultiPoint(np.c_[X, Y]).envelope
            for q in stree.query(env):
                k = ok_k[q]
                ins = contains_xy(seal_polys[k], X, Y)
                if not ins.any():
                    continue
                jb = jobs[k]
                ln = lines[k]
                S = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(jb[2][:, 0]), np.diff(jb[2][:, 1])))])
                for x, y, z in zip(X[ins], Y[ins], Z[ins]):
                    pt = Point(x, y)
                    sd = ln.project(pt)
                    dd = ln.distance(pt)
                    zs = float(np.interp(sd, S, jb[3])) + 2.0 - 0.03 * min(dd, jb[4]) - (0.10 * max(0.0, dd - jb[4]) + 3.0 if dd > jb[4] else 0.0)
                    n_in += 1
                    if z > zs + a.tol_cm:
                        hits.append({"road": jb[0], "id": jb[1], "mesh": mm["name"], "x": round(x, 1), "y": round(y, 1), "above_cm": round(z - zs, 1)})
        hits.sort(key=lambda h: -h["above_cm"])
        summary_cliff = {"vertices": n_v, "inside_formation": n_in, "above_surface": len(hits), "worst": hits[:10]}
        if hits:
            out.append({"road": "cliff meshes", "id": -1, "samples": n_in, "buried_frac": round(len(hits) / max(1, n_in), 4),
                        "buried_max_cm": hits[0]["above_cm"], "floating_frac": 0.0, "floating_max_cm": 0.0,
                        "buried_worst_at": [hits[0]["x"], hits[0]["y"], hits[0]["mesh"], hits[0]["road"]], "source": "cliff"})
    bad = [r for r in out if r.get("buried_n", 0) > 0 or r.get("floating_n", 0) > 0 or (r["source"] == "cliff" and r["buried_frac"] > 0)]
    allS = sum(r["samples"] for r in out)
    summ = {"terrain": os.path.basename(T.path), "window": WINDOW, "roads_checked": len(out), "samples": allS,
            "junction_samples_excluded": {"buried": sum(r.get("junction_buried_samples", 0) for r in out),
                                          "floating": sum(r.get("junction_floating_samples", 0) for r in out)},
            "roads_buried": sum(1 for r in out if r.get("buried_n", 0) > 0), "roads_floating": sum(1 for r in out if r.get("floating_n", 0) > 0),
            "buried_samples_frac": round(sum(r["buried_frac"] * r["samples"] for r in out) / max(1, allS), 5),
            "worst_buried": sorted([r for r in out if r.get("buried_n", 0) > 0], key=lambda r: -r["buried_max_cm"])[:15],
            "worst_floating": sorted([r for r in out if r.get("floating_n", 0) > 0], key=lambda r: -r["floating_max_cm"])[:15],
            "tolerance_cm": a.tol_cm, "gap_cm": a.gap_cm, "cliffs": summary_cliff, "result": "FAIL" if bad else "PASS"}
    json.dump({"summary": summ, "roads": out}, open(a.out, "w"), indent=1)
    print(f"[formation] {summ['result']}: {len(out)} roads, buried on {summ['roads_buried']}, floating on {summ['roads_floating']}, "
          f"buried sample fraction {summ['buried_samples_frac']}")
    for r in summ["worst_buried"][:8]:
        print(f"  buried {r['road']} ({r['id']}): {r['buried_frac'] * 100:.1f}% of samples, worst {r['buried_max_cm']} cm at {r.get('buried_worst_at')}")
    for r in summ["worst_floating"][:5]:
        print(f"  floating {r['road']} ({r['id']}): worst {r['floating_max_cm']} cm at {r.get('floating_worst_at')}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
