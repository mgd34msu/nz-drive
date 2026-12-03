#!/usr/bin/env python3
"""NZ-Drive lots: per-parcel plan from the real parcels (lots agent).

For every parcel with a building: boundary treatment per side (evidence from the imagery facts where decisive,
neighbourhood rule otherwise), gaps and gates, driveway from the frontage crossing to the garage door, path to the
front door, lawn and garden-bed areas (published for the vegetation agent, not planted here), letterboxes, bins,
clotheslines, water tanks, farm gates, gravel aprons, stock yards, driveway cars, retaining walls where the 1 m
LiDAR shows a step on the boundary, and the grading record for the geography agent.

Outputs (Unreal cm unless stated):
  NZData/lots/lots_fences.json     fence/wall bays as segments, posts, gates (spawned per cell by nz_lots.py)
  NZData/lots/lots_slabs.json      driveway / apron / path / gravel-apron slabs (grounded at spawn)
  NZData/lots/lots_props.json      point props: letterboxes, bins, clotheslines, tanks, cattle stops
  NZData/lots/lots_walls.json      retaining walls
  NZData/lots/lots_cars_lots.json  cars parked on driveways
  NZData/lot_grading.json          pads, driveway profiles, walls -> geography agent bakes into the 2 m terrain
  NZData/lots_planting.geojson     lawn, bed, sealed (no growth), hedge requests -> vegetation agent
  NZData/lots_access_points.json   driveway crossings (kerb drops for roads, fence gaps for civil)
  data/work/lots/plan/lots_plan.json   full per-lot plan (previews, debugging), stats.json
Run: .venv/bin/python scripts/lots/build_lot_plan.py   (light: ~1-1.5 GB; terrain memory-mapped)
"""
from __future__ import annotations

import collections
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import LineString, MultiLineString, Point, Polygon, MultiPolygon, box
from shapely.ops import unary_union, nearest_points, linemerge
from shapely.strtree import STRtree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lots_common as L  # noqa: E402

# ------------------------------------------------------------------------------------------- catalogue
# fence/wall type -> (height m, nominal bay m, mesh key, gate mesh key or None, side-fence capable)
FENCE = {
    "paling_18":   (1.8, 2.4, "SM_Lot_FencePaling18", "SM_Lot_GatePaling"),
    "paling_12":   (1.2, 2.4, "SM_Lot_FencePaling12", "SM_Lot_GatePaling"),
    "picket_10":   (1.0, 2.4, "SM_Lot_FencePicket", "SM_Lot_GatePicket"),
    "slat_12":     (1.2, 2.4, "SM_Lot_FenceSlat12", "SM_Lot_GateSlat"),
    "slat_18":     (1.8, 2.4, "SM_Lot_FenceSlat18", "SM_Lot_GateSlat"),
    "pool_12":     (1.2, 2.4, "SM_Lot_FencePool", "SM_Lot_GatePool"),
    "postrail":    (1.1, 2.4, "SM_Lot_FencePostRail", "SM_Lot_GateTimber5"),
    "postwire":    (1.15, 4.0, "SM_Lot_FencePostWire", "SM_Lot_GateFarm"),
    "chainlink":   (1.8, 2.8, "SM_Lot_FenceChain", None),
    "yard_rail":   (1.3, 2.4, "SM_Lot_FenceYard", None),
    "wall_block":  (0.9, 2.0, "SM_Lot_WallBlock", None),
    "wall_schist": (0.6, 2.0, "SM_Lot_WallSchist", None),
}
POST_MESH = {"paling_18": "SM_Lot_PostTimber18", "paling_12": "SM_Lot_PostTimber12", "picket_10": "SM_Lot_PostPicket",
             "slat_12": "SM_Lot_PostSlat12", "slat_18": "SM_Lot_PostSlat18", "pool_12": "SM_Lot_PostPool",
             "postrail": "SM_Lot_PostRail", "postwire": "SM_Lot_PostWire", "chainlink": "SM_Lot_PostChain",
             "yard_rail": "SM_Lot_PostYard", "wall_block": "SM_Lot_PierBlock", "wall_schist": None}
RETAIN = {"schist": "SM_Lot_RetainSchist", "block": "SM_Lot_RetainBlock", "timber": "SM_Lot_RetainTimber",
          "crib": "SM_Lot_RetainCrib"}

# Neighbourhood rules: front (open/low evidence or no evidence), front (solid evidence), side/rear,
# driveway surfaces, path surfaces, letterbox styles, retaining wall types, driveway car probability.
NB = {
    "qt_hill": dict(front=[("none", .32), ("wall_block", .24), ("wall_schist", .14), ("paling_12", .16), ("picket_10", .06), ("slat_12", .08)],
                    solid=[("paling_18", .5), ("wall_block", .3), ("slat_18", .2)],
                    side=[("paling_18", .85), ("slat_18", .15)],
                    drive=[("concrete", .55), ("asphalt", .25), ("aggregate", .15), ("pavers", .05)],
                    path=[("concrete", .6), ("pavers", .25), ("schistflag", .15)],
                    lbox=[("post", .45), ("pillar_block", .3), ("pillar_schist", .25)],
                    retain=[("schist", .4), ("block", .35), ("timber", .25)], car=.65),
    "qt_suburb": None, "kelvin": None, "arthurs_point": None,
    "frankton": dict(front=[("none", .3), ("paling_12", .25), ("wall_block", .2), ("picket_10", .1), ("slat_12", .15)],
                     solid=[("paling_18", .7), ("wall_block", .15), ("slat_18", .15)],
                     side=[("paling_18", .9), ("slat_18", .1)],
                     drive=[("concrete", .7), ("asphalt", .2), ("aggregate", .1)],
                     path=[("concrete", .75), ("pavers", .25)],
                     lbox=[("post", .6), ("pillar_block", .4)],
                     retain=[("block", .45), ("timber", .35), ("crib", .2)], car=.6),
    "new_sub": dict(front=[("none", .42), ("pool_12", .16), ("slat_12", .26), ("wall_schist", .1), ("wall_block", .06)],
                    solid=[("slat_18", .7), ("paling_18", .3)],
                    side=[("slat_18", .55), ("paling_18", .45)],
                    drive=[("aggregate", .55), ("pavers", .25), ("concrete", .2)],
                    path=[("pavers", .45), ("aggregate", .35), ("concrete", .2)],
                    lbox=[("modern", .7), ("pillar_schist", .3)],
                    retain=[("block", .45), ("schist", .35), ("timber", .2)], car=.55),
    "arrowtown_hist": dict(front=[("picket_10", .68), ("wall_schist", .2), ("none", .12)],
                           solid=[("picket_10", .6), ("paling_12", .4)],
                           side=[("paling_18", .55), ("picket_10", .25), ("none", .2)],
                           drive=[("gravel", .45), ("asphalt", .3), ("concrete", .25)],
                           path=[("schistflag", .45), ("gravel", .3), ("concrete", .25)],
                           lbox=[("post", .7), ("pillar_schist", .3)],
                           retain=[("schist", 1.0)], car=.5),
    "arrowtown": dict(front=[("picket_10", .3), ("none", .3), ("postrail", .15), ("paling_12", .15), ("wall_schist", .1)],
                      solid=[("paling_18", .7), ("picket_10", .3)],
                      side=[("paling_18", .8), ("postrail", .1), ("none", .1)],
                      drive=[("concrete", .4), ("gravel", .3), ("asphalt", .2), ("aggregate", .1)],
                      path=[("concrete", .5), ("schistflag", .3), ("gravel", .2)],
                      lbox=[("post", .7), ("pillar_schist", .3)],
                      retain=[("schist", .7), ("timber", .3)], car=.6),
    "lifestyle": dict(front=[("postrail", .5), ("postwire", .4), ("none", .1)],
                      solid=[("postrail", .7), ("paling_18", .3)],
                      side=[("postwire", .7), ("postrail", .3)],
                      drive=[("gravel", .8), ("asphalt", .12), ("concrete", .08)],
                      path=[("gravel", .5), ("concrete", .3), ("schistflag", .2)],
                      lbox=[("rural", 1.0)], retain=[("schist", .6), ("timber", .4)], car=.75),
    "rural": dict(front=[("postwire", 1.0)], solid=[("postwire", 1.0)], side=[("postwire", 1.0)],
                  drive=[("gravel", 1.0)], path=[("gravel", 1.0)], lbox=[("rural", 1.0)],
                  retain=[("timber", 1.0)], car=.6),
    "business": dict(front=[("none", .75), ("chainlink", .25)], solid=[("chainlink", 1.0)],
                     side=[("chainlink", .5), ("none", .5)], drive=[("asphalt", .7), ("concrete", .3)],
                     path=[("concrete", 1.0)], lbox=[("post", 1.0)], retain=[("block", 1.0)], car=.0),
}
NB["qt_suburb"] = NB["qt_hill"]
NB["kelvin"] = NB["frankton"]
NB["arthurs_point"] = dict(NB["frankton"], front=[("none", .4), ("postrail", .2), ("paling_12", .25), ("wall_schist", .15)])
URBAN = {"qt_hill", "qt_suburb", "frankton", "kelvin", "new_sub", "arrowtown_hist", "arrowtown", "arthurs_point"}
PLINTH = {"house_classic": 0.45, "farm_house": 0.5, "cottage": 0.55, "house_modern": 0.18, "house_hillside": 0.15,
          "townhouse": 0.18, "apartment": 0.15, "garage": 0.08, "shed": 0.12}
