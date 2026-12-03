#!/usr/bin/env python3
"""
NZ-Drive road network builder (roads agent).

Builds the complete drivable road network as ONE construction:
  * centrelines: the 145 engineered roads (roads_engineered.json, fixed frame, never moved) plus every other
    non-track OSM way (data/cache/osm/queenstown_roads.json) not already covered by them; new-road ends are snapped
    onto the road they join so every junction is exact;
  * widths: council RAMM carriageway sections (cway_width, matched by name and proximity, offset reported) where
    recorded, otherwise class values (NZS 4404:2010 Table 3.2 local roads; Austroads AGRD Part 3 Table 4.3 lane
    widths); the 145 engineered roads keep their v55 cross-sections (nz_road_xsection);
  * carriageway surface = union of every road's seal polygon with kerb returns filleted inside junction zones
    (6 m urban / 9 m rural, NZS 4404 Fig 3.x / Austroads AGRD Part 4A), roundabout islands as holes, turning heads at
    urban dead ends; rural roads carry a gravel shoulder band that the shader breaks up;
  * vertical design: per-road longitudinal profile fitted to the terrain (smoothed for vertical curves), minor-road
    ends tied to the major road's surface, 3% crown (Austroads AGRD Part 3 sect. 4.2.4);
  * kerb and channel along the union boundary where the council records kerb (or the road is kerbed by class), so
    kerbs return round every corner by construction; council footpath polygons as real footpaths;
  * output: 500 m tiles of glTF (.glb) meshes with per-vertex road-frame data in UV channels for the road shader,
    plus road_edges.json / road_corridor.geojson for the other agents.

Run (light, no Unreal):  .venv/bin/python3 scripts/build_road_network.py --stage qtown
Outputs: data/work/roads/net/<stage>/tiles/*.glb, tiles.json, stats.json, preview PNGs.
"""
import argparse
import json
import math
import os
import struct
import sys
import time
from collections import defaultdict

import numpy as np
import shapely
from PIL import Image
from shapely import STRtree
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box, mapping
from shapely.ops import unary_union

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NZDATA = os.path.join(ROOT, "ue5", "NZDrive", "Content", "NZData")
QLDC = os.path.join(ROOT, "data", "real", "vectors", "qldc")
OUT_ROOT = os.path.join(ROOT, "data", "work", "roads", "net")
sys.path.insert(0, os.path.join(ROOT, "ue5", "NZDrive", "Content", "Python"))
import nz_road_xsection as xsec  # noqa: E402
import nz_streaming as STREAM  # noqa: E402  (offline grid maths; NZ_STREAMING.md)

# Stage areas (UE cm boxes). Stages are cumulative: each later stage includes the earlier ones.
STAGES = {
    "qtown": [(-944000.0, 330000.0, -735000.0, 520000.0)],             # central Queenstown, Queenstown Hill, Fernhill
    "all": None,                                                        # whole map (coverage runs)
}
TILE_CM = 50000.0
CLASS_RANK = {"trunk": 5, "Highway": 5, "secondary": 4, "Secondary": 4, "secondary_link": 3, "tertiary": 3,
              "Tertiary": 3, "tertiary_link": 2, "unclassified": 1, "residential": 1, "living_street": 0, "service": 0}
# kerb-return radii (cm): NZS 4404:2010 local roads 6 m; rural/collector 9 m (Austroads AGRD Part 4A)
RETURN_URBAN = 600.0
RETURN_RURAL = 900.0
CROWN = 0.03
SURFACE_OFFSET = 16.0
GROUND_CLEARANCE = 4.0  # minimum road surface height above the terrain the level is built from   # road surface above the (carved) terrain formation, as for the v54/v55 spline roads


def log(*a):
    print("[RoadNet]", *a, flush=True)


# ---------------------------------------------------------------------------------------------
# terrain
# ---------------------------------------------------------------------------------------------
class Terrain:
    """Bilinear sampler of the game heightmap (size/georef from map_manifest.json; any resolution)."""

    def __init__(self, manifest, path=None):
        self.m = manifest
        path = path or os.path.join(NZDATA, manifest.get("heightmap_file", "Queenstown_Height_16bit.png"))
        self.path = path
        a = np.array(Image.open(path), dtype=np.float64)
        self.h, self.w = a.shape
        self.sx, self.sy, sz = manifest["landscape_scale_x"], manifest["landscape_scale_y"], manifest["landscape_scale_z"]
        self.z = manifest["landscape_origin_z_cm"] + (a - 32768.0) * (sz / 128.0)
        self.hx = (self.w - 1) * self.sx * 0.5
        self.hy = (self.h - 1) * self.sy * 0.5

    def sample(self, x, y):
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        fx = np.clip((x + self.hx) / self.sx, 0, self.w - 1.001)
        fy = np.clip((y + self.hy) / self.sy, 0, self.h - 1.001)
        ix = np.floor(fx).astype(np.int64)
        iy = np.floor(fy).astype(np.int64)
        tx, ty = fx - ix, fy - iy
        z = self.z
        # UE landscape quads are two triangles split along the (0,0)-(1,1) diagonal: sample the same planes
        z00, z10, z01, z11 = z[iy, ix], z[iy, ix + 1], z[iy + 1, ix], z[iy + 1, ix + 1]
        upper = tx >= ty
        za = np.where(upper, z00 + tx * (z10 - z00) + ty * (z11 - z10), z00 + ty * (z01 - z00) + tx * (z11 - z01))
        return za


# ---------------------------------------------------------------------------------------------
# network assembly
# ---------------------------------------------------------------------------------------------
def project_osm(manifest):
    return lambda g: xsec.latlon_to_game_cm(g["lat"], g["lon"])     # the single frame conversion (nz_road_xsection)


def norm_name(s):
    return " ".join(str(s or "").upper().replace("-", " ").split())


COVERED_BY = {}      # engineered road index -> OSM way ids it absorbed (for measured widths)


def densify(xy, step):
    """Insert vertices so no segment is longer than step (cm); never moves existing vertices."""
    out = [xy[0]]
    for i in range(1, len(xy)):
        d = float(np.hypot(*(xy[i] - xy[i - 1])))
        k = max(1, int(math.ceil(d / step)))
        for j in range(1, k + 1):
            out.append(xy[i - 1] + (xy[i] - xy[i - 1]) * (j / k))
    return np.array(out)


class Road:
    __slots__ = ("idx", "rid", "name", "cls", "rank", "pts", "closed", "oneway", "lanes", "bridge", "engineered",
                 "half", "edge", "kerb_l", "kerb_r", "shoulder", "surface", "maint", "seed", "speed", "urban",
                 "cmode", "rrpm", "s", "zprof", "nopass", "council_width_m", "ramp")


def build_roads(manifest, stage_boxes):
    P = project_osm(manifest)
    eng = json.load(open(os.path.join(NZDATA, "roads_engineered.json")))
    osm = json.load(open(os.path.join(ROOT, "data", "cache", "osm", "queenstown_roads.json")))
    roads = []
    # 1. the fixed frame: engineered roads
    for r in eng["roads"]:
        xs = xsec.cross_section(r)
        rd = Road()
        rd.rid = r["id"]
        rd.name = r["name"]
        rd.cls = r["kind"]
        rd.rank = CLASS_RANK.get(r["kind"], 1)
        rd.pts = np.array([[p[0], p[1], p[2]] for p in r["points_cm"]], dtype=np.float64)
        rd.closed = bool(r.get("closed_loop"))
        rd.oneway = bool(r.get("oneway"))
        rd.lanes = int(r.get("lanes", 2))
        rd.bridge = bool(r.get("bridge"))
        rd.engineered = True
        rd.half = float(xs["seal_half_m"]) * 100.0
        rd.edge = float(xs["edge_line_m"]) * 100.0
        rd.kerb_l, rd.kerb_r = bool(xs["kerb_left"]), bool(xs["kerb_right"])
        rd.shoulder = bool(xs["gravel_shoulder"])
        rd.surface = "asphalt" if xs["asphalt"] else "chipseal"
        rd.maint = float(xs["maintenance"])
        rd.seed = float(xs["seed"])
        rd.speed = int(r.get("speed_limit_kph", 100))
        rd.urban = rd.speed <= 60
        rd.cmode = 0 if rd.closed else ((2 if rd.lanes >= 2 else 0) if rd.oneway else 1)
        rd.rrpm = bool(xs["rrpm"])
        rd.council_width_m = None
        roads.append(rd)
    eng_lines = [LineString(r.pts[:, :2]) for r in roads]
    etree = STRtree(eng_lines)

    # 2. every other non-track OSM way
    added, covered = 0, 0
    for el in osm["elements"]:
        if el.get("type") != "way":
            continue
        t = el.get("tags", {})
        h = t.get("highway")
        if h in (None, "track", "path", "footway", "cycleway", "steps", "bridleway", "construction", "proposed"):
            continue
        xy = np.array([P(g) for g in el["geometry"]], dtype=np.float64)
        if len(xy) < 2:
            continue
        ls = LineString(xy)
        # covered by an engineered road?  (>= 60% of its length within 4 m)
        near = etree.query(ls.buffer(600.0))
        if len(near):
            cov = unary_union([eng_lines[i].buffer(400.0) for i in near])
            if ls.intersection(cov).length >= 0.6 * ls.length:
                covered += 1
                host = min(near, key=lambda i: eng_lines[i].distance(ls.interpolate(0.5, normalized=True)))
                COVERED_BY.setdefault(int(roads[host].rid), []).append(int(el["id"]))
                continue
        xy = densify(xy, 500.0)
        rd = Road()
        rd.rid = el["id"]
        rd.name = t.get("name", t.get("ref", ""))
        rd.cls = h
        rd.rank = CLASS_RANK.get(h, 1)
        closed = len(xy) > 3 and np.hypot(*(xy[0] - xy[-1])) < 50.0
        if closed:
            xy = xy[:-1]
        rd.pts = np.column_stack([xy, np.zeros(len(xy))])
        rd.closed = closed
        ow = str(t.get("oneway", "")).lower()
        rd.oneway = ow in ("yes", "1", "true", "-1") or t.get("junction") == "roundabout"
        if ow == "-1":
            rd.pts = rd.pts[::-1].copy()
        try:
            rd.lanes = max(1, min(4, int(str(t.get("lanes", "")).split(";")[0])))
        except Exception:
            rd.lanes = 1 if (rd.oneway and t.get("junction") != "roundabout") else 2
        rd.bridge = t.get("bridge") in ("yes", "viaduct")
        rd.engineered = False
        sp = str(t.get("maxspeed", "")).split()[0] if t.get("maxspeed") else ""
        rd.speed = int(sp) if sp.isdigit() else (50 if h in ("residential", "living_street", "service") else 80)
        mx, my = xy[len(xy) // 2]
        rd.urban = rd.speed <= 60 and xsec._in_zone(mx, my, xsec.TOWN_ZONES)
        surf = str(t.get("surface", "")).lower()
        unsealed = surf in ("unpaved", "gravel", "compacted", "fine_gravel", "dirt", "ground", "earth", "pebblestone")
        rd.surface = "gravel" if unsealed else ("asphalt" if xsec._in_zone(mx, my, xsec.CENTRE_ZONES) else "chipseal")
        rd.council_width_m = None
        w_tag = None
        try:
            w_tag = float(str(t.get("width", "")).replace("m", "").strip())
        except Exception:
            pass
        if w_tag and 3.0 <= w_tag <= 20.0:
            rd.half = w_tag * 50.0
        elif rd.closed and t.get("junction") == "roundabout":
            rd.half = 400.0
        elif rd.oneway and rd.lanes == 1:
            rd.half = 225.0
        elif h in ("residential", "living_street"):
            rd.half = 350.0 if rd.urban else 300.0          # NZS 4404 local road 7.0 m kerb to kerb / 6 m rural seal
        elif h == "unclassified":
            rd.half = 325.0 if not unsealed else 275.0      # rural local 6.5 m seal / 5.5 m gravel
        elif h in ("service",):
            rd.half = 250.0
        else:
            rd.half = 350.0 * max(1, rd.lanes) / 2.0
        rd.kerb_l = rd.kerb_r = rd.urban and not unsealed
        rd.shoulder = not rd.urban
        rd.edge = 0.0
        rd.maint = 0.85 if h in ("residential", "unclassified") else 0.6
        rd.seed = ((int(el["id"]) * 2654435761) & 0xFFFFFFFF) % 100000 / 100000.0
        rd.cmode = 0 if rd.closed else ((2 if rd.lanes >= 2 else 0) if rd.oneway else (1 if rd.half >= 300.0 else 0))
        rd.rrpm = False
        roads.append(rd)
        added += 1
    log(f"engineered roads {len(eng['roads'])}; OSM ways covered by them {covered}; new ways added {added}")

    # stage filter (roads with any vertex inside a stage box)
    if stage_boxes:
        sb = unary_union([box(*b) for b in stage_boxes])
        roads = [r for r in roads if LineString(r.pts[:, :2]).intersects(sb)]
    for i, r in enumerate(roads):
        r.idx = i
    return roads


def apply_surveyed_centrelines(roads, report):
    """--centrelines surveyed: move every road onto its surveyed centre (data/work/roads/centreline_offset.json from
    scripts/measure_centreline_offsets.py), offsets smoothed over ~50 m and clamped to +-6 m. Off by default: the
    original centrelines are the game's fixed frame until the user decides otherwise."""
    f = os.path.join(ROOT, "data", "work", "roads", "centreline_offset.json")
    data = {q["id"]: q for q in json.load(open(f))["roads"]}
    moved = 0
    for r in roads:
        q = data.get(int(r.rid))
        if not q:
            continue
        smp = [(a_ * 100.0, b_) for a_, b_ in q["samples"] if b_ is not None]
        if len(smp) < 2:
            continue
        ss = np.array([a_ for a_, _ in smp])
        oo = np.clip(np.array([b_ for _, b_ in smp]) * 100.0, -600.0, 600.0)
        k = np.ones(5) / 5.0
        oo = np.convolve(np.pad(oo, 2, mode="edge"), k, mode="valid")
        s = chainage(r.pts, False)
        off = np.interp(s, ss, oo)
        d = np.gradient(r.pts[:, :2], axis=0)
        ln = np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-6)
        lx, ly = d[:, 1] / ln, -d[:, 0] / ln
        r.pts[:, 0] += lx * off
        r.pts[:, 1] += ly * off
        moved += 1
    report["centrelines"] = f"surveyed ({moved} roads moved)"


