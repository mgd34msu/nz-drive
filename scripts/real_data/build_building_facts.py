#!/usr/bin/env python3
"""Per-building facts for every OSM building footprint in the project's own OSM cache
(data/cache/osm/queenstown_env.json), keyed by OSM way id.

From LiDAR (1 m DEM + DSM, same survey per pixel), the 1 m summer aerial mosaic, QLDC/LINZ parcels and
building outlines:
  ground_z_m            median bare-earth elevation inside the footprint (NZVD2016 m; game Z_cm = 100 * value)
  ground_min_m/max_m    min / max bare earth inside the footprint (sloping sites)
  ridge_h_m             98th percentile of (DSM - ground) inside the footprint = highest roof point above ground
  median_roof_h_m       median of (DSM - ground) over roof pixels
  eave_h_m              lower roof edge: 30th percentile of (DSM - ground) on the footprint's inner ring 1-3 m in from the outline
  roof_form             flat | mono_pitch | gable | hip | complex | unknown_small | no_lidar | not_in_lidar
  ridge_bearing_deg     compass bearing (0..180, clockwise from true north) of the ridge, for gable/hip/mono_pitch(the slope's
                        contour direction); ridge_yaw_deg is the same as an Unreal yaw (degrees from +X towards +Y)
  storeys_est           storeys implied by the eave height (flat roofs: by median height)
  roof_rgb_median       median sRGB (0..255) of roof pixels, shadows and overhanging vegetation excluded; roof_rgb_px = pixels used
  roof_rgb_source       aerial source of those pixels (2026_0.1m summer or 2017-2019_0.3m fill)
  parcel_id, address    QLDC/LINZ title parcel containing the footprint centroid
  frontage              road-frontage edge of that parcel (Unreal cm polyline) and its street, if within 30 m of a road
  linz_building_id, qldc_bldgheight_m, qldc_eaveheight_m, qldc_roofform   matched LINZ outline / QLDC Buildings_3D (reference only)
  lidar_survey          1 = Queenstown 2021, 2 = Queenstown 2016, 3 = Otago 2016
Light job (< 2 GB): run via scripts/real_data/light.sh.
"""
from __future__ import annotations

import csv
import json
import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import rasterio
from PIL import Image
from rasterio.features import rasterize
from rasterio.windows import Window
from scipy.ndimage import binary_erosion, gaussian_filter
import shapely
from shapely.geometry import Polygon, shape, mapping
from shapely.strtree import STRtree

from common import REPO, REAL, CACHE, HX, HY, grid, latlon_to_game_cm

OUT = REAL / "buildings"
OUT.mkdir(parents=True, exist_ok=True)
LID = CACHE / "lidar"


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def footprints():
    env = json.loads((REPO / "data/cache/osm/queenstown_env.json").read_text())
    out = []
    for e in env["elements"]:
        t = e.get("tags", {})
        if "building" not in t or len(e.get("geometry", [])) < 4:
            continue
        xs, ys = latlon_to_game_cm(np.array([p["lat"] for p in e["geometry"]]), np.array([p["lon"] for p in e["geometry"]]))
        try:
            poly = Polygon(np.c_[xs, ys]).buffer(0)
        except Exception:  # noqa
            continue
        if poly.is_empty or poly.area < 4e4:   # < 4 m2
            continue
        out.append((e["id"], t, poly))
    return out


