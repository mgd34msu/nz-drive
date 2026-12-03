#!/usr/bin/env python3
"""NZ-Drive town-centre street dressing (lots agent): central Queenstown and Arrowtown.

From council and OSM records at their real positions: benches and seats (QLDC park furniture, OSM benches), litter
bins (OSM waste baskets), cycle stands (QLDC cycle amenities, council bicycle parking points, OSM bicycle parking),
bus shelters (QLDC bus stops with shelter = True, facing the road), parking pay machines (QLDC meters), post boxes
(OSM). By rule where nothing is recorded (style guide 4.2 / 4.3 / T7): litter bins every ~40 m on town-centre
footpaths, oxblood domed bollards at ~2 m along shared-zone carriageway edges (Beach St, Rees St, The Mall; placed
whenever the roads agent publishes those roads), and outdoor dining sets (bistro table + chairs) in front of some
town-centre cafes and shopfronts on the pedestrian streets.

Output: NZData/lots/lots_street_props.json   {"meshes": {mesh: [[x_cm, y_cm, yaw], ...]}}
"""
from __future__ import annotations

import collections
import json
import math
import sys
from pathlib import Path

from shapely.geometry import LineString, Point, Polygon
from shapely.ops import nearest_points, unary_union
from shapely.strtree import STRtree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lots_common as L  # noqa: E402

SHARED = {"Beach Street", "Rees Street", "The Mall", "Searle Lane", "Cow Lane", "Ballarat Street Mall"}
DINING_STREETS = {"Beach Street", "Rees Street", "The Mall", "Church Street", "Camp Street", "Marine Parade", "Searle Lane",
                  "Cow Lane", "Buckingham Street", "Earl Street", "Shotover Street"}


