#!/usr/bin/env python3
"""Join every real building footprint with the evidence that describes it -> data/work/buildings/records.json

One record per QLDC/LINZ building outline (Current_Building_Outlines), inside the 18.89 x 12.25 km map:
  * footprint polygon (local metres, CCW), area, centroid, suburb
  * QLDC Buildings_3D: roof form, ridge height, eave height, base elevation (LiDAR derived)
  * LiDAR 1 m DSM/DEM: ridge direction (structure tensor of roof slopes), heights where QLDC has none
  * aerial_1m.tif: measured dominant roof colour
  * OSM building/amenity/shop tags (by overlap), district-plan zone, parcel (id, land use, improvements)
  * frontage: nearest road reserve / addressed road, the footprint edge that faces it
  * game terrain under the footprint (min/max/per-vertex), overlap with carriageways and game road corridors
  * building_facts.json (data/real/buildings/) overrides any of the above when it exists
and then a building type + style from scripts/nzbld/classify.py.

Memory: ~1.5 GB peak (parcels layer). Rasters are memory-mapped / windowed.
"""
import collections
import json
import math
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nzbld import common as C  # noqa: E402
from nzbld import classify  # noqa: E402

from shapely import STRtree  # noqa: E402
from shapely.geometry import LineString, Point, Polygon, shape, box  # noqa: E402
from shapely.ops import nearest_points  # noqa: E402
import shapely  # noqa: E402

T0 = time.time()


def log(*a):
    print(f"[{time.time() - T0:7.1f}s]", *a, flush=True)


def _conv_coords(c):
    """nested lon/lat coordinate lists -> game cm through the pipeline's single frame conversion."""
    if c and isinstance(c[0], (list, tuple)) and c[0] and isinstance(c[0][0], (list, tuple)):
        return [_conv_coords(x) for x in c]
    a = np.asarray(c, dtype=np.float64)
    if a.ndim == 1:
        e, n = C.latlon_to_local(a[1], a[0])
        return [float(e) * 100.0, float(-n) * 100.0]
    if a.ndim == 2 and a.shape[1] >= 2:
        e, n = C.latlon_to_local(a[:, 1], a[:, 0])
        return np.column_stack([e * 100.0, -n * 100.0]).tolist()
    return [_conv_coords(x) for x in c]


def load_fc(name):
    """QLDC layer in game cm.  Reads the lat/lon (_4326) copy and converts it here, so a change of game frame is
    one function (nzbld.common.latlon_to_local); falls back to the data agent's _game copy."""
    src = os.path.join(C.QLDC, name.replace("_game.geojson", "_4326.geojson"))
    if os.path.exists(src) and os.environ.get("NZB_USE_GAME_LAYERS", "0") != "1":
        with open(src) as f:
            feats = json.load(f)["features"]
        for ft in feats:
            g = ft.get("geometry")
            if g and g.get("coordinates") is not None:
                g["coordinates"] = _conv_coords(g["coordinates"])
        return feats
    with open(os.path.join(C.QLDC, name)) as f:
        return json.load(f)["features"]


def to_local_poly(coords_ring):
    return [(x / 100.0, -y / 100.0) for x, y in coords_ring]


def clean_ring(pts, tol=0.03):
    """Drop duplicate and collinear vertices (deviation < tol metres); return CCW list without closing point."""
    if len(pts) > 1 and abs(pts[0][0] - pts[-1][0]) < 1e-6 and abs(pts[0][1] - pts[-1][1]) < 1e-6:
        pts = pts[:-1]
    out = []
    for p in pts:
        if not out or math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) > 0.02:
            out.append(p)
    if len(out) > 2 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) < 0.02:
        out.pop()
    changed = True
    while changed and len(out) > 3:
        changed = False
        n = len(out)
        for i in range(n):
            a, b, c = out[i - 1], out[i], out[(i + 1) % n]
            ux, uy = c[0] - a[0], c[1] - a[1]
            L = math.hypot(ux, uy)
            if L < 1e-9:
                out.pop(i)
                changed = True
                break
            d = abs((b[0] - a[0]) * uy - (b[1] - a[1]) * ux) / L
            # also drop spikes (b projects outside a-c)
            t = ((b[0] - a[0]) * ux + (b[1] - a[1]) * uy) / (L * L)
            if d < tol and 0.0 <= t <= 1.0:
                out.pop(i)
                changed = True
                break
    if C.polygon_area_signed(out) < 0:
        out.reverse()
    return out