def roof_form(dsm, mask, axis_deg):
    """Classify the roof from the DSM aspect distribution relative to the building's long axis.
    dsm: window (m), mask: eroded footprint mask. axis_deg: long-axis direction in image coordinates
    (atan2(drow, dcol), degrees). Returns (form, ridge_dir_deg_image or None, info)."""
    n = int(mask.sum())
    if n < 12:
        return "unknown_small", None, {}
    # robust single-plane test first (flat roofs with parapets / plant, and mono-pitch roofs)
    rr, cc = np.nonzero(mask)
    zz = dsm[rr, cc]
    Amat = np.c_[cc, rr, np.ones_like(cc)].astype(float)
    coef, *_ = np.linalg.lstsq(Amat, zz, rcond=None)
    res = np.abs(zz - Amat @ coef)
    keep = res <= np.percentile(res, 80)
    coef, *_ = np.linalg.lstsq(Amat[keep], zz[keep], rcond=None)
    res = np.abs(zz - Amat @ coef)
    p80 = float(np.percentile(res, 80))
    pslope = math.degrees(math.atan(math.hypot(coef[0], coef[1])))
    if pslope < 6 and p80 < 0.4:
        return "flat", None, {"plane_slope_deg": round(pslope, 1), "plane_resid_p80_m": round(p80, 2)}
    if pslope >= 6 and p80 < 0.25:
        down = math.degrees(math.atan2(-coef[1], -coef[0]))
        return "mono_pitch", down + 90, {"plane_slope_deg": round(pslope, 1), "plane_resid_p80_m": round(p80, 2)}
    z = gaussian_filter(dsm, 0.6)
    gr, gc = np.gradient(z)            # per metre (1 m pixels): d/drow (south), d/dcol (east)
    slope = np.degrees(np.arctan(np.hypot(gr, gc)))[mask]
    # downslope direction in image coords
    asp = np.degrees(np.arctan2(-gr, -gc))[mask]
    sl = (slope > 9) & (slope < 60)
    frac_sloped = float(sl.mean())
    if frac_sloped < 0.3:
        return "flat", None, {"sloped_frac": round(frac_sloped, 2)}
    rel = (asp[sl] - axis_deg) % 360          # 0 = downslope along the long axis
    bins = np.zeros(4)
    for k, c in enumerate((0, 90, 180, 270)):
        d = np.abs(((rel - c) + 180) % 360 - 180)
        bins[k] = (d < 45).sum()
    share = bins / bins.sum()
    order = np.argsort(-share)
    info = {"sloped_frac": round(frac_sloped, 2), "aspect_share_axis_0_90_180_270": [round(float(x), 2) for x in share]}
    if share[order[0]] > 0.72:
        # single plane: contour (ridge-parallel) direction is perpendicular to the downslope direction
        down = axis_deg + (0, 90, 180, 270)[order[0]]
        return "mono_pitch", down + 90, info
    pair_long = share[1] + share[3]   # downslope across the long axis -> ridge along the long axis
    pair_short = share[0] + share[2]
    if pair_long > 0.78 and min(share[1], share[3]) > 0.2:
        return "gable", axis_deg, info
    if pair_short > 0.78 and min(share[0], share[2]) > 0.2:
        return "gable", axis_deg + 90, info
    if (share > 0.1).sum() == 4 and pair_long > 0.45:
        return "hip", axis_deg, info
    if (share > 0.1).sum() == 4:
        return "hip", axis_deg + 90, info
    return "complex", None, info


def img_deg_to_bearing(d):
    """Image direction (atan2(drow, dcol) in degrees; rows = south) -> compass bearing 0..180 of an undirected line."""
    # east = 0 deg image -> bearing 90; south = 90 deg image -> bearing 180
    return (90.0 + d) % 180.0


