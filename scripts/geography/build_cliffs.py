#!/usr/bin/env python3
"""Real cliff geometry where a 2 m heightmap cannot hold the face (bluffs, gorge walls, road cuttings).

Faces steeper than SLOPE_DEG in the LiDAR 1 m DEM (dilated by PAD_M) within NEAR_ROAD_M of a road get a 1 m mesh
built directly from the LiDAR DEM (Nanite, kind 'terrain', split on the Terrain streaming grid). Under each patch
the landscape is sunk SINK_M below the 1 m surface (cliff_sink_delta_2m.npy, applied by build_terrain.py), feathered
over FEATHER_M, so the landscape never pokes through the real face; collision stays on the landscape.
The 2 m landscape alone already matches LiDAR to 0.17 m (p95) on land; only faces > 60 deg (0.7 % of the area)
exceed 1 m, which is what these meshes fix.
Outputs: data/work/geography/cliff_meshes/*.obj + cliff_meshes.json, data/real/terrain/cliff_sink_delta_2m.npy
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "real_data"))
import numpy as np
from scipy import ndimage as ndi

from geo_common import WORK, TER, NZDATA, HX, HY, lidar_1m, log
import build_terrain as BT

SLOPE_DEG = 58.0
PAD_M = 3
NEAR_ROAD_M = 600.0
ROAD_KEEP_M = 8.0
SINK_M = 1.2
FEATHER_M = 4.0
OUT = WORK / "cliff_meshes"
_SG = json.loads((NZDATA / "map_manifest.json").read_text()).get("streaming", {}).get("grids", {}).get("Terrain", {})
CELL = float(_SG.get("cell_cm", 204250.0))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    only_sink = "--sink-only" in sys.argv
    if not only_sink:
        for p in OUT.glob("*.obj"):
            p.unlink()
    dem, _ = lidar_1m()
    H1, W1 = dem.shape
    d1x, d1y = 2 * HX / W1, 2 * HY / H1
    # road distance on a 4 m grid
    from rasterio.features import rasterize
    from affine import Affine
    from shapely.geometry import LineString
    eng = json.loads((NZDATA / "roads_engineered.json").read_text())["roads"]
    W4, H4 = W1 // 4, H1 // 4
    tr4 = Affine(2 * HX / W4, 0, -HX, 0, 2 * HY / H4, -HY)
    rl = rasterize([(LineString([(p[0], p[1]) for p in r["points_cm"]]), 1) for r in eng if len(r["points_cm"]) > 1],
                   out_shape=(H4, W4), transform=tr4, fill=0, dtype="uint8")
    dr4 = ndi.distance_transform_edt(rl == 0).astype(np.float32) * (2 * HX / W4 / 100)
    del rl
    # cliff mask at 1 m, strip-wise (opening, dilation, road limits and small-patch removal all local)
    mask = np.zeros((H1, W1), bool)
    cc4 = np.clip(np.arange(W1) // 4, 0, W4 - 1)
    OV = 48
    for r0 in range(0, H1, 1024):
        r1 = min(H1, r0 + 1024)
        lo, hi = max(0, r0 - OV), min(H1, r1 + OV)
        a = np.asarray(dem[lo:hi], np.float32)
        gy, gx = np.gradient(np.nan_to_num(a, nan=-9999), d1y / 100, d1x / 100)
        sl = np.degrees(np.arctan(np.hypot(gx, gy)))
        sl[~np.isfinite(a)] = 0
        sl[np.abs(gx) > 50] = 0
        m = sl > SLOPE_DEG
        del gx, gy, sl, a
        m = ndi.binary_opening(m, iterations=1)
        m = ndi.binary_dilation(m, iterations=PAD_M)
        rr = dr4[np.clip(np.arange(lo, hi) // 4, 0, H4 - 1)][:, cc4]
        m &= (rr < NEAR_ROAD_M) & (rr > ROAD_KEEP_M)
        del rr
        lab, n = ndi.label(m)
        if n:
            sizes = ndi.sum(m, lab, np.arange(1, n + 1))
            m = np.isin(lab, np.nonzero(sizes >= 40)[0] + 1)
        del lab
        mask[r0:r1] = m[r0 - lo:r0 - lo + (r1 - r0)]
    del dr4
    # clip against every road formation band + 2 m (roads agent's road_corridor.geojson), strip-wise at 1 m
    from geo_common import road_formation_mask
    for r0 in range(0, H1, 2048):
        r1 = min(H1, r0 + 2048)
        trs = Affine(d1x, 0, -HX, 0, d1y, -HY + r0 * d1y)
        mask[r0:r1] &= ~road_formation_mask((r1 - r0, W1), trs, buffer_cm=200.0)
    log(f"cliff mask {mask.sum() / 1e6:.3f} km2")
    # meshes per Terrain cell
    xs = -HX + (np.arange(W1) + 0.5) * d1x
    ys = -HY + (np.arange(H1) + 0.5) * d1y
    nx, ny = int(np.ceil(2 * HX / CELL)), int(np.ceil(2 * HY / CELL))
    meshes = []
    if only_sink:
        nx = ny = 0
    for ty in range(ny):
        for tx in range(nx):
            c0 = int(tx * CELL / d1x); c1 = min(W1 - 1, int((tx + 1) * CELL / d1x) + 1)
            r0 = int(ty * CELL / d1y); r1 = min(H1 - 1, int((ty + 1) * CELL / d1y) + 1)
            m = mask[r0:r1, c0:c1]
            if not m.any():
                continue
            Z = np.asarray(dem[r0:r1 + 1, c0:c1 + 1], np.float64)
            q = m[:Z.shape[0] - 1, :Z.shape[1] - 1]
            fin = np.isfinite(Z)
            q &= fin[:-1, :-1] & fin[1:, :-1] & fin[:-1, 1:] & fin[1:, 1:]
            if not q.any():
                continue
            h, w = Z.shape
            idx = np.arange(h * w).reshape(h, w)
            a, b, c, d = idx[:-1, :-1][q], idx[:-1, 1:][q], idx[1:, :-1][q], idx[1:, 1:][q]
            T = np.concatenate([np.stack([a, b, d], 1), np.stack([a, d, c], 1)])
            XX, YY = np.meshgrid(xs[c0:c0 + w], ys[r0:r0 + h])
            Zc = np.nan_to_num(Z) * 100.0
            gzy, gzx = np.gradient(Zc, d1y, d1x)
            N = np.stack([-gzx, -gzy, np.ones_like(Zc)], -1); N /= np.linalg.norm(N, axis=-1, keepdims=True)
            V = np.stack([XX.ravel(), YY.ravel(), Zc.ravel()], 1)
            Nf = N.reshape(-1, 3)
            used = np.unique(T)
            remap = -np.ones(len(V), int); remap[used] = np.arange(len(used))
            V, Nf, T = V[used], Nf[used], remap[T]
            from build_far_terrain import orient_up, obj_write
            T = orient_up(V, T)
            centre = np.array([V[:, 0].mean(), V[:, 1].mean(), V[:, 2].min()])
            name = f"SM_NZCliff_{tx:02d}_{ty:02d}"
            obj_write(OUT / f"{name}.obj", V, Nf, T, centre)
            meshes.append({"name": name, "cell": [tx, ty], "location_cm": [round(float(v), 1) for v in centre],
                           "verts": int(len(V)), "tris": int(len(T))})
            log(meshes[-1])
    if not only_sink:
        (OUT / "cliff_meshes.json").write_text(json.dumps({"meshes": meshes, "slope_deg": SLOPE_DEG, "sink_m": SINK_M}, indent=1))
    # landscape sink under the patches (2 m vertex grid), feathered
    log("sink")
    vx, vy = BT.vx(), BT.vy()
    ci = np.clip(((vx + HX) / d1x).astype(int), 0, W1 - 1)
    sink = np.zeros((BT.H, BT.W), np.float32)
    for r0 in range(0, BT.H, 512):
        r1 = min(BT.H, r0 + 512)
        ri = np.clip(((vy[r0:r1] + HY) / d1y).astype(int), 0, H1 - 1)
        sink[r0:r1] = mask[ri][:, ci]
    del mask
    wgt = np.clip(ndi.uniform_filter(sink, size=int(2 * FEATHER_M / (BT.SXN / 100)) + 1) * 2.0, 0, 1).astype(np.float32)
    # sink relative to the LiDAR 1 m minimum around each vertex: landscape <= real surface - SINK_M
    zb = np.load(TER / "terrain_surface_2m.npy", mmap_mode="r")
    for r0 in range(0, BT.H, 512):
        r1 = min(BT.H, r0 + 512)
        ri = np.clip(((vy[r0:r1] + HY) / d1y).astype(int), 0, H1 - 1)
        blk = np.asarray(dem[max(0, ri.min() - 2):ri.max() + 3], np.float32)
        mn = ndi.minimum_filter(np.nan_to_num(blk, nan=1e4), size=3)
        zmin = mn[ri - max(0, ri.min() - 2)][:, ci]
        zz = np.asarray(zb[r0:r1], np.float32)
        need = np.clip(zz - (np.minimum(zz, zmin) - SINK_M), 0, 3.0)
        sink[r0:r1] = need * wgt[r0:r1]
    from geo_common import road_formation_mask
    sink[road_formation_mask((BT.H, BT.W), Affine(BT.SXN, 0, -HX - BT.SXN / 2, 0, BT.SYN, -HY - BT.SYN / 2), buffer_cm=100.0)] = 0.0
    np.save(TER / "cliff_sink_delta_2m.npy", sink)
    log(f"sink applied on {(sink > 0).mean() * 100:.3f} % of vertices, max {sink.max():.2f} m")


if __name__ == "__main__":
    main()