def main():
    os.makedirs(C.WORK, exist_ok=True)
    with open(C.MANIFEST) as f:
        man = json.load(f)
    half_w = man["world_width_m"] * 0.5
    half_d = man["world_depth_m"] * 0.5

    # ---------------- outlines ----------------
    feats = load_fc("building_outlines_game.geojson")
    log("outlines", len(feats))
    seen = {}
    dup_ids = 0
    for ft in feats:
        p = ft["properties"]
        bid = int(p["building_id"]) if p.get("building_id") is not None else "q%d" % int(p["OBJECTID"])
        g = ft["geometry"]
        if g is None:
            continue
        rings = g["coordinates"]
        outer = clean_ring(to_local_poly(rings[0]))
        if len(outer) < 3:
            continue
        poly = Polygon(outer)
        if not poly.is_valid:
            poly = poly.buffer(0)
            if poly.geom_type != "Polygon":
                poly = max(poly.geoms, key=lambda g_: g_.area) if hasattr(poly, "geoms") else None
                if poly is None:
                    continue
            outer = clean_ring(list(poly.exterior.coords))
        key = bid
        if key in seen:
            dup_ids += 1
            # same id twice: keep the largest part, record the other as its own part
            key = f"{bid}_{dup_ids}"
        seen[key] = {
            "bid": bid,
            "poly": outer,
            "holes": len(rings) - 1,
            "suburb": p.get("suburb_locality"),
            "town": p.get("town_city"),
            "osm_use": p.get("use_"),
            "name": p.get("name"),
        }
    del feats
    log("unique outline records", len(seen), "duplicate-id parts", dup_ids)

    recs = []
    outside = 0
    for key, r in seen.items():
        pg = Polygon(r["poly"])
        c = pg.centroid
        if abs(c.x) > half_w or abs(c.y) > half_d:
            outside += 1
            continue
        r["id"] = str(key)
        r["area"] = round(pg.area, 2)
        r["cx"], r["cy"] = round(c.x, 3), round(c.y, 3)
        r["_pg"] = pg
        recs.append(r)
    log("inside map", len(recs), "outside", outside)
    # council-added outlines (no LINZ id, captured after 2019) supersede an older LINZ outline they overlap
    polys = [r["_pg"] for r in recs]
    tree = STRtree(polys)
    drop = set()
    for i, r in enumerate(recs):
        if not str(r["bid"]).startswith("q"):
            continue
        for j in tree.query(r["_pg"], predicate="intersects"):
            if j == i or str(recs[j]["bid"]).startswith("q"):
                continue
            ov = r["_pg"].intersection(recs[j]["_pg"]).area
            if ov > 0.5 * min(r["area"], recs[j]["area"]):
                drop.add(j)
    superseded = [recs[j]["id"] for j in sorted(drop)]
    recs = [r for j, r in enumerate(recs) if j not in drop]
    log("superseded LINZ outlines replaced by council outlines:", len(superseded))

    # ---------------- QLDC 3D attributes ----------------
    a3 = {}
    for ft in load_fc("buildings_3d_attributes_game.geojson"):
        p = ft["properties"]
        if p.get("building_id") is not None:
            a3.setdefault(int(p["building_id"]), p)
    for r in recs:
        p = a3.get(r["bid"]) if isinstance(r["bid"], int) else None
        if p:
            r["q3d"] = {
                "form": p.get("roofform"),
                "h": p.get("bldgheight"),
                "eave": p.get("eaveheight"),
                "base": p.get("baseelev"),
                "dir": p.get("roofdir"),
                "rmse": p.get("rmse"),
            }
    del a3
    log("q3d joined", sum(1 for r in recs if "q3d" in r))

    # ---------------- zones ----------------
    zf = load_fc("zones_operative_game.geojson")
    zpolys, znames = [], []
    for ft in zf:
        g = ft["geometry"]
        if not g:
            continue
        try:
            sg = shape(g)
        except Exception:
            continue
        sg = shapely.transform(sg, lambda a: np.column_stack([a[:, 0] / 100.0, -a[:, 1] / 100.0]))
        if not sg.is_valid:
            sg = sg.buffer(0)
        zpolys.append(sg)
        znames.append(ft["properties"].get("Zone_Name") or ft["properties"].get("ZONE"))
    del zf
    ztree = STRtree(zpolys)
    for r in recs:
        pt = r["_pg"].representative_point()
        idx = ztree.query(pt, predicate="intersects")
        best = None
        for i in idx:
            nm = znames[i]
            if nm and "Road" in nm and best is not None:
                continue
            best = nm
        r["zone"] = best
    log("zones done")

    # ---------------- OSM tags ----------------
    with open(C.OSM_ENV) as f:
        env = json.load(f)["elements"]
    # all lat/lon conversion goes through nzbld.common.latlon_to_local (frame v1 now, v2 via scripts/nz_frame.py)
    osm_polys, osm_tags = [], []
    for e in env:
        t = e.get("tags", {})
        if "building" not in t or not e.get("geometry"):
            continue
        es, ns = C.latlon_to_local(np.array([q["lat"] for q in e["geometry"]]), np.array([q["lon"] for q in e["geometry"]]))
        pts = list(zip(es.tolist(), ns.tolist()))
        if len(pts) < 4:
            continue
        try:
            pg = Polygon(pts)
            if not pg.is_valid:
                pg = pg.buffer(0)
        except Exception:
            continue
        keep = {k: v for k, v in t.items() if k in (
            "building", "amenity", "shop", "tourism", "name", "building:levels", "roof:shape", "roof:levels",
            "aeroway", "religion", "historic", "office", "leisure", "man_made", "craft", "industrial")}
        osm_polys.append(pg)
        keep["_osm_id"] = e["id"]
        osm_tags.append(keep)
    del env
    log("osm building polys", len(osm_polys))
    # estimate the OSM->QLDC offset (projection difference) from overlaps around the map centre
    otree = STRtree(osm_polys)
    shifts = []
    for r in recs[:: max(1, len(recs) // 800)]:
        idx = otree.query(r["_pg"].buffer(8.0))
        best = None
        for i in idx:
            d = r["_pg"].centroid.distance(osm_polys[i].centroid)
            if best is None or d < best[0]:
                best = (d, i)
        if best and best[0] < 6.0:
            oc = osm_polys[best[1]].centroid
            shifts.append((r["cx"] - oc.x, r["cy"] - oc.y))
    if shifts:
        sh = np.median(np.array(shifts), axis=0)
    else:
        sh = np.zeros(2)
    log("osm->qldc median shift m", sh.round(2), "from", len(shifts))
    osm_polys = [shapely.transform(p, lambda a: a + sh) for p in osm_polys]
    otree = STRtree(osm_polys)
    n_osm = 0
    for r in recs:
        idx = otree.query(r["_pg"], predicate="intersects")
        best, bov = None, 0.0
        for i in idx:
            try:
                ov = r["_pg"].intersection(osm_polys[i]).area
            except Exception:
                continue
            if ov > bov:
                best, bov = i, ov
        if best is not None and bov > 0.3 * min(r["area"], osm_polys[best].area):
            t = osm_tags[best]
            r["osm"] = {k: v for k, v in t.items() if k != "_osm_id"}
            r["osm_id"] = t["_osm_id"]
            n_osm += 1
    del osm_polys, osm_tags, otree
    log("osm tags joined", n_osm)

    # ---------------- parcels ----------------
    pf = load_fc("parcels_all_game.geojson")
    lots, lot_props, roads = [], [], []
    for ft in pf:
        g = ft["geometry"]
        p = ft["properties"]
        if not g:
            continue
        intent = p.get("parcel_intent")
        if intent not in ("Fee Simple Title", "DCDB", "Road", "Hydro", "Lease", "Lease 20 years or More") and not (intent or "").startswith("Vesting"):
            continue
        try:
            sg = shape(g)
        except Exception:
            continue
        sg = shapely.transform(sg, lambda a: np.column_stack([a[:, 0] / 100.0, -a[:, 1] / 100.0]))
        if not sg.is_valid:
            sg = sg.buffer(0)
        if intent == "Road":
            roads.append(sg)
        elif p.get("topology_type") == "Primary":
            lots.append(sg)
            lot_props.append({
                "pid": p.get("id"),
                "app": p.get("appellation"),
                "landuse": (p.get("LANDUSEDESCRIPTION") or "").strip() or None,
                "impr": (p.get("IMPROVEMENTDESCRIPTION") or "").strip() or None,
                "addr": p.get("PHYSADDRESS"),
                "street": p.get("STREET"),
                "area": p.get("calc_area"),
            })
    del pf
    log("lots", len(lots), "road parcels", len(roads))
    ltree = STRtree(lots)
    rtree = STRtree(roads)

    # road centrelines (all public roads, named) for frontage fallback
    cl_geoms, cl_names = [], []
    for ft in load_fc("road_centrelines_addressing_game.geojson"):
        g = ft["geometry"]
        if not g:
            continue
        sg = shape(g)
        sg = shapely.transform(sg, lambda a: np.column_stack([a[:, 0] / 100.0, -a[:, 1] / 100.0]))
        cl_geoms.append(sg)
        cl_names.append(ft["properties"].get("full_road_name"))
    ctree = STRtree(cl_geoms)

    # addresses
    ad_pts, ad_props = [], []
    for ft in load_fc("addresses_game.geojson"):
        g = ft["geometry"]
        if not g or g["type"] != "Point":
            continue
        x, y = g["coordinates"][:2]
        ad_pts.append(Point(x / 100.0, -y / 100.0))
        p = ft["properties"]
        ad_props.append({"road": p.get("full_road_name"), "num": p.get("full_address_number"), "unit": p.get("unit_value")})
    atree = STRtree(ad_pts)

    for r in recs:
        pg = r["_pg"]
        rp = pg.representative_point()
        idx = ltree.query(rp, predicate="intersects")
        lot_i = None
        if len(idx):
            lot_i = min(idx, key=lambda i: lots[i].area)  # smallest containing primary parcel
        else:
            idx = ltree.query(pg, predicate="intersects")
            if len(idx):
                lot_i = max(idx, key=lambda i: lots[i].intersection(pg).area)
        road_pt = None
        road_name = None
        if lot_i is not None:
            lp = lot_props[lot_i]
            lot = lots[lot_i]
            r["lot"] = {k: v for k, v in lp.items() if v is not None}
            r["lot"]["lot_area_m2"] = round(lot.area, 1)
            # frontage: lot boundary within 1 m of road reserve
            ridx = rtree.query(lot.buffer(1.5), predicate="intersects")
            best = None
            for ri in ridx:
                try:
                    shared = lot.exterior.intersection(roads[ri].buffer(1.0))
                except Exception:
                    continue
                if shared.is_empty or shared.length < 1.5:
                    continue
                p_b, p_s = nearest_points(pg, shared)
                d = p_b.distance(p_s)
                if best is None or d < best[0]:
                    best = (d, p_s, shared.length)
            if best is not None:
                road_pt = best[1]
                r["lot"]["frontage_len_m"] = round(best[2], 1)
            else:
                r["lot"]["rear_lot"] = True
        # addressed road
        aidx = atree.query(pg.buffer(25.0))
        if len(aidx):
            ai = min(aidx, key=lambda i: pg.distance(ad_pts[i]))
            if pg.distance(ad_pts[ai]) < 25.0:
                r["addr"] = ad_props[ai]
                road_name = ad_props[ai]["road"]
        if road_pt is None:
            # nearest point of road reserve, preferring the addressed road's centreline
            cidx = ctree.query(pg.buffer(250.0))
            cands = [i for i in cidx if road_name and cl_names[i] == road_name] or list(cidx)
            if cands:
                ci = min(cands, key=lambda i: pg.distance(cl_geoms[i]))
                road_pt = nearest_points(pg, cl_geoms[ci])[1]
                if road_name is None:
                    road_name = cl_names[ci]
            else:
                ridx = rtree.query(pg.buffer(400.0))
                if len(ridx):
                    ri = min(ridx, key=lambda i: pg.distance(roads[i]))
                    road_pt = nearest_points(pg, roads[ri])[1]
        if road_pt is not None:
            r["front_pt"] = [round(road_pt.x, 2), round(road_pt.y, 2)]
            r["front_dist"] = round(pg.distance(road_pt), 2)
        if road_name:
            r["front_road"] = road_name
    del lots, lot_props, ltree
    log("parcels + frontage done", sum(1 for r in recs if "lot" in r), "with lot;", sum(1 for r in recs if "front_pt" in r), "with frontage")

    # ---------------- carriageway overlaps (QLDC carriageway centrelines with widths) ----------------
    cw_geoms = []
    for ft in load_fc("carriageways_game.geojson"):
        g = ft["geometry"]
        if not g:
            continue
        sg = shape(g)
        sg = shapely.transform(sg, lambda a: np.column_stack([a[:, 0] / 100.0, -a[:, 1] / 100.0]))
        w = float(ft["properties"].get("cway_width") or 6.0)
        cw_geoms.append(sg.buffer(w * 0.5, cap_style="flat"))
    cwtree = STRtree(cw_geoms)
    for r in recs:
        idx = cwtree.query(r["_pg"], predicate="intersects")
        ov = 0.0
        for i in idx:
            ov += r["_pg"].intersection(cw_geoms[i]).area
        if ov > 0.5:
            r["ovl_carriageway_m2"] = round(ov, 1)
    # game road corridors (roads_engineered.json; half width, no shoulder)
    with open(C.ROADS_ENG) as f:
        eng = json.load(f)
    gr = []
    for rd in eng["roads"]:
        pts = [(p[0] / 100.0, -p[1] / 100.0) for p in rd["points_cm"]]
        if len(pts) < 2:
            continue
        if rd.get("closed_loop"):
            pts = pts + [pts[0]]
        gr.append(LineString(pts).buffer(float(rd.get("width_cm", 760.0)) / 200.0, cap_style="flat"))
    grtree = STRtree(gr)
    for r in recs:
        idx = grtree.query(r["_pg"], predicate="intersects")
        ov = 0.0
        for i in idx:
            ov += r["_pg"].intersection(gr[i]).area
        if ov > 0.25:
            r["ovl_game_road_m2"] = round(ov, 1)
    log("road overlaps:", sum(1 for r in recs if "ovl_carriageway_m2" in r), "carriageway;", sum(1 for r in recs if "ovl_game_road_m2" in r), "game road")

    # ---------------- rasters: roof colour, LiDAR ----------------
    import rasterio
    from rasterio.windows import Window
    from rasterio import features as rfeat
    from affine import Affine

    dem = np.load(os.path.join(C.LIDAR_DIR, "lidar_dem_1m.npy"), mmap_mode="r")
    dsm = np.load(os.path.join(C.LIDAR_DIR, "lidar_dsm_1m.npy"), mmap_mode="r")
    H, W = dem.shape
    with rasterio.open(C.AERIAL_1M) as ds:
        log("aerial", ds.width, ds.height, ds.count, ds.dtypes[0])
        for k, r in enumerate(recs):
            pg = r["_pg"]
            minx, miny, maxx, maxy = pg.bounds
            # grid: col from X (=E*100), row from Y (=-N*100)
            c0 = int(math.floor((minx * 100.0 - C.GRID_X0_CM) / C.GRID_DX_CM)) - 1
            c1 = int(math.ceil((maxx * 100.0 - C.GRID_X0_CM) / C.GRID_DX_CM)) + 1
            r0 = int(math.floor((-maxy * 100.0 - C.GRID_Y0_CM) / C.GRID_DY_CM)) - 1
            r1 = int(math.ceil((-miny * 100.0 - C.GRID_Y0_CM) / C.GRID_DY_CM)) + 1
            c0, r0 = max(c0, 0), max(r0, 0)
            c1, r1 = min(c1, W), min(r1, H)
            if c1 - c0 < 1 or r1 - r0 < 1:
                continue
            # local transform: pixel (col,row) centre -> local E,N
            tf = Affine(C.GRID_DX_CM / 100.0, 0, (C.GRID_X0_CM + c0 * C.GRID_DX_CM) / 100.0,
                        0, -C.GRID_DY_CM / 100.0, -(C.GRID_Y0_CM + r0 * C.GRID_DY_CM) / 100.0)
            inner = pg.buffer(-0.6)
            geom = inner if (not inner.is_empty and inner.area > 3.0) else pg
            mask = rfeat.geometry_mask([geom], out_shape=(r1 - r0, c1 - c0), transform=tf, invert=True, all_touched=geom is pg)
            if mask.sum() == 0:
                continue
            rgb = ds.read([1, 2, 3], window=Window(c0, r0, c1 - c0, r1 - r0))
            px = rgb[:, mask].T.astype(np.float32)
            if len(px):
                lum = px.mean(axis=1)
                sel = px[(lum > np.percentile(lum, 15)) & (lum < np.percentile(lum, 92))] if len(px) > 8 else px
                if len(sel) == 0:
                    sel = px
                r["roof_rgb"] = [int(v) for v in np.median(sel, axis=0)]
            D = np.asarray(dsm[r0:r1, c0:c1], dtype=np.float32)
            G = np.asarray(dem[r0:r1, c0:c1], dtype=np.float32)
            valid = mask & np.isfinite(D) & np.isfinite(G) & (D > -1000) & (G > -1000)
            if valid.sum() >= 3:
                base = float(np.min(G[valid]))
                rel = D[valid] - base
                r["lidar"] = {
                    "base": round(base, 2),
                    "top": round(float(np.percentile(rel, 98)), 2),
                    "p20": round(float(np.percentile(rel, 20)), 2),
                    "ground_drop": round(float(np.max(G[valid]) - base), 2),
                }
                # ridge direction from the structure tensor of DSM slopes inside the roof
                if valid.sum() >= 12:
                    gy, gx = np.gradient(D)
                    m2 = valid.copy()
                    m2[0, :] = m2[-1, :] = False
                    m2[:, 0] = m2[:, -1] = False
                    gxv, gyv = gx[m2], -gy[m2]  # rows go south -> flip to north
                    sl = np.hypot(gxv, gyv)
                    keep = (sl > 0.08) & (sl < 2.5)
                    if keep.sum() >= 8:
                        jxx = float(np.sum(gxv[keep] ** 2))
                        jyy = float(np.sum(gyv[keep] ** 2))
                        jxy = float(np.sum(gxv[keep] * gyv[keep]))
                        ang = 0.5 * math.atan2(2 * jxy, jxx - jyy)  # dominant slope direction (E-N frame)
                        coh = math.sqrt((jxx - jyy) ** 2 + 4 * jxy * jxy) / max(jxx + jyy, 1e-9)
                        ridge = ang + math.pi / 2  # ridge perpendicular to slope
                        bearing = (90.0 - math.degrees(ridge)) % 180.0
                        r["lidar"]["ridge_bearing"] = round(bearing, 1)
                        r["lidar"]["ridge_coh"] = round(coh, 3)
                    # roof form from the DSM: flat / gable / hip (ends of the ridge axis high = gable)
                    p95 = float(np.percentile(rel, 95))
                    p20 = float(np.percentile(rel, 20))
                    slf = float(np.mean(np.hypot(*np.gradient(D))[valid] > 0.12))
                    form = None
                    if p95 - p20 < 0.6 or slf < 0.3:
                        form = "Flat"
                    elif "ridge_bearing" in r["lidar"]:
                        br = math.radians(r["lidar"]["ridge_bearing"])
                        ux, uy = math.sin(br), math.cos(br)
                        rr, cc = np.nonzero(valid)
                        E = (C.GRID_X0_CM + (c0 + cc + 0.5) * C.GRID_DX_CM) / 100.0
                        Nn = -(C.GRID_Y0_CM + (r0 + rr + 0.5) * C.GRID_DY_CM) / 100.0
                        z = D[rr, cc] - base
                        s_ = E * ux + Nn * uy
                        t_ = -E * uy + Nn * ux
                        top = z >= np.percentile(z, 85)
                        tm = float(np.median(t_[top])) if top.any() else float(np.median(t_))
                        band = np.abs(t_ - tm) < 1.2
                        smin, smax = float(s_[band].min()) if band.any() else 0, float(s_[band].max()) if band.any() else 0
                        L = smax - smin
                        if L > 3.0 and band.sum() > 6:
                            ends = []
                            for lo, hi in ((smin, smin + 0.14 * L), (smax - 0.14 * L, smax)):
                                sel = band & (s_ >= lo) & (s_ <= hi)
                                if sel.sum() >= 2:
                                    ends.append((float(np.median(z[sel])) - p20) / max(p95 - p20, 0.3))
                            if ends:
                                er = float(np.mean(ends))
                                r["lidar"]["end_ratio"] = round(er, 2)
                                form = "Gable" if er > 0.62 else "Hip"
                    if form:
                        r["lidar"]["form"] = form
            if k % 2000 == 0:
                log("rasters", k, "/", len(recs))
    log("rasters done")

    # ---------------- game terrain under each footprint ----------------
    ter = C.Terrain()
    for r in recs:
        pg = r["_pg"]
        pts = np.array(r["poly"])
        zv = ter.z(pts[:, 0], pts[:, 1])
        minx, miny, maxx, maxy = pg.bounds
        xs = np.arange(minx, maxx + 1.0, 1.5)
        ys = np.arange(miny, maxy + 1.0, 1.5)
        gx, gy = np.meshgrid(xs, ys)
        gpts = shapely.points(gx.ravel(), gy.ravel())
        inside = shapely.contains(pg, gpts)
        zi = ter.z(gx.ravel()[inside], gy.ravel()[inside]) if inside.any() else np.array([])
        allz = np.concatenate([zv, zi])
        r["gz"] = {"min": round(float(allz.min()), 3), "max": round(float(allz.max()), 3), "v": [round(float(z), 3) for z in zv]}
    log("terrain done (heightmap mtime %d)" % ter.mtime)

    # ---------------- building_facts.json overrides ----------------
    facts = {}
    if os.path.exists(C.FACTS):
        with open(C.FACTS) as f:
            fd = json.load(f)
        items = fd.get("buildings", fd) if isinstance(fd, dict) else fd
        # building_facts.json is keyed by OSM way id (its footprints are the project's OSM cache).  Join by id only,
        # never by position (its game-coordinate fields are under a georeferencing review).
        if isinstance(items, dict):
            facts = {str(k): v for k, v in items.items()}
        else:
            for it in items:
                k = it.get("osm_id") or it.get("id")
                if k is not None:
                    facts[str(k)] = it
        log("building_facts entries", len(facts))
    for r in recs:
        f = facts.get(str(r.get("osm_id"))) if r.get("osm_id") is not None else None
        if f:
            # keep only position-free fields
            r["facts"] = {k: f[k] for k in ("osm_id", "roof_form", "ridge_h_m", "eave_h_m", "median_roof_h_m", "storeys_est",
                                            "roof_rgb_median", "parcel_id", "sloped_frac", "lidar_cover") if k in f}

    # ---------------- neighbourhood density (for type decisions) ----------------
    cents = shapely.points([r["cx"] for r in recs], [r["cy"] for r in recs])
    ctree2 = STRtree(cents)
    for i, r in enumerate(recs):
        idx = ctree2.query(cents[i].buffer(60.0))
        r["nb60"] = int(len(idx) - 1)
        tot = sum(recs[j]["area"] for j in idx)
        r["cover60"] = round(tot / (math.pi * 3600.0), 3)

    # ---------------- buildings missing from the 2021 LiDAR (built since): neighbourhood height prior ----------------
    for i, r in enumerate(recs):
        li = r.get("lidar") or {}
        ff = (r.get("facts") or {}).get("roof_form")
        if ff in ("not_in_lidar", "no_lidar") or (li.get("top", 0) < 1.8 and r["area"] > 25):
            r["not_in_lidar"] = True
            idx = ctree2.query(cents[i].buffer(120.0))
            hs = [recs[j]["lidar"]["top"] for j in idx if j != i and (recs[j].get("lidar") or {}).get("top", 0) > 2.0
                  and 0.5 < recs[j]["area"] / max(r["area"], 1.0) < 2.0]
            if hs:
                r["nb_top"] = round(float(np.median(hs)), 2)

    # ---------------- per-lot ranking (main building vs outbuildings) ----------------
    bylot = collections.defaultdict(list)
    for r in recs:
        pid = r.get("lot", {}).get("pid")
        if pid is not None:
            bylot[pid].append(r)
    for pid, rs in bylot.items():
        rs.sort(key=lambda q: -q["area"])
        for k, q in enumerate(rs):
            q["lot_rank"] = k
            q["lot_n"] = len(rs)

    # ---------------- classify ----------------
    classify.calibrate_roofs(recs)
    for r in recs:
        r.pop("_pg", None)
        classify.classify(r)
    cnt = collections.Counter(r["type"] for r in recs)
    log("types", dict(cnt.most_common()))

    out = os.path.join(C.WORK, "records.json")
    with open(out, "w") as f:
        json.dump({"generated": time.strftime("%Y-%m-%d %H:%M:%S"), "heightmap_mtime": ter.mtime,
                   "count": len(recs), "outside_map": outside, "superseded": superseded, "records": recs}, f, separators=(",", ":"))
    log("wrote", out, os.path.getsize(out) // 1024, "KB")


if __name__ == "__main__":
    main()
