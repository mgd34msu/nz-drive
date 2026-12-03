#!/usr/bin/env python3
"""Road-corridor street assets, measured against the game road network (the fixed frame).

Frame: ue5/NZDrive/Content/NZData/roads_engineered.json (145 roads the game builds today) and "street" = every
way in the project's own OSM road file data/cache/osm/queenstown_roads.json (1482 ways, which the roads agent is
now building). Widths for street ways: roads_ue5.json where the id matches, else the class median.
Nothing here moves or edits roads; every offset is reported relative to the game centreline / edge.

For every street-level layer (QLDC council records, OpenStreetMap) this writes
  data/real/corridor/<layer>.geojson  features within 30 m of a road edge, Unreal world cm, with
      road / road_id      nearest engineered road (name, index in roads_engineered.json)
      d_centre_m          distance to that road's centreline
      side                L or R of the road's digitising direction (NZ traffic keeps left)
      d_edge_m            d_centre_m - width/2 (negative = inside the game carriageway)
      street / d_street_edge_m   same against the full street set (roads_ue5.json)
      (lines/areas: medians over 2 m samples, plus min)
and data/real/corridor/corridor_stats.json (count in extent, count in corridor, offset percentiles, and the
specific checks: kerb vs game edge, RAMM carriageway centreline vs game centreline, carriageway width vs game width,
assets standing inside the carriageway). Signs get a derived facing yaw. Parcels get road-frontage edges.
Light job (< 2 GB): run via scripts/real_data/light.sh.
"""
from __future__ import annotations

import json
import math
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import shapely
from shapely.geometry import LineString, shape, mapping
from shapely.strtree import STRtree

from common import REAL, NZDATA, HX, HY, game_cm_to_latlon

OUT = REAL / "corridor"
OUT.mkdir(parents=True, exist_ok=True)
Q = REAL / "vectors/qldc"
OSMF = REAL / "vectors/osm/osm_features_game.geojson"
CORR_M = 30.0
SAMPLE_CM = 200.0


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ----------------------------------------------------------------------------- road frame
class Roads:
    def __init__(self, recs, label):
        self.label = label
        self.recs = recs
        self.lines = [LineString([(p[0], p[1]) for p in r["points_cm"]]) for r in recs]
        self.half = np.array([r.get("width_cm", 700.0) / 2.0 for r in recs])
        self.names = [r.get("name") or r.get("ref_code") or f"road_{i}" for i, r in enumerate(recs)]
        self.tree = STRtree(self.lines)
        self.arr = np.array(self.lines, dtype=object)

    def measure(self, xy):
        """xy: (N,2) game cm -> dict of arrays: idx, d_centre (cm), side (+1 left / -1 right), tangent (N,2), s (cm)."""
        pts = shapely.points(xy[:, 0], xy[:, 1])
        idx, dist = self.tree.query_nearest(pts, return_distance=True, all_matches=False)
        # query_nearest returns (2,M) indices when input is an array
        pi, li = idx
        order = np.argsort(pi)
        pi, li, dist = pi[order], li[order], dist[order]
        # one match per point (all_matches=False)
        n = len(xy)
        L = self.arr[li]
        s = shapely.line_locate_point(L, pts[pi])
        lens = shapely.length(L)
        a = shapely.line_interpolate_point(L, np.clip(s - 50, 0, lens))
        b = shapely.line_interpolate_point(L, np.clip(s + 50, 0, lens))
        ax, ay = shapely.get_x(a), shapely.get_y(a)
        bx, by = shapely.get_x(b), shapely.get_y(b)
        tx, ty = bx - ax, by - ay
        nrm = np.hypot(tx, ty) + 1e-9
        tx, ty = tx / nrm, ty / nrm
        foot = shapely.line_interpolate_point(L, s)
        vx, vy = xy[pi, 0] - shapely.get_x(foot), xy[pi, 1] - shapely.get_y(foot)
        # game frame is left-handed seen from above (X east, Y south): "left of travel" = cross > 0 means right
        cross = tx * vy - ty * vx
        side = np.where(cross < 0, 1, -1)   # +1 = left of the road direction (as a driver sees it)
        out = {"idx": np.full(n, -1), "d": np.full(n, np.nan), "side": np.zeros(n, int),
               "t": np.zeros((n, 2)), "s": np.zeros(n)}
        out["idx"][pi] = li
        out["d"][pi] = dist
        out["side"][pi] = side
        out["t"][pi] = np.c_[tx, ty]
        out["s"][pi] = s
        out["edge"] = out["d"] - self.half[np.maximum(out["idx"], 0)]
        return out