def apply_centreline_corrections(roads, report, out_dir):
    """Default construction ("corrected"): narrow correction of the game centrelines towards the surveyed centre
    (kerb-defined centre where council kerbs exist, else the LiDAR bench; scripts/measure_centreline_offsets.py).
    A stretch is corrected where the smoothed offset exceeds 1.0 m for at least 30 m, or where the uncorrected
    carriageway intersects a real building footprint. Shifts blend back to zero over 25 m; engineered roads keep
    their end points (junctions) fixed; new roads are re-snapped to whatever they join afterwards.
    Writes data/work/roads/centreline_corrections.json and building_intersections.json."""
    f = os.path.join(ROOT, "data", "work", "roads", "centreline_offset.json")
    data = {q["id"]: q for q in json.load(open(f))["roads"]}
    bl = json.load(open(os.path.join(ROOT, "data", "real", "corridor", "building_outlines.geojson")))["features"]
    blds = []
    for ft in bl:
        try:
            g = shapely.geometry.shape(ft["geometry"])
            if not g.is_valid:
                g = g.buffer(0)
            blds.append(g)
        except Exception:
            pass
    btree = STRtree(blds)
    stretches, hits_before = [], []
    total_m = 0.0
    for r in roads:
        if r.bridge:
            continue
        line = LineString(r.pts[:, :2] if not r.closed else np.vstack([r.pts[:, :2], r.pts[:1, :2]]))
        carriage = line.buffer(r.half, cap_style="flat")
        bhit = [blds[i] for i in btree.query(carriage, predicate="intersects") if blds[i].intersection(carriage).area > 1e4]
        hit_s = [line.project(b_.centroid) for b_ in bhit]
        for b_, sh in zip(bhit, hit_s):
            hits_before.append({"road": r.name, "id": int(r.rid), "chainage_m": round(sh / 100.0, 1),
                                "x": round(b_.centroid.x, 1), "y": round(b_.centroid.y, 1),
                                "overlap_m2": round(b_.intersection(carriage).area / 1e4, 1)})
        q = data.get(int(r.rid))
        if not q:
            continue
        ss = np.array([a_ * 100.0 for a_, _ in q["samples"]])
        oo = np.array([np.nan if b_ is None else b_ * 100.0 for _, b_ in q["samples"]])
        if len(ss) < 3 or np.all(np.isnan(oo)):
            continue
        # nan-aware running median over 5 samples (50 m)
        sm = np.array([np.nanmedian(oo[max(0, i - 2):i + 3]) if np.any(~np.isnan(oo[max(0, i - 2):i + 3])) else np.nan
                       for i in range(len(oo))])
        want = np.zeros(len(ss), dtype=bool)
        big = (np.abs(np.nan_to_num(sm)) > 100.0)
        i = 0
        while i < len(ss):
            if big[i]:
                j = i
                while j < len(ss) and big[j] and np.sign(sm[j]) == np.sign(sm[i]):
                    j += 1
                if j - i >= 3:
                    want[i:j] = True
                i = j
            else:
                i += 1
        for hs in hit_s:
            want |= (np.abs(ss - hs) <= 1500.0) & ~np.isnan(sm)
        if not want.any():
            continue
        target = np.where(want, np.clip(np.nan_to_num(sm), -600.0, 600.0), 0.0)
        # blend: spread each corrected sample with a 25 m cosine taper, keep the largest-magnitude contribution
        S = chainage(r.pts, False)
        off = np.zeros(len(S))
        for k in np.nonzero(want)[0]:
            d = np.abs(S - ss[k])
            w = np.where(d <= 500.0, 1.0, np.where(d <= 3000.0, 0.5 * (1 + np.cos(np.pi * (d - 500.0) / 2500.0)), 0.0))
            c = target[k] * w
            off = np.where(np.abs(c) > np.abs(off), c, off)
        if r.engineered:
            end_w = np.clip(np.minimum(S, S[-1] - S) / 2000.0, 0.0, 1.0)
            off *= end_w
        d = np.gradient(r.pts[:, :2], axis=0)
        ln = np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-6)
        r.pts[:, 0] += d[:, 1] / ln * off
        r.pts[:, 1] += -d[:, 0] / ln * off
        # record stretches
        moved = np.abs(off) > 10.0
        i = 0
        while i < len(S):
            if moved[i]:
                j = i
                while j < len(S) and moved[j]:
                    j += 1
                seg_len = S[j - 1] - S[i]
                total_m += seg_len / 100.0
                stretches.append({"road": r.name, "id": int(r.rid), "engineered": bool(r.engineered),
                                  "chainage_m": [round(S[i] / 100.0, 1), round(S[j - 1] / 100.0, 1)],
                                  "max_shift_m": round(float(np.max(np.abs(off[i:j]))) / 100.0, 2),
                                  "evidence": q["method"] + ("+building" if any(abs(hs - S[i]) < 3000 for hs in hit_s) else "")})
                i = j
            else:
                i += 1
    json.dump({"rule": "smoothed surveyed offset > 1.0 m over >= 30 m, or carriageway through a building; 25 m blends",
               "total_corrected_m": round(total_m, 1), "stretches": stretches},
              open(os.path.join(out_dir, "centreline_corrections.json"), "w"), indent=1)
    # intersections that remain after correction
    remain = []
    for r in roads:
        if r.bridge:
            continue
        line = LineString(r.pts[:, :2] if not r.closed else np.vstack([r.pts[:, :2], r.pts[:1, :2]]))
        carriage = line.buffer(r.half, cap_style="flat")
        for i in btree.query(carriage, predicate="intersects"):
            a_ = blds[i].intersection(carriage).area
            if a_ > 1e4:
                remain.append({"road": r.name, "id": int(r.rid), "x": round(blds[i].centroid.x, 1),
                               "y": round(blds[i].centroid.y, 1), "overlap_m2": round(a_ / 1e4, 1)})
    json.dump({"uncorrected": hits_before, "after_correction": remain},
              open(os.path.join(out_dir, "building_intersections.json"), "w"), indent=1)
    report["centrelines"] = {"mode": "corrected", "stretches": len(stretches), "total_corrected_m": round(total_m, 1),
                             "building_hits_uncorrected": len(hits_before), "building_hits_after": len(remain)}


def apply_council_widths(roads, report):
    """Width per new road from council RAMM carriageway sections (same name, within 15 m). Reports the offsets."""
    cw = json.load(open(os.path.join(QLDC, "carriageways_game.geojson")))["features"]
    secs = []
    for f in cw:
        g = f["geometry"]
        if not g or g["type"] != "LineString":
            continue
        w = f["properties"].get("cway_width")
        if not w:
            continue
        secs.append((norm_name(f["properties"].get("road_id")), LineString(g["coordinates"]), float(w),
                     str(f["properties"].get("pavement_type", "")), str(f["properties"].get("urban_rural", ""))))
    tree = STRtree([s[1] for s in secs])
    offs = []
    matched = 0
    for r in roads:
        if r.engineered:
            continue
        ls = LineString(r.pts[:, :2])
        nm = norm_name(r.name)
        cand = [secs[i] for i in tree.query(ls.buffer(1500.0)) if secs[i][0] == nm]
        if not cand:
            continue
        ws, os_ = [], []
        for t in np.linspace(0.05, 0.95, 7):
            p = ls.interpolate(t, normalized=True)
            best = min(cand, key=lambda c: c[1].distance(p))
            d = best[1].distance(p)
            if d < 1500.0:
                ws.append(best[2])
                os_.append(d / 100.0)
        if ws:
            w = float(np.median(ws))
            if 3.0 <= w <= 25.0:
                r.council_width_m = w
                r.half = w * 50.0
                matched += 1
                offs.extend(os_)
            if any("unsealed" in c[3].lower() for c in cand):
                r.surface = "gravel"
    offs = np.array(offs) if offs else np.zeros(1)
    report["council_width_matches"] = matched
    report["council_offset_m"] = {"n": int(len(offs)), "median": round(float(np.median(offs)), 2),
                                  "p90": round(float(np.percentile(offs, 90)), 2), "max": round(float(offs.max()), 2)}


LANE_WORDS = ("LANE", "MEWS", "ALLEY", "ROW", "ACCESS", "WALK", "SERVICE")


def is_lane(name):
    w = norm_name(name).split()
    return bool(w) and w[-1] in LANE_WORDS


def finalize_cmode(roads):
    """Centre-line mode after the real widths are known (TCD Part 5; KartaView 2019 checked on Church, Camp, Brecon,
    Man Streets and Kerry Drive): two-way roads with a seal of 6.0 m or more get a centre line, narrower ones none;
    one-way roads: lane lines with 2+ lanes; a single-lane one-way street 7 m or wider (parking both sides) gets
    continuous lane-edge lines; otherwise none."""
    for r in roads:
        if r.closed:
            r.cmode = 0
        elif r.oneway:
            r.cmode = 2 if r.lanes >= 2 else (3 if (r.half >= 350.0 and (r.kerb_l or r.kerb_r)) else 0)
        else:
            r.cmode = 1 if r.half >= 300.0 else 0


SURVEY_SUSPECT = []


def apply_measured_widths(roads, report):
    """Real kerb-face-to-kerb-face widths per OSM way (data/real/corridor/street_kerb_widths.json, from the council
    kerb survey). Applies to new ways by id and to the 145 engineered roads through the ways they absorbed; the
    real width wins over the class value. Ways without a survey get class medians of the measured distribution."""
    f = os.path.join(ROOT, "data", "real", "corridor", "street_kerb_widths.json")
    if not os.path.exists(f):
        return
    ways = json.load(open(f))["ways"]
    by_class = defaultdict(list)
    for w in ways.values():
        by_class[w.get("highway")].append(float(w["kerb_face_to_kerb_face_m_median"]))
    med = {k: float(np.median(v)) for k, v in by_class.items() if len(v) >= 5}
    n_new = n_eng = n_cls = n_lane = 0
    for r in roads:
        ids = COVERED_BY.get(int(r.rid), []) + [int(r.rid)] if r.engineered else [int(r.rid)]
        vals = [float(ways[str(i)]["kerb_face_to_kerb_face_m_median"]) for i in ids if str(i) in ways]
        if vals and r.council_width_m and float(np.median(vals)) < 0.7 * r.council_width_m and r.council_width_m <= 20.0:
            # the kerb survey pairs the traffic kerbs but misses parking bays (Church St: survey 8.0 m, council
            # carriageway 15 m, KartaView 2019 shows lane + angle parking + parallel parking): the carriageway wins
            r.half = r.council_width_m * 50.0
            r.kerb_l = r.kerb_r = True          # surveyed kerbs exist (the survey found them, just too close together)
            r.shoulder = False
            KERB_RECORDED[int(r.rid)] = (True, True)
            SURVEY_SUSPECT.append({"id": int(r.rid), "name": r.name, "survey_m": round(float(np.median(vals)), 2),
                                   "council_m": r.council_width_m})
        elif vals:
            w = float(np.median(vals))
            if 4.0 <= w <= 20.0 and (r.kerb_l or r.kerb_r or not r.engineered):
                r.half = w * 50.0
                if r.engineered:
                    n_eng += 1
                else:
                    n_new += 1
                    r.kerb_l = r.kerb_r = True
                    r.shoulder = False
        elif not r.engineered and r.council_width_m is None and is_lane(r.name):
            r.half = 250.0          # lanes / mews / alleys: council lane carriageways are ~5 m (e.g. Camp Lane 5.1, Campbell Lane 5.0)
            n_lane += 1
        elif not r.engineered and r.council_width_m is None and r.urban and r.cls in med:
            r.half = med[r.cls] * 50.0
            n_cls += 1
    # engineered roads: publish measured widths so NZRoadSplineActor (outside network stages) uses them too
    tab = {}
    for rid, wids in COVERED_BY.items():
        vals = [float(ways[str(i)]["kerb_face_to_kerb_face_m_median"]) for i in wids + [rid] if str(i) in ways]
        if vals:
            tab[str(rid)] = round(float(np.median(vals)), 2)
    json.dump({"source": "data/real/corridor/street_kerb_widths.json (QLDC RAMM kerb survey)", "kerb_to_kerb_m": tab},
              open(os.path.join(NZDATA, "road_widths_measured.json"), "w"), indent=1)
    caps = xsec._sign_caps()
    n_cap = 0
    for r in roads:
        c = caps.get(str(int(r.rid)))
        if c and not r.bridge and r.half > float(c) * 100.0:
            r.half = float(c) * 100.0
            n_cap += 1
    report["sign_post_width_caps"] = n_cap
    report["kerb_survey_overridden_by_council_width"] = SURVEY_SUSPECT
    report["measured_widths"] = {"new_ways": n_new, "engineered_roads": n_eng, "class_median_defaults": n_cls, "lanes_5m": n_lane,
                                 "class_medians_m": {k: round(v, 2) for k, v in med.items()}}


