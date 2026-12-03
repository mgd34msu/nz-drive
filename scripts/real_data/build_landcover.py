#!/usr/bin/env python3
"""Product 4: 2 m land-cover raster over the game extent.

Evidence combined per 2 m pixel (in priority order, later rules override earlier ones):
  1. slope/altitude rules from elevation (LiDAR 1 m DEM where present, game heightmap elsewhere)
  2. aerial colour (1 m mosaic averaged to 2 m): excess-green, brightness, saturation, redness
  3. canopy height (LiDAR CHM, 2 m max) and canopy-derived tree types (trees.csv)
  4. OpenStreetMap areas (water, landuse, leisure, natural, aeroway, parking, buildings)
  5. QLDC parks layers (grass, sports areas, gardens), QLDC district-plan zones (urban vs rural),
     project roads (roads_ue5.json, true width), building footprints (OSM + LINZ/QLDC outlines)

Outputs (data/real/landcover/):
  landcover_2m.png         uint8 class id, 9447 x 6123, game grid
  landcover_2m.tif         same as GeoTIFF (game-grid CRS)
  landcover_legend.json    id -> name, preview RGB, description
  landcover_stats.json     area per class
  landcover_preview_4k.png colour preview (also qa/c_landcover_full_4k.png via render_qa.py)
  landcover_colour_stats.json  median sRGB per class (summer 2026 imagery, shadows excluded), all and within 30 m of a road
Heavy job (peak ~2.4 GB): NZ_MIN_AVAIL_GB=6 scripts/ue_lock.sh .venv/bin/python scripts/real_data/build_landcover.py
"""
from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.features import rasterize
from scipy.ndimage import (maximum_filter, uniform_filter, binary_opening, binary_closing, median_filter,
                           distance_transform_edt, map_coordinates)
from shapely.geometry import shape, LineString, mapping

from common import REAL, REPO, NZDATA, WORK, HX, HY, grid, latlon_to_game_cm
import shapely
import shapely.affinity
from rasterio.windows import Window
from rasterops import write_geotiff

OUT = REAL / "landcover"
OUT.mkdir(parents=True, exist_ok=True)

CLASSES = [
    (1, "grazed_pasture", (88, 170, 60), "green grazed or irrigated pasture / paddock grass"),
    (2, "lawn_sports_turf", (150, 230, 110), "mown lawn, parks, sports fields, golf fairways (urban zones / park layers)"),
    (3, "tussock_dry_grassland", (214, 186, 110), "tussock and dry brown/golden grassland, unirrigated paddocks"),
    (4, "scrub", (140, 120, 60), "shrubs and scrub 0.8-4 m (matagouri, briar, broom, kanuka, garden shrubs)"),
    (5, "conifer_forest", (20, 70, 40), "conifer canopy > 4 m (Douglas fir, pines, larch, wilding conifers)"),
    (6, "broadleaf_willow", (60, 140, 120), "broadleaf / deciduous canopy > 4 m incl. willows and poplars"),
    (7, "bare_rock", (120, 110, 115), "bedrock outcrop and cliffs (schist)"),
    (8, "scree", (175, 165, 160), "loose rock debris slopes"),
    (9, "gravel_riverbed_beach", (225, 220, 200), "bare gravel bars, braided riverbed, lake beaches"),
    (10, "water", (40, 90, 200), "lakes, rivers, ponds"),
    (11, "snow", (255, 255, 255), "snow and ice at capture time"),
    (12, "sealed_surface", (60, 60, 60), "roads, car parks, driveways, runway, paved areas"),
    (13, "building", (220, 40, 40), "building footprints"),
]
URBAN_ZONE_WORDS = ("residential", "town centre", "business", "mixed use", "commercial", "industrial", "airport", "civic",
                    "shopping", "three parks", "community purposes",
                    "visitor accommodation", "local shopping", "special character", "township", "jacks point",
                    "remarkables park", "frankton", "five mile", "shotover country", "settlement", "urban")


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def eqc(g):
    def conv(c):
        if c and isinstance(c[0], (int, float)):
            return [c[0] / 100.0, -c[1] / 100.0]
        return [conv(cc) for cc in c]
    if g["type"] == "GeometryCollection":
        return {"type": "GeometryCollection", "geometries": [eqc(x) for x in g["geometries"]]}
    return {"type": g["type"], "coordinates": conv(g["coordinates"])}