STREET_W_DEFAULT_CM = {"trunk": 760, "primary": 760, "secondary": 720, "tertiary": 720, "secondary_link": 520,
                       "tertiary_link": 520, "trunk_link": 520, "residential": 580, "unclassified": 580, "track": 520}


def load_roads():
    """engineered = the 145 roads the game builds today; street = every way in the project's own OSM road file
    data/cache/osm/queenstown_roads.json (the roads agent is building all of them). Street widths: the project's
    roads_ue5.json width where the way id matches, else the project's median width for that highway class."""
    from common import REPO, latlon_to_game_cm
    eng = json.loads((NZDATA / "roads_engineered.json").read_text())["roads"]
    ue5 = {r["id"]: r for r in json.loads((NZDATA / "roads_ue5.json").read_text())}
    osm = json.loads((REPO / "data/cache/osm/queenstown_roads.json").read_text())["elements"]
    recs = []
    for e in osm:
        geom = e.get("geometry") or []
        if e.get("type") != "way" or len(geom) < 2:
            continue
        hw = e.get("tags", {}).get("highway")
        xs, ys = latlon_to_game_cm(np.array([p["lat"] for p in geom]), np.array([p["lon"] for p in geom]))
        w = ue5[e["id"]]["width_cm"] if e["id"] in ue5 else STREET_W_DEFAULT_CM.get(hw, 580)
        recs.append({"id": e["id"], "name": e.get("tags", {}).get("name") or hw, "highway": hw, "width_cm": w,
                     "points_cm": [[float(x), float(y)] for x, y in zip(xs, ys)]})
    return Roads(eng, "engineered"), Roads(recs, "street")


# ----------------------------------------------------------------------------- geometry helpers
def sample_geom(g):
    """Sample a game-cm geometry: points as-is, lines/areas (boundary) every SAMPLE_CM. Returns (N,2)."""
    if g.is_empty:
        return np.zeros((0, 2))
    if g.geom_type == "Point":
        return np.array([[g.x, g.y]])
    if g.geom_type in ("Polygon", "MultiPolygon"):
        g = g.boundary
    if g.geom_type == "MultiPoint":
        return np.array([[p.x, p.y] for p in g.geoms])
    parts = list(g.geoms) if hasattr(g, "geoms") else [g]
    pts = []
    for ln in parts:
        L = ln.length
        n = max(2, int(math.ceil(L / SAMPLE_CM)) + 1)
        for d in np.linspace(0, L, n):
            p = ln.interpolate(d)
            pts.append((p.x, p.y))
    return np.array(pts)


def to2d(g):
    return shapely.force_2d(g)


def load_features(path, filt=None):
    if not Path(path).exists():
        return []
    fc = json.loads(Path(path).read_text())
    out = []
    for f in fc["features"]:
        g = f.get("geometry")
        if not g or g.get("coordinates") in (None, []):
            continue
        if filt and not filt(f["properties"]):
            continue
        try:
            out.append((to2d(shape(g)), f["properties"]))
        except Exception:  # noqa
            pass
    return out


def pct(a, qs=(5, 50, 95)):
    a = np.asarray(a, float)
    a = a[np.isfinite(a)]
    if len(a) == 0:
        return None
    return {f"p{q}": round(float(np.percentile(a, q)), 2) for q in qs} | {"mean": round(float(a.mean()), 2), "n": int(len(a))}