KERB_RECORDED = {}     # road id -> (left, right) kerb-and-channel recorded by the council (kerb_channel layer)


def apply_council_kerbs(roads, report):
    """Kerb presence per new road side from council kerb-and-channel lines (by geometry, not RAMM side labels)."""
    kc = json.load(open(os.path.join(QLDC, "kerb_channel_game.geojson")))["features"]
    lines = [LineString(f["geometry"]["coordinates"]) for f in kc if f["geometry"] and f["geometry"]["type"] == "LineString"
             and "kerb" in str(f["properties"].get("road_channel_type", "")).lower()]
    tree = STRtree(lines)
    n_with = 0
    for r in roads:
        if r.engineered:
            continue
        ls = LineString(r.pts[:, :2])
        near = [lines[i] for i in tree.query(ls.buffer(r.half + 300.0))]
        if not near:
            if r.council_width_m is not None:
                r.kerb_l = r.kerb_r = False
            continue
        votes = {1: 0, -1: 0}
        for t in np.linspace(0.05, 0.95, 9):
            p = ls.interpolate(t, normalized=True)
            q = ls.interpolate(min(ls.length, ls.project(p) + 100.0))
            dx, dy = q.x - p.x, q.y - p.y
            ln = math.hypot(dx, dy) or 1.0
            lx, ly = dy / ln, -dx / ln                     # UE left of travel
            for sgn in (1, -1):
                probe = Point(p.x + lx * sgn * r.half, p.y + ly * sgn * r.half)
                if min(l.distance(probe) for l in near) < 150.0:
                    votes[sgn] += 1
        r.kerb_l = votes[1] >= 3
        r.kerb_r = votes[-1] >= 3
        KERB_RECORDED[int(r.rid)] = (r.kerb_l, r.kerb_r)
        if r.kerb_l or r.kerb_r:
            r.shoulder = False
            n_with += 1
    report["roads_with_council_kerb"] = n_with


def snap_junctions(roads):
    """Snap new-road end vertices onto the road they meet (engineered roads never move). Returns junction points."""
    lines = [LineString(r.pts[:, :2]) for r in roads]
    tree = STRtree(lines)
    junctions = []
    for r in roads:
        if r.engineered or r.closed:
            continue
        for end in (0, -1):
            p = Point(r.pts[end, 0], r.pts[end, 1])
            best, bd = None, 300.0
            for j in tree.query(p.buffer(300.0)):
                if j == r.idx:
                    continue
                d = lines[j].distance(p)
                if d < bd:
                    bd, best = d, j
            if best is None:
                continue
            q = lines[best].interpolate(lines[best].project(p))
            r.pts[end, 0], r.pts[end, 1] = q.x, q.y
            junctions.append((q.x, q.y, best, r.idx))
    # shared interior vertices / engineered junctions (aprons)
    eng = json.load(open(os.path.join(NZDATA, "roads_engineered.json")))
    for ap in eng.get("aprons", []):
        junctions.append((ap["x"], ap["y"], -1, -1))
    return junctions


# ---------------------------------------------------------------------------------------------
# vertical design
# ---------------------------------------------------------------------------------------------
def chainage(pts, closed):
    d = np.hypot(np.diff(pts[:, 0]), np.diff(pts[:, 1]))
    s = np.concatenate([[0.0], np.cumsum(d)])
    return s


def gaussian_smooth(z, s, sigma_cm, pinned):
    """Smooth z(s) with a Gaussian of sigma along chainage; pinned indices keep their value (soft-blended back)."""
    if len(z) < 3:
        return z.copy()
    out = np.empty_like(z)
    for i in range(len(z)):
        w = np.exp(-0.5 * ((s - s[i]) / sigma_cm) ** 2)
        out[i] = np.sum(w * z) / np.sum(w)
    for i, zi in pinned.items():
        # blend the pin into its neighbourhood so the profile meets it without a kink
        w = np.exp(-0.5 * ((s - s[i]) / sigma_cm) ** 2)
        out = out + (zi - out[i]) * w
    return out


def design_profiles(roads, terrain, junctions):
    """Engineered roads: same surface the spline actor produces (terrain + 16 cm, light smoothing).
    New roads: terrain + 16 cm along the centreline, smoothed (sigma 12 m, vertical curves), ends tied to the
    surface of the road they join. Done in rank order so majors are fixed before minors tie in."""
    order = sorted(roads, key=lambda r: -r.rank)
    by_idx = {r.idx: r for r in roads}
    lines = {r.idx: LineString(r.pts[:, :2]) for r in roads}
    done = {}

    def surface_z_on(rd, x, y):
        ls = lines[rd.idx]
        s = ls.project(Point(x, y))
        z = np.interp(s, rd.s, rd.zprof)
        lat = ls.distance(Point(x, y))
        return z - CROWN * min(lat, rd.half)

    for r in order:
        r.s = chainage(r.pts, r.closed)
        tz = terrain.sample(r.pts[:, 0], r.pts[:, 1]) + SURFACE_OFFSET
        if r.engineered:
            if r.bridge:
                z = r.pts[:, 2] + 23.0          # deck level from the LiDAR DSM (engineer_nz_roads.py --bridge-decks-from-dsm)
            elif r.closed:
                z = np.full(len(tz), float(np.mean(tz)))
            else:
                z = tz.copy()
                for _ in range(2):
                    z[1:-1] = 0.2 * z[:-2] + 0.6 * z[1:-1] + 0.2 * z[2:]
            r.zprof = z
            done[r.idx] = True
            continue
        # resample densely for a good profile, then back to vertices
        pins = {}
        for end in (0, len(r.pts) - 1):
            x, y = r.pts[end, 0], r.pts[end, 1]
            for j in junctions:
                if j[3] == r.idx and abs(j[0] - x) < 1.0 and abs(j[1] - y) < 1.0 and j[2] in done:
                    pins[end] = surface_z_on(by_idx[j[2]], x, y)
        if r.closed:
            r.zprof = np.full(len(tz), float(np.mean(tz)))
        elif r.bridge:
            # deck spans straight between its abutments (never follows the ground into the channel), small camber
            z0 = pins.get(0, tz[0])
            z1 = pins.get(len(r.pts) - 1, tz[-1])
            u = r.s / max(r.s[-1], 1.0)
            r.zprof = z0 + (z1 - z0) * u + min(45.0, r.s[-1] * 0.0018) * 4.0 * u * (1.0 - u)
        else:
            r.zprof = gaussian_smooth(tz, r.s, 1200.0, pins)
        done[r.idx] = True
        r.pts[:, 2] = r.zprof


def sight_nopass(r):
    """No-passing bits per vertex (1 = travelling along the points, 2 = against), TCD Part 5 / Austroads sight
    distance with a smoothed profile (so terrain stair-steps never read as crests)."""
    n = len(r.pts)
    np_bits = np.zeros(n, dtype=np.int32)
    if r.closed or r.oneway or r.speed < 70 or r.cmode != 1 or r.s[-1] < 15000.0:
        return np_bits
    need = 22000.0 if r.speed >= 90 else (17000.0 if r.speed >= 75 else 14000.0)
    max_dev = 450.0 + r.half
    zs = gaussian_smooth(r.zprof, r.s, 3000.0, {})
    S = r.s
    for i in range(n):
        for bit, sgn in ((1, 1.0), (2, -1.0)):
            s_end = S[i] + sgn * need
            if s_end < 0 or s_end > S[-1]:
                continue
            p0 = np.array([r.pts[i, 0], r.pts[i, 1], zs[i] + 115.0])
            x1, y1 = np.interp(s_end, S, r.pts[:, 0]), np.interp(s_end, S, r.pts[:, 1])
            p1 = np.array([x1, y1, np.interp(s_end, S, zs) + 115.0])
            ab = p1[:2] - p0[:2]
            ab2 = max(float(ab @ ab), 1.0)
            blocked = False
            for k in range(1, 16):
                t = k / 16.0
                sk = S[i] + sgn * need * t
                q = np.array([np.interp(sk, S, r.pts[:, 0]), np.interp(sk, S, r.pts[:, 1])])
                tp = min(1.0, max(0.0, float((q - p0[:2]) @ ab) / ab2))
                dev = np.hypot(*(q - (p0[:2] + ab * tp)))
                zl = p0[2] + (p1[2] - p0[2]) * t
                if dev > max_dev or np.interp(sk, S, zs) > zl:
                    blocked = True
                    break
            if blocked:
                np_bits[i] |= bit
    return np_bits


# ---------------------------------------------------------------------------------------------
# surface polygons
# ---------------------------------------------------------------------------------------------
def road_polygon(r, extra=0.0):
    """Variable-width seal polygon (half + extra each side), flat ends, round joins."""
    ls = LineString(r.pts[:, :2] if not r.closed else np.vstack([r.pts[:, :2], r.pts[:1, :2]]))
    return ls.buffer(r.half + extra, cap_style="flat", join_style="round", quad_segs=6)


BUILDINGS = {"real": None}


def classify_buildings(roads, out_dir, region):
    """Split building footprints that a carriageway touches into stale (the council RAMM carriageway of a road runs
    through it: the building was demolished for the road, e.g. the Town Centre Arterial) and real (kept; the road
    surface is cut back around it). Writes stale_buildings.json for the buildings agent."""
    bl = json.load(open(os.path.join(ROOT, "data", "real", "corridor", "building_outlines.geojson")))["features"]
    blds = []
    for ft in bl:
        try:
            g = shapely.geometry.shape(ft["geometry"])
            g = g if g.is_valid else g.buffer(0)
            if region is None or g.intersects(region):
                blds.append((g, ft.get("properties", {})))
        except Exception:
            pass
    cw = json.load(open(os.path.join(QLDC, "carriageways_game.geojson")))["features"]
    cpolys = [LineString(f["geometry"]["coordinates"]).buffer(float(f["properties"].get("cway_width") or 6.0) * 50.0, cap_style="flat")
              for f in cw if f["geometry"] and f["geometry"]["type"] == "LineString"]
    ctree = STRtree(cpolys)
    carriage = unary_union([road_polygon(r) for r in roads if not r.bridge])
    stale, real = [], []
    btree = STRtree([b[0] for b in blds])
    for i in btree.query(carriage, predicate="intersects"):
        g, props = blds[i]
        if g.intersection(carriage).area < 1e4:
            continue
        council = any(cpolys[k].intersection(g).area > 2e4 for k in ctree.query(g, predicate="intersects"))
        rec = {"x": round(g.centroid.x, 1), "y": round(g.centroid.y, 1), "area_m2": round(g.area / 1e4, 1),
               "overlap_m2": round(g.intersection(carriage).area / 1e4, 1),
               "building_id": props.get("building_id") or props.get("objectid") or props.get("id")}
        (stale if council else real).append(rec)
        if not council:
            BUILDINGS.setdefault("polys", []).append(g.buffer(30.0))
    BUILDINGS["real"] = unary_union(BUILDINGS.get("polys", [])) if BUILDINGS.get("polys") else None
    # every footprint within reach of a road (berms and paths stop 0.5 m short of a building)
    near = carriage.buffer(800.0)
    BUILDINGS["all"] = unary_union([b[0].buffer(50.0) for b in blds if b[0].intersects(near)]) if blds else None
    json.dump({"stale_drop_these": stale, "real_road_cut_back": real,
               "rule": "stale = the council RAMM carriageway also runs through the footprint (> 2 m2)"},
              open(os.path.join(out_dir, "building_conflicts.json"), "w"), indent=1)
    return len(stale), len(real)