CAR_MIX = {  # class -> weight, by neighbourhood group (NZ fleet: Japanese hatchbacks/wagons, utes, SUVs, vans)
    "urban": [("hatch", .34), ("sedan", .14), ("suv", .26), ("ute", .14), ("van", .08), ("camper", .04)],
    "rural": [("ute", .38), ("suv", .3), ("hatch", .14), ("sedan", .08), ("van", .07), ("camper", .03)],
}


def pick(rng, table):
    r = rng.random()
    acc = 0.0
    for k, w in table:
        acc += w
        if r <= acc:
            return k
    return table[-1][0]


# ------------------------------------------------------------------------------------------- geometry helpers
def largest(g):
    if g.is_empty:
        return g
    if g.geom_type == "Polygon":
        return g
    polys = [p for p in getattr(g, "geoms", []) if p.geom_type == "Polygon"]
    return max(polys, key=lambda p: p.area) if polys else g


def lines_of(g):
    if g.is_empty:
        return []
    if g.geom_type == "LineString":
        return [g]
    if g.geom_type in ("MultiLineString", "GeometryCollection"):
        out = []
        for x in g.geoms:
            out += lines_of(x)
        return out
    return []


def unit(vx, vy):
    n = math.hypot(vx, vy)
    return (vx / n, vy / n) if n > 1e-9 else (0.0, 0.0)


def resample(line: LineString, step):
    L_ = line.length
    n = max(1, int(math.ceil(L_ / step)))
    return [line.interpolate(L_ * k / n) for k in range(n + 1)]


def poly_rect(cx, cy, ux, uy, half_len, half_w):
    vx, vy = -uy, ux
    return Polygon([(cx - ux * half_len - vx * half_w, cy - uy * half_len - vy * half_w),
                    (cx + ux * half_len - vx * half_w, cy + uy * half_len - vy * half_w),
                    (cx + ux * half_len + vx * half_w, cy + uy * half_len + vy * half_w),
                    (cx - ux * half_len + vx * half_w, cy - uy * half_len + vy * half_w)])


def yaw_of(ux, uy):
    return math.degrees(math.atan2(uy, ux))