# ----------------------------------------------------------------------------- per-layer processing
def process_layer(name, feats, eng, allr, keep_props=None, extra=None):
    recs = []
    in_ext = 0
    edges_eng, edges_st, inside = [], [], 0
    pt_layer = all(g.geom_type == "Point" for g, _ in feats) if feats else False
    for g, p in feats:
        xy = sample_geom(g)
        if len(xy) == 0:
            continue
        inx = (np.abs(xy[:, 0]) <= HX) & (np.abs(xy[:, 1]) <= HY)
        if not inx.any():
            continue
        in_ext += 1
        recs.append((g, p, xy))
    if not recs:
        return {"count_in_extent": 0}, []
    # batch measure all sample points
    allxy = np.concatenate([r[2] for r in recs])
    me = eng.measure(allxy)
    ms = allr.measure(allxy)
    out_feats = []
    k = 0
    for g, p, xy in recs:
        n = len(xy)
        e_edge = me["edge"][k:k + n] / 100.0
        s_edge = ms["edge"][k:k + n] / 100.0
        j = int(np.nanargmin(e_edge)) if np.isfinite(e_edge).any() else 0
        props = {kk: p.get(kk) for kk in (keep_props or p.keys()) if kk in p}
        ri = int(me["idx"][k + j])
        props.update({
            "road": eng.names[ri] if ri >= 0 else None, "road_idx": ri,
            "d_centre_m": round(float(np.nanmedian(me["d"][k:k + n]) / 100.0), 2),
            "d_edge_m": round(float(np.nanmedian(e_edge[e_edge <= CORR_M] if (e_edge <= CORR_M).any() else e_edge)), 2),
            "d_edge_min_m": round(float(np.nanmin(e_edge)), 2),
            "side": "L" if np.sum(me["side"][k:k + n]) >= 0 else "R",
            "street": allr.names[int(ms["idx"][k + int(np.nanargmin(s_edge))])],
            "d_street_edge_m": round(float(np.nanmedian(s_edge[s_edge <= CORR_M] if (s_edge <= CORR_M).any() else s_edge)), 2),
            "d_street_edge_min_m": round(float(np.nanmin(s_edge)), 2),
        })
        if extra:
            extra(g, p, props, xy, me, ms, k)
        near_eng = np.nanmin(e_edge) <= CORR_M
        near_st = np.nanmin(s_edge) <= CORR_M
        props["in_engineered_corridor"] = bool(near_eng)
        props["in_street_corridor"] = bool(near_st)
        if near_eng:
            edges_eng.append(props["d_edge_m"] if not pt_layer else float(e_edge[0]))
        if near_st:
            edges_st.append(props["d_street_edge_m"] if not pt_layer else float(s_edge[0]))
            if pt_layer and s_edge[0] < -0.5:
                inside += 1
        if near_eng or near_st:
            out_feats.append({"type": "Feature", "properties": props, "geometry": mapping(g)})
        k += n
    st = {"count_in_extent": in_ext,
          "count_within_30m_of_engineered_road_edge": len(edges_eng),
          "count_within_30m_of_any_street_edge": len(edges_st),
          "edge_offset_m_engineered": pct(edges_eng), "edge_offset_m_street": pct(edges_st)}
    if pt_layer:
        st["points_inside_game_carriageway_street_set"] = inside
    (OUT / f"{name}.geojson").write_text(json.dumps({
        "type": "FeatureCollection", "name": name,
        "crs_note": "Unreal world cm (X east, Y south). d_* in metres. Frame: roads_engineered.json; street = data/cache/osm/queenstown_roads.json",
        "features": out_feats}))
    log(f"{name:32s} extent {in_ext:6d}  corridor(eng) {len(edges_eng):6d}  corridor(street) {len(edges_st):6d}")
    return st, out_feats


# ----------------------------------------------------------------------------- specific checks
def parallel_offsets(feats, eng, max_d_m=14.0, max_angle=20.0):
    """For line features roughly parallel to an engineered road: signed lateral offsets per sample."""
    rows = []
    for g, p in feats:
        xy = sample_geom(g)
        if len(xy) < 2:
            continue
        m = eng.measure(xy)
        # feature direction at each sample
        dxy = np.gradient(xy, axis=0)
        dn = dxy / (np.linalg.norm(dxy, axis=1, keepdims=True) + 1e-9)
        cosang = np.abs((dn * m["t"]).sum(1))
        ok = (m["d"] / 100 <= max_d_m) & (cosang >= math.cos(math.radians(max_angle)))
        for i in np.nonzero(ok)[0]:
            rows.append((int(m["idx"][i]), float(m["s"][i]), int(m["side"][i]), float(m["d"][i] / 100), xy[i, 0], xy[i, 1], p))
    return rows


