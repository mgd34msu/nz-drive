#!/usr/bin/env python3
"""Bake property grading (house pads, driveways) from the lots agent into the carved 2 m heightmap.

Input  ue5/NZDrive/Content/NZData/lot_grading.json, written by the lots agent:
  {"lots": [{"parcel_id": "...",
             "pads": [{"polygon_cm": [[x, y], ...], "z_cm": 34512.0}             # flat pad
                      | {"polygon_cm": [...], "plane": [z0_cm, dzdx, dzdy, x0_cm, y0_cm]}],   # sloping pad
             "driveways": [{"polygon_cm": [...], "profile_cm": [[x, y, z], ...]}],          # z interpolated along it
             "parcel_polygon_cm": [[x, y], ...],          # batters stay inside it (else: retaining wall, lots agent's mesh)
             "batter_slope": 0.5}]}                       # rise/run of the cut/fill batter, default 1:2
Order: base terrain -> roads carve -> this. Road corridors (road_corridor.geojson no_growth_union) and water are never
touched. Conflicts (a batter that would leave the parcel by more than 0.3 m of height) are written to
data/work/geography/lot_grading_report.json for the lots agent.
Usage: apply_lot_grading.py --height <carved.png> --out <graded.png> [--manifest map_manifest_terrain2m.json]
Memory: one uint16 copy of the grid + per-lot windows (~0.5 GB at 2 m).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from geo_common import WORK, TER, NZDATA, HX, HY, log


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--height", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--manifest", default=str(NZDATA / "map_manifest_terrain2m.json"))
    ap.add_argument("--lots", default=str(NZDATA / "lot_grading.json"))
    a = ap.parse_args()
    m = json.loads(Path(a.manifest).read_text())
    sx, sy, sz, oz = m["landscape_scale_x"], m["landscape_scale_y"], m["landscape_scale_z"], m["landscape_origin_z_cm"]
    u16 = np.array(Image.open(a.height), dtype=np.uint16)
    H, W = u16.shape
    lots = json.loads(Path(a.lots).read_text())["lots"]
    from rasterio.features import rasterize
    from affine import Affine
    from shapely.geometry import Polygon, shape
    nog = [shape(f["geometry"]) for f in json.loads((NZDATA / "road_corridor.geojson").read_text())["features"]
           if f["properties"].get("band") == "no_growth_union"]
    wc = TER / "water_class_2m.png"
    water = np.array(Image.open(wc)) > 0 if wc.exists() else None
    report = []
    for lot in lots:
        polys = [(Polygon(p["polygon_cm"]), p) for p in lot.get("pads", [])] + [(Polygon(d["polygon_cm"]), d) for d in lot.get("driveways", [])]
        if not polys:
            continue
        parcel = Polygon(lot["parcel_polygon_cm"]) if lot.get("parcel_polygon_cm") else None
        allb = (parcel or polys[0][0]).buffer(1500).bounds
        c0 = max(0, int((allb[0] + HX) / sx)); c1 = min(W, int((allb[2] + HX) / sx) + 2)
        r0 = max(0, int((allb[1] + HY) / sy)); r1 = min(H, int((allb[3] + HY) / sy) + 2)
        tr = Affine(sx, 0, -HX - sx / 2 + c0 * sx, 0, sy, -HY - sy / 2 + r0 * sy)
        shp = (r1 - r0, c1 - c0)
        z = oz + (u16[r0:r1, c0:c1].astype(np.float64) - 32768) * sz / 128
        X = -HX + np.arange(c0, c1) * sx; Y = -HY + np.arange(r0, r1) * sy
        XX, YY = np.meshgrid(X, Y)
        target = np.full(shp, np.nan)
        for g, p in polys:
            mk = rasterize([(g, 1)], out_shape=shp, transform=tr, fill=0, dtype="uint8").astype(bool)
            if "z_cm" in p:
                target[mk] = p["z_cm"]
            elif "plane" in p:
                z0, gx, gy, x0, y0 = p["plane"]
                target[mk] = (z0 + gx * (XX - x0) + gy * (YY - y0))[mk]
            elif "profile_cm" in p:
                pr = np.array(p["profile_cm"], float)
                s = np.r_[0, np.cumsum(np.hypot(np.diff(pr[:, 0]), np.diff(pr[:, 1])))]
                # project each cell onto the profile polyline (nearest vertex chainage, adequate at 2 m)
                d = np.hypot(XX[mk][:, None] - pr[None, :, 0], YY[mk][:, None] - pr[None, :, 1])
                target[mk] = pr[np.argmin(d, 1), 2]
        has = np.isfinite(target)
        if not has.any():
            continue
        # batters: blend from target to existing ground with slope limit
        dist, idx = ndi.distance_transform_edt(~has, return_indices=True)
        tz = target[idx[0], idx[1]]
        run_cm = dist * (sx + sy) / 2
        slope = float(lot.get("batter_slope", 0.5))
        lim = run_cm * slope
        newz = np.where(has, target, np.clip(z, tz - lim, tz + lim))
        keep = np.zeros(shp, bool)
        if nog:
            keep |= rasterize([(g, 1) for g in nog], out_shape=shp, transform=tr, fill=0, dtype="uint8").astype(bool)
        if water is not None:
            keep |= water[r0:r1, c0:c1]
        if parcel is not None:
            inside = rasterize([(parcel, 1)], out_shape=shp, transform=tr, fill=0, dtype="uint8").astype(bool)
            spill = (~inside) & (np.abs(newz - z) > 30)
            if spill.any():
                report.append({"parcel_id": lot.get("parcel_id"), "issue": "batter leaves parcel", "cells": int(spill.sum()),
                               "max_step_cm": round(float(np.abs(newz - z)[spill].max()), 1)})
            newz = np.where(inside, newz, z)
        newz = np.where(keep, z, newz)
        u16[r0:r1, c0:c1] = np.clip(np.round((newz - oz) * 128 / sz + 32768), 0, 65535).astype(np.uint16)
    Image.fromarray(u16).save(a.out)
    (WORK / "lot_grading_report.json").write_text(json.dumps(report, indent=1))
    log(f"graded {len(lots)} lots, {len(report)} conflicts -> {a.out}")


if __name__ == "__main__":
    main()