def all_osm_lines(manifest):
    """Every OSM way of any highway type (incl. pedestrian, footway, service, steps): used to tell a real cul-de-sac
    from a street that continues as a mall or path."""
    P = project_osm(manifest)
    osm = json.load(open(os.path.join(ROOT, "data", "cache", "osm", "queenstown_roads.json")))
    out = []
    for el in osm["elements"]:
        if el.get("type") == "way" and el.get("geometry"):
            out.append(LineString([P(g) for g in el["geometry"]]))
    return out


def build_surface(roads, junctions, region, other_lines=()):
    seals = []
    shoulders = []
    for r in roads:
        if r.engineered and r.bridge:
            continue          # engineered bridge decks stay with NZRoadSplineActor / the structures agent
        seals.append(road_polygon(r))
        if r.shoulder:
            shoulders.append(road_polygon(r, 160.0))
    U = unary_union(seals)
    # kerb returns / corner fillets only inside junction zones
    jz_urban, jz_rural = [], []
    for (x, y, a, b) in junctions:
        rads = [roads[k] for k in (a, b) if 0 <= k < len(roads)]
        urban = all(rr.urban for rr in rads) if rads else True
        (jz_urban if urban else jz_rural).append(Point(x, y).buffer(1800.0))
    F = []
    for zones, R in ((jz_urban, RETURN_URBAN), (jz_rural, RETURN_RURAL)):
        if zones:
            Z = unary_union(zones)
            F.append(U.buffer(R, quad_segs=8).buffer(-R, quad_segs=8).intersection(Z))
    # turning heads at urban dead ends of new residential roads
    heads = []
    endpoints = defaultdict(int)
    for r in roads:
        if r.closed:
            continue
        for end in (0, -1):
            endpoints[(round(r.pts[end, 0] / 100), round(r.pts[end, 1] / 100))] += 1
    lines = [LineString(r.pts[:, :2]) for r in roads]
    tree = STRtree(lines)
    # other OSM ways (paths, malls, service lanes) that a dead-end street continues into
    own = STRtree(lines)
    others_f = [ol for ol in other_lines if not len(own.query(ol, predicate="covered_by"))]
    other_lines = [ol for ol in others_f if all(ol.hausdorff_distance(lines[k]) > 300.0 for k in own.query(ol.buffer(300.0)))]
    otree = STRtree(other_lines) if other_lines else None
    for r in roads:
        if r.engineered or r.closed or not r.urban or r.cls not in ("residential", "living_street"):
            continue
        for end in (0, -1):
            p = Point(r.pts[end, 0], r.pts[end, 1])
            others = [j for j in tree.query(p.buffer(200.0)) if j != r.idx and lines[j].distance(p) < 200.0]
            continues = otree is not None and any(other_lines[k].distance(p) < 500.0 and other_lines[k].length > 1.0
                                                  and not other_lines[k].equals(lines[r.idx]) for k in otree.query(p.buffer(500.0)))
            length_ok = lines[r.idx].length > 4000.0
            if not others and not continues and length_ok:
                heads.append(p.buffer(max(r.half + 150.0, 750.0), quad_segs=10))   # NZS 4404 turning head ~15 m dia
    seal = unary_union([U] + F + heads)
    shoulder = unary_union(shoulders).difference(seal) if shoulders else Polygon()
    # a road may not pass through a real building: cut the surface back 0.3 m from every building footprint that the
    # council carriageway does not also run through (those footprints are stale and listed for the buildings agent)
    if BUILDINGS["real"] is not None:
        seal = seal.difference(BUILDINGS["real"])
        shoulder = shoulder.difference(BUILDINGS["real"])
    if region is not None:
        seal = seal.intersection(region)
        shoulder = shoulder.intersection(region)
    return seal, shoulder


# ---------------------------------------------------------------------------------------------
# meshing
# ---------------------------------------------------------------------------------------------
def triangulate(poly, cell=250.0):
    """Constrained triangulation with interior density: split the polygon on a cell grid and CDT each piece."""
    if poly.is_empty:
        return np.zeros((0, 3, 2))
    minx, miny, maxx, maxy = poly.bounds
    xs = np.arange(math.floor(minx / cell) * cell, maxx + cell, cell)
    ys = np.arange(math.floor(miny / cell) * cell, maxy + cell, cell)
    cells = [box(x, y, x + cell, y + cell) for x in xs[:-1] for y in ys[:-1]]
    tree = STRtree(cells)
    hit = tree.query(poly, predicate="intersects")
    pieces = shapely.intersection(np.array(cells, dtype=object)[hit], poly)
    tris = []
    for pc in pieces:
        if pc.is_empty:
            continue
        geoms = pc.geoms if hasattr(pc, "geoms") else [pc]
        for g in geoms:
            if g.geom_type != "Polygon" or g.area < 1.0:
                continue
            t = shapely.constrained_delaunay_triangles(g)
            for tri in t.geoms:
                c = np.array(tri.exterior.coords)[:3]
                tris.append(c)
    return np.array(tris) if tris else np.zeros((0, 3, 2))


def weld(tris):
    """Unique vertices (1 mm grid) + index buffer, CCW seen from above (+Z up in UE)."""
    flat = tris.reshape(-1, 2)
    key = np.round(flat * 10.0).astype(np.int64)
    uniq, inv = np.unique(key, axis=0, return_inverse=True)
    verts = uniq.astype(np.float64) / 10.0
    idx = inv.reshape(-1, 3)
    a, b, c = verts[idx[:, 0]], verts[idx[:, 1]], verts[idx[:, 2]]
    cross = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    flip = cross < 0
    idx[flip] = idx[flip][:, [0, 2, 1]]
    keep = np.abs(cross) > 1e-3
    return verts, idx[keep]


class Frame:
    """Nearest-road queries for per-vertex road-frame attributes and surface heights."""

    def __init__(self, roads, junctions):
        self.roads = roads
        segs, owner, s0 = [], [], []
        for r in roads:
            pts = r.pts[:, :2]
            if r.closed:
                pts = np.vstack([pts, pts[:1]])
            ss = chainage(pts, False)
            for i in range(len(pts) - 1):
                segs.append(LineString([pts[i], pts[i + 1]]))
                owner.append(r.idx)
                s0.append(ss[i])
        self.segs = segs
        self.owner = np.array(owner)
        self.s0 = np.array(s0)
        self.tree = STRtree(segs)
        self.junc = np.array([(j[0], j[1]) for j in junctions]) if junctions else np.zeros((0, 2))
        self.jtree = STRtree([Point(j) for j in self.junc]) if len(self.junc) else None

    def query(self, xy):
        """For each point: owning road index, chainage S (cm), signed lateral L (cm, + = left of travel),
        junction distance (cm), and surface z (cm)."""
        n = len(xy)
        road = np.full(n, -1)
        S = np.zeros(n)
        L = np.zeros(n)
        Z = np.zeros(n)
        J = np.full(n, 1e7)
        pts = shapely.points(xy)
        cand_pt, cand_seg = self.tree.query(pts, predicate="dwithin", distance=1500.0)
        best = {}
        for pi, si in zip(cand_pt, cand_seg):
            seg = self.segs[si]
            r = self.roads[self.owner[si]]
            d = seg.distance(pts[pi])
            # priority: inside a road's seal -> highest rank wins; else nearest edge distance
            inside = d <= r.half + 5.0
            score = (0 if inside else 1, -r.rank if inside else d - r.half, d)
            if pi not in best or score < best[pi][0]:
                best[pi] = (score, si, d)
        for pi, (score, si, d) in best.items():
            seg = self.segs[si]
            ri = self.owner[si]
            r = self.roads[ri]
            (x0, y0), (x1, y1) = seg.coords
            dx, dy = x1 - x0, y1 - y0
            l2 = max(dx * dx + dy * dy, 1e-6)
            px, py = xy[pi]
            t = min(1.0, max(0.0, ((px - x0) * dx + (py - y0) * dy) / l2))
            s = self.s0[si] + t * math.sqrt(l2)
            lx, ly = dy, -dx                                 # UE left of travel (X fwd, Y right)
            sgn = 1.0 if ((px - x0) * lx + (py - y0) * ly) >= 0 else -1.0
            road[pi] = ri
            S[pi] = s
            L[pi] = sgn * d
            zc = np.interp(s, r.s, r.zprof)
            Z[pi] = zc - CROWN * min(d, r.half) + 2.0
        if self.jtree is not None:
            jp, jj = self.jtree.query(pts, predicate="dwithin", distance=3000.0)
            for pi, ji in zip(jp, jj):
                dd = math.hypot(xy[pi, 0] - self.junc[ji, 0], xy[pi, 1] - self.junc[ji, 1])
                if dd < J[pi]:
                    J[pi] = dd
        return road, S, L, J, Z


def blend_junction_z(xy, road, Z, frame):
    """Smooth the surface across junction seams: average z with neighbours' road surfaces within 4 m."""
    return Z


# ---------------------------------------------------------------------------------------------
# glTF writer (positions in metres, glTF Y-up; UE import maps (x, y, z)_gltf -> (x, z, y)_ue and scales x100)
# ---------------------------------------------------------------------------------------------
def write_glb(path, prims, origin):
    """prims: list of dict(verts (n,3) UE cm, idx (m,3), normals (n,3), uvs: list of (n,2), material name)."""
    bin_parts = []
    views, accessors, meshes_prims, materials = [], [], [], []
    mat_index = {}
    off = 0

    def add(arr, target, comp=5126, typ="VEC3", minmax=False):
        nonlocal off
        b = arr.tobytes()
        pad = (-len(b)) % 4
        views.append({"buffer": 0, "byteOffset": off, "byteLength": len(b), **({"target": target} if target else {})})
        acc = {"bufferView": len(views) - 1, "componentType": comp, "count": int(arr.shape[0]), "type": typ}
        if minmax:
            acc["min"] = arr.min(axis=0).tolist()
            acc["max"] = arr.max(axis=0).tolist()
        accessors.append(acc)
        bin_parts.append(b + b"\0" * pad)
        off += len(b) + pad
        return len(accessors) - 1

    for p in prims:
        v = p["verts"] - origin[None, :]
        pos = np.column_stack([v[:, 0], v[:, 2], v[:, 1]]).astype(np.float32) / 100.0
        nrm = np.column_stack([p["normals"][:, 0], p["normals"][:, 2], p["normals"][:, 1]]).astype(np.float32)
        # (x, y, z)_ue -> (x, z, y)_gltf mirrors handedness: swap two indices to keep the faces' facing
        idx = p["idx"][:, [0, 2, 1]].astype(np.uint32).reshape(-1)
        attrs = {"POSITION": add(pos, 34962, minmax=True), "NORMAL": add(nrm, 34962)}
        for k, uv in enumerate(p["uvs"]):
            attrs[f"TEXCOORD_{k}"] = add(uv.astype(np.float32), 34962, typ="VEC2")
        ia = add(idx, 34963, comp=5125, typ="SCALAR")
        mn = p["material"]
        if mn not in mat_index:
            mat_index[mn] = len(materials)
            materials.append({"name": mn})
        meshes_prims.append({"attributes": attrs, "indices": ia, "material": mat_index[mn]})
    gltf = {"asset": {"version": "2.0", "generator": "nz-drive build_road_network"},
            "scene": 0, "scenes": [{"nodes": [0]}],
            "nodes": [{"mesh": 0, "name": os.path.splitext(os.path.basename(path))[0]}],
            "meshes": [{"primitives": meshes_prims}], "materials": materials,
            "buffers": [{"byteLength": off}], "bufferViews": views, "accessors": accessors}
    js = json.dumps(gltf).encode()
    js += b" " * ((-len(js)) % 4)
    blob = b"".join(bin_parts)
    with open(path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(blob)))
        f.write(struct.pack("<II", len(js), 0x4E4F534A))
        f.write(js)
        f.write(struct.pack("<II", len(blob), 0x004E4942))
        f.write(blob)


def vertex_normals(verts, idx):
    n = np.zeros_like(verts)
    a, b, c = verts[idx[:, 0]], verts[idx[:, 1]], verts[idx[:, 2]]
    fn = np.cross(b - a, c - a)
    for k in range(3):
        np.add.at(n, idx[:, k], fn)
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    n = n / np.maximum(ln, 1e-9)
    n[n[:, 2] < 0] *= -1.0
    return n


