#!/usr/bin/env python3
"""Per-parcel facts for town lots (title parcels that contain a building or lie in an urban zone, within 300 m of a
road), measured from the 1 m summer aerial mosaic, the 1 m LiDAR canopy height model, the 2 m land-cover raster and
the parcel road frontage:

  lawn_m2, lawn_frac          lawn inside the lot: grass of any colour (land-cover 1, 2, 3; summer 2026 lawns are often
                              brown), canopy < 0.8 m, not building, not sealed-looking
  lawn_polygons_cm            simplified lawn patches (Unreal cm), largest first (max 6)
  garden_shrub_m2, tree_canopy_m2, sealed_m2, building_m2
  buildings                   OSM building ids whose footprint centroid lies in the lot
  driveway                    least-cost path at 1 m from the road-frontage edge to the main building (cost: sealed or
                              gravel 1, grass 6, shrubs 25, tree canopy 10, building 1000); polyline in Unreal cm,
                              length, fraction of its pixels that look sealed/gravel (confidence), start point on the
                              frontage (= vehicle crossing location)
  frontage_boundary           what stands on the road-frontage edge: hedge (0.8-6 m canopy, green) | trees (>= 6 m) |
                              fence_or_wall (0.8-2.6 m, not green: solid fence, wall, or a parked car) |
                              open_or_low_fence (nothing >= 0.8 m: open, or a post-and-wire / low fence 1 m data
                              cannot see), with the fraction of the edge length for each
  other_boundaries            same classification for the remaining boundary
Outputs: data/real/towns/parcel_facts.geojson (lot polygons with the facts), parcel_facts_summary.json
Light job (memory-mapped rasters, < 2 GB): run via scripts/real_data/light.sh.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import rasterio
import shapely
from affine import Affine
from PIL import Image
from rasterio.features import rasterize, shapes as rio_shapes
from rasterio.windows import Window
from shapely.geometry import shape, mapping, LineString, Point
from shapely.strtree import STRtree
from skimage.graph import MCP_Geometric

from common import REAL, WORK, HX, HY, grid
from roadframe import RoadFrame

OUT = REAL / "towns"
OUT.mkdir(parents=True, exist_ok=True)
URBAN = ("residential", "town centre", "business", "mixed use", "commercial", "industrial", "visitor accommodation",
         "local shopping", "special character", "township", "settlement", "urban", "jacks point", "remarkables park")


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def boundary_class(line, chm, wt, c0, r0, exg=None):
    """Classify what stands along a boundary line from CHM samples every metre within +-1.5 m."""
    if line.length < 100:
        return None
    ds = np.arange(0, line.length, 100.0)
    hs, gs = [], []
    for d in ds:
        p = line.interpolate(d)
        col = int((p.x - wt.c) / wt.a); row = int((p.y - wt.f) / wt.e)
        sl = (slice(max(0, row - 1), row + 2), slice(max(0, col - 1), col + 2))
        a = chm[sl]
        hs.append(float(np.nanmax(a)) if a.size and np.isfinite(a).any() else 0.0)
        gs.append(float(np.max(exg[sl])) if exg is not None and exg[sl].size else 0.0)
    hs, gs = np.array(hs), np.array(gs)
    tree = hs >= 6
    hedge = (hs >= 0.8) & (hs < 6) & (gs > 0.02)
    fence = (hs >= 0.8) & (hs < 2.6) & ~hedge          # low, not green: solid fence or wall (or a parked car)
    res = {"hedge": round(float(hedge.mean()), 2), "trees": round(float(tree.mean()), 2),
           "fence_or_wall": round(float(fence.mean()), 2),
           "open_or_low_fence": round(float((~hedge & ~tree & ~fence).mean()), 2), "length_m": round(line.length / 100, 1)}
    res["type"] = max(("hedge", "trees", "fence_or_wall", "open_or_low_fence"), key=lambda k: res[k])
    if res["hedge"] >= 0.5:
        res["type"] = "hedge"
    return res


def main():
    W, H, tr = grid(1.0)
    dx, dy = 2 * HX / W, 2 * HY / H
    chm_all = np.load(WORK / "chm_1m.npy", mmap_mode="r")
    lc2 = np.array(Image.open(REAL / "landcover/landcover_2m.png"))
    H2, W2 = lc2.shape
    aer = rasterio.open(REAL / "aerial/aerial_1m.tif")
    bf = json.loads((REAL / "buildings/building_facts.json").read_text())["buildings"]
    bpts = [(k, v["centroid_cm"], v.get("footprint_m2", 0)) for k, v in bf.items()]
    btree = STRtree([Point(c) for _, c, _ in bpts])
    from build_building_facts import footprints
    fp = {str(oid): poly for oid, t, poly in footprints()}
    ZDOM = json.loads((REAL / "vectors/qldc/zones_pdp_domain.json").read_text())   # PDP zone codes -> names
    zones = [shapely.force_2d(shape(f["geometry"])) for f in
             json.loads((REAL / "vectors/qldc/zones_pdp_game.geojson").read_text())["features"]
             if f.get("geometry") and any(u in ZDOM.get(str(f["properties"].get("Zone")), "").lower() for u in URBAN)]
    ztree = STRtree(zones)
    fronts = {}
    for f in json.loads((REAL / "corridor/parcel_frontages.geojson").read_text())["features"]:
        fronts.setdefault(f["properties"]["parcel_id"], []).append(shapely.force_2d(shape(f["geometry"])))
    pf = json.loads((REAL / "vectors/qldc/parcels_all_game.geojson").read_text())["features"]
    lots = []
    for f in pf:
        p = f["properties"]
        if p.get("topology_type") != "Primary" or p.get("parcel_intent") in ("Road", "Hydro") or not f.get("geometry"):
            continue
        try:
            g = shapely.force_2d(shape(f["geometry"])).buffer(0)
        except Exception:  # noqa
            continue
        if g.area > 2e8 or g.area < 5e5:   # skip > 2 ha and < 50 m2
            continue
        lots.append((g, p))
    del pf
    rf = RoadFrame()
    cent = np.array([[g.centroid.x, g.centroid.y] for g, _ in lots])
    rd = rf.distances(cent[:, 0], cent[:, 1])
    log(f"{len(lots)} candidate lots")
    feats = []
    nd = 0
    for i, (g, p) in enumerate(lots):
        if rd["d_street_edge"][i] > 300:
            continue
        bh = btree.query(g, predicate="contains")
        blds = [bpts[j] for j in bh]
        urban = len(ztree.query(g.centroid, predicate="within")) > 0
        if not blds and not urban:
            continue
        x0, y0, x1, y1 = g.bounds
        c0 = max(0, int((x0 + HX) / dx) - 2); c1 = min(W, int((x1 + HX) / dx) + 3)
        r0 = max(0, int((y0 + HY) / dy) - 2); r1 = min(H, int((y1 + HY) / dy) + 3)
        wt = Affine(dx, 0, -HX + c0 * dx, 0, dy, -HY + r0 * dy)
        hh, ww = r1 - r0, c1 - c0
        if hh < 3 or ww < 3:
            continue   # lot outside the game extent
        m = rasterize([(mapping(g), 1)], out_shape=(hh, ww), transform=wt, fill=0, dtype="uint8").astype(bool)
        if m.sum() < 30:
            continue
        chm = np.nan_to_num(np.asarray(chm_all[r0:r1, c0:c1]), nan=0.0)
        rr = np.clip(((np.arange(r0, r1) + 0.5) * dy / (2 * HY / H2)).astype(int), 0, H2 - 1)
        cc = np.clip(((np.arange(c0, c1) + 0.5) * dx / (2 * HX / W2)).astype(int), 0, W2 - 1)
        lc = lc2[rr][:, cc]
        rgb = aer.read(window=Window(c0, r0, ww, hh)).astype(np.float32)
        R, G, B = rgb
        S = R + G + B + 1e-3
        sat = (np.maximum(np.maximum(R, G), B) - np.minimum(np.minimum(R, G), B)) / (np.maximum(np.maximum(R, G), B) + 1e-3)
        exg = (2 * G - R - B) / S
        sealedlike = (sat < 0.16) & (exg < 0.03) & (S / 3 > 55)
        bmask = rasterize([(mapping(fp[k]), 1) for k, _, _ in blds if k in fp] or [(mapping(Point(0, 0).buffer(1)), 0)],
                          out_shape=(hh, ww), transform=wt, fill=0, dtype="uint8").astype(bool)
        lawn = m & np.isin(lc, (1, 2, 3)) & (chm < 0.8) & ~bmask & ~(sealedlike & (lc != 2))
        shrub = m & (chm >= 0.8) & (chm < 4)
        treec = m & (chm >= 4)
        sealed = m & ((lc == 12) | sealedlike) & (chm < 0.8) & ~bmask
        props = {"parcel_id": p.get("id"), "appellation": p.get("appellation"), "address": p.get("PHYSADDRESS"),
                 "land_use": p.get("LANDUSEDESCRIPTION"), "area_m2": round(g.area / 1e4, 1), "urban_zone": urban,
                 "street": rf.sname[int(rd["street_idx"][i])], "d_road_edge_m": round(float(rd["d_street_edge"][i]), 1),
                 "buildings": [k for k, _, _ in blds], "lawn_m2": int(lawn.sum()), "lawn_frac": round(float(lawn.sum() / m.sum()), 2),
                 "garden_shrub_m2": int(shrub.sum()), "tree_canopy_m2": int(treec.sum()), "sealed_m2": int(sealed.sum()),
                 "building_m2": int((bmask & m).sum()),
                 "open_unclassified_m2": int((m & ~bmask & (chm < 0.8) & ~lawn & ~sealed).sum())}
        # lawn polygons
        polys = []
        for geom, v in rio_shapes(lawn.astype(np.uint8), mask=lawn, transform=wt):
            sg = shape(geom)
            if sg.area >= 2e5:
                polys.append(sg.simplify(80))
        polys.sort(key=lambda s: -s.area)
        props["lawn_polygons_cm"] = [[[round(x), round(y)] for x, y in pg.exterior.coords] for pg in polys[:6]]
        # boundaries
        fr = fronts.get(p.get("id"), [])
        frl = shapely.union_all(fr) if fr else None
        if frl is not None and not frl.is_empty:
            fl = shapely.line_merge(frl) if frl.geom_type == "MultiLineString" else frl
            props["frontage_boundary"] = boundary_class(fl if fl.geom_type == "LineString" else LineString(sum([list(x.coords) for x in fl.geoms], [])), chm, wt, c0, r0, exg)
            other = g.boundary.difference(frl.buffer(100))
        else:
            props["frontage_boundary"] = None
            other = g.boundary
        if not other.is_empty:
            ol = shapely.line_merge(other) if other.geom_type == "MultiLineString" else other
            parts = list(ol.geoms) if hasattr(ol, "geoms") else [ol]
            props["other_boundaries"] = [b for b in (boundary_class(x, chm, wt, c0, r0, exg) for x in parts if x.geom_type == "LineString") if b]
        # driveway: frontage -> largest building
        if blds and frl is not None and not frl.is_empty:
            main_b = max(blds, key=lambda b: b[2])[0]
            cost = np.full((hh, ww), 6.0)
            cost[sealedlike | (lc == 12) | (lc == 9)] = 1.0
            cost[(chm >= 0.8) & (chm < 4)] = 25.0
            cost[chm >= 4] = 10.0
            cost[bmask] = 1000.0
            cost[~m] = 60.0     # leaving the lot is allowed but expensive (shared accesses)
            starts = []
            for d in np.arange(0, frl.length, 100.0):
                q = frl.interpolate(d)
                cr, rr_ = int((q.x - wt.c) / wt.a), int((q.y - wt.f) / wt.e)
                if 0 <= rr_ < hh and 0 <= cr < ww:
                    starts.append((rr_, cr))
            if main_b in fp and starts:
                tgt = fp[main_b].exterior
                ends = []
                for d in np.arange(0, tgt.length, 100.0):
                    q = tgt.interpolate(d)
                    cr, rr_ = int((q.x - wt.c) / wt.a), int((q.y - wt.f) / wt.e)
                    if 0 <= rr_ < hh and 0 <= cr < ww:
                        ends.append((rr_, cr))
                if ends:
                    mcp = MCP_Geometric(cost)
                    cum, _ = mcp.find_costs(starts)
                    e = min(ends, key=lambda t: cum[t])
                    path = np.array(mcp.traceback(e))
                    xs = wt.c + (path[:, 1] + 0.5) * wt.a
                    ys = wt.f + (path[:, 0] + 0.5) * wt.e
                    ln = LineString(np.c_[xs, ys]).simplify(70) if len(path) > 1 else None
                    if ln is not None and ln.length > 0:
                        sealed_frac = float((sealedlike | (lc == 12) | (lc == 9))[path[:, 0], path[:, 1]].mean())
                        props["driveway"] = {"line_cm": [[round(x), round(y)] for x, y in ln.coords], "length_m": round(ln.length / 100, 1),
                                             "sealed_frac": round(sealed_frac, 2), "to_building": main_b,
                                             "crossing_cm": [round(xs[0]), round(ys[0])],
                                             "confidence": "high" if sealed_frac >= 0.7 else ("medium" if sealed_frac >= 0.4 else "low")}
                        nd += 1
        feats.append({"type": "Feature", "geometry": mapping(g.simplify(20)), "properties": props})
        if len(feats) % 2000 == 0:
            log(f"  {len(feats)} lots")
    aer.close()
    (OUT / "parcel_facts.geojson").write_text(json.dumps({"type": "FeatureCollection", "name": "parcel_facts",
        "crs_note": "Unreal world cm (X east, Y south); areas m2", "features": feats}))
    P = [f["properties"] for f in feats]
    from collections import Counter
    summ = {"lots": len(P), "with_buildings": sum(1 for p in P if p["buildings"]), "with_frontage": sum(1 for p in P if p["frontage_boundary"]),
            "with_driveway": nd, "driveway_confidence": dict(Counter(p["driveway"]["confidence"] for p in P if p.get("driveway"))),
            "frontage_boundary_types": dict(Counter(p["frontage_boundary"]["type"] for p in P if p["frontage_boundary"])),
            "median_lawn_frac": float(np.median([p["lawn_frac"] for p in P])) if P else None}
    (OUT / "parcel_facts_summary.json").write_text(json.dumps(summ, indent=1))
    log(json.dumps(summ))


if __name__ == "__main__":
    main()