def main():
    out = collections.defaultdict(list)
    st = collections.Counter()
    roads = L.read_road_edges()
    seal_lines = []
    for r in roads:
        for s in ("seal_left", "seal_right"):
            if len(r.get(s) or []) >= 2:
                seal_lines.append((LineString([(p[0] / 100, p[1] / 100) for p in r[s]]), r["name"]))
    stree = STRtree([g for g, _ in seal_lines]) if seal_lines else None

    def face_road(x, y):
        """yaw facing the nearest road edge (props face the carriageway)."""
        if stree is None:
            return 0.0, 99.0
        k = stree.query(Point(x, y).buffer(40))
        if not len(k):
            return 0.0, 99.0
        g = min((seal_lines[j][0] for j in k), key=lambda l: l.distance(Point(x, y)))
        q = nearest_points(g, Point(x, y))[0]
        return math.degrees(math.atan2(q.y - y, q.x - x)), q.distance(Point(x, y))

    def pts(path):
        for f in L._gj(path):
            g = f["geometry"]
            if g and g["type"] == "Point":
                yield g["coordinates"][0] / 100, g["coordinates"][1] / 100, f["properties"]

    # ---------------- recorded assets
    seen = []

    def add(mesh, x, y, yaw, tag):
        for (sx, sy) in seen:
            if abs(sx - x) < 1.0 and abs(sy - y) < 1.0:
                return
        seen.append((x, y))
        out[mesh].append([L.cm(x), L.cm(y), round(yaw, 1)])
        st[tag] += 1

    for x, y, p in pts(L.REAL / "vectors/qldc/park_furniture_game.geojson"):
        yaw, d = face_road(x, y)
        ft = str(p.get("FURNTYPE"))
        mesh = "SM_Lot_PicnicTable" if ft == "03" else "SM_Lot_Bench"
        add(mesh, x, y, yaw + 180.0 if d < 30 else float(L.hfrac("bench", x, y) * 360), "bench_council")
    for x, y, p in pts(L.REAL / "corridor/osm_street_furniture.geojson"):
        a = p.get("amenity")
        yaw, d = face_road(x, y)
        if a == "bench":
            add("SM_Lot_Bench", x, y, yaw + 180.0, "bench_osm")
        elif a == "waste_basket":
            add("SM_Lot_LitterBin", x, y, yaw, "litter_osm")
        elif a == "bicycle_parking":
            add("SM_Lot_CycleStand", x, y, yaw + 90.0, "cycle_osm")
        elif a == "post_box":
            add("SM_Lot_PostBox", x, y, yaw, "postbox_osm")
    for x, y, p in pts(L.REAL / "vectors/qldc/cycle_amenities_game.geojson"):
        yaw, d = face_road(x, y)
        n = 2
        try:
            n = max(1, min(6, int(int(p.get("cycle_capacity") or 2) / 2)))
        except Exception:
            pass
        a = math.radians(yaw + 90)
        for k in range(n):
            add("SM_Lot_CycleStand", x + math.cos(a) * (k - (n - 1) / 2) * 0.9, y + math.sin(a) * (k - (n - 1) / 2) * 0.9, yaw + 90.0, "cycle_council")
    for x, y, p in pts(L.REAL / "corridor/parking_points.geojson"):
        if p.get("park_bay_type") == "Bicycle":
            yaw, d = face_road(x, y)
            add("SM_Lot_CycleStand", x, y, yaw + 90.0, "cycle_council_parking")
    for x, y, p in pts(L.REAL / "corridor/bus_stops.geojson"):
        yaw, d = face_road(x, y)
        if str(p.get("shelter")) == "True":
            # shelter back to the property, open side to the road, ~1.2 m behind the stop point
            a = math.radians(yaw)
            add("SM_Lot_BusShelter", x - math.cos(a) * 1.2, y - math.sin(a) * 1.2, yaw, "bus_shelter")
        elif str(p.get("seating")) == "True":
            add("SM_Lot_Bench", x, y, yaw + 180.0, "bus_seat")
    for x, y, p in pts(L.REAL / "corridor/parking_meters.geojson"):
        if (p.get("asset_status") or "In Use") != "In Use":
            continue
        yaw, d = face_road(x, y)
        add("SM_Lot_PayMachine", x, y, yaw, "pay_machine")
    # ---------------- town-centre rules
    tc = []
    shops = []
    for b in L.read_buildings():
        if (b.get("zone") or "") in L.TOWN_CENTRE_ZONES:
            g = Polygon(b["poly"])
            if g.is_valid:
                tc.append(g)
                shops.append((b, g))
    tc_area = unary_union([g.buffer(35) for g in tc]) if tc else None
    if tc_area is not None:
        bl = unary_union(tc)
        for r in roads:
            for side in ("kerb_left", "kerb_right"):
                k = r.get(side)
                if not k or len(k.get("back_of_footpath_line") or []) < 2:
                    continue
                fl = LineString([(p[0] / 100, p[1] / 100) for p in k["kerb_face_line"]])
                fl = fl.intersection(tc_area)
                for piece in getattr(fl, "geoms", [fl]):
                    if piece.geom_type != "LineString" or piece.length < 15:
                        continue
                    # litter bins every ~40 m, 0.6 m behind the kerb face
                    n = int(piece.length // 40)
                    for i in range(n):
                        d = 20 + i * 40 + 6 * (L.hfrac("lb", r["id"], side, i) - 0.5)
                        if d > piece.length - 5:
                            break
                        a = piece.interpolate(d)
                        b2 = piece.interpolate(min(piece.length, d + 1))
                        tx, ty = b2.x - a.x, b2.y - a.y
                        tl = math.hypot(tx, ty) or 1
                        nx, ny = -ty / tl, tx / tl
                        # pick the side away from the carriageway (towards the buildings)
                        c = r["centreline"]
                        cl = LineString([(p[0] / 100, p[1] / 100) for p in c])
                        if Point(a.x + nx, a.y + ny).distance(cl) < Point(a.x - nx, a.y - ny).distance(cl):
                            nx, ny = -nx, -ny
                        px, py = a.x + nx * 0.6, a.y + ny * 0.6
                        if bl.distance(Point(px, py)) > 0.8:
                            add("SM_Lot_LitterBin", px, py, math.degrees(math.atan2(-ny, -nx)), "litter_rule")
            # shared-zone bollards
            if r["name"] in SHARED:
                for s in ("seal_left", "seal_right"):
                    if len(r.get(s) or []) < 2:
                        continue
                    e = LineString([(p[0] / 100, p[1] / 100) for p in r[s]])
                    cl = LineString([(p[0] / 100, p[1] / 100) for p in r["centreline"]])
                    n = int(e.length // 2.0)
                    for i in range(1, n):
                        a = e.interpolate(i * 2.0)
                        q = nearest_points(cl, a)[0]
                        vx, vy = a.x - q.x, a.y - q.y
                        vl = math.hypot(vx, vy) or 1
                        add("SM_Lot_Bollard", a.x + vx / vl * 0.3, a.y + vy / vl * 0.3, 0.0, "bollard_rule")
        # outdoor dining in front of some shopfronts on pedestrian streets
        for b, g in shops:
            if b["type"] not in ("commercial_cbd", "shop_historic", "commercial_low", "hotel"):
                continue
            fr = b.get("front_road") or ""
            if fr not in DINING_STREETS or L.hfrac("dine", b["id"]) > 0.35:
                continue
            yaw, d = face_road(g.centroid.x, g.centroid.y)
            if d > 30:
                continue
            a = math.radians(yaw)
            # point on the facade facing the road, then 1.6 m out onto the footpath
            far = Point(g.centroid.x + math.cos(a) * 60, g.centroid.y + math.sin(a) * 60)
            f = nearest_points(g.exterior, far)[0]
            ux, uy = math.cos(a), math.sin(a)
            tx, ty = -uy, ux
            for k in range(2 if L.hfrac("dine2", b["id"]) < 0.6 else 1):
                cx, cy = f.x + ux * 1.6 + tx * (k * 2.2 - 1.1), f.y + uy * 1.6 + ty * (k * 2.2 - 1.1)
                _, dd = face_road(cx, cy)
                if dd < 1.8 or g.buffer(0.3).contains(Point(cx, cy)):
                    continue
                out["SM_Lot_BistroTable"].append([L.cm(cx), L.cm(cy), round(yaw, 1)])
                for s_ in (-1, 1):
                    out["SM_Lot_BistroChair"].append([L.cm(cx + tx * 0.55 * s_), L.cm(cy + ty * 0.55 * s_), round(yaw - 90 * s_ + 180, 1)])
                st["dining_sets"] += 1
            if L.hfrac("board", b["id"]) < 0.5:
                out["SM_Lot_SandwichBoard"].append([L.cm(f.x + ux * 0.9 + tx * 2.6), L.cm(f.y + uy * 0.9 + ty * 2.6), round(yaw, 1)])
                st["sandwich_boards"] += 1
    json.dump({"version": 1, "units": "cm, yaw deg", "meshes": out}, open(L.OUT_DIR / "lots_street_props.json", "w"), separators=(",", ":"))
    json.dump(dict(st), open(L.WORK / "plan/street_props_stats.json", "w"), indent=1)
    L.log("street dressing: " + json.dumps(dict(st)))


if __name__ == "__main__":
    main()