# ---------------------------------------------------------------------------------------------
# kerbs along the surface boundary
# ---------------------------------------------------------------------------------------------
def kerb_rings(seal, roads, frame):
    """Boundary pieces of the seal polygon that are kerbed (nearest road has kerb on that side)."""
    out = []
    geoms = seal.geoms if hasattr(seal, "geoms") else [seal]
    for g in geoms:
        for ring in [g.exterior] + list(g.interiors):
            c = np.array(ring.coords)
            if len(c) < 3:
                continue
            # densify to <= 1.5 m
            dense = [c[0]]
            for i in range(1, len(c)):
                d = np.hypot(*(c[i] - c[i - 1]))
                k = max(1, int(math.ceil(d / 150.0)))
                for j in range(1, k + 1):
                    dense.append(c[i - 1] + (c[i] - c[i - 1]) * j / k)
            dense = np.array(dense)
            road, S, L, J, Z = frame.query(dense)
            kerbed = np.zeros(len(dense), dtype=bool)
            for i in range(len(dense)):
                ri = road[i]
                if ri < 0:
                    continue
                r = roads[ri]
                kerbed[i] = (r.kerb_l if L[i] >= 0 else r.kerb_r)
            # runs of kerbed points
            run = []
            for i in range(len(dense)):
                if kerbed[i]:
                    run.append(i)
                elif run:
                    if len(run) >= 3:
                        out.append((dense[run], Z[run]))
                    run = []
            if len(run) >= 3:
                out.append((dense[run], Z[run]))
    return out


def kerb_mesh(polyline, zs, inside_poly):
    """Extrude kerb + channel along a boundary polyline. Outward = away from the seal polygon."""
    # profile across (offset cm outward from the seal edge, z cm above the seal surface)
    prof = [(-30.0, 0.5), (-15.0, -2.0), (0.0, -0.3), (2.0, 13.5), (4.0, 15.0), (15.0, 15.5), (17.0, -40.0)]
    n = len(polyline)
    verts, uvs = [], []
    for i in range(n):
        a = polyline[max(0, i - 1)]
        b = polyline[min(n - 1, i + 1)]
        d = b - a
        ln = math.hypot(*d) or 1.0
        nx, ny = d[1] / ln, -d[0] / ln
        # make the normal point out of the seal
        probe = Point(polyline[i][0] + nx * 40.0, polyline[i][1] + ny * 40.0)
        if inside_poly.contains(probe):
            nx, ny = -nx, -ny
        for (o, h) in prof:
            verts.append((polyline[i][0] + nx * o, polyline[i][1] + ny * o, zs[i] + h))
    verts = np.array(verts)
    m = len(prof)
    idx = []
    for i in range(n - 1):
        for k in range(m - 1):
            a0, a1 = i * m + k, i * m + k + 1
            b0, b1 = (i + 1) * m + k, (i + 1) * m + k + 1
            idx.append((a0, b0, b1))
            idx.append((a0, b1, a1))
    idx = np.array(idx)
    # orientation: faces must face up/outward; fix by checking the top face normal
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(polyline, axis=0).T))])
    uv_s = np.repeat(s / 100.0, m)
    uv_w = np.tile(np.array([o for o, _ in prof]) / 100.0, n)
    return verts, idx, uv_s, uv_w


# ---------------------------------------------------------------------------------------------
# footpaths (council polygons)
# ---------------------------------------------------------------------------------------------
FP_KERB_H = 15.0      # kerb upstand: footpath back of kerb above the channel / seal edge (NZS 4404 / QLDC CoP 150 mm)
FP_XFALL = 0.02       # footpath crossfall towards the kerb (2 %)
FP_ROAD_REF_CM = 400.0  # within 4 m of the seal edge the footpath is road-referenced; beyond, it follows the ground
FP_BLEND_CM = 800.0     # gentle: the 2 m terrain grid cannot follow a steep blend


def junction_smooth_z(v2, road, J, Z, frame, radius=400.0):
    """Near junctions the nearest-road surface jumps where two roads meet at different levels (Church / Camp St: 46 cm),
    which put steps into the kerbside paving. There, use the mean of the nearest-road surface over a 4 m ring so the
    berm and path surfaces of the two roads meet without a step (position-only, so every piece agrees)."""
    near = np.nonzero((road >= 0) & (J < 1500.0))[0]
    if not len(near):
        return Z
    Z = Z.copy()
    ang = np.linspace(0.0, 2.0 * np.pi, 8, endpoint=False)
    acc = Z[near].copy()
    for a_ in ang:
        q = v2[near] + radius * np.column_stack([np.full(len(near), math.cos(a_)), np.full(len(near), math.sin(a_))])
        rq, _, Lq, _, Zq = frame.query(q)
        half = np.array([frame.roads[r].half if r >= 0 else 0.0 for r in rq])
        # sample points inside a seal stand for that seal's edge level (the paving meets the kerb top, not the crown)
        Zedge = Zq - CROWN * np.maximum(0.0, half - np.abs(Lq))
        acc += np.where(rq >= 0, Zedge, Z[near])
    Z[near] = acc / (len(ang) + 1)
    return Z


def footpath_z(v2, road, L, Z, roads, base_terrain):
    """Footpath surface: kerb top + 2 % rising away from the kerb near the road, blending to the natural ground (+5 cm)
    for footpath beyond 4-8 m from the seal edge (wide plazas, paths that leave the road)."""
    half = np.array([roads[r].half if r >= 0 else 0.0 for r in road])
    dist_edge = np.where(road >= 0, np.maximum(0.0, np.abs(L) - half), 1e6)
    zr = Z + FP_KERB_H + FP_XFALL * np.minimum(dist_edge, FP_ROAD_REF_CM)
    zg = base_terrain.sample(v2[:, 0], v2[:, 1]) + 5.0
    w = np.clip((dist_edge - FP_ROAD_REF_CM) / FP_BLEND_CM, 0.0, 1.0)
    w = w * w * (3.0 - 2.0 * w)
    # town centre: frontage paving stays at street level (kerb + 2 %) all the way to the shop fronts
    if len(v2):
        c = v2.mean(axis=0)
        if xsec._in_zone(c[0], c[1], xsec.CENTRE_ZONES):
            w = np.zeros_like(w)
    return zr * (1.0 - w) + zg * w


_INNER = None


def inner_far_surface(xy):
    """Geography's 32 m inner far-terrain surface (data/real/terrain/far/inner_surface_32m.npy, metres), bilinear,
    in game cm; -inf outside its lattice."""
    global _INNER
    if _INNER is None:
        f = os.path.join(ROOT, "data", "real", "terrain", "far", "inner_surface_32m.npy")
        if not os.path.exists(f):
            _INNER = False
        else:
            m = json.load(open(f.replace(".npy", ".json")))
            _INNER = (np.load(f).astype(np.float64) * 100.0, m["x_cm"][0], m["y_cm"][0], m["spacing_cm"])
    if _INNER is False:
        return np.full(len(xy), -np.inf)
    A, x0, y0, sp = _INNER
    fx = (xy[:, 0] - x0) / sp
    fy = (xy[:, 1] - y0) / sp
    ok = (fx >= 0) & (fy >= 0) & (fx <= A.shape[1] - 1) & (fy <= A.shape[0] - 1)
    fx = np.clip(fx, 0, A.shape[1] - 1.001)
    fy = np.clip(fy, 0, A.shape[0] - 1.001)
    ix, iy = fx.astype(int), fy.astype(int)
    tx, ty = fx - ix, fy - iy
    z = (A[iy, ix] * (1 - tx) + A[iy, ix + 1] * tx) * (1 - ty) + (A[iy + 1, ix] * (1 - tx) + A[iy + 1, ix + 1] * tx) * ty
    return np.where(ok, z, -np.inf)


MAX_SIDE_GRADE = 0.35   # berm / path triangles steeper than this are steps between roads on different levels: dropped


def drop_steps(verts, idx, max_grade=MAX_SIDE_GRADE, base_terrain=None, max_off_ground_cm=150.0):
    """Remove triangles whose surface gradient exceeds max_grade (a berm or path spanning two roads at different
    levels is a retaining-wall location, not a surface), and - for berms - triangles more than 1.5 m off the natural
    ground (the strip between side-by-side roads on different levels: a wall/batter, data/work/roads/retaining_walls_needed.json)."""
    if not len(idx):
        return idx
    if base_terrain is not None:
        zb = base_terrain.sample(verts[:, 0], verts[:, 1])
        off = np.abs(verts[:, 2] - zb)
        idx = idx[(off[idx] <= max_off_ground_cm).all(axis=1)]
        if not len(idx):
            return idx
    p0, p1, p2 = verts[idx[:, 0]], verts[idx[:, 1]], verts[idx[:, 2]]
    n = np.cross(p1 - p0, p2 - p0)
    horiz = np.hypot(n[:, 0], n[:, 1])
    grade = horiz / np.maximum(np.abs(n[:, 2]), 1e-6)
    return idx[grade <= max_grade]


def mesh_skirt(verts, idx, attached, frame, base_terrain, min_depth=30.0):
    """Skirt (low retaining edge) on every free boundary edge of a berm / path mesh: edges not lying against the
    kerb / seal or a neighbouring berm / path (`attached`, a polygon). The bottom reaches below whatever the carve
    leaves under the edge: min(top - 30 cm, road formation - 20 cm, natural ground - 10 cm)."""
    if not len(idx):
        return None
    e = np.vstack([idx[:, [0, 1]], idx[:, [1, 2]], idx[:, [2, 0]]])
    es = np.sort(e, axis=1)
    uniq, inv, cnt = np.unique(es, axis=0, return_inverse=True, return_counts=True)
    bnd = e[cnt[inv] == 1]
    if not len(bnd):
        return None
    mid = (verts[bnd[:, 0], :2] + verts[bnd[:, 1], :2]) * 0.5
    free = ~shapely.contains_xy(attached, mid[:, 0], mid[:, 1]) if attached is not None and not attached.is_empty else np.ones(len(bnd), bool)
    bnd = bnd[free]
    if not len(bnd):
        return None
    ids = np.unique(bnd)
    rq, _, _, _, zr = frame.query(verts[ids, :2])
    zb = base_terrain.sample(verts[ids, 0], verts[ids, 1])
    zr = np.where(rq >= 0, zr, zb + SURFACE_OFFSET)
    bottom = np.minimum(np.minimum(verts[ids, 2] - min_depth, zr - SURFACE_OFFSET - 20.0), zb - 10.0)
    bmap = dict(zip(ids.tolist(), bottom.tolist()))
    V, I, U = [], [], []
    for a_, b_ in bnd:
        A, Bv = verts[a_], verts[b_]
        k = len(V)
        V += [A, [A[0], A[1], bmap[a_]], Bv, [Bv[0], Bv[1], bmap[b_]]]
        I += [[k, k + 2, k + 1], [k + 1, k + 2, k + 3], [k, k + 1, k + 2], [k + 1, k + 3, k + 2]]
        L_ = float(np.hypot(*(Bv[:2] - A[:2]))) / 100.0
        U += [[0.0, 0.0], [0.0, -(A[2] - bmap[a_]) / 100.0], [L_, 0.0], [L_, -(Bv[2] - bmap[b_]) / 100.0]]
    return np.array(V, dtype=np.float64), np.array(I, dtype=np.int64), np.array(U, dtype=np.float64)


def footpath_skirt(fpc, seal, frame, roads, base_terrain, depth=30.0):
    """Vertical 30 cm face under every footpath edge that is not against the seal/kerb."""
    near = seal.buffer(60.0)
    V, I, U = [], [], []
    geoms = fpc.geoms if hasattr(fpc, "geoms") else [fpc]
    for g in geoms:
        if g.geom_type != "Polygon":
            continue
        for ring in [g.exterior] + list(g.interiors):
            c = np.array(ring.coords)
            dense = [c[0]]
            for i in range(1, len(c)):
                k = max(1, int(math.ceil(np.hypot(*(c[i] - c[i - 1])) / 150.0)))
                for j in range(1, k + 1):
                    dense.append(c[i - 1] + (c[i] - c[i - 1]) * j / k)
            dense = np.array(dense)
            free = ~shapely.contains_xy(near, dense[:, 0], dense[:, 1])
            road, S, L, J, Z = frame.query(dense)
            zt = footpath_z(dense, road, L, Z, roads, base_terrain)
            s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(dense, axis=0).T))]) / 100.0
            for i in range(len(dense) - 1):
                if not (free[i] and free[i + 1]):
                    continue
                b = sum(len(v) for v in V)
                V.append(np.array([[dense[i][0], dense[i][1], zt[i]], [dense[i][0], dense[i][1], zt[i] - depth],
                                   [dense[i + 1][0], dense[i + 1][1], zt[i + 1]], [dense[i + 1][0], dense[i + 1][1], zt[i + 1] - depth]]))
                I.append(np.array([[b, b + 2, b + 1], [b + 1, b + 2, b + 3], [b, b + 1, b + 2], [b + 1, b + 3, b + 2]]))
                U.append(np.array([[s[i], 0.0], [s[i], -depth / 100.0], [s[i + 1], 0.0], [s[i + 1], -depth / 100.0]]))
    if not V:
        return None
    return np.vstack(V), np.vstack(I), np.vstack(U)
