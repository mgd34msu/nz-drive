#!/usr/bin/env python3
"""Terrain against the road surface along every road (cross-check of the roads agent's carve check).

For each non-bridge road in roads_engineered.json, samples the CARVED heightmap across the seal (centreline +-
half width, 0.5 m steps, every 1 m along) and compares it with the road surface (design centreline Z; crossfall is
not known here, so a 3 % tolerance band, +-0.03 * offset, is allowed). Reports where the terrain rises above the
road (clipping) at full landscape detail (LOD0) and at landscape LOD 1-3 (UE landscape mips: every 2^n-th vertex,
bilinear), which is what the player sees at distance.
Usage: terrain_vs_road.py [--height Queenstown_Height_2m.png] [--manifest map_manifest_terrain2m_carved.json]
Output: data/work/geography/terrain_vs_road.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
from PIL import Image

from geo_common import WORK, NZDATA, HX, HY, log

TOL_CM = 5.0


def bilinear(z, fi, fj):
    i0 = np.clip(np.floor(fi).astype(int), 0, z.shape[1] - 2); j0 = np.clip(np.floor(fj).astype(int), 0, z.shape[0] - 2)
    tx = fi - i0; ty = fj - j0
    return (z[j0, i0] * (1 - tx) * (1 - ty) + z[j0, i0 + 1] * tx * (1 - ty) + z[j0 + 1, i0] * (1 - tx) * ty + z[j0 + 1, i0 + 1] * tx * ty)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--height", default=str(NZDATA / "Queenstown_Height_2m.png"))
    ap.add_argument("--manifest", default=str(NZDATA / "map_manifest_terrain2m_carved.json"))
    a = ap.parse_args()
    m = json.loads(Path(a.manifest).read_text())
    sx, sy, sz, oz = m["landscape_scale_x"], m["landscape_scale_y"], m["landscape_scale_z"], m["landscape_origin_z_cm"]
    u = np.array(Image.open(a.height)).astype(np.float32)
    z0 = oz + (u - 32768.0) * (sz / 128.0)   # cm
    del u
    lods = {0: z0}
    for n in (1, 2, 3):
        s = 2 ** n
        lods[n] = z0[::s, ::s]
    eng = json.loads((NZDATA / "roads_engineered.json").read_text())["roads"]
    res = []
    for r in eng:
        if r.get("bridge") or len(r["points_cm"]) < 2:
            continue
        P = np.array(r["points_cm"], float)
        seg = np.hypot(np.diff(P[:, 0]), np.diff(P[:, 1])); s = np.r_[0, np.cumsum(seg)]
        if s[-1] < 200:
            continue
        ss = np.arange(0, s[-1], 100.0)
        x = np.interp(ss, s, P[:, 0]); y = np.interp(ss, s, P[:, 1]); zr = np.interp(ss, s, P[:, 2])
        tx = np.gradient(x); ty = np.gradient(y); nn = np.hypot(tx, ty) + 1e-9
        nx, ny = -ty / nn, tx / nn
        hw = float(r.get("width_cm", 700)) / 2
        offs = np.arange(-hw, hw + 1, 50.0)
        X = x[:, None] + nx[:, None] * offs[None]; Y = y[:, None] + ny[:, None] * offs[None]
        band = TOL_CM + 0.03 * np.abs(offs)[None]
        rec = {"id": r["id"], "name": r.get("name"), "length_m": round(s[-1] / 100)}
        for n, z in lods.items():
            sc = 2 ** n
            t = bilinear(z, (X + HX) / (sx * sc), (Y + HY) / (sy * sc))
            over = t - zr[:, None] - band
            clip = (over > 0).any(1)
            rec[f"lod{n}_pct_len_terrain_above_road"] = round(float(clip.mean() * 100), 1)
            rec[f"lod{n}_max_above_cm"] = round(float(max(0.0, over.max())), 1)
            under = (zr[:, None] - t)[:, [0, -1]]  # gap at the seal edges (terrain below road edge)
            if n == 0:
                rec["lod0_edge_gap_p95_cm"] = round(float(np.percentile(np.maximum(under, 0), 95)), 1)
        res.append(rec)
    res.sort(key=lambda r: -r["lod0_pct_len_terrain_above_road"])
    summ = {f"lod{n}": {"roads_with_clipping": sum(1 for r in res if r[f"lod{n}_pct_len_terrain_above_road"] > 0),
                        "median_max_above_cm": float(np.median([r[f'lod{n}_max_above_cm'] for r in res])),
                        "p95_max_above_cm": float(np.percentile([r[f'lod{n}_max_above_cm'] for r in res], 95))} for n in lods}
    out = {"heightmap": Path(a.height).name, "tolerance": f"{TOL_CM} cm + 3 % of offset (unknown crossfall)", "roads": len(res),
           "summary": summ, "per_road": res}
    (WORK / "terrain_vs_road.json").write_text(json.dumps(out, indent=1))
    log(json.dumps(summ, indent=1))
    for r in res[:12]:
        log(r)


if __name__ == "__main__":
    main()
