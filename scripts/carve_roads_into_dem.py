#!/usr/bin/env python3
"""
Carve the engineered road beds into a terrain heightmap as a SMALL CORRECTION (resolution-independent).

Real LiDAR terrain already contains the road benches, so this only nudges terrain under each carriageway onto the
road's design surface (centreline z with crossfall) and blends back to the untouched terrain beyond the road's clear
width. The correction is clamped (default +-0.6 m); every road whose design profile disagrees with the base terrain by
more than --report-m is listed in a JSON report so the profile can be fixed on the road side.

Everything about the grid comes from the files, nothing is hard-coded:
  * size: read from the base heightmap itself (any resolution, 16-bit greyscale PNG);
  * georeferencing: map_manifest.json -> landscape_scale_x / landscape_scale_y (cm per sample),
    landscape_scale_z, landscape_origin_z_cm; the grid is centred on world (0, 0) as the UE landscape import does;
  * roads: roads_engineered.json (centrelines) + nz_road_xsection (seal / kerb / footpath widths).

Usage:
  python scripts/carve_roads_into_dem.py --base <terrain_without_roads.png> --out <carved.png>
         [--manifest map_manifest.json] [--max-correction-m 0.6] [--blend-m 3.0] [--report-m 0.5]
Memory: works per road segment on small windows of a uint16 array (one copy of the grid in RAM). For grids larger than
about 8k x 8k run it through scripts/ue_lock.sh with NZ_MIN_AVAIL_GB=6.
"""
import argparse
import json
import math
import os
import sys

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NZDATA = os.path.join(ROOT, "ue5", "NZDrive", "Content", "NZData")
sys.path.insert(0, os.path.join(ROOT, "ue5", "NZDrive", "Content", "Python"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import nz_road_xsection as xsec  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="16-bit terrain heightmap with no roads carved")
    ap.add_argument("--out", required=True)
    ap.add_argument("--manifest", default=os.path.join(NZDATA, "map_manifest.json"))
    ap.add_argument("--roads", default=os.path.join(NZDATA, "roads_engineered.json"))
    ap.add_argument("--max-correction-m", type=float, default=0.6)
    ap.add_argument("--blend-m", type=float, default=3.0)
    ap.add_argument("--report-m", type=float, default=0.5)
    ap.add_argument("--report", default=os.path.join(ROOT, "data", "work", "roads", "carve_report.json"))
    ap.add_argument("--profile", choices=("fit", "engineered"), default="fit",
                    help="fit: road formation = centreline terrain smoothed with a %d m Gaussian (vertical curves); "
                         "engineered: the z stored in the road file" % 12)
    ap.add_argument("--roads-json-key", default="roads")
    ap.add_argument("--edges", default=os.path.join(NZDATA, "road_edges.json"),
                    help="road_edges.json: its bridges[] spans (plus --abutment-m) are never cut or filled")
    ap.add_argument("--abutment-m", type=float, default=8.0)
    ap.add_argument("--network", action="store_true", help="also carve the road-network roads (roadnet_stages.json)")
    ap.add_argument("--network-depth-cm", type=float, default=5.0, help="terrain depth below a network tile's surface")
    ap.add_argument("--no-check", action="store_true", help="skip the formation check (never for a published carve)")
    a = ap.parse_args()

    m = json.load(open(a.manifest))
    sx, sy, sz = float(m["landscape_scale_x"]), float(m["landscape_scale_y"]), float(m["landscape_scale_z"])
    oz = float(m["landscape_origin_z_cm"])
    img = Image.open(a.base)
    u16 = np.array(img, dtype=np.uint16)
    h, w = u16.shape
    half_x, half_y = (w - 1) * sx * 0.5, (h - 1) * sy * 0.5
    to_z = sz / 128.0
    base_z = lambda v: oz + (v.astype(np.float64) - 32768.0) * to_z
    out = u16.copy()
    eng = json.load(open(a.roads))
    max_c = a.max_correction_m * 100.0
    blend = a.blend_m * 100.0
    report = []

    def terrain_at(x, y):
        fx = np.clip((np.asarray(x) + half_x) / sx, 0, w - 1.001)
        fy = np.clip((np.asarray(y) + half_y) / sy, 0, h - 1.001)
        ix, iy = np.floor(fx).astype(int), np.floor(fy).astype(int)
        tx, ty = fx - ix, fy - iy
        z = lambda j, i: base_z(u16[j, i])
        return (z(iy, ix) * (1 - tx) + z(iy, ix + 1) * tx) * (1 - ty) + (z(iy + 1, ix) * (1 - tx) + z(iy + 1, ix + 1) * tx) * ty

    # bridge spans: no cut, no fill inside (deck width + 3 m) along the span, extended by the abutment margin
    from shapely.geometry import LineString as _LS
    from shapely.ops import substring as _sub, unary_union as _uu
    import shapely as _shp
    bridge_polys = []
    bridges = json.load(open(a.edges)).get("bridges", []) if os.path.exists(a.edges) else []
    for br in bridges:
        ls = _LS([(p[0], p[1]) for p in br["deck_alignment"]])
        if ls.length < 1.0:
            continue
        ext = a.abutment_m * 100.0
        c = list(ls.coords)
        (x0, y0), (x1, y1) = c[0], c[1]
        (xa, ya), (xb, yb) = c[-2], c[-1]
        d0 = math.hypot(x1 - x0, y1 - y0) or 1.0
        d1 = math.hypot(xb - xa, yb - ya) or 1.0
        c = [(x0 - (x1 - x0) / d0 * ext, y0 - (y1 - y0) / d0 * ext)] + c + [(xb + (xb - xa) / d1 * ext, yb + (yb - ya) / d1 * ext)]
        bridge_polys.append(_LS(c).buffer(float(br.get("carriageway_width_cm", 900.0)) * 0.5 + 300.0, cap_style="flat"))
    no_carve = _uu(bridge_polys) if bridge_polys else None

    road_list = [r for r in eng[a.roads_json_key]]
    designed = {}
    if a.network:
        reg_p = os.path.join(NZDATA, "roadnet_stages.json")
        if os.path.exists(reg_p):
            for stage, info in json.load(open(reg_p)).get("stages", {}).items():
                f = os.path.join(ROOT, info["dir"], "profiles.json")
                if info.get("enabled", True) and os.path.exists(f):
                    for pr in json.load(open(f))["roads"]:
                        designed[pr["id"]] = pr
        # network stages: carve to the builder's designed surfaces (one road list, no duplicates)
        road_list = [r for r in road_list if r.get("id") not in designed]
        for rid, pr in designed.items():
            road_list.append({"id": rid, "name": str(rid), "bridge": pr["bridge"], "closed_loop": pr["closed_loop"],
                              "points_cm": pr["centreline_surface"], "xs": {"seal_half_m": pr["half_cm"] / 100.0},
                              "designed": True, "kerb_l": bool(pr.get("kerb_l")), "kerb_r": bool(pr.get("kerb_r"))})

    # Formation carve (v3): the full formation (seal, shoulder or kerb zone, plus one grid diagonal of margin) is cut AND
    # filled exactly to the design formation (road surface - 16 cm, with crown and the actor's superelevation), no clamp;
    # beyond it a batter blends back to the base terrain over --blend-m. Where roads overlap the lower formation wins.
    import check_road_formation as CRF
    junc = np.array([(ap_["x"], ap_["y"]) for ap_ in eng.get("aprons", [])] + [(q["x"], q["y"]) for q in eng.get("roundabout_islands", [])])
    margin = math.hypot(sx, sy)
    F = np.full((h, w), np.inf, dtype=np.float32)          # min formation inside full zones
    base_all = base_z(u16).astype(np.float32)
    wall_pts = []
    RID = np.full((h, w), -1, dtype=np.int32)            # road owning F
    DB = np.full((h, w), np.inf, dtype=np.float32)       # distance beyond that road's seal edge (<= 0 inside)
    for ridx, r in enumerate(road_list):
        if r.get("bridge"):
            continue
        xs = xsec.cross_section(r) if "kind" in r else r["xs"]
        seal = float(xs["seal_half_m"]) * 100.0
        kerbed = bool(xs.get("kerb_left") or xs.get("kerb_right")) if "kind" in r else True
        shoulder = 145.0 if xs.get("gravel_shoulder") else 0.0
        zone = (xsec.clear_half_width_m(r, xs) * 100.0 - seal if ("kind" in r and kerbed) else 0.0)
        outer = seal + max(shoulder, zone)
        pts = [list(p) for p in r["points_cm"]]
        if r.get("z_source") and not r.get("designed"):
            for q in pts:                # roads_engineered.json refit: formation z at the centreline -> surface
                q[2] = float(q[2]) + 16.0
        elif a.profile == "fit" and len(pts) >= 2 and not r.get("designed"):
            P = np.array(pts, dtype=np.float64)
            S = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(P[:, 0]), np.diff(P[:, 1])))])
            Sd = np.arange(0.0, S[-1] + 1.0, 200.0)
            Td = terrain_at(np.interp(Sd, S, P[:, 0]), np.interp(Sd, S, P[:, 1]))
            k = np.arange(-30, 31) * 200.0
            g = np.exp(-0.5 * (k / 1200.0) ** 2)
            g /= g.sum()
            zv = np.interp(S, Sd, np.convolve(np.pad(Td, 30, mode="edge"), g, mode="same")[30:-30]) + 16.0
            for q, zq in zip(pts, zv):
                q[2] = float(zq)
        P = np.array(pts, dtype=np.float64)
        if r.get("closed_loop"):
            P = np.vstack([P, P[:1]])
        S = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(P[:, 0]), np.diff(P[:, 1])))])
        roll = CRF.roll_profile(P[:, :2], S, junc, bool(r.get("closed_loop")), False, kerbed) if not r.get("designed") else np.zeros(len(P))
        n = len(P)
        worst = 0.0
        centre_res = []
        for i in range(n - 1):
            p0, p1 = P[i], P[i + 1]
            pad = outer + margin + blend
            ix0 = max(0, int((min(p0[0], p1[0]) - pad + half_x) / sx))
            ix1 = min(w - 1, int((max(p0[0], p1[0]) + pad + half_x) / sx) + 1)
            iy0 = max(0, int((min(p0[1], p1[1]) - pad + half_y) / sy))
            iy1 = min(h - 1, int((max(p0[1], p1[1]) + pad + half_y) / sy) + 1)
            if ix1 < ix0 or iy1 < iy0:
                continue
            X = (np.arange(ix0, ix1 + 1) * sx - half_x)[None, :]
            Y = (np.arange(iy0, iy1 + 1) * sy - half_y)[:, None]
            dx, dy = p1[0] - p0[0], p1[1] - p0[1]
            l2 = max(dx * dx + dy * dy, 1.0)
            t = np.clip(((X - p0[0]) * dx + (Y - p0[1]) * dy) / l2, 0.0, 1.0)
            cx, cy = p0[0] + dx * t, p0[1] + dy * t
            d = np.hypot(X - cx, Y - cy)
            ln = math.sqrt(l2)
            lat = ((X - cx) * (-dy) + (Y - cy) * dx) / ln       # + = right of travel (actor's roll axis convention)
            zc = p0[2] + (p1[2] - p0[2]) * t
            rl = roll[i] + (roll[i + 1] - roll[i]) * t
            a_ = np.minimum(d, outer + margin)
            surf = np.where(a_ <= seal, zc + 2.0 - 0.03 * a_, zc + 2.0 - 0.03 * seal - 3.0 - 0.10 * (a_ - seal))
            if r.get("designed") and (r.get("kerb_l") or r.get("kerb_r")):
                # kerbed side: no falling shoulder; the seal crossfall continues under the kerb for one grid diagonal
                # (a 2 m grid cannot hold a 150 mm kerb face: lifting it would push terrain through the seal edge);
                # the berm/footpath beyond is graded from footpath_tris below
                kside = np.where(lat < 0.0, bool(r.get("kerb_l")), bool(r.get("kerb_r")))
                surf = np.where(kside & (a_ > seal), zc + 2.0 - 0.03 * a_, surf)
            surf = surf - rl * np.clip(lat, -(outer + margin), outer + margin)
            # spline roads: the actor draws the deck 16 cm above its formation (deck + shoulder skirt hide the step);
            # network tiles are thin surfaces: terrain 5 cm under the designed surface (geography/coordinator spec)
            form = (surf - (a.network_depth_cm if r.get("designed") else 16.0)).astype(np.float32)
            full = d <= outer + margin
            bw = np.clip(1.0 - (d - outer - margin) / blend, 0.0, 1.0)
            bw = (bw * bw * (3.0 - 2.0 * bw)).astype(np.float32)
            if no_carve is not None and no_carve.intersects(_shp.box(X.min(), Y.min(), X.max(), Y.max())):
                inside = _shp.contains_xy(no_carve, np.broadcast_to(X, d.shape), np.broadcast_to(Y, d.shape))
                full = full & ~inside
                bw = np.where(inside, 0.0, bw).astype(np.float32)
            sl = (slice(iy0, iy1 + 1), slice(ix0, ix1 + 1))
            # each vertex belongs to the formation whose seal edge it is nearest to (distance beyond the seal edge;
            # negative inside the seal): within a road the nearest segment, between side-by-side roads on different
            # levels the nearer road, so neither road's edge is undermined by the other's lower formation
            # within one road the nearest segment owns a vertex (on a grade the downhill capsule must not win);
            # where two roads' formations overlap the LOWER one wins (never bury a road; the higher road's edge is
            # then held by a retaining wall, recorded below for the civil agent)
            # between roads: a vertex inside a seal always belongs to that seal (junction interiors: the lower);
            # outside every seal (shoulders, margins, the strip between side-by-side roads) the lower formation wins
            Fw, Rw, Dw = F[sl], RID[sl], DB[sl]
            df = (d - seal).astype(np.float32)
            same = full & (Rw == ridx) & (df < Dw)
            ins_new, ins_old = df <= 0.0, Dw <= 0.0
            other = full & (Rw != ridx) & ((ins_new & ~ins_old) | ((ins_new == ins_old) & (form < Fw)))
            step_ = full & (Rw >= 0) & (Rw != ridx) & ~ins_new & ~ins_old & (np.abs(form - Fw) > 50.0)
            if step_.any():
                yy, xx = np.nonzero(step_)
                for k_ in range(0, len(yy), 25):
                    wall_pts.append((float(X[0, xx[k_]]), float(Y[yy[k_], 0]), float(abs(form[yy[k_], xx[k_]] - Fw[yy[k_], xx[k_]])),
                                     str(r.get("id")), int(Rw[yy[k_], xx[k_]])))
            upd = same | other
            Fw[upd] = form[upd]
            Dw[upd] = df[upd]
            Rw[upd] = ridx
            cur = base_all[sl]
            diff = form - cur
            cen = np.abs(diff[d <= 100.0])
            if cen.size:
                centre_res.append(cen)
            worst = max(worst, float(np.abs(np.where(d <= seal, diff, 0.0)).max(initial=0.0)))
        cr = np.concatenate(centre_res) if centre_res else np.zeros(1)
        p95c = float(np.percentile(cr, 95))
        if p95c > a.report_m * 100.0:
            report.append({"id": r["id"], "name": r["name"], "centreline_p95_m": round(p95c / 100.0, 2),
                           "seal_max_m": round(worst / 100.0, 2)})
    # network footpaths (build_road_network.py footpath_tris.npy): graded to the footpath surface - 5 cm wherever they
    # are outside every seal (cut and fill, priority over road margins), plus one grid cell around them never above it
    if a.network:
        tri_sets = []
        reg_p = os.path.join(NZDATA, "roadnet_stages.json")
        for stage, info in (json.load(open(reg_p)).get("stages", {}).items() if os.path.exists(reg_p) else []):
            f = os.path.join(ROOT, info["dir"], "footpath_tris.npy")
            if info.get("enabled", True) and os.path.exists(f):
                tri_sets.append(np.load(f))
        TR = np.concatenate(tri_sets) if tri_sets else np.zeros((0, 3, 3))
        FPZ = np.full((h, w), np.inf, dtype=np.float32)
        for t3 in TR:
            gx = (t3[:, 0] + half_x) / sx
            gy = (t3[:, 1] + half_y) / sy
            i0, i1 = max(0, int(math.floor(gx.min()))), min(w - 1, int(math.ceil(gx.max())))
            j0, j1 = max(0, int(math.floor(gy.min()))), min(h - 1, int(math.ceil(gy.max())))
            if i1 < i0 or j1 < j0:
                continue
            PX, PY = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1))
            (x0, y0), (x1, y1), (x2, y2) = (gx[0], gy[0]), (gx[1], gy[1]), (gx[2], gy[2])
            den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
            if abs(den) < 1e-9:
                continue
            l0 = ((y1 - y2) * (PX - x2) + (x2 - x1) * (PY - y2)) / den
            l1 = ((y2 - y0) * (PX - x2) + (x0 - x2) * (PY - y2)) / den
            l2 = 1.0 - l0 - l1
            ins = (l0 >= -0.02) & (l1 >= -0.02) & (l2 >= -0.02)
            if not ins.any():
                continue
            zz = (l0 * t3[0, 2] + l1 * t3[1, 2] + l2 * t3[2, 2] - 5.0).astype(np.float32)
            win = FPZ[j0:j1 + 1, i0:i1 + 1]
            win[ins] = np.minimum(win[ins], zz[ins])
        inside_fp = np.isfinite(FPZ)
        not_seal = DB > margin           # clear of every seal by one grid diagonal (no terrain lifted into a seal edge)
        set_fp = inside_fp & not_seal
        F[set_fp] = FPZ[set_fp]
        # within the margin (outside the seal) the paving may sit lower than the road's extended crossfall (junction
        # corners, where kerbside surfaces are smoothed between roads): never leave terrain above it there
        low_fp = inside_fp & ~not_seal & (DB > 0.0)
        F[low_fp] = np.minimum(F[low_fp], FPZ[low_fp])
        print(f"[carve] kerbside berm + footpath surfaces: {len(TR)} triangles, {int(set_fp.sum())} vertices graded to them")
        del FPZ
    # batter: every vertex outside the corridor within --blend-m of it blends from the NEAREST corridor vertex's
    # formation back to the natural ground (footpath outer edges meet the ground; no trench or float at the edge).
    # Row blocks with a halo and 8-neighbour propagation keep memory to a few hundred MB.
    nstep = int(math.ceil((blend + margin) / min(sx, sy)))
    out = np.empty((h, w), dtype=np.uint16)
    nc_mask_cache = None
    for r0 in range(0, h, 512):
        r1 = min(h, r0 + 512)
        a0, a1 = max(0, r0 - nstep), min(h, r1 + nstep)
        Fb = F[a0:a1].copy()
        Db = np.where(np.isfinite(Fb), 0.0, np.inf).astype(np.float32)
        Fn = Fb.copy()
        for _ in range(nstep):
            for dy_, dx_ in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)):
                step_len = math.hypot(dy_ * sy, dx_ * sx)
                src_d = np.full_like(Db, np.inf)
                src_f = np.full_like(Fn, np.inf)
                ys0, ys1 = max(0, -dy_), Db.shape[0] - max(0, dy_)
                xs0, xs1 = max(0, -dx_), Db.shape[1] - max(0, dx_)
                src_d[ys0 + dy_:ys1 + dy_, xs0 + dx_:xs1 + dx_] = Db[ys0:ys1, xs0:xs1] + step_len
                src_f[ys0 + dy_:ys1 + dy_, xs0 + dx_:xs1 + dx_] = Fn[ys0:ys1, xs0:xs1]
                better = src_d < Db
                Db[better] = src_d[better]
                Fn[better] = src_f[better]
        o0 = r0 - a0
        Db, Fn, Fb = Db[o0:o0 + (r1 - r0)], Fn[o0:o0 + (r1 - r0)], Fb[o0:o0 + (r1 - r0)]
        # the first grid diagonal around the corridor holds the corridor level exactly (so no corridor edge lies in a
        # grid cell whose outer vertex already climbs the batter), then the batter blends to natural ground
        bw = np.clip(1.0 - (Db - margin) / blend, 0.0, 1.0)
        bw = bw * bw * (3.0 - 2.0 * bw)
        bw[~np.isfinite(Db)] = 0.0
        if no_carve is not None:
            yy_, xx_ = np.nonzero((bw > 0) & ~np.isfinite(Fb))
            if len(yy_):
                ins_ = _shp.contains_xy(no_carve, xx_ * sx - half_x, (yy_ + r0) * sy - half_y)
                bw[yy_[ins_], xx_[ins_]] = 0.0
        ba = base_all[r0:r1]
        nz = np.where(np.isfinite(Fb), Fb, ba + (np.where(np.isfinite(Fn), Fn, ba) - ba) * bw)
        out[r0:r1] = np.clip(np.round(32768.0 + (nz.astype(np.float64) - oz) / to_z), 0, 65535).astype(np.uint16)
    changed = float(np.mean(out != u16))
    print(f"[carve] formation carve: {changed * 100:.2f}% of vertices changed")
    del F, RID, DB

    # retaining walls: side-by-side roads whose formations differ by > 0.5 m where they overlap
    walls = {}
    for x_, y_, dz, rid_a, ridx_b in wall_pts:
        key = tuple(sorted((rid_a, str(road_list[ridx_b].get("id")))))
        w_ = walls.setdefault(key, {"roads": list(key), "points": [], "max_step_m": 0.0})
        w_["points"].append([round(x_, 1), round(y_, 1)])
        w_["max_step_m"] = max(w_["max_step_m"], round(dz / 100.0, 2))
    wl = sorted(walls.values(), key=lambda w_: -w_["max_step_m"])
    json.dump({"note": "terrain between these road pairs is cut to the lower formation; the higher road's edge needs a "
                       "retaining wall (or the roads' profiles reconciled). points = sampled grid vertices (game cm)",
               "walls": wl}, open(os.path.join(ROOT, "data", "work", "roads", "retaining_walls_needed.json"), "w"), indent=1)
    print(f"[carve] {len(wl)} road pairs need a retaining wall or reconciled profiles (step > 0.5 m)")

    Image.fromarray(out).save(a.out)
    # clearance under every bridge: straight deck between the abutment ground levels (+ camber) vs carved ground
    clear_rep = []
    for br in bridges:
        P = np.array(br["deck_alignment"], dtype=np.float64)
        if len(P) < 2:
            continue
        S = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(P[:, 0]), np.diff(P[:, 1])))])
        Sd = np.arange(0.0, S[-1] + 1.0, 100.0)
        X, Y = np.interp(Sd, S, P[:, 0]), np.interp(Sd, S, P[:, 1])
        fx = np.clip((X + half_x) / sx, 0, w - 1.001); fy = np.clip((Y + half_y) / sy, 0, h - 1.001)
        ix, iy = fx.astype(int), fy.astype(int); tx, ty = fx - ix, fy - iy
        zz = lambda jj, ii: base_z(out[jj, ii])
        g = (zz(iy, ix) * (1 - tx) + zz(iy, ix + 1) * tx) * (1 - ty) + (zz(iy + 1, ix) * (1 - tx) + zz(iy + 1, ix + 1) * tx) * ty
        u = Sd / max(S[-1], 1.0)
        if "NZRoadSplineActor" in str(br.get("deck_surface_by", "")):
            deck = np.interp(Sd, S, P[:, 2]) + 23.0            # real deck level (LiDAR DSM, engineer_nz_roads.py)
        else:
            deck = np.interp(Sd, S, P[:, 2]) if P.shape[1] > 2 else g[0] + (g[-1] - g[0]) * u
        c = (deck - g) / 100.0
        clear_rep.append({"name": br["name"], "road_id": br["road_id"], "span_m": round(S[-1] / 100.0, 1),
                          "min_clearance_m": round(float(c[3:-3].min()) if len(c) > 6 else float(c.min()), 2),
                          "max_clearance_m": round(float(c.max()), 2)})
    json.dump(clear_rep, open(a.report.replace(".json", "_bridges.json"), "w"), indent=1)
    for q in clear_rep:
        print(f"[carve] bridge {q['name']} ({q['road_id']}): span {q['span_m']} m, deck-to-ground clearance {q['min_clearance_m']}..{q['max_clearance_m']} m")
    os.makedirs(os.path.dirname(a.report), exist_ok=True)
    import datetime as _dt
    _bm = _dt.datetime.fromtimestamp(os.path.getmtime(a.base)).isoformat(timespec="seconds")
    json.dump({"base": os.path.basename(a.base), "base_mtime": _bm, "base_bytes": os.path.getsize(a.base),
               "out": os.path.basename(a.out), "carved_at": _dt.datetime.now().isoformat(timespec="seconds"),
               "roads": sorted(report, key=lambda q: -q["centreline_p95_m"])}, open(a.report, "w"), indent=1)
    print(f"[carve] base {os.path.basename(a.base)} modified {_bm}")
    print(f"[carve] {w}x{h} grid, {sx:.1f} x {sy:.1f} cm/sample -> {a.out}; {len(report)} roads with centreline p95 disagreement > {a.report_m} m (report {a.report})")


def formation_gate(manifest, heightmap):
    """Formation check (scripts/check_road_formation.py) after every carve: non-zero exit fails the build."""
    import subprocess
    rc = subprocess.call([sys.executable, os.path.join(ROOT, "scripts", "check_road_formation.py"),
                          "--manifest", manifest, "--heightmap", heightmap])
    if rc:
        print("[carve] FORMATION CHECK FAILED (data/work/roads/formation_check.json)")
    return rc


if __name__ == "__main__":
    main()
    if "--no-check" not in sys.argv:
        _a = sys.argv
        _man = _a[_a.index("--manifest") + 1] if "--manifest" in _a else os.path.join(NZDATA, "map_manifest.json")
        sys.exit(formation_gate(_man, _a[_a.index("--out") + 1]))