def council_footpaths(region, seal):
    fp = json.load(open(os.path.join(QLDC, "footpaths_game.geojson")))["features"]
    polys = []
    for f in fp:
        g = f["geometry"]
        if not g:
            continue
        try:
            sh = shapely.geometry.shape(g)
        except Exception:
            continue
        valid = sh.is_valid
        if not valid:
            sh = sh.buffer(0)
        if region is not None and not sh.intersects(region):
            continue
        pos = str(f["properties"].get("footpath_position", ""))
        mat = str(f["properties"].get("footpath_surf_mat", ""))
        polys.append((sh, pos, mat, valid))
    if not polys:
        return Polygon(), []
    # classify: a footpath is a strip ~0.9-3.5 m wide (2 x area / perimeter), several times longer than wide, near a
    # seal. Larger or irregular polygons (plazas, car-park aprons, accessways, driveways) are not laid as raised
    # concrete; they are listed for the lots agent (non_footpath_polygons.json) and the street gets a generated path.
    # shape rules (coordinator / user 2026-12-02): a footpath is a strip of roughly constant width 1.2-3 m (up to 4 m),
    # several times longer than wide, beside a seal. Rejected: self-overlapping (invalid) records, slivers (< 1.0 m),
    # wedges and fans (widest point > 1.8 x mean width), pieces not near a seal. Reclassified (not built by roads):
    # anything wider than 4 m (plaza / car-park apron) or wide-and-short (accessway / driveway).
    near_seal = seal.buffer(1200.0)
    keep, other = [], []
    counts = defaultdict(int)
    for f_sh, pos, mat, valid in polys:
        for g in (f_sh.geoms if hasattr(f_sh, "geoms") else [f_sh]):
            if g.is_empty or g.area < 1.0 or g.geom_type != "Polygon":
                continue
            w_ = 2.0 * g.area / max(g.exterior.length, 1.0)
            ln_ = g.exterior.length / 2.0
            try:
                wmax = 2.0 * shapely.maximum_inscribed_circle(g, 5.0).length if hasattr(shapely, "maximum_inscribed_circle") else w_
            except Exception:
                wmax = w_
            rec = {"area_m2": round(g.area / 1e4, 1), "width_m": round(w_ / 100.0, 2), "max_width_m": round(wmax / 100.0, 2),
                   "footpath_position": pos, "surface": mat, "polygon_cm": [[round(x, 1), round(y, 1)] for x, y in g.exterior.coords]}
            if not valid:
                rec["kind"] = "rejected_self_overlapping"
            elif w_ > 400.0 or wmax > 500.0:
                rec["kind"] = "reclassified_plaza_or_carpark" if g.area > 100e4 else "reclassified_accessway_or_driveway"
            elif w_ < 100.0:
                rec["kind"] = "rejected_sliver"
            elif wmax > 1.8 * w_ + 30.0:
                rec["kind"] = "rejected_wedge_or_fan"
            elif ln_ < 3.0 * w_:
                rec["kind"] = "reclassified_accessway_or_driveway"
            elif not g.intersects(near_seal):
                rec["kind"] = "reclassified_walkway_track_or_steps"
            elif not _beside_kerb(g, seal):
                rec["kind"] = "reclassified_walkway_track_or_steps"
            else:
                keep.append(g)
                counts["kept"] += 1
                continue
            counts[rec["kind"]] += 1
            other.append(rec)
    # strips that cross each other: drop the smaller of any pair overlapping by > 2 m2
    keep.sort(key=lambda g: -g.area)
    kept2 = []
    for g in keep:
        if any(g.intersection(k).area > 2e4 for k in kept2):
            counts["kept"] -= 1
            counts["rejected_crossing_another_strip"] += 1
            other.append({"kind": "rejected_crossing_another_strip", "area_m2": round(g.area / 1e4, 1),
                          "polygon_cm": [[round(x, 1), round(y, 1)] for x, y in g.exterior.coords]})
            continue
        kept2.append(g)
    keep = kept2
    U = unary_union(keep).difference(seal.buffer(5.0)) if keep else Polygon()
    if region is not None and not U.is_empty:
        U = U.intersection(region)
    COUNCIL_FP_REPORT.clear()
    COUNCIL_FP_REPORT.update(dict(counts))
    COUNCIL_FP_OTHER[:] = other
    return U, polys


def _beside_kerb(g, seal, reach_cm=700.0, max_angle_deg=25.0):
    """Within a kerb's reach and parallel to it: the whole strip lies within 7 m of the seal edge (berm + path),
    and its long axis runs within 25 deg of the nearest seal edge."""
    if g.hausdorff_distance(g.intersection(seal.buffer(reach_cm))) > 50.0:
        return False
    rr = g.minimum_rotated_rectangle
    c = np.array(rr.exterior.coords)[:4]
    e1, e2 = c[1] - c[0], c[2] - c[1]
    ax = e1 if np.hypot(*e1) >= np.hypot(*e2) else e2
    if np.hypot(*ax) < 4.0 * 2.0 * g.area / max(g.exterior.length, 1.0):
        return True                       # curved strip: its bounding box is not elongated, accept on reach alone
    p = shapely.ops.nearest_points(seal.boundary, g.centroid)[0]
    b = seal.boundary
    s0 = b.project(p)
    q = b.interpolate(s0 + 200.0)
    q0 = b.interpolate(max(0.0, s0 - 200.0))
    ed = np.array([q.x - q0.x, q.y - q0.y])
    cosang = abs(float(np.dot(ax, ed))) / (np.hypot(*ax) * np.hypot(*ed) + 1e-9)
    return cosang >= math.cos(math.radians(max_angle_deg))


COUNCIL_FP_REPORT = {}
COUNCIL_FP_OTHER = []


GENERATED_FP = []


def berm_band(roads, seal, fpath, region, frame):
    """Grass berm on every kerbed side: from the back of the kerb (seal edge + 0.17 m) to the road's clear half-width
    (berm + path zone, nz_road_xsection), minus footpaths. A mesh, so kerb, berm and path are one continuous graded
    surface and the terrain is carved just below it (no trench behind the kerb)."""
    bands = []
    for r in roads:
        if r.bridge or r.closed or not (r.kerb_l or r.kerb_r):
            continue
        ls = LineString(r.pts[:, :2])
        if ls.length < 300.0:
            continue
        wb = 480.0          # kerb back to 4.97 m (NZS 4404 road reserve: berm + path 4-6 m each side): the outer ~2 m lies
                            # beyond the carve margin (2.84 m) so the terrain is graded to the berm's outer edge
        for side, has in ((1.0, r.kerb_l), (-1.0, r.kerb_r)):
            if not has:
                continue
            for sgn in (1.0, -1.0):
                try:
                    off = ls.offset_curve(sgn * (r.half + 17.0 + wb * 0.5))
                except Exception:
                    continue
                if off.is_empty or off.geom_type != "LineString":
                    continue
                mid = np.array(off.interpolate(0.5, normalized=True).coords)
                _, _, Lq, _, _ = frame.query(mid)
                if (Lq[0] >= 0.0) != (side > 0.0):
                    continue
                bands.append(off.buffer(wb * 0.5, cap_style="flat"))
                break
    if not bands:
        return Polygon()
    B = unary_union(bands).difference(seal.buffer(17.0))
    if BUILDINGS.get("all") is not None:
        B = B.difference(BUILDINGS["all"])
    if not fpath.is_empty:
        B = B.difference(fpath.buffer(2.0))
    if region is not None:
        B = B.intersection(region)
    # drop slivers left between junction kerb returns and paths
    parts = [g for g in (B.geoms if hasattr(B, "geoms") else [B]) if g.area > 2e4 and 2.0 * g.area / max(g.length, 1.0) > 40.0]
    return unary_union(parts) if parts else Polygon()


def generated_footpaths(roads, seal, council_fp, region, frame, max_gap_cm=6000.0):
    """Evidence-only rule: a footpath is generated ONLY to close a short gap (<= 60 m) in a recorded council footpath
    along the same kerb, on an urban road side whose kerb-and-channel is recorded by the council, with recorded path on
    both sides of the gap (driveway crossings and record breaks). Never on rural roads, highways outside towns, or any
    road side without a record. Every generated stretch is listed (GENERATED_FP -> generated_footpaths.json)."""
    from shapely.ops import substring as _sub
    GENERATED_FP.clear()
    bands = []
    if council_fp.is_empty:
        return Polygon()
    probe_near = council_fp.buffer(300.0)
    for r in roads:
        rec = KERB_RECORDED.get(int(r.rid))
        if r.bridge or r.closed or not rec or not getattr(r, "urban", False):
            continue
        ls = LineString(r.pts[:, :2])
        if ls.length < 1000.0:
            continue
        for side, has in ((1.0, rec[0]), (-1.0, rec[1])):
            if not has:
                continue
            for sgn in (1.0, -1.0):
                try:
                    off = ls.offset_curve(sgn * (r.half + 17.0 + 75.0))
                except Exception:
                    continue
                if off.is_empty or off.geom_type != "LineString" or off.length < 1000.0:
                    continue
                mid = np.array(off.interpolate(0.5, normalized=True).coords)
                _, _, Lq, _, _ = frame.query(mid)
                if (Lq[0] >= 0.0) != (side > 0.0):
                    continue
                n = max(2, int(off.length / 500.0) + 1)
                cov = [probe_near.contains(off.interpolate(k / (n - 1), normalized=True)) for k in range(n)]
                k = 0
                while k < n:
                    if cov[k]:
                        k += 1
                        continue
                    a_ = k
                    while k < n and not cov[k]:
                        k += 1
                    b_ = k - 1
                    bounded = a_ > 0 and k < n          # recorded path before and after the gap
                    glen = (b_ - a_ + 2) * off.length / (n - 1)
                    if bounded and glen <= max_gap_cm:
                        seg = _sub(off, (a_ - 1) / (n - 1), (b_ + 1) / (n - 1), normalized=True)
                        bands.append(seg.buffer(75.0, cap_style="flat"))
                        c = seg.interpolate(0.5, normalized=True)
                        GENERATED_FP.append({"road_id": int(r.rid), "name": r.name, "side": "left" if side > 0 else "right",
                                             "length_m": round(seg.length / 100.0, 1), "at_cm": [round(c.x, 1), round(c.y, 1)]})
                break
    if not bands:
        return Polygon()
    G = unary_union(bands).difference(seal.buffer(20.0)).difference(council_fp)
    if region is not None:
        G = G.intersection(region)
    return G