def burn(shapes, H, W, tr):
    shapes = [s for s in shapes if s[0] is not None]
    if not shapes:
        return np.zeros((H, W), bool)
    return rasterize(shapes, out_shape=(H, W), transform=tr, fill=0, dtype="uint8").astype(bool)


def load_geojson(p):
    p = Path(p)
    return json.loads(p.read_text())["features"] if p.exists() else []


def classify_strip(dem, slope_s, lidar_w, R, G, B, chm, tt, M):
    """Rules for one strip. All inputs 2-D arrays of the strip; M = dict of vector masks for the strip."""
    S = R + G + B + 1e-3
    bright = S / 3
    exg = (2 * G - R - B) / S
    red = (R - B) / S
    mx, mn = np.maximum(np.maximum(R, G), B), np.minimum(np.minimum(R, G), B)
    sat = (mx - mn) / (mx + 1e-3)
    tex = np.sqrt(np.maximum(uniform_filter(bright ** 2, 5) - uniform_filter(bright, 5) ** 2, 0))
    no_img = bright < 1.0
    lc = np.full(dem.shape, 3, np.uint8)
    # 1. slope / altitude prior
    lc[(dem < 900) & (slope_s < 12)] = 1
    lc[(dem > 1500) & (slope_s >= 32)] = 8
    lc[(dem > 1300) & (slope_s >= 42)] = 7
    lc[(dem > 1900) & (slope_s >= 25)] = 7
    lc[slope_s >= 50] = 7
    # 2. imagery colour
    img = ~no_img
    greenish = img & (exg > 0.035)
    golden = img & (exg <= 0.035) & (red > 0.04)
    grey = img & (sat < 0.14) & (np.abs(exg) < 0.04)
    lc[img & golden] = 3
    # green grass is grazed/irrigated pasture only on the valley floors and gentle lower slopes; higher up the green
    # is tussock / herbfield / unimproved grassland
    lc[img & greenish & (dem < 650) & (slope_s < 25)] = 1
    lc[img & greenish & ~((dem < 650) & (slope_s < 25))] = 3
    lc[img & ~greenish & ~golden] = 3
    # basin floor: straw-gold unirrigated paddocks are still pasture (STYLE_GUIDE 5.1); tussock / dry grassland only
    # on hill faces (>= 12 deg) and at altitude
    lc[img & (lc == 3) & (dem < 650) & (slope_s < 12)] = 1
    lc[img & ~lidar_w & (exg > 0.0) & (bright < 70) & (tex > 9) & (slope_s > 8)] = 4
    rocky = grey & (bright > 70)
    lc[rocky & (slope_s >= 38)] = 7
    lc[rocky & (slope_s >= 22) & (slope_s < 38)] = 8
    lc[rocky & (slope_s < 22) & (dem > 900)] = 8
    lc[grey & (bright > 60) & (bright <= 70) & (slope_s >= 30) & (dem > 1000)] = 7
    lc[img & (bright < 55) & (slope_s >= 40) & (sat < 0.2)] = 7
    lc[grey & (bright > 120) & (slope_s < 8) & (dem < 450)] = 9
    lc[img & (bright > 215) & (sat < 0.10) & (dem > 1200)] = 11
    # 3. canopy (LiDAR)
    # LiDAR shrubs must also look vegetated (rough rock and boulders give spurious 1-3 m DSM-DEM differences)
    shrub = lidar_w & (chm >= 0.8) & (chm < 4.0) & (exg > 0.0) & ~(grey & (bright > 70)) & ((dem < 1300) | (exg > 0.03))
    tall = lidar_w & (chm >= 4.0)
    lc[shrub] = 4
    lc[tall] = 6
    lc[tall & (tt == 1)] = 5
    lc[tall & (tt == 0) & (bright < 60) & (exg < 0.08)] = 5
    lc[lidar_w & (chm < 0.8) & (lc == 4)] = 3
    lc[~lidar_w & M["osm_wood"] & img & (bright < 80)] = 5
    # 4. OSM / council semantics
    lc[M["osm_pasture"] & ~tall & ~shrub & (lc == 3) & (exg > 0.0)] = 1
    lc[M["osm_scrub"] & (lc == 3) & ~lidar_w] = 4
    lc[M["osm_scree"] & ~tall] = 8
    lc[M["osm_rock"] & ~tall & (lc != 8)] = 7
    lc[M["osm_gravel"] & ~tall & ~M["water"]] = 9
    lc[M["osm_glacier"]] = 11
    # in towns and parks, grass is mown lawn whether green or summer-brown
    lawn = (M["osm_lawn"] | M["park_grass"] | (M["urban"] & ~M["park_garden"])) & ((lc == 1) | ((lc == 3) & (slope_s < 20)))
    lc[lawn] = 2
    lc[M["park_grass"] & ~tall & ~shrub & img & (exg > -0.01)] = 2
    lc[M["urban"] & grey & (bright > 60) & ~tall & ~shrub & (lc != 2)] = 12
    lc[M["osm_sealed"] | M["footpaths"]] = 12
    lc[M["roads"]] = 12
    lc[M["water"] & ~(grey & (bright > 135) & (slope_s < 8))] = 10
    # Lake Wakatipu where the OSM polygon is missing (Queenstown Bay): flat, at the lake surface (LiDAR 309.35 m)
    lc[M["wakatipu_west"] & (dem < 309.8) & (slope_s < 2) & ~M["building"] & ~(grey & (bright > 135))] = 10
    lc[M["building"]] = 13
    shadow = img & (bright < 0.55 * uniform_filter(bright, 31)) & (bright < 70)
    return lc, shadow