def kerb_check(kerbs, eng, per_way_out=None):
    kerbs = [(g, p) for g, p in kerbs if "kerb" in str(p.get("road_channel_type") or "").lower()]
    rows = parallel_offsets(kerbs, eng)
    per_road = defaultdict(list)
    bins = defaultdict(lambda: {1: [], -1: []})
    worst = []
    for ri, s, side, d, x, y, p in rows:
        off = d - eng.half[ri] / 100
        per_road[eng.names[ri]].append(off)
        bins[(ri, int(s // 5000))][side].append((d, x, y))
    shifts, widths, ex = [], [], []
    for (ri, b), sd in bins.items():
        if sd[1] and sd[-1]:
            dl = np.median([v[0] for v in sd[1]]); dr = np.median([v[0] for v in sd[-1]])
            sh = (dl - dr) / 2.0
            shifts.append(sh)
            widths.append((dl + dr) - 2 * eng.half[ri] / 100)
            x = np.mean([v[1] for v in sd[1] + sd[-1]]); y = np.mean([v[2] for v in sd[1] + sd[-1]])
            ex.append((abs(sh), sh, eng.names[ri], x, y, dl + dr, 2 * eng.half[ri] / 100))
    ex.sort(reverse=True)
    def loc(x, y):
        la, lo = game_cm_to_latlon(x, y)
        return {"x_cm": round(float(x)), "y_cm": round(float(y)), "lat": round(float(la), 6), "lon": round(float(lo), 6)}
    if per_way_out is not None:
        per = defaultdict(lambda: {"w": [], "sh": []})
        for (ri, b), sd in bins.items():
            if sd[1] and sd[-1]:
                dl = np.median([v[0] for v in sd[1]]); dr = np.median([v[0] for v in sd[-1]])
                per[ri]["w"].append(dl + dr); per[ri]["sh"].append((dl - dr) / 2)
        tab = {}
        for ri, v in per.items():
            rec = eng.recs[ri]
            tab[str(rec.get("id", ri))] = {"name": eng.names[ri], "highway": rec.get("highway") or rec.get("kind"),
                                           "game_or_default_width_m": round(2 * eng.half[ri] / 100, 2),
                                           "kerb_face_to_kerb_face_m_median": round(float(np.median(v["w"])), 2),
                                           "kerb_centre_shift_left_m_median": round(float(np.median(v["sh"])), 2),
                                           "bins_50m": len(v["w"])}
        per_way_out.update(tab)
    return {
        "kerb_samples_parallel_within_14m": len(rows),
        "kerb_minus_game_edge_m_all": pct([r[3] - eng.half[r[0]] / 100 for r in rows], (5, 25, 50, 75, 95)),
        "per_road_kerb_minus_game_edge_m": {k: pct(v) for k, v in sorted(per_road.items(), key=lambda kv: -len(kv[1]))[:40]},
        "lateral_shift_of_kerb_centre_vs_game_centreline_m": pct(np.abs(shifts), (50, 95)) | {"signed_mean": round(float(np.mean(shifts)), 2) if shifts else None, "bins_50m": len(shifts)},
        "kerb_to_kerb_minus_game_width_m": pct(widths, (5, 50, 95)),
        "worst_lateral_shifts": [{"shift_m": round(float(s), 2), "road": n, **loc(x, y), "kerb_to_kerb_m": round(float(w), 2),
                                  "game_width_m": round(float(gw), 2)} for _, s, n, x, y, w, gw in ex[:15]],
    }


def carriageway_check(cways, eng):
    rows = parallel_offsets(cways, eng, max_d_m=10.0, max_angle=15.0)
    off = [r[2] * r[3] for r in rows]  # signed lateral offset (+ = left of road direction)
    per_road = defaultdict(list)
    wdiff = []
    for ri, s, side, d, x, y, p in rows:
        per_road[eng.names[ri]].append(d)
        w = p.get("cway_width")
        if w:
            wdiff.append(float(w) - 2 * eng.half[ri] / 100)
    big = sorted(rows, key=lambda r: -r[3])[:15]
    def loc(x, y):
        la, lo = game_cm_to_latlon(x, y)
        return {"lat": round(float(la), 6), "lon": round(float(lo), 6), "x_cm": round(float(x)), "y_cm": round(float(y))}
    return {"ramm_centreline_samples_parallel_within_10m": len(rows),
            "abs_lateral_offset_m": pct(np.abs(off), (50, 90, 95, 99)),
            "signed_offset_m_mean": round(float(np.mean(off)), 2) if off else None,
            "per_road_median_abs_offset_m": {k: round(float(np.median(v)), 2) for k, v in sorted(per_road.items(), key=lambda kv: -len(kv[1]))[:40]},
            "ramm_width_minus_game_width_m": pct(wdiff, (5, 50, 95)),
            "largest_offsets": [{"offset_m": round(r[3], 2), "road": eng.names[r[0]], "ramm_road": r[6].get("road_id"), **loc(r[4], r[5])} for r in big]}


def sign_facing(signs_feats, cways):
    """Derive facing yaw for RAMM signs from indicating_dir and the RAMM carriageway digitising direction
    (assumed to run in increasing RAMM chainage)."""
    lines, rid = [], []
    for g, p in cways:
        for ln in (g.geoms if hasattr(g, "geoms") else [g]):
            lines.append(ln); rid.append(str(p.get("road_id_road_id")))
    tree = STRtree(lines)
    by_rid = defaultdict(list)
    for i, r in enumerate(rid):
        by_rid[r].append(i)
    def facing(g, p, props, xy, me, ms, k):
        pt = shapely.Point(xy[0])
        cands = by_rid.get(str(p.get("road_id_road_id")), [])
        if cands:
            dists = [lines[i].distance(pt) for i in cands]
            li = cands[int(np.argmin(dists))]
        else:
            li = int(np.atleast_1d(tree.query_nearest(pt))[0])
        L = lines[li]
        s = L.project(pt)
        a, b = L.interpolate(max(0, s - 50)), L.interpolate(min(L.length, s + 50))
        t = np.array([b.x - a.x, b.y - a.y]); t /= (np.linalg.norm(t) + 1e-9)
        foot = L.interpolate(s)
        to_road = np.array([foot.x - pt.x, foot.y - pt.y]); to_road /= (np.linalg.norm(to_road) + 1e-9)
        ind = (p.get("indicating_dir") or "").lower()
        if ind == "for":
            f = -t
        elif ind == "against":
            f = t
        elif ind in ("left", "right", "side"):
            f = to_road
        elif ind == "both":
            f = -t
            props["second_face_yaw_deg"] = round(float(math.degrees(math.atan2(t[1], t[0]))) % 360, 1)
        else:
            # unknown: NZ keeps left, so a sign faces the traffic in the lane nearest to it
            cross = t[0] * (pt.y - foot.y) - t[1] * (pt.x - foot.x)
            f = -t if cross < 0 else t
        props["face_yaw_deg"] = round(float(math.degrees(math.atan2(f[1], f[0]))) % 360, 1)
        props["facing_source"] = "RAMM indicating_dir + carriageway direction" if ind in ("for", "against", "both") else "derived"
    return facing


def frontage(parcels, eng, allr):
    """Road-frontage edges: parts of each title parcel boundary that touch a Road parcel."""
    roads_p = [g for g, p in parcels if p.get("parcel_intent") == "Road"]
    lots = [(g, p) for g, p in parcels if p.get("topology_type") == "Primary" and p.get("parcel_intent") not in ("Road", "Hydro")]
    road_buf = [g.buffer(30) for g in roads_p]  # 0.3 m tolerance
    rtree = STRtree(road_buf)
    out, stats = [], []
    for g, p in lots:
        hits = rtree.query(g, predicate="intersects")
        if len(hits) == 0:
            continue
        fr = g.boundary.intersection(shapely.union_all([road_buf[i] for i in hits]))
        if fr.is_empty or fr.length < 100:
            continue
        fr = shapely.line_merge(fr) if fr.geom_type == "MultiLineString" else fr
        xy = sample_geom(fr)
        if len(xy) == 0:
            continue
        me, ms = eng.measure(xy), allr.measure(xy)
        props = {"parcel_id": p.get("id"), "appellation": p.get("appellation"), "address": p.get("PHYSADDRESS"),
                 "land_use": p.get("LANDUSEDESCRIPTION"), "frontage_len_m": round(fr.length / 100, 1),
                 "street": allr.names[int(ms["idx"][0])], "d_street_centre_m": round(float(np.median(ms["d"]) / 100), 2),
                 "d_street_edge_m": round(float(np.median(ms["edge"]) / 100), 2),
                 "road": eng.names[int(me["idx"][0])], "d_engineered_centre_m": round(float(np.median(me["d"]) / 100), 2),
                 "d_engineered_edge_m": round(float(np.median(me["edge"]) / 100), 2)}
        if props["d_street_edge_m"] <= CORR_M or props["d_engineered_edge_m"] <= CORR_M:
            out.append({"type": "Feature", "properties": props, "geometry": mapping(fr)})
            stats.append(props["d_street_edge_m"])
    (OUT / "parcel_frontages.geojson").write_text(json.dumps({"type": "FeatureCollection", "name": "parcel_frontages",
        "crs_note": "Unreal world cm; road-frontage edge of each title parcel (shared boundary with a Road parcel)",
        "features": out}))
    log(f"parcel frontages: {len(out)}")
    return {"title_parcels": len(lots), "road_parcels": len(roads_p), "frontage_edges_within_30m": len(out),
            "frontage_minus_street_edge_m (berm+footpath reserve)": pct(stats, (5, 25, 50, 75, 95))}


# ----------------------------------------------------------------------------- main
QLDC_LAYERS = {
    # name: (file stem, keep props or None)
    "kerb_channel": ("kerb_channel", ["road_id", "side", "channel_type", "channel_material", "top_width", "offset_", "length_m"]),
    "footpaths": ("footpaths", ["road_id", "side", "footpath_position", "width", "footpath_surf_mat", "length_m", "purpose"]),
    "carriageways_ramm": ("carriageways", ["road_id", "road_id_road_id", "cway_width", "pavement_type", "pavement_use",
                                           "urban_rural", "cway_hierarchy", "start_name", "end_name"]),
    "bus_stops": ("bus_stops", ["stop_name", "stop_code", "shelter", "seating", "side", "road_id", "lighting"]),
    "parking_lines": ("parking_lines", ["restriction_type", "park_bay_type", "parking_type", "number_of_parks", "side", "road_id"]),
    "parking_points": ("parking_points", None),
    "parking_polygons": ("parking_polygons", ["restriction_type", "park_bay_type", "number_of_parks", "road_id"]),
    "parking_meters": ("parking_meters", None),
    "signs": ("signs", ["road_id", "road_id_road_id", "sign_class", "sign_type", "legend_note", "indicating_dir", "post_count",
                        "sign_width", "sign_height", "ground_height", "bground_colour", "legend_colour"]),
    "streetlights": ("streetlights", ["pole_id", "pole_purpose", "pole_owner", "pole_model", "use_height", "light_model", "road_id"]),
    "street_trees_council": ("park_trees", ["TREENME", "SIZECLASS", "AGECLASS", "GIRTH", "CROWNRAD", "ROAD", "SITENME"]),
    "trees_3d_council": ("trees_3d", ["height", "baseelev"]),
    "protected_trees": ("protected_trees", None),
    "hedges_council": ("hedges", ["SPECIES", "LENGTHM", "HEIGHTM", "SITENME"]),
    "park_structures_lines": ("park_structures_ln", ["SUBTYPE", "STLNTYPE", "PURPOSE", "MATERIAL", "HEIGHTM", "SITENME"]),
    "park_furniture": ("park_furniture", None),
    "bridges_council": ("bridges_3d", None),
    "stormwater_sumps": ("stormwater_inlets_sumps", None),
    "stormwater_manholes": ("stormwater_manholes", None),
    "stormwater_structures": ("stormwater_structures", None),
    "stormwater_channels": ("stormwater_channels", None),
    "hydrants": ("hydrants", None),
    "power_lines_council": ("power_lines", None),
    "cycleways": ("cycleways_lines", None),
    "reserve_carparks_accessways": ("reserve_carparks_accessways", None),
    "building_outlines": ("building_outlines", ["building_id", "name", "use_", "suburb_locality"]),
}

OSM_LAYERS = {
    "osm_driveways_service": lambda p: p.get("highway") == "service",
    "osm_footways_paths": lambda p: p.get("highway") in ("footway", "path", "cycleway", "pedestrian", "steps"),
    "osm_crossings": lambda p: p.get("highway") == "crossing" or "crossing" in p and p.get("osm_kind") == "point",
    "osm_kerbs": lambda p: "kerb" in p or p.get("barrier") == "kerb",
    "osm_traffic_islands_calming": lambda p: "traffic_calming" in p or p.get("area:highway") == "traffic_island"
                                             or p.get("crossing:island") == "yes",
    "osm_guardrails_barriers": lambda p: p.get("barrier") in ("guard_rail", "jersey_barrier", "bollard", "block", "cattle_grid",
                                                            "gate", "lift_gate", "handrail", "retaining_wall"),
    "osm_fences_walls_hedges": lambda p: p.get("barrier") in ("fence", "wall", "hedge"),
    "osm_power": lambda p: "power" in p,
    "osm_street_furniture": lambda p: p.get("highway") in ("street_lamp", "bus_stop", "traffic_signals", "stop", "give_way",
                                                          "speed_camera", "milestone") or p.get("amenity") in (
        "post_box", "bench", "waste_basket", "bicycle_parking", "drinking_water") or p.get("man_made") in ("street_cabinet",)
        or "traffic_sign" in p or p.get("emergency") == "fire_hydrant",
    "osm_parking_areas": lambda p: p.get("amenity") == "parking" and p.get("osm_kind") == "area",
    "osm_trees_treerows": lambda p: p.get("natural") in ("tree", "tree_row"),
}


def main():
    eng, allr = load_roads()
    log(f"frame: {len(eng.recs)} engineered roads, {len(allr.recs)} streets")
    stats = {"frame": "engineered = roads_engineered.json (145 roads); street = data/cache/osm/queenstown_roads.json (all ways)", "corridor_m": CORR_M,
             "layers": {}}
    only = set(sys.argv[1:])
    cways = load_features(Q / "carriageways_game.geojson")
    for name, (stem, keep) in QLDC_LAYERS.items():
        if only and name not in only:
            continue
        feats = load_features(Q / f"{stem}_game.geojson")
        extra = sign_facing(feats, cways) if name == "signs" else None
        st, _ = process_layer(name, feats, eng, allr, keep, extra)
        st["source"] = f"QLDC {stem}"
        stats["layers"][name] = st
        if name == "kerb_channel":
            stats["check_kerb_vs_game_edge"] = kerb_check(feats, eng)
            per_way = {}
            stats["check_kerb_vs_osm_street_edge"] = kerb_check(feats, allr, per_way)
            (OUT / "street_kerb_widths.json").write_text(json.dumps({
                "note": "Per OSM way of data/cache/osm/queenstown_roads.json: median distance kerb-to-kerb measured from QLDC "
                        "RAMM kerb lines (both sides present in 50 m bins, parallel within 20 deg, within 14 m of the centreline), "
                        "and the median lateral shift of the kerb-defined centre from the OSM centreline (+ = to the left of "
                        "the way's digitising direction). Kerb lines are copyright QLDC (RAMM export), licence pending.",
                "ways": per_way}, indent=1))
            unl = [(g, p) for g, p in feats if "kerb" not in str(p.get("road_channel_type") or "").lower()]
            rows = parallel_offsets(unl, allr)
            stats["check_unlined_channel_vs_street_edge_m"] = pct([r[3] - allr.half[r[0]] / 100 for r in rows], (5, 25, 50, 75, 95))
        if name == "carriageways_ramm":
            stats["check_ramm_centreline_vs_game"] = carriageway_check(feats, eng)
        del feats
    if OSMF.exists():
        osm = load_features(OSMF)
        for name, pred in OSM_LAYERS.items():
            if only and name not in only:
                continue
            feats = [(g, p) for g, p in osm if pred(p)]
            st, _ = process_layer(name, feats, eng, allr, None)
            st["source"] = "OpenStreetMap (ODbL)"
            stats["layers"][name] = st
        del osm
    if not only or "parcels" in only:
        parcels = load_features(Q / "parcels_all_game.geojson")
        stats["parcel_frontages"] = frontage(parcels, eng, allr)
        del parcels
    p = OUT / "corridor_stats.json"
    if only and p.exists():
        old = json.loads(p.read_text())
        old["layers"].update(stats["layers"])
        for k, v in stats.items():
            if k != "layers":
                old[k] = v
        stats = old
    p.write_text(json.dumps(stats, indent=1))
    log("done")


if __name__ == "__main__":
    main()