# ---------------------------------------------------------------------------------------------
# main build
# ---------------------------------------------------------------------------------------------
def build(stage, cell_cm, grid_origin, terrain_manifest, out_dir, centrelines="corrected"):
    t0 = time.time()
    report = {"stage": stage}
    manifest = json.load(open(os.path.join(NZDATA, "map_manifest.json")))
    tm = json.load(open(terrain_manifest)) if terrain_manifest else manifest
    terrain = Terrain(tm, os.path.join(NZDATA, tm["heightmap_file"]))
    report["terrain"] = os.path.basename(terrain.path)
    boxes = STAGES.get(stage)
    region = unary_union([box(*b) for b in boxes]) if boxes else None
    roads = build_roads(manifest, boxes)
    apply_council_widths(roads, report)
    apply_council_kerbs(roads, report)
    apply_measured_widths(roads, report)
    finalize_cmode(roads)
    if centrelines == "surveyed":
        apply_surveyed_centrelines(roads, report)
    elif centrelines == "corrected":
        apply_centreline_corrections(roads, report, out_dir)
    else:
        report["centrelines"] = "original (game fixed frame)"
    junctions = snap_junctions(roads)
    n_stale, n_real = classify_buildings(roads, out_dir, region)
    report["building_conflicts"] = {"stale_footprints_to_drop": n_stale, "real_buildings_road_cut_back": n_real}
    design_profiles(roads, terrain, junctions)
    for r in roads:
        r.nopass = sight_nopass(r)
    log(f"{len(roads)} roads, {len(junctions)} junction points, profiles done ({time.time() - t0:.1f}s)")

    seal, shoulder = build_surface(roads, junctions, region, all_osm_lines(manifest))
    write_markings(roads, junctions, out_dir)
    fpath, fp_src = council_footpaths(region, seal)
    frame0 = Frame(roads, junctions)
    gen_fp = generated_footpaths(roads, seal, fpath, region, frame0)
    report["footpaths"] = dict(COUNCIL_FP_REPORT, generated_m2=round(gen_fp.area / 1e4), generated_stretches=len(GENERATED_FP),
                               generated_m=round(sum(g["length_m"] for g in GENERATED_FP)))
    json.dump({"rule": generated_footpaths.__doc__, "stretches": GENERATED_FP},
              open(os.path.join(out_dir, "generated_footpaths.json"), "w"), indent=1)
    json.dump({"note": "council 'footpath' polygons that are not footpath strips (width = 2 x area / perimeter outside "
                       "0.9-3.5 m, or not elongated): plazas, car-park aprons, accessways, driveways. Not built by roads.",
               "polygons": COUNCIL_FP_OTHER}, open(os.path.join(out_dir, "non_footpath_polygons.json"), "w"))
    fpath = unary_union([fpath, gen_fp]) if not gen_fp.is_empty else fpath
    berm = berm_band(roads, seal, fpath, region, frame0)
    report["berm_m2"] = round(berm.area / 1e4)
    log(f"surface: seal {seal.area / 1e4:.0f} m2, shoulder {shoulder.area / 1e4:.0f} m2, footpath {fpath.area / 1e4:.0f} m2 ({time.time() - t0:.1f}s)")
    frame = Frame(roads, junctions)

    tiles_dir = os.path.join(out_dir, "tiles")
    os.makedirs(tiles_dir, exist_ok=True)
    minx, miny, maxx, maxy = (region or seal).bounds
    ox, oy = grid_origin
    ix0, ix1 = int(math.floor((minx - ox) / cell_cm)), int(math.floor((maxx - ox) / cell_cm))
    iy0, iy1 = int(math.floor((miny - oy) / cell_cm)), int(math.floor((maxy - oy) / cell_cm))
    formation_tris = []
    base_terrain = Terrain(json.load(open(os.path.join(NZDATA, "map_manifest_terrain2m.json"))),
                           os.path.join(NZDATA, "Queenstown_TerrainBase_2m.png")) if os.path.exists(os.path.join(NZDATA, "Queenstown_TerrainBase_2m.png")) else terrain
    kerb_runs = kerb_rings(seal, roads, frame)
    kerb_lines = [(LineString(pl), np.maximum(zs, terrain.sample(pl[:, 0], pl[:, 1]) + GROUND_CLEARANCE)) for pl, zs in kerb_runs]
    tiles = []
    tri_total = 0
    for ix in range(ix0, ix1 + 1):
        for iy in range(iy0, iy1 + 1):
            cb = box(ox + ix * cell_cm, oy + iy * cell_cm, ox + (ix + 1) * cell_cm, oy + (iy + 1) * cell_cm)
            prims = []
            for part, zone in ((seal.intersection(cb), 0), (shoulder.intersection(cb), 1)):
                if part.is_empty or part.area < 100.0:
                    continue
                tris = triangulate(part, 250.0)
                if len(tris) == 0:
                    continue
                v2, idx = weld(tris)
                road, S, L, J, Z = frame.query(v2)
                Z = junction_blend(v2, road, Z, frame)
                miss = road < 0
                if miss.any():
                    Z[miss] = terrain.sample(v2[miss, 0], v2[miss, 1]) + SURFACE_OFFSET
                # until the carved terrain is in the level, never let the ground show through the surface
                on_bridge = np.array([r >= 0 and roads[r].bridge for r in road])
                Z = np.where(on_bridge, Z, np.maximum(Z, terrain.sample(v2[:, 0], v2[:, 1]) + GROUND_CLEARANCE))
                verts = np.column_stack([v2, Z])
                attrs = road_attrs(roads, road, S, L, J, zone)
                prims.append({"verts": verts, "idx": idx, "normals": vertex_normals(verts, idx), "uvs": attrs,
                              "material": "RoadSurface"})
            fpc = fpath.intersection(cb)
            if not fpc.is_empty and fpc.area > 50.0:
                tris = triangulate(fpc, 150.0)
                if len(tris):
                    v2, idx = weld(tris)
                    road, S, L, J, Z = frame.query(v2)
                    Z = junction_smooth_z(v2, road, J, Z, frame)
                    Z = footpath_z(v2, road, L, Z, roads, base_terrain)
                    verts = np.column_stack([v2, Z])
                    idx = drop_steps(verts, idx)
                    uv0 = np.column_stack([S / 100.0, (np.abs(L) - np.array([roads[r].half if r >= 0 else 0.0 for r in road])) / 100.0])
                    if len(idx):
                        prims.append({"verts": verts, "idx": idx, "normals": vertex_normals(verts, idx),
                                      "uvs": [uv0, np.column_stack([v2[:, 0] / 100.0, v2[:, 1] / 100.0])], "material": "Footpath"})
                        formation_tris.append(verts[idx])
                    # low retaining edge on the free edges (not against the kerb or a berm)
                    sk = mesh_skirt(verts, idx, seal.buffer(60.0).union(berm.buffer(5.0)) if not berm.is_empty else seal.buffer(60.0), frame, base_terrain)
                    if sk is not None:
                        sv, si, su = sk
                        prims.append({"verts": sv, "idx": si, "normals": vertex_normals(sv, si), "uvs": [su, su],
                                      "material": "Footpath"})
            bmc = berm.intersection(cb)
            if not bmc.is_empty and bmc.area > 50.0:
                tris = triangulate(bmc, 150.0)
                if len(tris):
                    v2, idx = weld(tris)
                    road, S, L, J, Z = frame.query(v2)
                    Z = junction_smooth_z(v2, road, J, Z, frame)
                    Z = footpath_z(v2, road, L, Z, roads, base_terrain)
                    verts = np.column_stack([v2, Z])
                    idx = drop_steps(verts, idx, base_terrain=base_terrain)
                    uv0 = np.column_stack([S / 100.0, (np.abs(L) - np.array([roads[r].half if r >= 0 else 0.0 for r in road])) / 100.0])
                    # town centre (KartaView: Church / Camp / Beach Streets): paved from kerb to frontage, no grass
                    cxy = np.array(cb.centroid.coords)[0]
                    bmat = "Footpath" if xsec._in_zone(cxy[0], cxy[1], xsec.CENTRE_ZONES) else "Berm"
                    if len(idx):
                        prims.append({"verts": verts, "idx": idx, "normals": vertex_normals(verts, idx),
                                      "uvs": [uv0, np.column_stack([v2[:, 0] / 100.0, v2[:, 1] / 100.0])], "material": bmat})
                        formation_tris.append(verts[idx])
                    sk = mesh_skirt(verts, idx, seal.buffer(60.0).union(fpath.buffer(5.0)) if not fpath.is_empty else seal.buffer(60.0),
                                    frame, base_terrain)
                    if sk is not None:
                        sv, si, su = sk
                        prims.append({"verts": sv, "idx": si, "normals": vertex_normals(sv, si), "uvs": [su, su], "material": bmat})
            kv, ki, ku = [], [], []
            koff = 0
            for ls, zs in kerb_lines:
                if not ls.intersects(cb):
                    continue
                c = np.array(ls.coords)
                inside = np.array([cb.contains(Point(p)) or cb.touches(Point(p)) for p in c])
                # split into runs inside the cell (+1 vertex of overlap at each end for continuity)
                runs, cur = [], []
                for i in range(len(c)):
                    if inside[i]:
                        cur.append(i)
                    elif cur:
                        runs.append(cur); cur = []
                if cur:
                    runs.append(cur)
                for run in runs:
                    a, b = max(0, run[0] - 1), min(len(c) - 1, run[-1] + 1)
                    if b - a < 1:
                        continue
                    v, idx, us, uw = kerb_mesh(c[a:b + 1], zs[a:b + 1], seal)
                    kv.append(v); ki.append(idx + koff); ku.append(np.column_stack([us, uw])); koff += len(v)
            if kv:
                kverts = np.vstack(kv)
                kidx = np.vstack(ki)
                prims.append({"verts": kverts, "idx": kidx, "normals": vertex_normals(kverts, kidx),
                              "uvs": [np.vstack(ku)], "material": "Kerb"})
            if not prims:
                continue
            origin = np.array([cb.centroid.x, cb.centroid.y, float(np.mean(prims[0]["verts"][:, 2]))])
            name = "RoadNet_" + STREAM.cell_key(ix, iy, "Main").replace("-", "m")
            path = os.path.join(tiles_dir, name + ".glb")
            write_glb(path, prims, origin)
            ntri = int(sum(len(p["idx"]) for p in prims))
            tri_total += ntri
            # HLOD stand-in: simplified seal only, no interior grid, no kerbs/footpaths
            hl = seal.intersection(cb).simplify(150.0)
            if not hl.is_empty and hl.area > 100.0:
                ht = triangulate(hl, 5000.0)
                if len(ht):
                    hv2, hidx = weld(ht)
                    _, _, _, _, hz = frame.query(hv2)
                    # beyond 3 km the ground is the 32 m inner far terrain: never sink into its chords (geography)
                    hz = np.maximum(hz, inner_far_surface(hv2) + 50.0)
                    hverts = np.column_stack([hv2, hz])
                    write_glb(os.path.join(tiles_dir, name + "_HLOD.glb"),
                              [{"verts": hverts, "idx": hidx, "normals": vertex_normals(hverts, hidx), "uvs": [hv2 / 100.0], "material": "RoadSurfaceHLOD"}], origin)
            tiles.append({"name": name, "cell": [ix, iy], "origin_cm": origin.round(1).tolist(), "tris": ntri,
                          "bounds_cm": [round(v, 1) for v in cb.bounds]})
    json.dump({"cell_cm": cell_cm, "grid_origin_cm": list(grid_origin), "tiles": tiles}, open(os.path.join(out_dir, "tiles.json"), "w"), indent=1)
    # footpath surfaces for the carve (scripts/carve_roads_into_dem.py --network grades the terrain to them)
    np.save(os.path.join(out_dir, "footpath_tris.npy"), np.concatenate(formation_tris).astype(np.float64) if formation_tris else np.zeros((0, 3, 3)))

    # coverage stats
    def km(rs):
        return round(sum(LineString(r.pts[:, :2]).length for r in rs) / 1e5, 2)
    by = defaultdict(list)
    for r in roads:
        by[r.cls].append(r)
    report["roads"] = {k: {"ways": len(v), "km": km(v)} for k, v in sorted(by.items())}
    report["junction_points"] = len(junctions)
    report["tiles"] = len(tiles)
    report["triangles"] = tri_total
    report["seal_m2"] = round(seal.area / 1e4)
    report["footpath_m2"] = round(fpath.area / 1e4)
    report["kerb_km"] = round(sum(l.length for l, _ in kerb_lines) / 1e5, 2)
    report["seconds"] = round(time.time() - t0, 1)
    json.dump(report, open(os.path.join(out_dir, "stats.json"), "w"), indent=1)
    preview(out_dir, seal, shoulder, fpath, kerb_lines, roads, region)
    json.dump(road_table(roads), open(os.path.join(out_dir, "road_table.json"), "w"))
    net = []
    for r in roads:
        if r.engineered:
            continue
        clear = r.half + (45.0 + 180.0 + 30.0 if (r.kerb_l or r.kerb_r) else 0.0)
        net.append({"id": int(r.rid), "name": r.name, "class": r.cls, "half_cm": float(r.half), "clear_half_cm": float(clear),
                    "bridge": bool(r.bridge), "chainage_cm": [0.0, round(float(r.s[-1]), 1)],
                    "kerb_left": bool(r.kerb_l), "kerb_right": bool(r.kerb_r), "shoulder": bool(r.shoulder),
                    "surface": r.surface, "oneway": bool(r.oneway), "closed_loop": bool(r.closed),
                    "council_width_m": r.council_width_m, "centreline": np.round(r.pts, 1).tolist()})
    json.dump({"stage": stage, "roads": net}, open(os.path.join(out_dir, "network_roads.json"), "w"))
    if stage == "all":
        # HUD / minimap: every network street in the roads_engineered.json schema (the engineered roads stay there)
        hud = [{"id": int(r.rid), "name": r.name, "ref_code": "", "speed_limit_kph": int(r.speed), "class": r.cls,
                "oneway": bool(r.oneway), "closed_loop": bool(r.closed),
                "points_cm": np.round(np.column_stack([r.pts[:, :2], r.zprof]), 1).tolist()}
               for r in roads if not r.engineered and not r.closed]
        json.dump({"note": "road-network streets (scripts/build_road_network.py --stage all) in the roads_engineered.json "
                           "road schema, for the HUD road lookup and the minimap; engineered roads are not repeated",
                   "roads": hud}, open(os.path.join(NZDATA, "roads_network.json"), "w"))
        log(f"published NZData/roads_network.json: {len(hud)} streets")
    json.dump({str(int(r.rid)): np.round(r.pts[:, :2], 1).tolist() for r in roads if r.engineered},
              open(os.path.join(out_dir, "engineered_centrelines.json"), "w"))
    # designed road-surface profiles for every road in the stage (carve_roads_into_dem.py --network uses these)
    json.dump({"terrain": os.path.basename(terrain.path), "surface_offset_cm": SURFACE_OFFSET, "crown": CROWN,
               "roads": [{"id": int(r.rid), "engineered": bool(r.engineered), "bridge": bool(r.bridge), "closed_loop": bool(r.closed),
                          "half_cm": float(r.half), "kerb_l": bool(r.kerb_l), "kerb_r": bool(r.kerb_r), "centreline_surface": np.round(np.column_stack([r.pts[:, :2], r.zprof]), 1).tolist()}
                         for r in roads]}, open(os.path.join(out_dir, "profiles.json"), "w"))
    log(json.dumps(report))
    return roads, seal, shoulder, fpath, kerb_lines


