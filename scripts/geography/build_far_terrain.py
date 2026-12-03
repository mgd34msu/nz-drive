#!/usr/bin/env python3
"""Always-loaded far-terrain proxy: Nanite mesh tiles of the real terrain AROUND the playable landscape.

The playable landscape covers 18.9 x 12.2 km; the real skyline (Remarkables crest, Cecil Peak, Walter Peak,
Ben Lomond, Bowen Peak, Coronet Peak, Lake Wakatipu beyond the map) lies outside it. This builds 3 km tiles from the
far-field DEM (fetch_far_dem.py, LINZ 8 m) out to +-45 km x +-40 km:
  tiles within 3 km of the extent: 10 m vertex spacing; within 12 km: 30 m; beyond: 90 m;
  quads wholly inside the playable extent (shrunk by 20 m) are dropped; vertices inside it sink 1.5 m so the
  landscape always wins at the seam; every tile has a 40 m skirt to hide resolution cracks.
Summits: the contour DEM shaves peaks; known summits are raised to their official LINZ heights with a narrow
Gaussian (listed in SUMMITS, recorded in far_terrain.json).
Lakes outside the extent (Lake Wakatipu, Moke Lake) are found as the DEM's flat water surfaces, lowered by a
shore-distance depth profile, and get one flat water mesh each (Lake Wakatipu at the LiDAR level 309.35 m).
Outputs: data/work/geography/far_meshes/SM_NZFar_*.obj, far_water_*.obj, far_terrain.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
from scipy import ndimage as ndi

from geo_common import WORK, FAR, HX, HY, REPO, latlon_to_game_cm, log

OUT = WORK / "far_meshes"
TILE_M = 3000.0
INNER_SINK_CM = 300.0  # inner tiles sit 3 m under the landscape (98 % of land then lies below it); dithered out inside ~2.7 km
SUMMITS = [  # name, lat, lon (DEM summit), official height m (LINZ Topo50)
    ("Ben Lomond", -45.0062, 168.6157, 1748), ("Bowen Peak", -44.9963, 168.6395, 1631),
    ("Coronet Peak", -44.9158, 168.7396, 1651), ("Cecil Peak", -45.1216, 168.6330, 1978),
    ("Walter Peak", -45.1286, 168.5598, 1800), ("The Remarkables, Single Cone", -45.0714, 168.8078, 2319),
]
LAKES = [  # name, seed lat, lon, DEM water level tolerance, real level (m) or None = DEM level
    ("Lake Wakatipu", -45.08, 168.62, 309.35), ("Moke Lake", -44.993, 168.575, None),
]


def obj_write(path, V, N, T, centre):
    V = V - centre
    txt = ("# NZ-Drive far terrain (geography agent), cm, actor-relative\n"
           + "".join(f"v {p[0]:.1f} {-p[1]:.1f} {p[2]:.1f}\n" for p in V)
           + "".join(f"vn {n[0]:.4f} {-n[1]:.4f} {n[2]:.4f}\n" for n in N)
           + "".join(f"vt {(p[0] + centre[0]) / 100000.0:.5f} {(p[1] + centre[1]) / 100000.0:.5f}\n" for p in V)
           + "s 1\n"
           + "".join(f"f {a+1}/{a+1}/{a+1} {b+1}/{b+1}/{b+1} {c+1}/{c+1}/{c+1}\n" for a, b, c in T))
    path = Path(path)
    if path.exists() and path.read_text() == txt:
        return False
    path.write_text(txt)
    return True


def orient_up(V, T):
    """Make triangles CCW seen from +Z in OBJ coordinates (y flipped) = up-facing after import."""
    a, b, c = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
    cz = (b[:, 0] - a[:, 0]) * (-c[:, 1] + a[:, 1]) - (-b[:, 1] + a[:, 1]) * (c[:, 0] - a[:, 0])
    return np.where((cz < 0)[:, None], T[:, [0, 2, 1]], T)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    inner_only = "--inner-only" in sys.argv
    # OBJs are rewritten only when their content changes (obj_write), so the Unreal asset step stays incremental
    info = json.loads((FAR / "far_dem8.json").read_text())
    res, x0, y0n = info["res_m"], info["x0_m"], info["y0_north_m"]
    dem = np.array(np.load(FAR / "far_dem8.npy", mmap_mode="r"), np.float32)  # 450 MB
    Hn, Wn = dem.shape
    dem = np.where(np.isfinite(dem), dem, np.nanmin(dem))
    # pixel centre -> game cm
    gx = lambda c: (x0 + (c + 0.5) * res) * 100.0
    gy = lambda r: -(y0n - (r + 0.5) * res) * 100.0
    rec = {"summits": [], "lakes": []}
    # ---- summits: every named peak in the far box with an official (LINZ gazetteer / Topo50) height, at its OSM
    # position; raise the DEM summit cone to the official height where the source DEM is lower (contour DEMs and 8 m
    # averages shave sharp summits). Never lowered.
    peaks = []
    try:
        for e in json.loads((REPO / "data/cache/osm/geography/peaks_trig.json").read_text())["elements"]:
            t = e["tags"]
            if t.get("natural") == "peak" and t.get("name") and t.get("ele") and e.get("lat"):
                peaks.append((t["name"], e["lat"], e["lon"], float(t["ele"])))
    except Exception:
        peaks = [(n, la, lo, ele) for n, la, lo, ele in SUMMITS]
    for nm, la, lo, ele in peaks:
        X, Y = (float(v) for v in latlon_to_game_cm(la, lo))
        # (peaks inside the playable extent are raised too: that only affects the 32 m inner tiles, which stand in
        #  for the landscape beyond the 3 km Terrain loading range)
        c = int((X / 100 - x0) / res); r = int((y0n + Y / 100) / res)
        if not (200 < c < Wn - 200 and 200 < r < Hn - 200):
            continue
        k = 190
        j0, i0 = np.unravel_index(np.argmax(dem[r - 30:r + 31, c - 30:c + 31]), (61, 61))  # DEM summit within 240 m
        r, c = r - 30 + j0, c - 30 + i0
        win = dem[r - k:r + k, c - k:c + k]
        zmax = float(dem[r, c])
        add = ele - zmax
        if add > 1.0:
            Hc = max(120.0, 4.0 * add)
            jj, ii = np.mgrid[-k:k, -k:k]
            r_m = np.hypot(jj, ii) * res
            t = np.clip((win - (zmax - Hc)) / Hc, 0, 1) ** 1.5 * np.clip(1.0 - r_m / 1500.0, 0, 1)
            win += (add * t).astype(np.float32)
        rec["summits"].append({"name": nm, "dem_summit_m": round(zmax, 1), "official_m": ele, "raised_m": round(max(0, add), 1)})
    log(f"{len(rec['summits'])} named far summits checked, {sum(1 for s in rec['summits'] if s['raised_m'] > 0)} raised")
    # ---- lakes
    gyy, gxx = np.gradient(dem, res)
    flat = np.hypot(gxx, gyy) < 0.004
    del gyy, gxx
    lake_mask = np.zeros(dem.shape, bool)
    lake_level = np.zeros(dem.shape, np.float32)
    for nm, la, lo, real in LAKES:
        X, Y = (float(v) for v in latlon_to_game_cm(la, lo))
        c = int((X / 100 - x0) / res); r = int((y0n + Y / 100) / res)
        lv = float(np.median(dem[r - 3:r + 4, c - 3:c + 4]))
        cand = flat & (np.abs(dem - lv) < 0.6)
        lab, n = ndi.label(cand)
        lid = lab[r, c]
        if lid == 0:
            log("lake seed missed", nm); continue
        sl = ndi.find_objects((lab == lid).astype(np.uint8))[0]
        sl = (slice(max(0, sl[0].start - 4), sl[0].stop + 4), slice(max(0, sl[1].start - 4), sl[1].stop + 4))
        m = ndi.binary_closing(lab[sl] == lid, iterations=2)
        del lab
        level = real if real is not None else lv
        d = ndi.distance_transform_edt(m) * res
        depth = np.minimum(60.0, np.where(d < 12, 0.1 * d, 1.2 + 0.35 * (d - 12)))
        sub = dem[sl]
        sub[m] = np.minimum(sub[m], level - 0.05 - depth[m])
        lake_mask[sl] |= m; lake_level[sl][m] = level
        rec["lakes"].append({"name": nm, "dem_level_m": round(lv, 2), "level_used_m": level, "area_km2_in_far_box": round(float(m.sum()) * res * res / 1e6, 2)})
        log(rec["lakes"][-1])
        del d, depth
    BASE = np.load(REPO / "data/real/terrain/terrain_base_2m.npy", mmap_mode="r")
    BSX, BSY = 2 * HX / (BASE.shape[1] - 1), 2 * HY / (BASE.shape[0] - 1)
    # ---- tiles: pass A = 3 km tiles near the extent (8 m / 16 m), pass B = 9 km tiles elsewhere (32 m / 88 m)
    ext = (-HX + 2000, -HY + 2000, HX - 2000, HY - 2000)  # cm, quads wholly inside are dropped
    tiles = []
    totv = 0
    covered = np.zeros(dem.shape, bool)  # pixels meshed by pass A

    def tile_dist(X0, X1, Y0, Y1):
        ddx = max(0.0, max(-HX - X1, X0 - HX)); ddy = max(0.0, max(-HY - Y1, Y0 - HY))
        return np.hypot(ddx, ddy) / 100.0

    def emit(name, c0, c1, r0, r1, step, skip_mask, inner=False):
        nonlocal totv
        cs = np.arange(c0, min(c1, Wn - 1) + 1, step); rs = np.arange(r0, min(r1, Hn - 1) + 1, step)
        if cs[-1] != min(c1, Wn - 1): cs = np.r_[cs, min(c1, Wn - 1)]
        if rs[-1] != min(r1, Hn - 1): rs = np.r_[rs, min(r1, Hn - 1)]
        Z = dem[np.ix_(rs, cs)].astype(np.float64) * 100.0
        if step > 1:  # summit/ridge preservation: blocks containing a local maximum keep their maximum
            h = step
            ra, rb = max(0, rs[0] - 2 * h), min(Hn, rs[-1] + 2 * h + 1)
            ca, cb = max(0, cs[0] - 2 * h), min(Wn, cs[-1] + 2 * h + 1)
            sub = dem[ra:rb, ca:cb]
            bm = ndi.maximum_filter(sub, size=h + 1)
            # only prominent summits/ridge tops: local maxima over ~330 m that stand >= 25 m above their 330 m surroundings
            big = ndi.maximum_filter(sub, size=41)
            pk = (sub >= big - 0.01) & (sub - ndi.minimum_filter(sub, size=41) >= 25.0)
            pkb = ndi.maximum_filter(pk.astype(np.uint8), size=h + 1) > 0
            ii, jj = np.ix_(rs - ra, cs - ca)
            Z = np.where(pkb[ii, jj], bm[ii, jj].astype(np.float64) * 100.0, Z)
        XX, YY = np.meshgrid(gx(cs), gy(rs))
        inside = (XX > -HX) & (XX < HX) & (YY > -HY) & (YY < HY)
        XX0, YY0 = XX, YY
        if inner:
            Z = Z - INNER_SINK_CM
        elif inside.any():
            # stitch to the playable landscape: vertices inside the extent move onto the extent edge and take the 2 m
            # landscape height there (-0.2 m), so far terrain meets the landscape edge with no overlap and no gap
            dxl, dxr = XX + HX, HX - XX
            dyt, dyb = YY + HY, HY - YY
            m4 = np.minimum(np.minimum(dxl, dxr), np.minimum(dyt, dyb))
            XX = np.where(inside & (m4 == dxl), -HX, np.where(inside & (m4 == dxr), HX, XX))
            YY = np.where(inside & (m4 == dyt) & ~(m4 == dxl) & ~(m4 == dxr), -HY, np.where(inside & (m4 == dyb) & ~(m4 == dxl) & ~(m4 == dxr), HY, YY))
            bi = np.clip(np.round((XX[inside] + HX) / BSX).astype(int), 0, BASE.shape[1] - 1)
            bj = np.clip(np.round((YY[inside] + HY) / BSY).astype(int), 0, BASE.shape[0] - 1)
            Z = Z.copy()
            Z[inside] = np.asarray(BASE[bj, bi], np.float64) * 100.0 - 20.0
        h, w = Z.shape
        if h < 2 or w < 2:
            return
        dzx = np.gradient(Z, axis=1) / np.gradient(XX0, axis=1)
        dzy = np.gradient(Z, axis=0) / np.gradient(YY0, axis=0)
        N = np.stack([-dzx, -dzy, np.ones_like(Z)], -1)
        N /= np.linalg.norm(N, axis=-1, keepdims=True)
        idx = np.arange(h * w).reshape(h, w)
        a, b, c, d = idx[:-1, :-1], idx[:-1, 1:], idx[1:, :-1], idx[1:, 1:]
        qin = inside[:-1, :-1] & inside[:-1, 1:] & inside[1:, :-1] & inside[1:, 1:]
        qx = (XX[:-1, :-1] > ext[0]) & (XX[:-1, 1:] < ext[2]) & (YY[:-1, :-1] > ext[1]) & (YY[1:, :-1] < ext[3])
        keep = np.ones_like(qin) if inner else ~(qin & qx)
        if skip_mask is not None:
            sk = skip_mask[np.ix_(rs, cs)]
            keep &= ~(sk[:-1, :-1] & sk[:-1, 1:] & sk[1:, :-1] & sk[1:, 1:])
        if not keep.any():
            return
        T = np.concatenate([np.stack([a[keep], b[keep], d[keep]], 1), np.stack([a[keep], d[keep], c[keep]], 1)])
        V = np.stack([XX.ravel(), YY.ravel(), Z.ravel()], 1)
        Nf = N.reshape(-1, 3)
        border = np.r_[idx[0, :], idx[1:, -1], idx[-1, -2::-1], idx[-2:0:-1, 0]]
        if inner:
            border = border[:0]
        sv = V[border].copy(); sv[:, 2] -= 4000.0
        base = len(V)
        V = np.r_[V, sv]; Nf = np.r_[Nf, Nf[border]]
        nb = len(border)
        k2 = np.arange(nb); k3 = (k2 + 1) % nb
        sk = np.r_[np.stack([border[k2], border[k3], base + k3], 1), np.stack([border[k2], base + k3, base + k2], 1)]
        T = np.r_[T, sk]
        used = np.unique(T)
        remap = -np.ones(len(V), int); remap[used] = np.arange(len(used))
        V, Nf, T = V[used], Nf[used], remap[T]
        T = orient_up(V, T)
        centre = np.array([V[:, 0].mean(), V[:, 1].mean(), V[:, 2].min()])
        obj_write(OUT / f"{name}.obj", V, Nf, T, centre)
        tiles.append({"name": name, "location_cm": [round(float(v), 1) for v in centre], "spacing_m": step * res,
                      "verts": int(len(V)), "tris": int(len(T))})
        totv += len(V)

    # pass R: the Remarkables face from the national LiDAR 1 m DEM (4 m overview) where it exists -- the most looked-at
    # mountain wall; the 8 m pass-A tiles skip the quads this patch covers.
    fine_skip = np.zeros(dem.shape, bool)
    fj = FAR / "remarkables_lidar_4m.json"
    if fj.exists() and not inner_only:
        fi_ = json.loads(fj.read_text())
        F = np.load(FAR / "remarkables_lidar_4m.npy")
        fres = fi_["res_m"] * 100.0
        FX = fi_["x0_cm"] + (np.arange(F.shape[1]) + 0.5) * fres
        FY = fi_["y0_cm"] + (np.arange(F.shape[0]) + 0.5) * fres
        ok = np.isfinite(F)
        ok &= ~((np.abs(FX)[None, :] < HX - 2000) & (np.abs(FY)[:, None] < HY - 2000))
        okc = ndi.binary_erosion(ok, iterations=3)
        # mark far-grid cells under the eroded patch
        GX = (FX / 100 - x0) / res; GY = (y0n + FY / 100) / res
        jj, ii = np.nonzero(okc)
        fine_skip[np.clip(GY[jj].astype(int), 0, Hn - 1), np.clip(GX[ii].astype(int), 0, Wn - 1)] = True
        TS = 375  # 1.5 km tiles
        for ty in range(0, F.shape[0] - 1, TS):
            for tx in range(0, F.shape[1] - 1, TS):
                sub = F[ty:ty + TS + 1, tx:tx + TS + 1]
                hh, ww = sub.shape[0] - 1, sub.shape[1] - 1
                q = ok[ty:ty + hh, tx:tx + ww] & ok[ty + 1:ty + hh + 1, tx:tx + ww] & ok[ty:ty + hh, tx + 1:tx + ww + 1] & ok[ty + 1:ty + hh + 1, tx + 1:tx + ww + 1]
                if not q.any():
                    continue
                h, w = sub.shape
                XX, YY = np.meshgrid(FX[tx:tx + w], FY[ty:ty + h])
                Z = np.nan_to_num(sub, nan=float(np.nanmin(sub))) * 100.0
                dzx = np.gradient(Z, axis=1) / fres; dzy = np.gradient(Z, axis=0) / fres
                N = np.stack([-dzx, -dzy, np.ones_like(Z)], -1); N /= np.linalg.norm(N, axis=-1, keepdims=True)
                idx = np.arange(h * w).reshape(h, w)
                a_, b_, c_, d_ = idx[:-1, :-1][q], idx[:-1, 1:][q], idx[1:, :-1][q], idx[1:, 1:][q]
                T = np.concatenate([np.stack([a_, b_, d_], 1), np.stack([a_, d_, c_], 1)])
                V = np.stack([XX.ravel(), YY.ravel(), Z.ravel()], 1); Nf = N.reshape(-1, 3)
                # skirts on patch boundary edges (quad present, neighbour absent)
                sk = []
                base = len(V); extra = []
                qp = np.pad(q, 1)
                for (dj, di, e0, e1) in ((-1, 0, (0, 0), (0, 1)), (1, 0, (1, 0), (1, 1)), (0, -1, (0, 0), (1, 0)), (0, 1, (0, 1), (1, 1))):
                    bj, bi = np.nonzero(q & ~qp[1 + dj:1 + dj + q.shape[0], 1 + di:1 + di + q.shape[1]])
                    for j_, i_ in zip(bj, bi):
                        p0 = idx[j_ + e0[0], i_ + e0[1]]; p1 = idx[j_ + e1[0], i_ + e1[1]]
                        k0 = base + len(extra); extra.append(p0); extra.append(p1)
                        sk += [[p0, p1, k0 + 1], [p0, k0 + 1, k0]]
                if extra:
                    ev = V[extra].copy(); ev[:, 2] -= 3000.0
                    V = np.r_[V, ev]; Nf = np.r_[Nf, Nf[extra]]
                    T = np.r_[T, np.array(sk)]
                used = np.unique(T)
                remap = -np.ones(len(V), int); remap[used] = np.arange(len(used))
                V, Nf, T = V[used], Nf[used], remap[T]
                T = orient_up(V, T)
                centre = np.array([V[:, 0].mean(), V[:, 1].mean(), V[:, 2].min()])
                name = f"SM_NZFar_R_{tx // TS:02d}_{ty // TS:02d}"
                obj_write(OUT / f"{name}.obj", V, Nf, T, centre)
                tiles.append({"name": name, "location_cm": [round(float(v), 1) for v in centre], "spacing_m": fi_["res_m"],
                              "verts": int(len(V)), "tris": int(len(T)), "source": "LINZ national LiDAR 1 m DEM, 4 m overview"})
                totv += len(V)
        log(f"Remarkables LiDAR patch: {sum(1 for t in tiles if '_R_' in t['name'])} tiles")

    # pass A
    nA_x = 0 if inner_only else int(2 * info["far_x_m"] / TILE_M)
    nA_y = 0 if inner_only else int(2 * info["far_y_m"] / TILE_M)
    for ty in range(nA_y):
        for tx in range(nA_x):
            c0 = int(tx * TILE_M / res); c1 = int((tx + 1) * TILE_M / res)
            r0 = int(ty * TILE_M / res); r1 = int((ty + 1) * TILE_M / res)
            X0, X1, Y0, Y1 = gx(c0), gx(c1), gy(r0), gy(r1)
            if X0 > ext[0] and X1 < ext[2] and Y0 > ext[1] and Y1 < ext[3]:
                continue
            dist = tile_dist(X0, X1, Y0, Y1)
            if dist >= 4500:
                continue
            emit(f"SM_NZFar_A_{tx:02d}_{ty:02d}", c0, c1, r0, r1, 1 if dist < 1500 else 2, fine_skip if fine_skip[r0:r1, c0:c1].any() else None)
            covered[r0:r1, c0:c1] = True
    # pass B: 9 km tiles, skipping what pass A meshed
    TB = 9000.0
    for ty in ([] if inner_only else range(int(np.ceil(2 * info["far_y_m"] / TB)))):
        for tx in range(int(np.ceil(2 * info["far_x_m"] / TB))):
            c0 = int(tx * TB / res); c1 = min(Wn - 1, int((tx + 1) * TB / res))
            r0 = int(ty * TB / res); r1 = min(Hn - 1, int((ty + 1) * TB / res))
            if covered[r0:r1, c0:c1].all():
                continue
            X0, X1, Y0, Y1 = gx(c0), gx(c1), gy(r0), gy(r1)
            dist = tile_dist(X0, X1, Y0, Y1)
            emit(f"SM_NZFar_B_{tx:02d}_{ty:02d}", c0, c1, r0, r1, 4 if dist < 20000 else 8, covered)
    log(f"{len(tiles)} far tiles, {totv / 1e6:.2f} M vertices")
    # pass I (scratch levels only): 1.5 km tiles at 32 m over the playable extent, so small scratch levels still show
    # the real basin between their cropped landscape and the far proxy. Never placed in the integration level.
    inner = []
    TI = 1500.0
    n_before = len(tiles)
    for ty in range(int(np.ceil(2 * HY / 100 / TI))):
        for tx in range(int(np.ceil(2 * HX / 100 / TI))):
            X0 = -HX / 100 + tx * TI; Y0n = HY / 100 - ty * TI  # metres: x east, y north
            c0 = int((X0 - x0) / res); c1 = int((X0 + TI - x0) / res)
            r0 = int((y0n - Y0n) / res); r1 = int((y0n - (Y0n - TI)) / res)
            emit(f"SM_NZFar_I_{tx:02d}_{ty:02d}", c0, c1, r0, r1, 4, None, inner=True)
    inner = tiles[n_before:]
    del tiles[n_before:]
    rec["inner"] = inner
    # the inner surface as the roads agent's distant stand-ins should follow it (32 m lattice, block-max rule, -1 m)
    try:
        lat = {}
        for t in inner:
            V = []
            with open(OUT / f"{t['name']}.obj") as f:
                for line in f:
                    if line.startswith("v "):
                        V.append([float(a) for a in line.split()[1:4]])
            V = np.array(V); c = t["location_cm"]
            for x_, y_, z_ in zip(V[:, 0] + c[0], -V[:, 1] + c[1], V[:, 2] + c[2]):
                lat[(round(x_), round(y_))] = z_
        xs = np.unique([k[0] for k in lat]); ys = np.unique([k[1] for k in lat])
        G = np.full((len(ys), len(xs)), np.nan, np.float32)
        xi = {v: i for i, v in enumerate(xs)}; yi = {v: i for i, v in enumerate(ys)}
        for (a, b), z_ in lat.items():
            G[yi[b], xi[a]] = z_ / 100.0
        np.save(FAR / "inner_surface_32m.npy", G)
        (FAR / "inner_surface_32m.json").write_text(json.dumps({"x_cm": [float(v) for v in xs], "y_cm": [float(v) for v in ys],
            "grid": "rectilinear, NOT uniform: column i is at x_cm[i], row j at y_cm[j] (tile lattices meet at tile edges)",
            "nx": int(len(xs)), "ny": int(len(ys)), "spacing_cm": float(np.median(np.diff(xs))), "units": "metres (game Z/100)",
            "note": "height of the always-loaded inner terrain tiles that draw the map beyond the 3 km landscape loading range "
                    "(32 m lattice of the 8 m DEM, prominent-summit block-max rule, sunk 3 m); bilinear between lattice points"}, indent=1))
    except Exception as ex:  # noqa
        log(f"inner surface export failed: {ex}")
    del dem, covered, flat
    import gc
    gc.collect()
    # ---- far water: grid quads (64 m) over each lake, outside the extent only
    wm = []
    step = 8
    for lk in ([] if inner_only else rec["lakes"]):
        lv = lk["level_used_m"]
        m = lake_mask[::step, ::step] & (np.abs(lake_level[::step, ::step] - lv) < 0.01)
        mm = ndi.binary_dilation(m, iterations=1)
        rs = np.arange(0, Hn, step); cs = np.arange(0, Wn, step)
        XX, YY = np.meshgrid(gx(cs), gy(rs))
        h, w = mm.shape
        q = mm[:-1, :-1] | mm[:-1, 1:] | mm[1:, :-1] | mm[1:, 1:]
        qin = (XX[:-1, :-1] > -HX + 3000) & (XX[:-1, 1:] < HX - 3000) & (YY[:-1, :-1] > -HY + 3000) & (YY[1:, :-1] < HY - 3000)
        q &= ~qin
        if not q.any():
            continue
        idx = np.arange(h * w).reshape(h, w)
        a, b, c, d = idx[:-1, :-1][q], idx[:-1, 1:][q], idx[1:, :-1][q], idx[1:, 1:][q]
        T = np.concatenate([np.stack([a, b, d], 1), np.stack([a, d, c], 1)])
        V = np.stack([XX.ravel(), YY.ravel(), np.full(XX.size, lv * 100.0)], 1)
        # clamp quads that straddle the extent edge to the edge (the near water meshes take over inside)
        used = np.unique(T)
        remap = -np.ones(len(V), int); remap[used] = np.arange(len(used))
        V, T = V[used], remap[T]
        T = orient_up(V, T)
        centre = np.array([V[:, 0].mean(), V[:, 1].mean(), lv * 100.0])
        name = "SM_NZFarWater_" + lk["name"].replace(" ", "")
        obj_write(OUT / f"{name}.obj", V, np.tile([0.0, 0.0, 1.0], (len(V), 1)), T, centre)
        wm.append({"name": name, "location_cm": [round(float(v), 1) for v in centre], "level_m": lv, "tris": int(len(T))})
        log(wm[-1])
    if inner_only:
        old = json.loads((OUT / "far_terrain.json").read_text())
        old["inner"] = rec["inner"]
        rec = old
    else:
        rec.update({"tiles": tiles, "water": wm, "total_vertices": int(totv)})
    (OUT / "far_terrain.json").write_text(json.dumps(rec, indent=1))


if __name__ == "__main__":
    main()