def main():
    W, H, tr = grid(1.0)
    dx, dy = 2 * HX / W, 2 * HY / H
    dem = np.load(LID / "lidar_dem_1m.npy", mmap_mode="r")
    dsm = np.load(LID / "lidar_dsm_1m.npy", mmap_mode="r")
    srcs = np.load(LID / "lidar_src_1m.npy", mmap_mode="r")
    src4 = np.array(Image.open(REAL / "aerial/aerial_source_4m.png"))
    aer = rasterio.open(REAL / "aerial/aerial_1m.tif")

    fps = footprints()
    log(f"{len(fps)} OSM building footprints")

    # parcels (title parcels) and frontages
    pf = json.loads((REAL / "vectors/qldc/parcels_all_game.geojson").read_text())["features"]
    parcels, pprops = [], []
    for f in pf:
        p = f["properties"]
        if p.get("topology_type") != "Primary" or p.get("parcel_intent") in ("Road", "Hydro") or not f.get("geometry"):
            continue
        try:
            parcels.append(shapely.force_2d(shape(f["geometry"]))); pprops.append(p)
        except Exception:  # noqa
            pass
    del pf
    ptree = STRtree(parcels)
    fronts = {}
    ff = REAL / "corridor/parcel_frontages.geojson"
    if ff.exists():
        for f in json.loads(ff.read_text())["features"]:
            fronts.setdefault(f["properties"]["parcel_id"], []).append(f)
    # LINZ outlines + QLDC Buildings_3D attributes (reference)
    lo = json.loads((REAL / "vectors/qldc/building_outlines_game.geojson").read_text())["features"]
    lpolys, lids = [], []
    for f in lo:
        if f.get("geometry"):
            try:
                lpolys.append(shapely.force_2d(shape(f["geometry"]))); lids.append(f["properties"].get("building_id"))
            except Exception:  # noqa
                pass
    del lo
    ltree = STRtree(lpolys)
    b3 = {}
    bf = REAL / "vectors/qldc/buildings_3d_attributes_4326.geojson"
    if bf.exists():
        for f in json.loads(bf.read_text())["features"]:
            p = f["properties"]
            if p.get("building_id") is not None:
                b3[p["building_id"]] = p

    res = {}
    cnt = {"footprints": len(fps), "with_lidar": 0, "not_in_lidar": 0, "with_parcel": 0, "with_frontage": 0,
           "with_linz_match": 0, "with_roof_colour": 0}
    forms = {}
    for n, (oid, tags, poly) in enumerate(fps):
        x0, y0, x1, y1 = poly.bounds
        c0 = max(0, int((x0 + HX) / dx) - 3); c1 = min(W, int((x1 + HX) / dx) + 4)
        r0 = max(0, int((y0 + HY) / dy) - 3); r1 = min(H, int((y1 + HY) / dy) + 4)
        if c1 - c0 < 2 or r1 - r0 < 2:
            continue
        from affine import Affine
        wt = Affine(dx, 0, -HX + c0 * dx, 0, dy, -HY + r0 * dy)  # game cm, rows +Y
        m = rasterize([(mapping(poly), 1)], out_shape=(r1 - r0, c1 - c0), transform=wt, fill=0, dtype="uint8").astype(bool)
        if m.sum() == 0:
            m = rasterize([(mapping(poly), 1)], out_shape=(r1 - r0, c1 - c0), transform=wt, fill=0, dtype="uint8",
                          all_touched=True).astype(bool)
        inner = binary_erosion(m, iterations=1) if m.sum() > 20 else m
        e1 = binary_erosion(m, iterations=1)
        ring = e1 & ~binary_erosion(m, iterations=3)       # inner ring, skipping the partly-outside edge pixels
        if ring.sum() < 4:
            ring = m & ~binary_erosion(m, iterations=2)
        z_dem = np.asarray(dem[r0:r1, c0:c1]); z_dsm = np.asarray(dsm[r0:r1, c0:c1])
        valid = np.isfinite(z_dem) & np.isfinite(z_dsm)
        rec = {"osm_id": oid, "building_tag": tags.get("building"), "name": tags.get("name"),
               "levels_tag": tags.get("building:levels"), "height_tag": tags.get("height"),
               "footprint_m2": round(poly.area / 1e4, 1),
               "centroid_cm": [round(poly.centroid.x), round(poly.centroid.y)]}
        cov = float((valid & m).sum() / max(1, m.sum()))
        if cov >= 0.6:
            cnt["with_lidar"] += 1
            g = float(np.nanmedian(z_dem[m & valid]))
            h = (z_dsm - g)
            hin = h[inner & valid] if (inner & valid).sum() >= 4 else h[m & valid]
            ridge = float(np.percentile(hin, 98))
            med = float(np.median(hin[hin > 1.0])) if (hin > 1.0).sum() >= 3 else float(np.median(hin))
            eave = float(np.percentile(h[ring & valid], 30)) if (ring & valid).sum() >= 4 else med
            rec.update({"ground_z_m": round(g, 2), "ground_min_m": round(float(np.nanmin(z_dem[m & valid])), 2),
                        "ground_max_m": round(float(np.nanmax(z_dem[m & valid])), 2),
                        "ridge_h_m": round(ridge, 2), "median_roof_h_m": round(med, 2), "eave_h_m": round(max(0.0, eave), 2),
                        "lidar_cover": round(cov, 2), "lidar_survey": int(np.bincount(np.asarray(srcs[r0:r1, c0:c1])[m]).argmax())})
            if ridge < 1.8:
                form, rdir, info = "not_in_lidar", None, {}
                cnt["not_in_lidar"] += 1
                rec["storeys_est"] = None
            else:
                rect = poly.minimum_rotated_rectangle
                cx = np.array(rect.exterior.coords)[:4]
                e1, e2 = cx[1] - cx[0], cx[2] - cx[1]
                ax = e1 if np.linalg.norm(e1) >= np.linalg.norm(e2) else e2
                axis_deg = math.degrees(math.atan2(ax[1], ax[0]))   # game cm: rows follow +Y, so same as image
                zz = np.where(valid, z_dsm, g)
                form, rdir, info = roof_form(zz, inner & valid & (h > 1.0), axis_deg)
                if form == "flat":
                    st = max(1, int(round((med - 0.6) / 3.3)))
                else:
                    st = max(1, int(round((max(eave, 2.4) + 0.3) / 3.0)))
                rec["storeys_est"] = st
                rec.update(info)
            rec["roof_form"] = form
            forms[form] = forms.get(form, 0) + 1
            if rdir is not None:
                rec["ridge_bearing_deg"] = round(img_deg_to_bearing(rdir), 1)
                rec["ridge_yaw_deg"] = round(rdir % 180.0, 1)
        else:
            rec["roof_form"] = "no_lidar"
            forms["no_lidar"] = forms.get("no_lidar", 0) + 1
        # roof colour (2026 summer pixels preferred), shadows and vegetation excluded
        rgb = aer.read(window=Window(c0, r0, c1 - c0, r1 - r0)).astype(np.float32)
        px = rgb[:, inner if inner.sum() >= 4 else m]
        if px.shape[1] >= 4:
            lum = px.mean(0)
            exg = (2 * px[1] - px[0] - px[2]) / (px.sum(0) + 1e-3)
            keep = (lum >= 0.6 * np.median(lum)) & (exg < 0.08)
            if keep.sum() >= 3:
                rec["roof_rgb_median"] = [int(v) for v in np.median(px[:, keep], axis=1)]
                rec["roof_rgb_px"] = int(keep.sum())
                s4 = src4[min(src4.shape[0] - 1, (r0 + r1) // 8), min(src4.shape[1] - 1, (c0 + c1) // 8)]
                rec["roof_rgb_source"] = {1: "queenstown_2026_0.1m (Feb-Mar 2026)", 2: "otago_2017-2019_0.3m (colour-matched fill)"}.get(int(s4), "none")
                cnt["with_roof_colour"] += 1
        # parcel
        cpt = poly.representative_point()
        hits = ptree.query(cpt, predicate="within")
        if len(hits):
            j = int(hits[np.argmin([parcels[i].area for i in hits])])
            p = pprops[j]
            rec.update({"parcel_id": p.get("id"), "parcel_appellation": p.get("appellation"), "address": p.get("PHYSADDRESS"),
                        "parcel_area_m2": round(parcels[j].area / 1e4, 1), "parcel_land_use": p.get("LANDUSEDESCRIPTION")})
            cnt["with_parcel"] += 1
            fr = fronts.get(p.get("id"))
            if fr:
                rec["frontage"] = [{"street": f["properties"]["street"], "len_m": f["properties"]["frontage_len_m"],
                                    "d_street_edge_m": f["properties"]["d_street_edge_m"],
                                    "line_cm": [[round(c[0]), round(c[1])] for c in (f["geometry"]["coordinates"]
                                                if f["geometry"]["type"] == "LineString" else
                                                [cc for part in f["geometry"]["coordinates"] for cc in part])]} for f in fr]
                cnt["with_frontage"] += 1
        # LINZ outline / QLDC 3D reference
        lh = ltree.query(poly, predicate="intersects")
        if len(lh):
            ov = [(poly.intersection(lpolys[i]).area / max(poly.area, lpolys[i].area), i) for i in lh]
            best, bi = max(ov)
            if best > 0.5:
                bid = lids[bi]
                rec["linz_building_id"] = bid
                rec["linz_overlap"] = round(best, 2)
                q = b3.get(bid)
                if q:
                    rec.update({"qldc_bldgheight_m": q.get("bldgheight"), "qldc_eaveheight_m": q.get("eaveheight"),
                                "qldc_roofform": q.get("roofform"), "qldc_roofdir": q.get("roofdir")})
                cnt["with_linz_match"] += 1
        res[str(oid)] = rec
        if n % 2000 == 0:
            log(f"  {n}/{len(fps)}")
    aer.close()

    # validation against QLDC Buildings_3D where both exist
    dh = [r["ridge_h_m"] - float(r["qldc_bldgheight_m"]) for r in res.values()
          if r.get("ridge_h_m") is not None and r.get("qldc_bldgheight_m") and r.get("roof_form") not in ("not_in_lidar",)]
    from collections import Counter
    fm = Counter((r.get("roof_form"), str(r.get("qldc_roofform")).lower()) for r in res.values() if r.get("qldc_roofform"))
    out = {
        "units": {"lengths_heights": "metres", "elevations": "metres NZVD2016 (game Z_cm = 100 x value; see MANIFEST.md)",
                  "coordinates": "Unreal world cm (X east, Y south)", "bearings": "degrees clockwise from true north",
                  "yaw": "Unreal yaw degrees (0 = +X east, 90 = +Y south)", "colour": "sRGB 0..255"},
        "sources": {"footprints": "data/cache/osm/queenstown_env.json (project OSM cache, ODbL)",
                    "lidar": "LINZ Queenstown LiDAR 1m DEM/DSM 2021 (2016 where 2021 absent), CC BY 4.0",
                    "imagery": "LINZ Queenstown 0.1m Urban Aerial Photos 2026 (1 m analysis mosaic), CC BY 4.0",
                    "parcels": "QLDC All Parcels All Properties (LINZ parcels + QLDC property data), CC BY 4.0",
                    "reference": "QLDC Current_Building_Outlines (LINZ NZ Building Outlines) and Buildings_3D attributes (licence not stated)"},
        "coverage": cnt, "roof_forms": forms,
        "validation_ridge_minus_qldc_bldgheight_m": {"n": len(dh), "median": round(float(np.median(dh)), 2) if dh else None,
                                                     "p05": round(float(np.percentile(dh, 5)), 2) if dh else None,
                                                     "p95": round(float(np.percentile(dh, 95)), 2) if dh else None},
        "roof_form_vs_qldc_roofform_counts": {f"{a} | {b}": v for (a, b), v in fm.most_common(40)},
        "buildings": res}
    (OUT / "building_facts.json").write_text(json.dumps(out))
    cols = ["osm_id", "footprint_m2", "ground_z_m", "eave_h_m", "ridge_h_m", "median_roof_h_m", "roof_form",
            "ridge_bearing_deg", "ridge_yaw_deg", "storeys_est", "roof_rgb_median", "parcel_id", "address", "lidar_survey"]
    with open(OUT / "building_facts.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in res.values():
            w.writerow([r.get(c) if c != "roof_rgb_median" else ("#%02x%02x%02x" % tuple(r[c]) if r.get(c) else "") for c in cols])
    log(json.dumps(cnt), json.dumps(forms))
    log(json.dumps(out["validation_ridge_minus_qldc_bldgheight_m"]))


if __name__ == "__main__":
    main()