def main():
    W, H, tr = grid(2.0)
    log("vector masks")
    osm = load_geojson(REAL / "vectors/osm/osm_features_game.geojson")
    def osm_sel(pred):
        out = []
        for ft in osm:
            p = ft["properties"]
            if p.get("osm_kind") == "area" and pred(p):
                try:
                    out.append((eqc(ft["geometry"]), 1))
                except Exception:  # noqa
                    pass
        return burn(out, H, W, tr)
    M = {}
    M["water"] = osm_sel(lambda p: p.get("natural") == "water" or "water" in p or p.get("waterway") == "riverbank"
                         or p.get("landuse") == "reservoir")
    M["osm_lawn"] = osm_sel(lambda p: p.get("leisure") in ("park", "pitch", "golf_course", "garden", "playground", "common",
                                                           "recreation_ground", "sports_centre")
                            or p.get("landuse") in ("grass", "recreation_ground", "village_green", "cemetery")
                            or p.get("golf") in ("fairway", "green", "tee", "rough") or p.get("amenity") in ("school", "grave_yard")
                            or p.get("surface") == "grass")
    M["osm_pasture"] = osm_sel(lambda p: p.get("landuse") in ("meadow", "farmland", "orchard", "vineyard"))
    M["osm_gravel"] = osm_sel(lambda p: p.get("natural") in ("shingle", "beach", "sand") or p.get("landuse") == "quarry"
                              or p.get("golf") == "bunker")
    M["osm_scree"] = osm_sel(lambda p: p.get("natural") == "scree")
    M["osm_rock"] = osm_sel(lambda p: p.get("natural") == "bare_rock")
    M["osm_scrub"] = osm_sel(lambda p: p.get("natural") in ("scrub", "heath"))
    M["osm_wood"] = osm_sel(lambda p: p.get("natural") == "wood" or p.get("landuse") == "forest")
    M["osm_sealed"] = osm_sel(lambda p: p.get("amenity") in ("parking", "parking_space") or p.get("aeroway") in ("runway", "apron", "taxiway", "helipad")
                              or p.get("area:highway") is not None
                              or (p.get("surface") in ("asphalt", "paved", "concrete", "paving_stones")
                                  and (p.get("highway") or p.get("place") == "square" or p.get("amenity") or p.get("area:highway"))
                                  and not p.get("leisure") and not p.get("natural")))
    M["osm_glacier"] = osm_sel(lambda p: p.get("natural") == "glacier")
    del osm
    bshapes = []
    env = json.loads((REPO / "data/cache/osm/queenstown_env.json").read_text())
    for e in env["elements"]:
        if "building" in e.get("tags", {}) and len(e.get("geometry", [])) >= 4:
            xs, ys = latlon_to_game_cm(np.array([p["lat"] for p in e["geometry"]]), np.array([p["lon"] for p in e["geometry"]]))
            bshapes.append(({"type": "Polygon", "coordinates": [[[float(x) / 100, -float(y) / 100] for x, y in zip(xs, ys)]]}, 1))
    del env
    for ft in load_geojson(REAL / "vectors/qldc/building_outlines_game.geojson"):
        if ft.get("geometry"):
            bshapes.append((eqc(ft["geometry"]), 1))
    M["building"] = burn(bshapes, H, W, tr)
    del bshapes
    # roads: every way of the project's OSM road file at its game/default width (the roads agent builds them all)
    from roadframe import RoadFrame
    rf = RoadFrame()
    rshapes = [(mapping(shapely.affinity.scale(ln, 0.01, -0.01, origin=(0, 0)).buffer(w / 200.0)), 1) for ln, w in zip(rf.sl, rf.sw)]
    rshapes += [(mapping(shapely.affinity.scale(ln, 0.01, -0.01, origin=(0, 0)).buffer(w / 200.0)), 1) for ln, w in zip(rf.el, rf.ew)]
    M["roads"] = burn(rshapes, H, W, tr)
    q = REAL / "vectors/qldc"
    M["park_grass"] = burn([(eqc(f["geometry"]), 1) for n in ("park_grass", "sports_areas", "playground_areas")
                            for f in load_geojson(q / f"{n}_game.geojson") if f.get("geometry")], H, W, tr)
    M["park_garden"] = burn([(eqc(f["geometry"]), 1) for n in ("park_gardens", "community_planting")
                             for f in load_geojson(q / f"{n}_game.geojson") if f.get("geometry")], H, W, tr)
    # parking polygons are restriction zones; only actual parking / bus / loading areas are sealed
    ZDOM = json.loads((q / "zones_pdp_domain.json").read_text())
    M["footpaths"] = burn([(eqc(f["geometry"]), 1) for n in ("footpaths", "reserve_carparks_accessways", "parking_polygons")
                           for f in load_geojson(q / f"{n}_game.geojson") if f.get("geometry")
                           and not (n == "parking_polygons" and str(f["properties"].get("restriction_type") or "").startswith("No "))],
                          H, W, tr)
    M["urban"] = burn([(eqc(f["geometry"]), 1) for f in load_geojson(q / "zones_pdp_game.geojson")
                       if f.get("geometry") and any(w in ZDOM.get(str(f["properties"].get("Zone")), "").lower() for w in URBAN_ZONE_WORDS)],
                      H, W, tr)
    # the lake-level water rule only applies to Lake Wakatipu west of the Frankton Arm (Queenstown Bay); further east
    # the Kawarau / Shotover flats sit near the same level and must not be flooded
    M["wakatipu_west"] = np.zeros((H, W), bool)
    M["wakatipu_west"][:, : int((-600000.0 + HX) / (2 * HX / W))] = True
    log("tree types")
    tt = np.zeros((H, W), np.uint8)  # 1 conifer, 2 broadleaf/columnar
    from shapely.geometry import Point
    for typ, val in (("b", 2), ("conifer", 1)):
        # rasterise crown discs in batches so the shape list never holds more than 40 000 polygons
        def flush(shp):
            if shp:
                tt[burn(shp, H, W, tr)] = val
        shp = []
        with open(REAL / "vegetation/trees.csv") as f:
            for row in csv.DictReader(f):
                if row["type"] == "shrub" or (typ == "conifer") != (row["type"] == "conifer"):
                    continue
                shp.append((mapping(Point(float(row["x_cm"]) / 100, -float(row["y_cm"]) / 100).buffer(max(1.0, float(row["crown_diam_m"]) / 2), 4)), 1))
                if len(shp) >= 40000:
                    flush(shp); shp = []
        flush(shp)
        del shp
    # road distance at 4 m for colour statistics near the road
    log("road distance")
    rd4 = distance_transform_edt(~M["roads"][1::2, 1::2]) * 4.0
    log("classifying in strips")
    # elevation: LiDAR 1 m DEM (memory-mapped) where present, else the game heightmap (terrain products belong to
    # the geography agent; land cover only needs slope and altitude)
    from common import load_heightmap_m, SX, SY
    hm = load_heightmap_m()
    dem1 = np.load(REAL.parent / "real/cache/lidar/lidar_dem_1m.npy", mmap_mode="r")
    aer = rasterio.open(REAL / "aerial/aerial_1m.tif", overview_level=0)   # factor-2 overview = this 2 m grid
    assert aer.width == W and aer.height == H, (aer.width, aer.height, W, H)
    Xc = -HX + (np.arange(W) + 0.5) * (2 * HX / W)
    src4 = np.array(Image.open(REAL / "aerial/aerial_source_4m.png"))
    chm1 = np.load(WORK / "chm_1m.npy", mmap_mode="r")
    H1, W1 = chm1.shape
    cc1 = np.clip(((np.arange(W) + 0.5) * (2 * HX / W) / (2 * HX / W1) - 0.5).astype(int), 0, W1 - 2)
    lc = np.zeros((H, W), np.uint8)
    hist = np.zeros((14, 2, 3, 256), np.int64)   # class, [all, within 30 m of road], channel, value
    STRIP, MG = 512, 4
    for r0 in range(0, H, STRIP):
        r1 = min(H, r0 + STRIP)
        a0, a1 = max(0, r0 - MG), min(H, r1 + MG)
        Yc = -HY + (np.arange(a0, a1) + 0.5) * (2 * HY / H)
        JJ, II = np.meshgrid((Yc + HY) / SY, (Xc + HX) / SX, indexing="ij")
        hms = map_coordinates(hm, [JJ, II], order=1, mode="nearest")
        rr1d = np.clip(((np.arange(a0, a1) + 0.5) * (2 * HY / H) / (2 * HY / dem1.shape[0])).astype(int), 0, dem1.shape[0] - 1)
        cc1d = np.clip(((np.arange(W) + 0.5) * (2 * HX / W) / (2 * HX / dem1.shape[1])).astype(int), 0, dem1.shape[1] - 1)
        lid = np.asarray(dem1[rr1d[0]:rr1d[-1] + 1])[rr1d - rr1d[0]][:, cc1d]
        lidw = np.isfinite(lid)
        dem = np.where(lidw, lid, hms).astype(np.float32)
        gy, gx = np.gradient(dem, 2 * HY / 100 / H, 2 * HX / 100 / W)
        slope_s = uniform_filter(np.degrees(np.arctan(np.hypot(gx, gy))).astype(np.float32), 5)
        rgb = aer.read(window=Window(0, a0, W, a1 - a0)).astype(np.float32)
        rr1 = np.clip(((np.arange(a0, a1) + 0.5) * (2 * HY / H) / (2 * HY / H1) - 0.5).astype(int), 0, H1 - 2)
        lo, hi = rr1.min(), rr1.max() + 2
        blk = np.nan_to_num(np.asarray(chm1[lo:hi]), nan=0.0)
        blk = np.maximum(np.maximum(blk[:-1, :-1], blk[1:, :-1]), np.maximum(blk[:-1, 1:], blk[1:, 1:]))
        chm = blk[rr1 - lo][:, cc1]
        Ms = {k: v[a0:a1] for k, v in M.items()}
        lcs, shadow = classify_strip(dem, slope_s, lidw, rgb[0], rgb[1], rgb[2], chm, tt[a0:a1], Ms)
        k0 = r0 - a0
        lc[r0:r1] = lcs[k0:k0 + (r1 - r0)]
        # colour statistics: summer 2026 pixels only, shadows excluded
        sub = slice(k0, k0 + (r1 - r0))
        s4 = src4[np.minimum((np.arange(r0, r1)) // 2, src4.shape[0] - 1)][:, np.minimum(np.arange(W) // 2, src4.shape[1] - 1)]
        near = rd4[np.minimum(np.arange(r0, r1) // 2, rd4.shape[0] - 1)][:, np.minimum(np.arange(W) // 2, rd4.shape[1] - 1)] <= 30
        ok = (s4 == 1) & ~shadow[sub]
        cls = lcs[sub]
        for c in range(1, 14):
            for j, msk in ((0, ok & (cls == c)), (1, ok & (cls == c) & near)):
                if msk.any():
                    for ch in range(3):
                        hist[c, j, ch] += np.bincount(rgb[ch][sub][msk].astype(np.uint8), minlength=256)
        log(f"  strip {r0}")
    aer.close()
    del M, tt
    log("smoothing")
    nat = np.isin(lc, [1, 2, 3, 4, 7, 8])
    sm = median_filter(lc, size=3)
    lc = np.where(nat & np.isin(sm, [1, 2, 3, 4, 7, 8]), sm, lc).astype(np.uint8)
    del sm, nat
    Image.fromarray(lc).save(OUT / "landcover_2m.png")
    write_geotiff(OUT / "landcover_2m.tif", lc, tr, compress="deflate")
    leg = {"classes": [{"id": i, "name": n, "rgb": list(c), "description": d} for i, n, c, d in CLASSES],
           "nodata": 0, "resolution_m": 2.0, "note": "rgb here is the PREVIEW legend colour, not a material tint; "
                                                      "see landcover_colour_stats.json for measured tints"}
    (OUT / "landcover_legend.json").write_text(json.dumps(leg, indent=1))
    pal = np.zeros((256, 3), np.uint8)
    for i, n, c, d in CLASSES:
        pal[i] = c
    Image.fromarray(pal[lc]).resize((4096, int(round(4096 * H / W))), Image.NEAREST).save(OUT / "landcover_preview_4k.png")
    px_area = (2 * HX / 100 / W) * (2 * HY / 100 / H)
    cnt = np.bincount(lc.ravel(), minlength=14)
    stats = {n: {"km2": float(cnt[i] * px_area / 1e6), "pct": float(cnt[i] / lc.size * 100)} for i, n, c, d in CLASSES}
    (OUT / "landcover_stats.json").write_text(json.dumps(stats, indent=1))
    def med(h):
        c = np.cumsum(h)
        return int(np.searchsorted(c, c[-1] / 2)) if c[-1] else None
    def q(h, f):
        c = np.cumsum(h)
        return int(np.searchsorted(c, c[-1] * f)) if c[-1] else None
    col = {}
    for i, n, c, d in CLASSES:
        e = {}
        for j, tag in ((0, "all"), (1, "within_30m_of_road")):
            hh = hist[i, j]
            if hh[0].sum() == 0:
                continue
            e[tag] = {"median_srgb": [med(hh[k]) for k in range(3)], "p25_srgb": [q(hh[k], 0.25) for k in range(3)],
                      "p75_srgb": [q(hh[k], 0.75) for k in range(3)], "pixels_2m": int(hh[0].sum())}
        col[n] = e
    (OUT / "landcover_colour_stats.json").write_text(json.dumps({
        "note": "Per-class sRGB of the Feb-Mar 2026 summer imagery (LINZ Queenstown 0.1 m urban, averaged to 2 m), "
                "pixels from the 2017-19 fill excluded, shadows excluded (pixel < 0.55 x its 62 m neighbourhood mean and "
                "luminance < 70). Values are top-down, as-photographed sRGB 0-255 (per-channel medians): use as tint "
                "targets for albedo, not as albedo itself.", "classes": col}, indent=1))
    log(json.dumps({k: round(v["pct"], 2) for k, v in stats.items()}))


if __name__ == "__main__":
    main()