# ------------------------------------------------------------------------------------------- the builder
class Builder:
    def __init__(self):
        t0 = time.time()
        L.log("reading parcels, buildings, frontages, addresses, hedges, roads ...")
        self.P = L.read_parcels()
        self.B = [b for b in L.read_buildings() if len(b["poly"]) >= 3]
        self.F = L.read_frontages()
        self.A = L.read_addresses()
        self.H = L.read_hedges()
        self.roads = L.read_road_edges()
        self.corr = [g for g, band, _ in L.read_road_corridor() if band in ("seal", "kerb_channel", "footpath", "shoulder", "berm")]
        self.civil_posts = L.read_civil_fence_posts()
        evp = L.WORK / "evidence/kartaview_frontages.json"
        self.street_ev = {int(k): v for k, v in json.load(open(evp))["by_parcel"].items()} if evp.exists() else {}
        self.ter = L.Terrain()
        L.log(f"  parcels {len(self.P)}  buildings {len(self.B)} ({self.B[0]['source'] if self.B else '-'})  frontage parcels {len(self.F)}"
              f"  addresses {len(self.A)}  hedges {len(self.H)}  roads {len(self.roads)}  corridor polys {len(self.corr)}  ({time.time()-t0:.0f}s)")
        # building polygons + index
        self.bpoly = []
        for b in self.B:
            g = Polygon(b["poly"])
            if not g.is_valid:
                g = g.buffer(0)
            self.bpoly.append(largest(g))
        self.btree = STRtree(self.bpoly)
        self.htree = STRtree([h[0] for h in self.H]) if self.H else None
        self.ctree = STRtree(self.corr) if self.corr else None
        self.atree = STRtree([Point(a[0], a[1]) for a in self.A])
        # road seal edge lines (for aprons, bins) and kerb lines
        segs = []
        self.kerb_lines = []
        for r in self.roads:
            for side in ("seal_left", "seal_right"):
                pts = r.get(side) or []
                if len(pts) >= 2:
                    segs.append(LineString([(p[0] / 100.0, p[1] / 100.0) for p in pts]))
            for side in ("kerb_left", "kerb_right"):
                k = r.get(side)
                if k and len(k.get("kerb_face_line") or []) >= 2:
                    self.kerb_lines.append(LineString([(p[0] / 100.0, p[1] / 100.0) for p in k["kerb_face_line"]]))
        self.seal_edges = segs
        self.etree = STRtree(segs) if segs else None
        self.ktree = STRtree(self.kerb_lines) if self.kerb_lines else None
        self.cptree = STRtree([Point(p) for p in self.civil_posts]) if len(self.civil_posts) else None
        # outputs
        self.lots = []
        self.runs = []            # candidate boundary runs before dedupe
        self.slabs = collections.defaultdict(list)
        self.props = collections.defaultdict(list)
        self.cars = []
        self.walls = []
        self.planting = []
        self.access = []
        self.grading = []
        self.no_frontage_boxes = []
        self.stats = collections.Counter()

    # --------------------------------------------------------------------- assignment
    def assign_buildings(self):
        ids = list(self.P)
        geoms = [self.P[i]["geom"] for i in ids]
        ptree = STRtree(geoms)
        by_lot = collections.defaultdict(list)
        unassigned = []
        for bi, g in enumerate(self.bpoly):
            c = g.representative_point()
            hit = ptree.query(c, predicate="within")
            if len(hit):
                # the smallest containing lot (unit titles inside a larger lot)
                j = min(hit, key=lambda k: geoms[k].area)
                by_lot[ids[j]].append(bi)
            else:
                unassigned.append(bi)
        # large lots not in parcel_facts: farms, lifestyle blocks > 2 ha (from parcels_all, no imagery facts)
        need = [bi for bi in unassigned if self.B[bi]["type"] in L.RESIDENTIAL | L.FARM | L.OUTBUILDING]
        if need:
            tree, pg, pp = L.read_parcels_all_index()
            for bi in need:
                c = self.bpoly[bi].representative_point()
                hit = tree.query(c, predicate="within")
                if not len(hit):
                    continue
                j = min(hit, key=lambda k: pg[k].area)
                pid = int(pp[j]["id"])
                if pid not in self.P:
                    if pg[j].area > 400000:   # > 40 ha station blocks: only a house yard is dressed
                        pass
                    self.P[pid] = {"geom": largest(pg[j]), "props": {"parcel_id": pid, "appellation": pp[j].get("appellation"),
                                   "address": pp[j].get("PHYSADDRESS"), "area_m2": pg[j].area, "land_use": pp[j].get("LANDUSEDESCRIPTION")},
                                   "source": "parcels_all"}
                by_lot[pid].append(bi)
        self.by_lot = by_lot
        L.log(f"buildings on lots: {sum(len(v) for v in by_lot.values())} in {len(by_lot)} lots; unassigned {len(unassigned)}")

    # --------------------------------------------------------------------- per lot
    def plan_lot(self, pid, bis):
        P = self.P[pid]
        geom = largest(P["geom"])
        if geom.is_empty or geom.geom_type != "Polygon":
            return None
        props = P["props"]
        area = geom.area
        btypes = {self.B[i]["type"] for i in bis}
        res = [i for i in bis if self.B[i]["type"] in L.RESIDENTIAL]
        farm = [i for i in bis if self.B[i]["type"] in L.FARM]
        main_i = max(res or farm or bis, key=lambda i: self.bpoly[i].area)
        mb = self.B[main_i]
        nb = L.neighbourhood(mb.get("zone"), mb.get("suburb"), mb.get("town"), mb.get("era"), area, btypes)
        if nb == "town_centre":
            self.stats["skip_town_centre"] += 1
            return None
        if not res and not farm and nb != "business":
            self.stats["skip_no_dwelling"] += 1
            return None
        R = NB[nb]
        rng = L.rng_for("lot", pid)
        lot = {"pid": pid, "nb": nb, "src": P["source"], "area": round(area, 1), "main": mb["id"],
               "bld_src": mb["source"], "fronts": [], "cx": round(geom.centroid.x, 2), "cy": round(geom.centroid.y, 2)}
        mainpoly = self.bpoly[main_i]
        lot_bpolys = [self.bpoly[i] for i in bis]
        # ---------------- frontage lines
        fr = [g for g, _ in self.F.get(pid, [])]
        fr_union = unary_union(fr) if fr else None
        ring = LineString(geom.exterior.coords)
        if fr_union is not None:
            fr_on_ring = ring.intersection(fr_union.buffer(0.8))
            fr_lines = [l for l in lines_of(fr_on_ring) if l.length > 1.0]
            if not fr_lines:   # frontage lines are a little off the ring: take the ring part nearest
                fr_lines = [l for l in lines_of(ring.intersection(fr_union.buffer(2.0))) if l.length > 1.0]
        else:
            fr_lines = []
        front_geom = unary_union(fr_lines) if fr_lines else None
        # front setback (distance frontage -> main building)
        setback = front_geom.distance(mainpoly) if front_geom is not None else None
        # ---------------- evidence: frontage boundary type
        fb = props.get("frontage_boundary") or {}
        ev = "rule"
        ftype = None
        hedge_front = False
        if fb and fb.get("length_m"):
            hf, ff, of, tf = (float(fb.get(k) or 0) for k in ("hedge", "fence_or_wall", "open_or_low_fence", "trees"))
            if hf >= 0.45:
                ftype, ev, hedge_front = "none", "evidence_hedge", True
            elif ff >= 0.3:
                ftype, ev = pick(rng, R["solid"]), "evidence_solid"
            elif of >= 0.5:
                ftype, ev = pick(rng, R["front"]), "evidence_open_low"
            elif tf >= 0.4:
                ftype, ev = pick(rng, [("none", .6)] + [(k, .4 * w) for k, w in R["front"] if k != "none"]), "evidence_trees"
        sl = self.street_ev.get(pid)
        if sl and sl.get("front_type") in list(FENCE) + ["none"]:
            # street-level frame (KartaView) beats the aerial facts and the rule
            ftype, ev, hedge_front = sl["front_type"], "evidence_streetlevel", False
        if ftype is None:
            ftype = pick(rng, R["front"])
        side_type = pick(rng, R["side"])
        lot.update(front_type=ftype, side_type=side_type, evidence=ev)
        self.stats[f"front_{nb}_{ftype}"] += 1
        self.stats[f"ev_{ev}"] += 1
        # ---------------- driveway
        drv = self.plan_driveway(pid, props, geom, nb, R, rng, front_geom, fr_lines, bis, main_i)
        lot["driveway"] = drv
        # ---------------- path to the front door
        path = self.plan_path(geom, nb, R, rng, front_geom, mainpoly, mb, drv, lot_bpolys)
        lot["path"] = path
        # ---------------- boundary runs
        self.plan_boundaries(lot, geom, ring, front_geom, setback, ftype, side_type, nb, rng, drv, path, lot_bpolys, hedge_front, mainpoly)
        # ---------------- lawn and beds (published for vegetation)
        self.plan_planting(lot, geom, nb, rng, props, lot_bpolys, mainpoly, front_geom, drv, path)
        # ---------------- furniture, cars
        self.plan_furniture(lot, geom, nb, R, rng, front_geom, mainpoly, mb, drv, path, bis, pid, props)
        # ---------------- grading
        self.plan_grading(lot, geom, bis, main_i, drv, path, nb)
        self.lots.append(lot)
        return lot

    # --------------------------------------------------------------------- driveway
    def _garage_targets(self, bis, main_i, cross_pt):
        tg = []
        for i in bis:
            b = self.B[i]
            for g in b.get("garage_doors") or []:
                tg.append(dict(x=g["pos"][0], y=g["pos"][1], nx=g["normal"][0], ny=g["normal"][1], w=g["width"], z=g["pos"][2], src="building_access"))
        if tg:
            return tg
        # fallback without building_access: detached garage, else the main building edge facing the crossing
        cands = [i for i in bis if self.B[i]["type"] == "garage"] or [main_i]
        if cross_pt is None:
            return []
        i = min(cands, key=lambda k: self.bpoly[k].distance(cross_pt))
        poly = self.bpoly[i]
        cs = list(poly.exterior.coords)
        if poly.exterior.is_ccw:   # make edges clockwise in a Y-south frame -> outward normal = (dy, -dx) for CW in Y-up
            cs = cs[::-1]
        best = None
        for a, b in zip(cs[:-1], cs[1:]):
            ex, ey = b[0] - a[0], b[1] - a[1]
            Le = math.hypot(ex, ey)
            if Le < 2.6:
                continue
            mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            nx, ny = unit(ey, -ex)
            if poly.contains(Point(mx + nx * 0.3, my + ny * 0.3)):
                nx, ny = -nx, -ny
            to = unit(cross_pt.x - mx, cross_pt.y - my)
            score = nx * to[0] + ny * to[1]
            if best is None or score > best[0]:
                best = (score, mx, my, nx, ny, Le)
        if best is None or best[0] < -0.2:
            return []
        _, mx, my, nx, ny, Le = best
        # garage width: a double door when the edge is long enough on garages / modern houses
        w = 4.8 if Le > 6.5 else 2.6
        return [dict(x=mx, y=my, nx=nx, ny=ny, w=w, z=None, src="rule")]

    def plan_driveway(self, pid, props, geom, nb, R, rng, front_geom, fr_lines, bis, main_i):
        dv = props.get("driveway") or {}
        cross = None
        ev = "rule"
        if dv.get("crossing_cm"):
            c = Point(dv["crossing_cm"][0] / 100.0, dv["crossing_cm"][1] / 100.0)
            if front_geom is not None and front_geom.distance(c) < 4.0:
                cross = nearest_points(front_geom, c)[0]
                ev = "imagery_" + (dv.get("confidence") or "low")
            elif front_geom is None and geom.exterior.distance(c) < 3.0:
                cross = nearest_points(geom.exterior, c)[0]
                ev = "imagery_" + (dv.get("confidence") or "low")
        targets = self._garage_targets(bis, main_i, cross if cross is not None else (front_geom.centroid if front_geom is not None else None))
        if cross is None and front_geom is not None and targets:
            t = targets[0]
            cross = nearest_points(front_geom, Point(t["x"] + t["nx"] * 6, t["y"] + t["ny"] * 6))[0]
        if cross is None:
            return None
        # outward direction at the crossing (towards the road): away from the parcel interior
        ux, uy = self._outward(geom, cross)
        width = 3.0 if nb in URBAN else 3.3
        surf = pick(rng, R["drive"])
        if dv.get("sealed_frac") is not None and nb in ("lifestyle", "rural", "arrowtown", "arrowtown_hist") and float(dv["sealed_frac"]) < 0.3:
            surf = "gravel"
        hint = None
        if dv.get("line_cm") and len(dv["line_cm"]) >= 2 and ev != "rule" and dv.get("confidence") != "low":
            # low-confidence imagery paths are not followed: the drive is derived from the crossing, the garage door and
            # the frontage instead
            hint = LineString([(p[0] / 100.0, p[1] / 100.0) for p in dv["line_cm"]]).simplify(1.5)
        lot_bl = unary_union([self.bpoly[i].buffer(-0.25) for i in bis])
        legs = []
        aprons = []
        if targets:
            t0 = targets[0]
            door = Point(t0["x"], t0["y"])
            appr = Point(t0["x"] + t0["nx"] * 5.5, t0["y"] + t0["ny"] * 5.5)
            straight = LineString([cross, appr, door]) if appr.distance(cross) > 1.0 else LineString([cross, door])
            line = straight
            if straight.intersects(lot_bl) and hint is not None:
                coords = list(hint.coords)
                if Point(coords[0]).distance(cross) > Point(coords[-1]).distance(cross):
                    coords = coords[::-1]
                coords[0] = (cross.x, cross.y)
                line = LineString(coords + [(appr.x, appr.y), (door.x, door.y)])
                if line.intersects(lot_bl):
                    line = None
            elif straight.intersects(lot_bl):
                line = None
            if line is None:
                # a parking pad just inside the frontage
                line = LineString([cross, (cross.x - ux * 6.0, cross.y - uy * 6.0)])
                targets = []
                self.stats["drive_pad_only"] += 1
            legs.append(line)
            for t in targets:
                aw = max(3.4, t["w"] + 0.9)
                cx, cy = t["x"] + t["nx"] * 3.0, t["y"] + t["ny"] * 3.0
                aprons.append({"poly": poly_rect(cx, cy, t["nx"], t["ny"], 3.0, aw / 2), "c": (cx, cy), "n": (t["nx"], t["ny"]),
                               "w": aw, "door_z": t["z"]})
                if t is not t0:
                    sp = nearest_points(legs[0], Point(cx, cy))[0]
                    if sp.distance(Point(cx, cy)) > 2.0:
                        l2 = LineString([sp, (cx, cy)])
                        if not l2.intersects(lot_bl):
                            legs.append(l2)
        elif hint is not None:
            coords = list(hint.coords)
            if Point(coords[0]).distance(cross) > Point(coords[-1]).distance(cross):
                coords = coords[::-1]
            coords[0] = (cross.x, cross.y)
            legs.append(LineString(coords))
            e = coords[-1]
            aprons.append({"poly": Point(e).buffer(2.8, cap_style=3), "c": e, "n": unit(e[0] - coords[-2][0], e[1] - coords[-2][1]), "w": 5.6, "door_z": None})
        else:
            legs.append(LineString([cross, (cross.x - ux * 6.0, cross.y - uy * 6.0)]))
        poly = unary_union([l.buffer(width / 2, cap_style=2, join_style=1) for l in legs] + [a["poly"] for a in aprons])
        poly = poly.intersection(geom.buffer(0.05))
        poly = poly.difference(unary_union([self.bpoly[i] for i in bis]).buffer(0.05))
        if poly.is_empty or poly.area < 8:
            return None
        self.stats[f"drive_{surf}"] += 1
        self.stats[f"drive_ev_{ev.split('_')[0]}"] += 1
        return {"legs": [list(l.coords) for l in legs], "width": width, "surface": surf, "poly": poly, "aprons": aprons,
                "cross": (cross.x, cross.y), "out": (ux, uy), "evidence": ev, "garage_src": targets[0]["src"] if targets else None}

    def _outward(self, geom, p):
        # outward = from the polygon interior towards p's side
        best = None
        for ang in range(0, 360, 15):
            a = math.radians(ang)
            q = Point(p.x + math.cos(a) * 1.5, p.y + math.sin(a) * 1.5)
            if not geom.contains(q):
                inside = geom.contains(Point(p.x - math.cos(a) * 1.5, p.y - math.sin(a) * 1.5))
                s = 1 if inside else 0
                if best is None or s > best[0]:
                    best = (s, math.cos(a), math.sin(a))
        if best is None:
            c = geom.centroid
            return unit(p.x - c.x, p.y - c.y)
        # refine with the boundary normal
        ring = geom.exterior
        d = ring.project(p)
        a = ring.interpolate(max(0, d - 1.0))
        b = ring.interpolate(min(ring.length, d + 1.0))
        tx, ty = unit(b.x - a.x, b.y - a.y)
        nx, ny = -ty, tx
        if nx * best[1] + ny * best[2] < 0:
            nx, ny = -nx, -ny
        return nx, ny

    # --------------------------------------------------------------------- path
    def plan_path(self, geom, nb, R, rng, front_geom, mainpoly, mb, drv, lot_bpolys):
        if front_geom is None or nb in ("business",):
            return None
        if mb.get("entrance"):
            E = Point(mb["entrance"]["pos"][0], mb["entrance"]["pos"][1])
            en = mb["entrance"]["normal"]
            E = Point(E.x + en[0] * 0.6, E.y + en[1] * 0.6)   # bottom of the buildings agent's steps
            esrc = "building_access"
        else:
            # mid-point of the building edge that faces the frontage, kept away from the driveway apron
            p_fr = nearest_points(mainpoly.exterior, front_geom)[0]
            E = p_fr
            if drv:
                ring = mainpoly.exterior
                d0 = ring.project(p_fr)
                bestd, bestq = -1, p_fr
                for k in range(-6, 7):
                    q = ring.interpolate((d0 + k * 1.2) % ring.length)
                    dd = drv["poly"].distance(q)
                    if q.distance(front_geom) < p_fr.distance(front_geom) + 4.0 and dd > bestd:
                        bestd, bestq = dd, q
                E = bestq
            c = mainpoly.centroid
            ox, oy = unit(E.x - c.x, E.y - c.y)
            E = Point(E.x + ox * 0.5, E.y + oy * 0.5)
            esrc = "rule"
        width = 1.2 if nb == "new_sub" else 1.0
        surf = pick(rng, R["path"])
        if nb in ("lifestyle", "rural"):
            if not drv or drv["poly"].distance(E) > 30.0:
                return None
        if drv and (drv["poly"].distance(E) < 3.5 or nb in ("lifestyle", "rural")):
            # branch off the driveway
            q = nearest_points(drv["poly"], E)[0]
            line = LineString([E, q])
            gate = None
        else:
            S0 = nearest_points(front_geom, E)[0]
            if drv:
                cx, cy = drv["cross"]
                dd = S0.distance(Point(cx, cy))
                need = drv["width"] / 2 + 1.8
                if dd < need:
                    # slide along the frontage away from the crossing
                    fl = max(lines_of(front_geom), key=lambda l: l.distance(S0) * -1) if lines_of(front_geom) else None
                    if fl is not None:
                        d0 = fl.project(S0)
                        dc = fl.project(Point(cx, cy))
                        sgn = 1 if d0 >= dc else -1
                        S0 = fl.interpolate(min(max(dc + sgn * need, 0.5), fl.length - 0.5))
            line = LineString([S0, E])
            gate = (S0.x, S0.y)
        if line.length < 0.8 or line.intersects(unary_union([b.buffer(-0.3) for b in lot_bpolys])):
            return None
        self.stats[f"path_{surf}"] += 1
        return {"line": list(line.coords), "width": width, "surface": surf, "gate": gate, "src": esrc,
                "poly": line.buffer(width / 2, cap_style=2).intersection(geom.buffer(0.05))}

    # --------------------------------------------------------------------- boundaries
    def plan_boundaries(self, lot, geom, ring, front_geom, setback, ftype, side_type, nb, rng, drv, path, lot_bpolys, hedge_front, mainp=None):
        pid = lot["pid"]
        pts = resample(ring, 1.0)
        cls = []
        for p in pts:
            if front_geom is not None and front_geom.distance(p) < 0.9:
                cls.append("front")
            elif front_geom is not None and setback is not None and front_geom.distance(p) < max(2.0, setback - 0.5) and nb in URBAN:
                cls.append("side_front")
            else:
                cls.append("side")
        runs = []
        cur = [pts[0]]
        cc = cls[0]
        for p, c in zip(pts[1:], cls[1:]):
            if c == cc:
                cur.append(p)
            else:
                cur.append(p)
                runs.append((cc, cur))
                cur, cc = [p], c
        runs.append((cc, cur))
        # merge the wrap-around piece
        if len(runs) > 1 and runs[0][0] == runs[-1][0]:
            runs[0] = (runs[0][0], runs[-1][1][:-1] + runs[0][1])
            runs.pop()
        # masks: hedges, buildings, driveway + path gaps, road corridor
        bb = geom.buffer(3.0)
        masks = []
        if self.htree is not None:
            for k in self.htree.query(bb):
                g, hw, hh, src = self.H[k]
                masks.append(g.buffer(hw + 0.35))
        for k in self.btree.query(bb):
            masks.append(self.bpoly[k].buffer(0.35))
        if self.ctree is not None:
            for k in self.ctree.query(bb):
                masks.append(self.corr[k].buffer(0.25))
        gaps = []
        if drv:
            cx, cy = drv["cross"]
            gaps.append(Point(cx, cy).buffer(drv["width"] / 2 + 0.25))
        if path and path.get("gate"):
            gaps.append(Point(path["gate"]).buffer(0.55))
        mask = unary_union(masks) if masks else None
        gap = unary_union(gaps) if gaps else None
        wall_runs = []
        for role, rp in runs:
            line = LineString([(p.x, p.y) for p in rp]).simplify(0.08)
            if line.length < 1.0:
                continue
            if role == "front":
                t = ftype
            elif role == "side_front":
                t = ftype if ftype not in ("none",) and FENCE.get(ftype, (0,))[0] <= 1.2 else ("none" if ftype == "none" else "paling_12")
                if nb in ("new_sub",) and ftype == "none":
                    t = "none"
            else:
                t = side_type
                if nb in ("lifestyle", "rural") and line.length > 20:
                    # paddock boundaries: keep the parts within 120 m of the house or 60 m of the frontage
                    keep = mainp.buffer(120.0)
                    if front_geom is not None:
                        keep = keep.union(front_geom.buffer(60.0))
                    line2 = line.intersection(keep)
                    ls = lines_of(line2)
                    if not ls:
                        continue
                    line = max(ls, key=lambda q: q.length) if len(ls) == 1 else linemerge(ls) if False else ls[0]
                    for extra in ls[1:]:
                        if extra.length >= 1.0:
                            self.runs.append({"pid": pid, "role": role, "type": t, "line": extra, "nb": nb, "ev": "rule"})
            wall_runs.append((role, line))
            if t == "none":
                continue
            # rural frontage on a road the civil agent already fences: only the gate and apron
            if role == "front" and t in ("postwire", "postrail") and self.cptree is not None:
                near = self.cptree.query(line.buffer(4.0))
                if len(near) >= max(2, line.length / 8):
                    self.stats["front_skip_civil_fence"] += 1
                    continue
            g = line
            if mask is not None:
                g = g.difference(mask)
            if gap is not None and role == "front":
                g = g.difference(gap)
            for piece in lines_of(g):
                if piece.length >= 1.0:
                    self.runs.append({"pid": pid, "role": role, "type": t, "line": piece, "nb": nb, "ev": lot["evidence"] if role == "front" else "rule"})
        # gates
        lot["gates"] = []
        if path and path.get("gate") and ftype in FENCE and FENCE[ftype][3]:
            gx, gy = path["gate"]
            ux, uy = self._outward(geom, Point(gx, gy))
            lot["gates"].append({"mesh": FENCE[ftype][3], "x": gx, "y": gy, "yaw": yaw_of(-uy, ux), "w": 1.0})
        if drv and ftype in ("postwire", "postrail") and nb in ("lifestyle", "rural"):
            cx, cy = drv["cross"]
            ux, uy = drv["out"]
            gm = "SM_Lot_GateFarm" if (nb == "rural" or ftype == "postwire") else "SM_Lot_GateTimber5"
            if nb == "rural" and L.hfrac("cattlestop", lot["pid"]) < 0.35:
                gm = "SM_Lot_CattleStop"
            lot["gates"].append({"mesh": gm, "x": cx - ux * 0.6, "y": cy - uy * 0.6, "yaw": yaw_of(-uy, ux), "w": drv["width"] + 0.8})
        if hedge_front and front_geom is not None and self.htree is not None:
            hq = [k for k in self.htree.query(front_geom.buffer(2.0)) if self.H[k][0].distance(front_geom) < 2.0]
            if not hq:
                fl = front_geom if gap is None else front_geom.difference(gap)
                for piece in lines_of(fl):
                    if piece.length > 2.0:
                        self.planting.append({"cls": "hedge_request", "geom": piece.parallel_offset(0.6, "left") if False else piece, "pid": pid,
                                              "height_m": 1.6 if nb in URBAN else 2.5})
                self.stats["hedge_requests"] += 1
        lot["wall_runs"] = wall_runs

    # --------------------------------------------------------------------- planting areas
    def plan_planting(self, lot, geom, nb, rng, props, lot_bpolys, mainpoly, front_geom, drv, path):
        bl = unary_union(lot_bpolys).buffer(0.25)
        sealed = []
        if drv:
            sealed.append(drv["poly"])
        if path:
            sealed.append(path["poly"])
        sealed_u = unary_union(sealed) if sealed else None
        free = geom.difference(bl)
        if sealed_u is not None:
            free = free.difference(sealed_u.buffer(0.05))
        if nb in ("lifestyle", "rural"):
            free = free.intersection(mainpoly.buffer(28.0))
        shrub = float(props.get("garden_shrub_m2") or 0) / max(1.0, lot["area"])
        bw = 1.2 + (1.0 if shrub > 0.25 else 0.0)
        bands = [geom.exterior.buffer(bw).intersection(geom)] if nb in URBAN else []
        bands.append(mainpoly.buffer(1.0 if nb in URBAN else 1.5).difference(mainpoly))
        beds = free.intersection(unary_union(bands))
        lawn = free.difference(beds)
        # evidence: where the imagery shows little lawn (vacant, scrubby or bush sections), mown lawn is kept to the
        # imagery lawn patches and the house surrounds; the rest is published as 'rough' for the vegetation agent
        lawn_frac = (float(props.get("lawn_m2") or 0) + float(props.get("open_unclassified_m2") or 0)) / max(1.0, lot["area"])
        rough = None
        if props.get("lawn_polygons_cm") is not None and (lawn_frac < 0.5 or lot["area"] > 1500):
            ev_l = [Polygon([(c[0] / 100.0, c[1] / 100.0) for c in pl]).buffer(1.0) for pl in props.get("lawn_polygons_cm") or [] if len(pl) >= 3]
            keep = unary_union(ev_l + [mainpoly.buffer(10.0 if nb in URBAN else 20.0)])
            rough = lawn.difference(keep)
            lawn = lawn.intersection(keep)
        lawn = lawn.buffer(-0.2).buffer(0.2)
        for g, c in ((lawn, "lawn"), (beds, "bed"), (rough if rough is not None else Polygon(), "rough")):
            g = g.simplify(0.15)
            for poly in getattr(g, "geoms", [g]):
                if poly.geom_type == "Polygon" and poly.area > 1.5:
                    self.planting.append({"cls": c, "geom": poly, "pid": lot["pid"], "nb": nb})
        if sealed_u is not None:
            for poly in getattr(sealed_u, "geoms", [sealed_u]):
                if poly.geom_type == "Polygon" and poly.area > 0.5:
                    self.planting.append({"cls": "sealed", "geom": poly.simplify(0.1), "pid": lot["pid"]})
        lot["lawn_m2"] = round(lawn.area, 1)
        lot["bed_m2"] = round(beds.area, 1)
        lot["_lawn"] = lawn

    # --------------------------------------------------------------------- furniture and cars
    def plan_furniture(self, lot, geom, nb, R, rng, front_geom, mainpoly, mb, drv, path, bis, pid, props):
        P = self.props
        # addresses in the lot -> number of letterboxes
        hits = self.atree.query(geom, predicate="contains")
        n_addr = max(1, len(hits)) if nb != "business" else len(hits)
        n_addr = min(n_addr, 12)
        style = pick(rng, R["lbox"])
        col = int(rng.integers(0, 6))
        if front_geom is not None and n_addr:
            if drv:
                cx, cy = drv["cross"]
                ux, uy = drv["out"]
                tx, ty = -uy, ux
                # side away from the path gate
                sgn = 1.0
                if path and path.get("gate"):
                    gx, gy = path["gate"]
                    if (gx - cx) * tx + (gy - cy) * ty > 0:
                        sgn = -1.0
                # in the driveway gap, against the end of the front fence, on the boundary line
                off = drv["width"] / 2 + 0.12
                bx, by = cx + tx * off * sgn - ux * 0.05, cy + ty * off * sgn - uy * 0.05
            else:
                c = front_geom.interpolate(0.5, normalized=True) if front_geom.geom_type == "LineString" else front_geom.representative_point()
                bx, by = c.x, c.y
                ux, uy = self._outward(geom, Point(bx, by))
                tx, ty = -uy, ux
                bx, by = bx - ux * 0.35, by - uy * 0.35
            yaw = yaw_of(ux, uy)    # box face toward the road
            mesh = {"post": "SM_Lot_LetterboxPost", "pillar_block": "SM_Lot_LetterboxPillarBlock", "pillar_schist": "SM_Lot_LetterboxPillarSchist",
                    "modern": "SM_Lot_LetterboxModern", "rural": "SM_Lot_LetterboxRural"}[style]
            if n_addr == 1 or style.startswith("pillar"):
                P[mesh if style not in ("post", "rural") else f"{mesh}_{col}"].append((bx, by, yaw))
                if style.startswith("pillar") and n_addr > 1:
                    for k in range(1, n_addr):
                        P[f"SM_Lot_LetterboxPost_{(col + k) % 6}"].append((bx + tx * 0.45 * k * sgn if drv else bx + tx * 0.45 * k, by + ty * 0.45 * k, yaw))
            else:
                for k in range(n_addr):
                    s = (k - (n_addr - 1) / 2) * 0.42
                    P[f"{mesh}_{(col + k) % 6}" if style in ("post", "rural") else mesh].append((bx + tx * s, by + ty * s, yaw))
            self.stats["letterboxes"] += n_addr
        elif n_addr:
            # no road frontage (rear lot on a private lane): box goes to the lane mouth (rows at road ends)
            self.no_frontage_boxes.append((pid, geom.centroid.x, geom.centroid.y, n_addr, nb))
        # bins: on the kerb on collection day for some streets, otherwise beside the garage
        if nb in URBAN and drv:
            street = (props.get("street") or mb.get("front_road") or "")
            cx, cy = drv["cross"]
            ux, uy = drv["out"]
            tx, ty = -uy, ux
            kerb_day = L.hfrac("bins", street) < 0.35 and L.hfrac("binlot", pid) < 0.8
            placed = False
            if kerb_day and self.ktree is not None:
                k = self.ktree.query(Point(cx, cy).buffer(12.0))
                if len(k):
                    kl = min((self.kerb_lines[j] for j in k), key=lambda l: l.distance(Point(cx, cy)))
                    q = nearest_points(kl, Point(cx, cy))[0]
                    if q.distance(Point(cx, cy)) < 12.0:
                        vx, vy = unit(cx - q.x, cy - q.y)
                        bxx, byy = q.x + vx * 0.55 + tx * (drv["width"] / 2 + 1.2), q.y + vy * 0.55 + ty * (drv["width"] / 2 + 1.2)
                        P["SM_Lot_BinRed"].append((bxx, byy, yaw_of(-vx, -vy)))
                        P["SM_Lot_BinYellow"].append((bxx + tx * 0.75, byy + ty * 0.75, yaw_of(-vx, -vy)))
                        placed = True
                        self.stats["bins_kerb"] += 2
            if not placed and drv["aprons"]:
                a = drv["aprons"][0]
                ax, ay = a["c"]
                nx, ny = a["n"]
                px, py = -ny, nx
                bxx, byy = ax - nx * 2.6 + px * (a["w"] / 2 + 0.45), ay - ny * 2.6 + py * (a["w"] / 2 + 0.45)
                if not mainpoly.buffer(0.1).contains(Point(bxx, byy)):
                    P["SM_Lot_BinRed"].append((bxx, byy, yaw_of(nx, ny)))
                    P["SM_Lot_BinYellow"].append((bxx + nx * 0.75, byy + ny * 0.75, yaw_of(nx, ny)))
                    self.stats["bins_house"] += 2
        # rotary clothesline in the back lawn
        lawn = lot.get("_lawn")
        if mb["type"] in ("house_classic", "house_modern", "house_hillside", "cottage", "farm_house") and lawn is not None and not lawn.is_empty \
                and L.hfrac("line", pid) < 0.55 and front_geom is not None:
            inner = lawn.buffer(-2.2)
            if not inner.is_empty:
                cands = [inner.representative_point()] + [inner.centroid] if inner.geom_type == "Polygon" else [inner.representative_point()]
                q = max(cands, key=lambda c: c.distance(front_geom) if inner.contains(c) else -1)
                if inner.contains(q):
                    P["SM_Lot_Clothesline"].append((q.x, q.y, float(rng.uniform(0, 90))))
                    self.stats["clotheslines"] += 1
        # water tank on lifestyle / rural houses
        if nb in ("lifestyle", "rural") and mb["type"] in L.RESIDENTIAL and L.hfrac("tank", pid) < (0.7 if nb == "rural" else 0.35):
            c = mainpoly.centroid
            far = front_geom.centroid if front_geom is not None else Point(c.x + 1, c.y)
            vx, vy = unit(c.x - far.x, c.y - far.y)
            q = nearest_points(mainpoly.exterior, Point(c.x + vx * 100, c.y + vy * 100))[0]
            tx_, ty_ = q.x + vx * 2.4, q.y + vy * 2.4
            if geom.contains(Point(tx_, ty_)) and not any(self.bpoly[i].buffer(1.8).contains(Point(tx_, ty_)) for i in bis):
                P["SM_Lot_WaterTank"].append((tx_, ty_, float(rng.uniform(0, 360))))
                self.stats["water_tanks"] += 1
        # woolshed stock yards
        for i in bis:
            if self.B[i]["type"] == "woolshed":
                self.plan_yards(i, geom, pid)
        # gravel apron between the gate and the road seal (rural / lifestyle)
        if drv and nb in ("lifestyle", "rural") and self.etree is not None:
            cx, cy = drv["cross"]
            k = self.etree.query(Point(cx, cy).buffer(25.0))
            if len(k):
                el = min((self.seal_edges[j] for j in k), key=lambda l: l.distance(Point(cx, cy)))
                q = nearest_points(el, Point(cx, cy))[0]
                d = q.distance(Point(cx, cy))
                if 0.5 < d < 25.0:
                    vx, vy = unit(q.x - cx, q.y - cy)
                    self.slabs["gravel_apron"].append(((cx, cy), (q.x + vx * 0.3, q.y + vy * 0.3), 4.0, 7.0))
                    self.stats["gravel_aprons"] += 1
        # cars on driveway aprons
        if drv and drv["aprons"] and R["car"] > 0:
            mix = CAR_MIX["rural" if nb in ("lifestyle", "rural") else "urban"]
            for ai, a in enumerate(drv["aprons"][:3]):
                if L.hfrac("dcar", pid, ai) < R["car"]:
                    nx, ny = a["n"]
                    px, py = -ny, nx
                    ax, ay = a["c"]
                    nose_in = L.hfrac("nose", pid, ai) < 0.8
                    yaw = yaw_of(-nx, -ny) if nose_in else yaw_of(nx, ny)
                    off = 0.0 if a["w"] < 5.0 else -1.3
                    self.cars.append({"x": ax + px * off, "y": ay + py * off, "yaw": yaw, "cls": pick(L.rng_for("dcc", pid, ai), mix), "where": "driveway"})
                    if a["w"] >= 5.0 and L.hfrac("dcar2", pid, ai) < 0.4:
                        self.cars.append({"x": ax + px * 1.35, "y": ay + py * 1.35, "yaw": yaw, "cls": pick(L.rng_for("dcc2", pid, ai), mix), "where": "driveway"})

    def plan_yards(self, i, geom, pid):
        poly = self.bpoly[i]
        mrr = poly.minimum_rotated_rectangle
        cs = list(mrr.exterior.coords)[:4]
        best = None
        for a, b in zip(cs, cs[1:] + cs[:1]):
            mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            c = poly.centroid
            nx, ny = unit(mx - c.x, my - c.y)
            ex, ey = unit(b[0] - a[0], b[1] - a[1])
            yard = poly_rect(mx + nx * 6.5, my + ny * 6.5, nx, ny, 6.0, 5.0)
            score = yard.intersection(geom).area - 10 * sum(1 for k in self.btree.query(yard) if self.bpoly[k].intersects(yard))
            if best is None or score > best[0]:
                best = (score, yard, mx, my, nx, ny)
        if best is None or best[0] < 50:
            return
        _, yard, mx, my, nx, ny = best
        ring = LineString(yard.exterior.coords)
        self.runs.append({"pid": pid, "role": "yard", "type": "yard_rail", "line": ring, "nb": "rural", "ev": "rule"})
        px, py = -ny, nx
        cx, cy = mx + nx * 6.5, my + ny * 6.5
        self.runs.append({"pid": pid, "role": "yard", "type": "yard_rail", "nb": "rural", "ev": "rule",
                          "line": LineString([(cx - nx * 6.0, cy - ny * 6.0), (cx + nx * 6.0, cy + ny * 6.0)])})
        self.runs.append({"pid": pid, "role": "yard", "type": "yard_rail", "nb": "rural", "ev": "rule",
                          "line": LineString([(cx - px * 5.0, cy - py * 5.0), (cx + px * 5.0, cy + py * 5.0)])})
        self.stats["stock_yards"] += 1

    # --------------------------------------------------------------------- grading and retaining walls
    def plan_grading(self, lot, geom, bis, main_i, drv, path, nb):
        T = self.ter
        rec = {"parcel_id": lot["pid"], "pads": [], "driveways": [], "walls": [], "max_batter": 0.5, "nb": nb}
        maxcorr = 0.0
        for i in bis:
            b = self.B[i]
            if b["type"] not in L.RESIDENTIAL | {"garage", "shed"} or self.bpoly[i].area < 12:
                continue
            fp = self.bpoly[i]
            pad = fp.buffer(0.8, join_style=2)
            cs = np.array(pad.exterior.coords)[:-1]
            inner = np.array(fp.exterior.coords)[:-1]
            zs = T.z(np.r_[cs[:, 0], inner[:, 0]], np.r_[cs[:, 1], inner[:, 1]])
            zmin, zmax, zmed = float(zs.min()), float(zs.max()), float(np.median(zs))
            if b.get("floor_z") is not None:
                target = b["floor_z"] - PLINTH.get(b["type"], 0.2)
                target = min(max(target, zmin), zmax)
                p = {"z_cm": L.cm(target), "src": "floor_z"}
                corr = max(abs(target - zmin), abs(target - zmax))
            elif zmax - zmin <= 1.0:
                p = {"z_cm": L.cm(zmed), "src": "lidar_median"}
                corr = max(zmax - zmed, zmed - zmin)
            else:
                # sloping site: keep the LiDAR plane (stepped / pole houses), only smooth it
                A = np.c_[cs[:, 0] - cs[:, 0].mean(), cs[:, 1] - cs[:, 1].mean(), np.ones(len(cs))]
                zc = T.z(cs[:, 0], cs[:, 1])
                sol, *_ = np.linalg.lstsq(A, zc, rcond=None)
                p = {"plane": {"x0_cm": L.cm(cs[:, 0].mean()), "y0_cm": L.cm(cs[:, 1].mean()), "z0_cm": L.cm(sol[2]),
                               "dzdx": round(float(sol[0]), 4), "dzdy": round(float(sol[1]), 4)}, "src": "lidar_plane"}
                corr = float(np.abs(A @ sol - zc).max())
            maxcorr = max(maxcorr, corr)
            p["building_id"] = b["id"]
            p["polygon_cm"] = [[L.cm(x), L.cm(y)] for x, y in pad.exterior.coords[:-1]]
            rec["pads"].append(p)
        if drv:
            for leg in drv["legs"]:
                ln = LineString(leg)
                if ln.length < 1.0:
                    continue
                sp = resample(ln, 2.0)
                xs = np.array([q.x for q in sp])
                ys = np.array([q.y for q in sp])
                z = T.z(xs, ys)
                if len(z) >= 3:
                    zk = np.convolve(np.pad(z, 2, mode="edge"), np.ones(5) / 5, mode="valid")
                    zk[0] = z[0]
                else:
                    zk = z
                rec["driveways"].append({"centreline_cm": [[L.cm(x), L.cm(y), L.cm(zz)] for x, y, zz in zip(xs, ys, zk)],
                                         "width_cm": L.cm(drv["width"])})
            for a in drv["aprons"]:
                c = np.array(a["poly"].exterior.coords)[:-1]
                rec["driveways"].append({"apron_polygon_cm": [[L.cm(x), L.cm(y)] for x, y in c],
                                         "z_cm": L.cm(float(np.median(T.z(c[:, 0], c[:, 1]))))})
        # retaining walls where the 1 m LiDAR shows a step across the boundary
        R = NB[nb]
        rtype = pick(L.rng_for("ret", lot["pid"]), R["retain"])
        for role, line in lot.get("wall_runs", []):
            if role == "side" and nb in ("lifestyle", "rural"):
                continue
            sp = resample(line, 1.0)
            if len(sp) < 3:
                continue
            xs = np.array([q.x for q in sp])
            ys = np.array([q.y for q in sp])
            tx = np.gradient(xs)
            ty = np.gradient(ys)
            tn = np.hypot(tx, ty) + 1e-9
            nx, ny = -ty / tn, tx / tn
            inside = np.array([geom.contains(Point(x + a * 1.0, y + b * 1.0)) for x, y, a, b in zip(xs, ys, nx, ny)])
            nx = np.where(inside, nx, -nx)
            ny = np.where(inside, ny, -ny)
            zi = T.z1(xs + nx * 1.2, ys + ny * 1.2)
            zo = T.z1(xs - nx * 1.2, ys - ny * 1.2)
            zi2 = T.z1(xs + nx * 3.6, ys + ny * 3.6)
            zo2 = T.z1(xs - nx * 3.6, ys - ny * 3.6)
            step = zi - zo
            slope_out = np.maximum(np.abs(zi2 - zi), np.abs(zo - zo2))
            is_wall = (np.abs(step) >= 0.75) & (np.abs(step) >= 2.0 * slope_out)
            # LiDAR ground next to buildings and under dense hedges is interpolated: no wall evidence there
            near_b = self._near_buildings(xs, ys, 1.8)
            is_wall &= ~near_b
            # runs of consecutive wall samples, >= 3 m long
            k = 0
            n = len(sp)
            while k < n:
                if not is_wall[k]:
                    k += 1
                    continue
                j = k
                while j + 1 < n and is_wall[j + 1] and np.sign(step[j + 1]) == np.sign(step[k]):
                    j += 1
                if j - k + 1 >= 3:
                    h = float(np.clip(np.percentile(np.abs(step[k:j + 1]), 70), 0.6, 3.2))
                    pts = [(float(xs[m]), float(ys[m])) for m in range(k, j + 1)]
                    w = {"pts": pts, "height": round(h, 2), "type": rtype, "high_side": "in" if step[k] > 0 else "out", "role": role,
                         "pid": lot["pid"], "nb": nb}
                    self.walls.append(w)
                    rec["walls"].append({"line_cm": [[L.cm(x), L.cm(y)] for x, y in pts], "height_cm": L.cm(h), "type": rtype,
                                         "high_side": w["high_side"], "src": "lidar_1m_step"})
                    self.stats[f"walls_{nb}"] += 1
                k = j + 1
        rec["max_correction_cm"] = L.cm(maxcorr)
        if maxcorr > 1.5:
            rec["warning"] = "large pad correction: check building position"
            self.stats["grading_large_correction"] += 1
        if rec["pads"] or rec["driveways"] or rec["walls"]:
            self.grading.append(rec)

    def _near_buildings(self, xs, ys, d):
        out = np.zeros(len(xs), bool)
        for k, (x, y) in enumerate(zip(xs, ys)):
            q = Point(x, y)
            for j in self.btree.query(q.buffer(d)):
                if self.bpoly[j].distance(q) < d:
                    out[k] = True
                    break
        return out

    # --------------------------------------------------------------------- after all lots
    def emit_fences(self):
        """Dedupe shared boundaries (front > side_front > side > yard), cut into bays, posts, z-mode."""
        order = {"front": 0, "side_front": 1, "side": 2, "yard": 3}
        self.runs.sort(key=lambda r: (order[r["role"]], r["pid"]))
        occ = set()

        def keys(line):
            out = []
            for q in resample(line, 0.5):
                out.append((int(math.floor(q.x / 0.6)), int(math.floor(q.y / 0.6))))
            return out
        segs = collections.defaultdict(list)
        posts = collections.defaultdict(list)
        self.fence_runs_out = []
        for r in self.runs:
            line = r["line"]
            # drop parts already fenced by a neighbour (shared boundary)
            sp = resample(line, 0.5)
            free = []
            for q in sp:
                kx, ky = int(math.floor(q.x / 0.6)), int(math.floor(q.y / 0.6))
                taken = any((kx + a, ky + b) in occ for a in (-1, 0, 1) for b in (-1, 0, 1))
                free.append(not taken)
            pieces = []
            cur = []
            for q, f in zip(sp, free):
                if f:
                    cur.append((q.x, q.y))
                elif len(cur) >= 3:
                    pieces.append(cur)
                    cur = []
                else:
                    cur = []
            if len(cur) >= 3:
                pieces.append(cur)
            for pc in pieces:
                ln = LineString(pc).simplify(0.08)
                if ln.length < 1.0:
                    continue
                for kk in keys(ln):
                    occ.add(kk)
                t = r["type"]
                H, bay, mesh, _gm = FENCE[t]
                self.fence_runs_out.append({"pid": r["pid"], "role": r["role"], "type": t, "ev": r["ev"], "nb": r["nb"], "pts": list(ln.coords)})
                self.stats[f"fence_m_{t}"] += ln.length
                self.stats[f"fence_runs_{r['role']}_{r['ev']}"] += 1
                cs = list(ln.coords)
                for a, b in zip(cs[:-1], cs[1:]):
                    Ls = math.hypot(b[0] - a[0], b[1] - a[1])
                    if Ls < 0.2:
                        continue
                    n = max(1, int(round(Ls / bay)))
                    for k in range(n):
                        t0, t1 = k / n, (k + 1) / n
                        p0 = (a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0)
                        p1 = (a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1)
                        segs[mesh].append((p0, p1))
                        if POST_MESH.get(t):
                            posts[POST_MESH[t]].append((p0, yaw_of(b[0] - a[0], b[1] - a[1])))
                    if POST_MESH.get(t):
                        posts[POST_MESH[t]].append((b, yaw_of(b[0] - a[0], b[1] - a[1])))
        self.fence_segs = segs
        self.fence_posts = posts

    def place_lane_letterboxes(self):
        """Rear lots without road frontage: letterbox rows where their lane meets the road (clusters within 30 m)."""
        if not self.no_frontage_boxes or self.etree is None:
            return
        pts = []
        for pid, x, y, n, nb in self.no_frontage_boxes:
            k = self.etree.query(Point(x, y).buffer(150.0))
            if not len(k):
                continue
            el = min((self.seal_edges[j] for j in k), key=lambda l: l.distance(Point(x, y)))
            q = nearest_points(el, Point(x, y))[0]
            vx, vy = unit(x - q.x, y - q.y)
            pts.append((q.x + vx * 2.2, q.y + vy * 2.2, vx, vy, n, nb, pid))
        used = [False] * len(pts)
        for i, p in enumerate(pts):
            if used[i]:
                continue
            grp = [j for j in range(len(pts)) if not used[j] and math.hypot(pts[j][0] - p[0], pts[j][1] - p[1]) < 30.0]
            for j in grp:
                used[j] = True
            n = min(40, sum(pts[j][4] for j in grp))
            x, y, vx, vy = p[0], p[1], p[2], p[3]
            tx, ty = -vy, vx
            rural = p[5] in ("lifestyle", "rural")
            mesh = "SM_Lot_LetterboxRural" if rural else "SM_Lot_LetterboxPost"
            if n > 3:
                self.props["SM_Lot_LetterboxRowRail"].append((x, y, yaw_of(-vx, -vy), n * 0.42 + 0.3))
            for k in range(n):
                s = (k - (n - 1) / 2) * 0.42
                self.props[f"{mesh}_{(p[6] + k) % 6}"].append((x + tx * s, y + ty * s, yaw_of(-vx, -vy)))
            self.stats["letterbox_rows" if n > 3 else "lane_letterboxes"] += 1
            self.stats["letterboxes"] += n

    # --------------------------------------------------------------------- write
    def write(self):
        out = L.OUT_DIR
        out.mkdir(parents=True, exist_ok=True)

        def c2(p):
            return [L.cm(p[0]), L.cm(p[1])]
        fences = {"version": 1, "units": "cm (UE world)", "z": "grounded at spawn on the loaded landscape",
                  "bay_meshes": {}, "posts": {}, "gates": {}, "fence_types": {k: {"height_m": v[0], "bay_m": v[1], "mesh": v[2]} for k, v in FENCE.items()}}
        for mesh, ss in self.fence_segs.items():
            fences["bay_meshes"][mesh] = [c2(a) + c2(b) for a, b in ss]
        for mesh, ps in self.fence_posts.items():
            seen = set()
            lst = []
            for p, yw in ps:
                k = (round(p[0], 1), round(p[1], 1))
                if k in seen:
                    continue
                seen.add(k)
                lst.append(c2(p) + [round(yw, 1)])
            fences["posts"][mesh] = lst
        for lot in self.lots:
            for g in lot.get("gates", []):
                fences["gates"].setdefault(g["mesh"], []).append([L.cm(g["x"]), L.cm(g["y"]), round(g["yaw"], 1), round(g["w"], 2)])
        json.dump(fences, open(out / "lots_fences.json", "w"), separators=(",", ":"))
        # slabs: driveways, aprons, paths, gravel aprons
        slabs = {"version": 1, "units": "cm", "format": "[x0, y0, x1, y1, width_cm] centreline segment; grounded and rolled at spawn",
                 "surfaces": {}}
        for lot in self.lots:
            d = lot.get("driveway")
            if d:
                s = slabs["surfaces"].setdefault(d["surface"], [])
                for leg in d["legs"]:
                    for a, b in zip(leg[:-1], leg[1:]):
                        self._slab_segments(s, a, b, d["width"])
                for a in d["aprons"]:
                    cx, cy = a["c"]
                    nx, ny = a["n"]
                    self._slab_segments(s, (cx - nx * 3.0, cy - ny * 3.0), (cx + nx * 3.0, cy + ny * 3.0), a["w"])
            p = lot.get("path")
            if p:
                s = slabs["surfaces"].setdefault("path_" + p["surface"], [])
                ln = p["line"]
                for a, b in zip(ln[:-1], ln[1:]):
                    self._slab_segments(s, a, b, p["width"])
        for (a, b, w0, w1) in self.slabs["gravel_apron"]:
            self._slab_segments(slabs["surfaces"].setdefault("gravel", []), a, b, 0.5 * (w0 + w1))
        json.dump(slabs, open(out / "lots_slabs.json", "w"), separators=(",", ":"))
        props = {"version": 1, "units": "cm, yaw deg (0 = +X east, 90 = +Y south)", "format": "[x, y, yaw] or [x, y, yaw, length_m]", "meshes": {}}
        for mesh, lst in self.props.items():
            if mesh == "gravel_apron":
                continue
            props["meshes"][mesh] = [[L.cm(t[0]), L.cm(t[1]), round(t[2], 1)] + ([round(t[3], 2)] if len(t) > 3 else []) for t in lst]
        json.dump(props, open(out / "lots_props.json", "w"), separators=(",", ":"))
        walls = {"version": 1, "units": "cm", "meshes": {k: v for k, v in RETAIN.items()},
                 "walls": [{"type": w["type"], "h": L.cm(w["height"]), "high": w["high_side"], "pts": [c2(p) for p in w["pts"]]} for w in self.walls]}
        json.dump(walls, open(out / "lots_walls.json", "w"), separators=(",", ":"))
        json.dump({"version": 1, "units": "cm, yaw deg", "cars": [[L.cm(c["x"]), L.cm(c["y"]), round(c["yaw"], 1), c["cls"], c["where"]] for c in self.cars]},
                  open(out / "lots_cars_lots.json", "w"), separators=(",", ":"))
        # grading for the geography agent
        json.dump({"version": 1, "producer": "lots agent (scripts/lots/build_lot_plan.py)", "units": "cm, Unreal world (X east, Y south)",
                   "doc": "Per lot: pads (polygon + z_cm, or plane z = z0 + dzdx*(x-x0) + dzdy*(y-y0) in cm/cm), driveways (centreline "
                          "[x, y, z] with width, or apron polygon + z), walls (retaining wall line, height, high side 'in' = parcel side "
                          "higher). max_batter is rise/run (0.5 = 1:2). Pads come from the buildings agent's floor level when published, "
                          "else the LiDAR terrain (median when the footprint is near flat, a fitted plane when it slopes).",
                   "lots": self.grading}, open(L.NZDATA / "lot_grading.json", "w"), separators=(",", ":"))
        # planting areas for the vegetation agent
        feats = []
        for p in self.planting:
            g = p["geom"]
            if g.geom_type == "Polygon":
                geo = {"type": "Polygon", "coordinates": [[c2(c) for c in g.exterior.coords]] + [[c2(c) for c in r.coords] for r in g.interiors]}
            else:
                geo = {"type": "LineString", "coordinates": [c2(c) for c in g.coords]}
            pr = {"class": p["cls"], "parcel_id": p["pid"]}
            if "nb" in p:
                pr["neighbourhood"] = p["nb"]
            if "height_m" in p:
                pr["height_m"] = p["height_m"]
            feats.append({"type": "Feature", "properties": pr, "geometry": geo})
        json.dump({"type": "FeatureCollection", "name": "lots_planting", "crs_note": "Unreal world cm (X east, Y south)",
                   "classes": {"lawn": "mown lawn inside the lot (plant it)", "bed": "garden bed: shrubs, flax, perennials, mulch",
                               "sealed": "driveway / path / apron: nothing grows (no landscape grass)",
                               "rough": "inside the lot but not lawn in the imagery: rank grass, scrub or bush as the land cover says",
                               "hedge_request": "imagery says the frontage is hedged but no traced hedge line exists: plant a clipped hedge along this line"},
                   "features": feats}, open(L.NZDATA / "lots_planting.geojson", "w"), separators=(",", ":"))
        acc = []
        for lot in self.lots:
            d = lot.get("driveway")
            if d:
                acc.append({"parcel_id": lot["pid"], "x": L.cm(d["cross"][0]), "y": L.cm(d["cross"][1]),
                            "out": [round(d["out"][0], 3), round(d["out"][1], 3)], "width_cm": L.cm(d["width"]), "surface": d["surface"],
                            "rural": lot["nb"] in ("lifestyle", "rural"), "evidence": d["evidence"]})
        json.dump({"version": 1, "units": "cm", "doc": "Driveway crossings on the parcel frontage: roads agent = vehicle crossing + kerb drop "
                   "from here to the kerb along 'out'; civil agent = leave a gap in road-reserve fences here (a lots-agent gate stands just "
                   "inside the boundary on rural lots).", "crossings": acc}, open(L.NZDATA / "lots_access_points.json", "w"), separators=(",", ":"))
        # full plan for previews
        plan = []
        for lot in self.lots:
            d = lot.get("driveway")
            p = lot.get("path")
            plan.append({k: v for k, v in lot.items() if not k.startswith("_") and k not in ("driveway", "path", "wall_runs")} | {
                "driveway": None if not d else {"poly": shapely.geometry.mapping(d["poly"]), "surface": d["surface"], "cross": d["cross"],
                                                "evidence": d["evidence"], "garage_src": d["garage_src"]},
                "path": None if not p else {"line": p["line"], "surface": p["surface"], "src": p["src"]}})
        WP = L.WORK / "plan"
        WP.mkdir(parents=True, exist_ok=True)
        json.dump({"lots": plan, "fence_runs": [{**r, "pts": [[round(x, 2), round(y, 2)] for x, y in r["pts"]]} for r in self.fence_runs_out],
                   "walls": self.walls, "cars": self.cars,
                   "props": {k: v for k, v in self.props.items()}},
                  open(WP / "lots_plan.json", "w"), separators=(",", ":"), default=lambda o: shapely.geometry.mapping(o) if hasattr(o, "geom_type") else str(o))
        st = dict(self.stats)
        st = {k: (round(v, 1) if isinstance(v, float) else v) for k, v in sorted(st.items())}
        st["lots_dressed"] = len(self.lots)
        st["fence_bays"] = {k: len(v) for k, v in self.fence_segs.items()}
        st["posts"] = {k: len(v) for k, v in fences["posts"].items()}
        st["props"] = {k: len(v) for k, v in props["meshes"].items()}
        st["slab_segments"] = {k: len(v) for k, v in slabs["surfaces"].items()}
        st["walls"] = len(self.walls)
        st["driveway_cars"] = len(self.cars)
        st["by_neighbourhood"] = dict(collections.Counter(l["nb"] for l in self.lots))
        st["evidence_by_nb"] = {}
        for l in self.lots:
            e = st["evidence_by_nb"].setdefault(l["nb"], collections.Counter())
            e["evidence" if l["evidence"].startswith("evidence") else "rule"] += 1
        json.dump(st, open(WP / "stats.json", "w"), indent=1, default=dict)
        L.log("stats: " + json.dumps({k: v for k, v in st.items() if not isinstance(v, dict)})[:3000])

    def _slab_segments(self, lst, a, b, w):
        Ls = math.hypot(b[0] - a[0], b[1] - a[1])
        if Ls < 0.3:
            return
        n = max(1, int(math.ceil(Ls / 3.0)))
        for k in range(n):
            t0, t1 = k / n, (k + 1) / n
            p0 = (a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0)
            p1 = (a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1)
            lst.append([L.cm(p0[0]), L.cm(p0[1]), L.cm(p1[0]), L.cm(p1[1]), L.cm(w)])

    def run(self, only_bbox=None):
        self.assign_buildings()
        t0 = time.time()
        n = 0
        for pid, bis in sorted(self.by_lot.items()):
            if only_bbox is not None:
                c = self.P[pid]["geom"].centroid
                if not (only_bbox[0] <= c.x <= only_bbox[2] and only_bbox[1] <= c.y <= only_bbox[3]):
                    continue
            try:
                self.plan_lot(pid, bis)
            except Exception as ex:  # one bad parcel must not stop the map
                self.stats["lot_errors"] += 1
                if self.stats["lot_errors"] < 8:
                    import traceback
                    L.log(f"lot {pid} failed: {ex}\n{traceback.format_exc()}")
            n += 1
            if n % 2000 == 0:
                L.log(f"  {n} lots ({time.time()-t0:.0f}s)")
        self.emit_fences()
        self.place_lane_letterboxes()
        L.log("lots planned")
        self.write()
        L.log("written")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--bbox", help="x0,y0,x1,y1 metres (test subset)")
    a = ap.parse_args()
    bb = tuple(float(v) for v in a.bbox.split(",")) if a.bbox else None
    Builder().run(bb)
