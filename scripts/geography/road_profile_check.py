#!/usr/bin/env python3
"""Road centreline heights (roads_engineered.json) against the LiDAR bare-earth surface.

For each non-bridge road: densify the centreline at 2 m, compare the road's design Z with LiDAR (2 m grid, bilinear).
Also estimates a lateral misalignment on side-slopes: at each sample the LiDAR cross-section (+-10 m) is searched for
the flattest 7 m bench; the signed offset of that bench from the centreline (left = +) is reported where the terrain
cross-fall is > 8 %.
Output: data/work/geography/road_profile_vs_lidar.json (+ .md table)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
from scipy.ndimage import map_coordinates

from geo_common import WORK, NZDATA, HX, HY, lidar_2m, log

THRESH = 0.5


def main(roads_path=NZDATA / "roads_engineered.json"):
    lid = np.asarray(lidar_2m(), np.float32)  # 231 MB
    H2, W2 = lid.shape
    dx, dy = 2 * HX / W2, 2 * HY / H2

    def samp(x, y):
        return map_coordinates(lid, [(y + HY) / dy - 0.5, (x + HX) / dx - 0.5], order=1, mode="nearest", prefilter=False)
    eng = json.loads(Path(roads_path).read_text())
    res = []
    for r in eng["roads"]:
        if r.get("bridge") or len(r["points_cm"]) < 2:
            continue
        P = np.array(r["points_cm"], float)
        seg = np.hypot(np.diff(P[:, 0]), np.diff(P[:, 1]))
        s = np.r_[0, np.cumsum(seg)]
        L = s[-1]
        if L < 400:
            continue
        ss = np.arange(0, L, 200.0)
        x = np.interp(ss, s, P[:, 0]); y = np.interp(ss, s, P[:, 1]); z = np.interp(ss, s, P[:, 2]) / 100
        lz = samp(x, y)
        # NaN-safe: LiDAR holes
        bad = ~np.isfinite(lz)
        tx = np.gradient(x); ty = np.gradient(y); n = np.hypot(tx, ty) + 1e-9
        nx, ny = -ty / n, tx / n
        offs = np.arange(-1000, 1001, 100.0)  # cm
        cs = np.stack([samp(x + nx * o, y + ny * o) for o in offs], 1)  # [N, 21]
        crossfall = np.abs(cs[:, -1] - cs[:, 0]) / 20.0
        # flattest 7 m window
        rough = np.stack([np.abs(np.diff(cs[:, k:k + 8], axis=1)).sum(1) for k in range(len(offs) - 7)], 1)
        best = np.argmin(rough, 1) + 3.5
        bench_off = (best - 10) * 1.0  # metres, + = left of travel direction
        d = z - lz
        d = d[~bad]
        if d.size < 3:
            continue
        hill = (crossfall > 0.08) & ~bad
        rec = {"id": r["id"], "name": r.get("name"), "length_m": round(L / 100), "n": int(d.size),
               "mean_road_minus_lidar_m": round(float(d.mean()), 2), "rms_m": round(float(np.sqrt((d ** 2).mean())), 2),
               "p95_abs_m": round(float(np.percentile(np.abs(d), 95)), 2), "max_abs_m": round(float(np.abs(d).max()), 2),
               "pct_len_gt_0.5m": round(float((np.abs(d) > THRESH).mean() * 100), 1),
               "worst_at_cm": [round(float(x[~bad][np.argmax(np.abs(d))])), round(float(y[~bad][np.argmax(np.abs(d))]))],
               "hillside_samples": int(hill.sum()),
               "hillside_bench_offset_median_m": round(float(np.median(bench_off[hill])), 2) if hill.sum() > 10 else None}
        res.append(rec)
    res.sort(key=lambda r: -r["p95_abs_m"])
    flagged = [r for r in res if r["p95_abs_m"] > THRESH]
    allx = {"threshold_m": THRESH, "roads_checked": len(res), "roads_flagged_p95_gt_threshold": len(flagged),
            "note": "road Z = roads_engineered.json design centreline; LiDAR = bare-earth DEM (2 m). Positive = road above ground. "
                    "hillside_bench_offset = lateral position of the flattest 7 m bench in the LiDAR cross-section relative "
                    "to the centreline (+ = left of digitised direction), median over samples with > 8 % cross-fall; "
                    "|offset| > ~2 m suggests horizontal misalignment of centreline vs ground.",
            "roads": res}
    (WORK / "road_profile_vs_lidar.json").write_text(json.dumps(allx, indent=1))
    lines = ["| road | id | length m | mean road-LiDAR m | RMS m | p95 abs m | max abs m | % length > 0.5 m | bench offset m |", "|---|---|---|---|---|---|---|---|---|"]
    for r in flagged:
        lines.append(f"| {r['name']} | {r['id']} | {r['length_m']} | {r['mean_road_minus_lidar_m']} | {r['rms_m']} | {r['p95_abs_m']} | {r['max_abs_m']} | {r['pct_len_gt_0.5m']} | {r['hillside_bench_offset_median_m']} |")
    (WORK / "road_profile_vs_lidar.md").write_text("\n".join(lines) + "\n")
    allp = np.concatenate([[r["mean_road_minus_lidar_m"]] for r in res])
    log(f"{len(res)} roads, {len(flagged)} flagged; median of road means {np.median(allp):.2f} m")


if __name__ == "__main__":
    main(*(sys.argv[1:2]))