def write_markings(roads, junctions, out_dir):
    """Give-way limit line + triangle (TCD Part 5) on every new minor-road approach that joins a higher or equal
    class road (new junctions only; the engineered network keeps its own markings)."""
    out = []
    # through routes: an approach that continues straight on (same street name, or < 30 deg deflection into another
    # way ending at the same point with equal or higher rank) has priority and gets no give-way (no all-way give-ways)
    ends = defaultdict(list)
    for k, rr in enumerate(roads):
        if rr.closed:
            continue
        for e in (0, -1):
            q = rr.pts[e]
            nb = rr.pts[1] if e == 0 else rr.pts[-2]
            d_ = np.array([q[0] - nb[0], q[1] - nb[1]])          # direction arriving at this end
            ends[(round(q[0] / 50.0), round(q[1] / 50.0))].append((k, d_ / (np.linalg.norm(d_) + 1e-9)))

    def partner(k, x, y):
        """The way this approach continues straight into at (x, y), or None."""
        lst = ends.get((round(x / 50.0), round(y / 50.0)), [])
        me = [d for kk, d in lst if kk == k]
        if not me:
            return None
        best = None
        for kk, d in lst:
            if kk == k or roads[kk].closed:
                continue
            if not ((roads[k].name and roads[kk].name == roads[k].name) or roads[kk].rank > roads[k].rank):
                continue          # a street continues as itself (same name) or into a higher-class road
            c = float(np.dot(me[0], -d))
            if c > math.cos(math.radians(30.0)) and (best is None or c > best[1]):
                best = (kk, c)
        return best[0] if best else None

    def route_key(k, x, y):
        p = partner(k, x, y)
        ks = [k] + ([p] if p is not None else [])
        return (max(roads[q].rank for q in ks), max(roads[q].half for q in ks),
                sum(roads[q].s[-1] for q in ks), roads[k].name or "")

    def is_through(k, x, y, major):
        """Straight-on approach: it keeps priority unless the crossing road also runs straight through the junction
        and has the higher priority (rank, then width, then length of the through route): one route always has
        priority, so there is never an all-way give-way."""
        if partner(k, x, y) is None:
            return False
        lst = ends.get((round(x / 50.0), round(y / 50.0)), [])
        m_ends_here = any(kk == major for kk, _ in lst)
        m_through = (partner(major, x, y) is not None) if m_ends_here else True
        if not m_through:
            return True
        km = route_key(major, x, y) if m_ends_here else (roads[major].rank, roads[major].half, roads[major].s[-1], roads[major].name or "")
        return route_key(k, x, y) > km

    # every approach at every junction node: the top-priority route (rank, width, through-route length) and its
    # straight-on continuation keep priority; every other approach gives way (never all-way)
    passing = defaultdict(set)
    nodes = {}
    for (x, y, major, minor) in junctions:
        key = (round(x / 50.0), round(y / 50.0))
        nodes[key] = (x, y)
        for q in (major, minor):
            if q >= 0 and not any(kk == q for kk, _ in ends.get(key, [])):
                passing[key].add(q)
    cand = []
    for key, (x, y) in nodes.items():
        appr = [kk for kk, _ in ends.get(key, []) if not roads[kk].closed]
        routes = [(route_key(a, x, y), a, "end") for a in appr] + \
                 [((roads[m].rank, roads[m].half, roads[m].s[-1], roads[m].name or ""), m, "pass") for m in passing[key]]
        if len(appr) + 2 * len(passing[key]) < 3 or not routes:
            continue
        top = max(routes)
        keep = {top[1]}
        if top[2] == "end":
            p_ = partner(top[1], x, y)
            if p_ is not None:
                keep.add(p_)
        for a in appr:
            if a not in keep and roads[a].rank <= top[0][0]:
                cand.append((x, y, top[1], a))
    for (x, y, major, minor) in cand:
        r, M = roads[minor], roads[major]
        end = 0 if (abs(r.pts[0, 0] - x) < 1.0 and abs(r.pts[0, 1] - y) < 1.0) else -1
        pts = r.pts if end == -1 else r.pts[::-1]
        s = chainage(pts, False)
        want = M.half + 50.0 + 240.0
        if s[-1] < want + 300.0:
            continue
        sp = s[-1] - want
        px, py, pz = (np.interp(sp, s, pts[:, k]) for k in range(3))
        qx, qy = np.interp(sp + 100.0, s, pts[:, 0]), np.interp(sp + 100.0, s, pts[:, 1])
        tdx, tdy = qx - px, qy - py
        ln = math.hypot(tdx, tdy) or 1.0
        tdx, tdy = tdx / ln, tdy / ln
        lx, ly = tdy, -tdx                                      # UE left of travel (NZ keeps left)
        lat = 0.0 if r.oneway else r.half * 0.5
        out.append({"kind": "GIVE_WAY_BAR", "x": round(px + lx * lat, 1), "y": round(py + ly * lat, 1), "z": round(float(pz) - SURFACE_OFFSET - CROWN * lat + 1.0, 1),
                    "yaw_deg": round(math.degrees(math.atan2(tdy, tdx)), 1), "scale_x": 1.0,
                    "scale_y": round(min(1.15, max(0.7, (r.half * (1.7 if r.oneway else 0.9)) / 380.0)), 2), "pitch_deg": 0.0})
    json.dump(out, open(os.path.join(out_dir, "markings.json"), "w"))
    log(f"give-way markings at new junctions: {len(out)}")


def junction_blend(xy, road, Z, frame):
    """Tie minor-road surfaces into the major road's crossfall within 6 m of the major's seal edge."""
    pts = shapely.points(xy)
    cp, cs = frame.tree.query(pts, predicate="dwithin", distance=1200.0)
    best = {}
    for pi, si in zip(cp, cs):
        r = frame.roads[frame.owner[si]]
        own = road[pi]
        if own < 0 or r.rank <= frame.roads[own].rank:
            continue
        d = frame.segs[si].distance(pts[pi])
        if d > r.half + 600.0:
            continue
        if pi not in best or d < best[pi][1]:
            best[pi] = (si, d)
    Z = Z.copy()
    for pi, (si, d) in best.items():
        r = frame.roads[frame.owner[si]]
        (x0, y0), (x1, y1) = frame.segs[si].coords
        dx, dy = x1 - x0, y1 - y0
        l2 = max(dx * dx + dy * dy, 1e-6)
        t = min(1.0, max(0.0, ((xy[pi, 0] - x0) * dx + (xy[pi, 1] - y0) * dy) / l2))
        s = frame.s0[si] + t * math.sqrt(l2)
        zr = np.interp(s, r.s, r.zprof) - CROWN * min(d, r.half) + 2.0
        u = min(1.0, max(0.0, (d - r.half) / 600.0))
        u = u * u * (3 - 2 * u)
        Z[pi] = zr * (1 - u) + Z[pi] * u
    return Z


def road_attrs(roads, road, S, L, J, zone):
    n = len(road)
    g = lambda f, d=0.0: np.array([f(roads[r]) if r >= 0 else d for r in road], dtype=np.float64)
    nop = np.zeros(n)
    for i, r in enumerate(road):
        if r >= 0 and roads[r].nopass is not None and len(roads[r].nopass):
            nop[i] = roads[r].nopass[int(np.clip(np.searchsorted(roads[r].s, S[i]), 0, len(roads[r].s) - 1))]
    kind = g(lambda r: (1 if r.closed else 0) + (2 if r.bridge else 0) + (4 if r.surface == "asphalt" else 0) + (8 if r.surface == "gravel" else 0)
             + (16 if (getattr(r, "urban", False) and (r.kerb_l or r.kerb_r)) else 0))
    return [
        np.column_stack([S / 100.0, L / 100.0]),
        np.column_stack([road.astype(np.float64), np.minimum(J, 1e5) / 100.0]),
        np.column_stack([nop, kind]),
        np.column_stack([g(lambda r: r.half) / 100.0, g(lambda r: r.edge) / 100.0]),
        np.column_stack([g(lambda r: r.maint), g(lambda r: r.seed)]),
        np.column_stack([g(lambda r: r.cmode + 8 * r.lanes), g(lambda r: (1 if r.rrpm else 0) + (2 if r.shoulder else 0)) + 4.0 * zone]),
    ]


def road_table(roads):
    return [{"idx": int(r.idx), "id": int(r.rid), "name": r.name, "class": r.cls, "engineered": bool(r.engineered),
             "half_cm": float(r.half), "surface": r.surface, "kerb_left": bool(r.kerb_l), "kerb_right": bool(r.kerb_r),
             "shoulder": bool(r.shoulder), "council_width_m": r.council_width_m, "oneway": bool(r.oneway),
             "closed": bool(r.closed)} for r in roads]


def preview(out_dir, seal, shoulder, fpath, kerb_lines, roads, region):
    minx, miny, maxx, maxy = (region or seal).bounds
    W = 2400
    sc = W / (maxx - minx)
    H = int((maxy - miny) * sc)
    img = Image.new("RGB", (W, H), (38, 64, 32))
    from PIL import ImageDraw
    dr = ImageDraw.Draw(img)
    tp = lambda x, y: ((x - minx) * sc, (y - miny) * sc)

    def fill(geom, col):
        for g in getattr(geom, "geoms", [geom]):
            if g.is_empty or g.geom_type != "Polygon":
                continue
            dr.polygon([tp(*p) for p in g.exterior.coords], fill=col)
            for h in g.interiors:
                dr.polygon([tp(*p) for p in h.coords], fill=(38, 64, 32))
    fill(shoulder, (120, 110, 90))
    fill(seal, (75, 75, 78))
    fill(fpath, (170, 170, 165))
    for ls, _ in kerb_lines:
        dr.line([tp(*p) for p in ls.coords], fill=(235, 235, 235), width=1)
    for r in roads:
        dr.line([tp(*p) for p in r.pts[:, :2]], fill=(220, 190, 40) if not r.engineered else (230, 80, 60), width=1)
    img.save(os.path.join(out_dir, "preview.png"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="qtown")
    try:
        main_grid = json.load(open(os.path.join(NZDATA, "map_manifest.json")))["streaming"]["grids"]["Main"]
        def_cell, def_origin = float(main_grid["cell_cm"]), tuple(main_grid["origin_cm"])
    except Exception:
        def_cell, def_origin = 20000.0, (0.0, 0.0)
    ap.add_argument("--cell-cm", type=float, default=def_cell, help="streaming cell (map_manifest.json streaming.grids.Main)")
    ap.add_argument("--grid-origin", type=float, nargs=2, default=def_origin)
    ap.add_argument("--no-check", action="store_true")
    ap.add_argument("--terrain-manifest", default=os.path.join(NZDATA, "map_manifest_terrain2m.json"),
                    help="manifest of the terrain the profiles are fitted to (default: LiDAR base terrain, 2 m)")
    ap.add_argument("--no-register", action="store_true", help="build only; do not enable the stage in roadnet_stages.json")
    ap.add_argument("--centrelines", choices=("original", "corrected", "surveyed"), default="corrected",
                    help="corrected (default): narrow correction where >1 m off over 30 m or through a building; "
                         "original: game centrelines untouched; surveyed: every road fully onto the surveyed centre")
    a = ap.parse_args()
    out = os.path.join(OUT_ROOT, a.stage)
    os.makedirs(out, exist_ok=True)
    build(a.stage, a.cell_cm, tuple(a.grid_origin), a.terrain_manifest, out, a.centrelines)
    if a.no_register:
        return
    # register the stage for the UE world assembly (nz_roads.py reads this; delete an entry to switch a stage off)
    reg_path = os.path.join(NZDATA, "roadnet_stages.json")
    reg = json.load(open(reg_path)) if os.path.exists(reg_path) else {"stages": {}}
    reg["stages"][a.stage] = {"boxes_cm": STAGES.get(a.stage, []), "dir": os.path.relpath(out, ROOT), "enabled": True}
    json.dump(reg, open(reg_path, "w"), indent=1)


if __name__ == "__main__":
    main()
    if "--no-check" not in sys.argv:
        # formation check after every network build: the terrain the stage was fitted to must hold every road
        import subprocess
        _a = sys.argv
        _tm = _a[_a.index("--terrain-manifest") + 1] if "--terrain-manifest" in _a else os.path.join(NZDATA, "map_manifest_terrain2m.json")
        _rc = subprocess.call([sys.executable, os.path.join(ROOT, "scripts", "check_road_formation.py"), "--manifest", _tm])
        if _rc:
            print("[RoadNet] FORMATION CHECK FAILED (data/work/roads/formation_check.json)")
        sys.exit(_rc)
