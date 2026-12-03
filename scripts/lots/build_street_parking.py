#!/usr/bin/env python3
"""NZ-Drive on-street parking and car parks (lots agent).

Cars along every kerb of the published game roads (road_edges.json) where the street is parked up, facing the
direction of the adjacent lane for left-hand traffic; council parking restrictions (parking_lines) decide where
parking is forbidden (no stopping, bus stops, loading zones, taxi stands) and where it is marked; gaps at driveway
crossings (lots_access_points.json, OSM driveways), pedestrian crossings, bus stops and junction mouths. Car parks
(council reserve car parks, OSM surface parking, council parking polygons) are laid out in stalls and filled.
Only roads present in road_edges.json get kerb parking, so a re-run picks up roads as the roads agent adds them.

Outputs: NZData/lots/lots_cars_street.json   [[x_cm, y_cm, yaw_deg, class, where], ...]
         data/work/lots/plan/street_cars.json   (metres, previews)
"""
from __future__ import annotations

import collections
import json
import math
import sys
from pathlib import Path

import numpy as np
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union, substring
from shapely.strtree import STRtree
from shapely import affinity

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lots_common as L  # noqa: E402

FORBID = {"No Stopping", "No Stopping - Yellow Lines", "Bus Stop", "No Parking", "Loading Zone", "PSV Stand (Taxi)",
          "Pick up / Drop Off", "Bus Only", "Clearway", "Cycle Lane"}   # 'No Parking off Roadway' is about berms, not the kerb
ALLOW = {"Parking", "Pay & Display", "No Restrictions", "Mobility", "Campervan", "P120", "P60", "P30"}
OCC = {"qt_hill": .78, "qt_suburb": .7, "town_centre": .9, "frankton": .4, "kelvin": .3, "new_sub": .22,
       "arrowtown_hist": .45, "arrowtown": .35, "arthurs_point": .3, "lifestyle": 0.0, "rural": 0.0, "business": .45}
MIX = [("hatch", .34), ("sedan", .13), ("suv", .26), ("ute", .14), ("van", .09), ("camper", .04)]
MIX_CENTRE = [("hatch", .3), ("sedan", .12), ("suv", .26), ("ute", .1), ("van", .14), ("camper", .08)]
DEBUG_ROADS = {"Dublin Street", "Melbourne Street"}
CAR_LEN = {"hatch": 4.1, "sedan": 4.6, "suv": 4.6, "ute": 5.3, "van": 5.0, "camper": 5.6}


def pick(r, table):
    acc = 0.0
    for k, w in table:
        acc += w
        if r <= acc:
            return k
    return table[-1][0]


def line_m(pts):
    return LineString([(p[0] / 100.0, p[1] / 100.0) for p in pts])


def main():
    roads = L.read_road_edges()
    plan = json.load(open(L.WORK / "plan/lots_plan.json"))
    lots = plan["lots"]
    lot_xy = np.array([[l["cx"], l["cy"]] for l in lots]) if lots else np.zeros((0, 2))
    lot_nb = [l["nb"] for l in lots]
    # town-centre zone points from buildings (records zones), for the nb lookup
    tc_pts = []
    for b in L.read_buildings():
        if (b.get("zone") or "") in L.TOWN_CENTRE_ZONES:
            xs = [p[0] for p in b["poly"]]
            ys = [p[1] for p in b["poly"]]
            tc_pts.append((sum(xs) / len(xs), sum(ys) / len(ys)))
    from scipy.spatial import cKDTree
    lot_kd = cKDTree(lot_xy) if len(lot_xy) else None
    tc_kd = cKDTree(np.array(tc_pts)) if tc_pts else None

    def nb_at(x, y):
        if tc_kd is not None:
            d, _ = tc_kd.query([x, y])
            if d < 45:
                return "town_centre"
        if lot_kd is None:
            return "rural"
        d, i = lot_kd.query([x, y], k=5)
        near = [lot_nb[j] for dd, j in zip(np.atleast_1d(d), np.atleast_1d(i)) if dd < 70]
        if not near:
            return "rural"
        return collections.Counter(near).most_common(1)[0][0]

    # exclusions
    acc = json.load(open(L.NZDATA / "lots_access_points.json"))["crossings"] if (L.NZDATA / "lots_access_points.json").exists() else []
    gap_pts = [(a["x"] / 100.0, a["y"] / 100.0, a["width_cm"] / 200.0 + 1.0) for a in acc]
    for g, p in L.read_osm_driveways():
        cs = list(g.coords)
        gap_pts.append((cs[0][0], cs[0][1], 2.5))
        gap_pts.append((cs[-1][0], cs[-1][1], 2.5))
    for f in L._gj(L.REAL / "corridor/osm_crossings.geojson"):
        if f["geometry"]["type"] == "Point":
            x, y = f["geometry"]["coordinates"][:2]
            gap_pts.append((x / 100.0, y / 100.0, 8.0))
    for f in L._gj(L.REAL / "corridor/bus_stops.geojson"):
        x, y = f["geometry"]["coordinates"][:2]
        gap_pts.append((x / 100.0, y / 100.0, 13.0))
    for f in L._gj(L.REAL / "corridor/hydrants.geojson"):
        if f["geometry"]["type"] == "Point":
            x, y = f["geometry"]["coordinates"][:2]
            gap_pts.append((x / 100.0, y / 100.0, 1.2))
    gap_kd = cKDTree(np.array([[g[0], g[1]] for g in gap_pts])) if gap_pts else None
    rules = []
    for f in L._gj(L.REAL / "corridor/parking_lines.geojson"):
        p = f["properties"]
        g = L._geom_m(f["geometry"])
        rt = p.get("restriction_type") or ""
        bay = p.get("park_bay_type") or ""
        npk = p.get("number_of_parks")
        kind = "forbid" if rt in FORBID else ("allow" if (rt in ALLOW or bay in ("Car", "Mobility", "Campervan")) else None)
        if kind is None:
            continue
        angle = False
        try:
            n = int(npk)
            if n > 0 and g.length / n < 4.2:
                angle = True
        except Exception:
            pass
        rules.append((g, kind, angle, rt, bay, (p.get("side") or "").upper()[:1]))
    rtree = STRtree([r[0] for r in rules]) if rules else None
    seal_polys = [(g, name) for g, band, name in L.read_road_corridor() if band == "seal"]
    stree = STRtree([s[0] for s in seal_polys]) if seal_polys else None
    bpolys = [Polygon(b["poly"]) for b in L.read_buildings()]
    bpolys = [g for g in bpolys if g.is_valid]
    btree = STRtree(bpolys)

    cars = []
    stats = collections.Counter()
    for r in roads:
        if r.get("bridge") or r.get("closed_loop"):
            continue
        cl = line_m(r["centreline"])
        if cl.length < 40:
            continue
        sides = {}
        for s in ("left", "right"):
            k = r.get(f"kerb_{s}")
            if k and len(k.get("kerb_face_line") or []) >= 2:
                sides[s] = (line_m(k["kerb_face_line"]), True)
            elif len(r.get(f"seal_{s}") or []) >= 2:
                sides[s] = (line_m(r[f"seal_{s}"]), False)
        if len(sides) < 1:
            continue
        # kerb-to-kerb width at the middle
        mid = cl.interpolate(0.5, normalized=True)
        width = sum(v[0].distance(mid) for v in sides.values()) if len(sides) == 2 else 2 * r["seal_half_cm"] / 100.0
        oneway = bool(r.get("oneway"))
        allowed_sides = []
        if width >= 7.4:
            allowed_sides = list(sides)
        elif width >= 6.0 or (oneway and width >= 5.4):
            # one side only: the left (as digitised) unless the council marks the right
            allowed_sides = ["left" if L.hfrac("side", r["id"]) < 0.6 else "right"]
        for s in allowed_sides:
            K, kerbed = sides[s]
            if not kerbed and r.get("kind") in ("Highway",) and r.get("speed_limit_kph", 50) > 60:
                continue
            Lk = K.length
            # offset direction: from the kerb towards the centreline
            step = 1.0
            n = int(Lk / step)
            if n < 10:
                continue
            ds = np.linspace(0, Lk, n + 1)
            pts = [K.interpolate(d) for d in ds]
            xs = np.array([p.x for p in pts])
            ys = np.array([p.y for p in pts])
            tx, ty = np.gradient(xs), np.gradient(ys)
            tn = np.hypot(tx, ty) + 1e-9
            tx, ty = tx / tn, ty / tn
            nx, ny = -ty, tx
            # orient normals towards the road centre
            cpts = [cl.interpolate(cl.project(p)) for p in pts]
            cx = np.array([c.x for c in cpts])
            cy = np.array([c.y for c in cpts])
            flip = (cx - xs) * nx + (cy - ys) * ny < 0
            nx = np.where(flip, -nx, nx)
            ny = np.where(flip, -ny, ny)
            ok = np.ones(len(ds), bool)
            ev = np.zeros(len(ds), bool)
            ang = np.zeros(len(ds), bool)
            ok[ds < 9.0] = False
            ok[ds > Lk - 9.0] = False
            why = ["end" if not o else "" for o in ok]
            # junction mouths: another road's seal within 8 m of the kerb
            if stree is not None:
                for j in stree.query(K.buffer(9.0)):
                    g, name = seal_polys[j]
                    if name == r["name"]:
                        continue
                    for i in range(len(ds)):
                        if ok[i] and g.distance(pts[i]) < 8.0:
                            ok[i] = False
                            why[i] = "junction"
            if gap_kd is not None:
                for i in range(len(ds)):
                    if not ok[i]:
                        continue
                    for j in gap_kd.query_ball_point([xs[i], ys[i]], 14.0):
                        gx, gy, gr = gap_pts[j]
                        if math.hypot(gx - xs[i], gy - ys[i]) < gr + 1.0:
                            ok[i] = False
                            why[i] = "gap"
                            break
            if rtree is not None:
                for j in rtree.query(K.buffer(9.0)):
                    g, kind, angle, rt, bay, rside = rules[j]
                    for i in range(len(ds)):
                        dd = g.distance(pts[i])
                        if dd >= 8.0:
                            continue
                        if dd > 1.5 and rside in ("L", "R"):
                            # RAMM lines run along the carriageway with a side flag: apply to this kerb only when the
                            # kerb lies on that side of the line's direction (left = negative cross in the Y-south frame)
                            pr = g.project(pts[i])
                            a_ = g.interpolate(max(0.0, pr - 0.5))
                            b_ = g.interpolate(min(g.length, pr + 0.5))
                            q_ = g.interpolate(pr)
                            cr = (b_.x - a_.x) * (pts[i].y - q_.y) - (b_.y - a_.y) * (pts[i].x - q_.x)
                            if (cr < 0) != (rside == "L"):
                                continue
                            if kind == "forbid":
                                ok[i] = False
                                why[i] = "forbid"
                            else:
                                ev[i] = True
                                ang[i] = ang[i] or angle
            # buildings right at the kerb (shopfront roads where the kerb data is approximate)
            for j in btree.query(K.buffer(3.0)):
                for i in range(len(ds)):
                    if ok[i] and bpolys[j].distance(Point(xs[i] + nx[i] * 1.0, ys[i] + ny[i] * 1.0)) < 0.5:
                        ok[i] = False
                        why[i] = "building"
            if r["name"] in DEBUG_ROADS:
                stats[f"dbg_{r['name']}_{r['id']}_{s}"] = dict(collections.Counter(why), n=len(ds))
            # walk the kerb placing cars
            d = 9.0 + 3.0 * L.hfrac("start", r["id"], s)
            k = 0
            while d < Lk - 9.0:
                i = int(round(d / step))
                if i >= len(ds):
                    break
                x, y = xs[i], ys[i]
                nb = nb_at(x, y)
                occ = OCC.get(nb, 0.2)
                if ev[i]:
                    occ = min(0.95, occ * 1.25 + 0.2)
                elif r.get("kind") == "Highway" or "Roundabout" in r["name"] or r.get("speed_limit_kph", 50) > 50:
                    occ = 0.0      # state highways and roundabouts: only where the council marks parking
                is_angle = ang[i]
                rnd = L.hfrac("car", r["id"], s, k)
                cls = pick(L.hfrac("cls", r["id"], s, k), MIX_CENTRE if nb == "town_centre" else MIX)
                if is_angle and cls == "camper":
                    cls = "suv"
                clen = CAR_LEN[cls]
                pitch = 2.7 if is_angle else clen + 0.6 + 1.4 * L.hfrac("gap", r["id"], s, k)
                span = 2.6 if is_angle else clen
                j0, j1 = int((d - 0.2) / step), int(math.ceil((d + span + 0.2) / step))
                if j1 >= len(ds) or not ok[max(0, j0):j1 + 1].all():
                    d += 1.0
                    k += 1
                    continue
                if occ > 0 and rnd < occ:
                    c = d + span / 2
                    ic = min(len(ds) - 1, int(round(c / step)))
                    px, py = K.interpolate(c).x, K.interpolate(c).y
                    if is_angle:
                        off = 2.65
                        # nose in to the kerb, angled 60 deg towards the traffic direction
                        fx, fy = (tx[ic], ty[ic]) if s == "left" or oneway else (-tx[ic], -ty[ic])
                        # nose towards the kerb at 60 deg to it, leaning with the traffic so cars drive straight in
                        hx = -nx[ic] * math.sin(math.radians(60)) + fx * math.cos(math.radians(60))
                        hy = -ny[ic] * math.sin(math.radians(60)) + fy * math.cos(math.radians(60))
                        yaw = math.degrees(math.atan2(hy, hx))
                        stats["angle"] += 1
                    else:
                        off = 1.05 + (0.1 if kerbed else 0.6) + 0.08 * (L.hfrac("off", r["id"], s, k) - 0.5)
                        fx, fy = (tx[ic], ty[ic]) if (s == "left" or oneway) else (-tx[ic], -ty[ic])
                        yaw = math.degrees(math.atan2(fy, fx)) + 2.0 * (L.hfrac("yawj", r["id"], s, k) - 0.5)
                    cars.append({"x": px + nx[ic] * off, "y": py + ny[ic] * off, "yaw": yaw, "cls": cls, "where": "street", "ev": bool(ev[ic]), "nb": nb})
                    stats[f"street_{nb}"] += 1
                    stats["street_evidence" if ev[ic] else "street_rule"] += 1
                d += pitch
                k += 1
    # ---------------- car parks
    areas = []
    for f in L._gj(L.REAL / "corridor/osm_parking_areas.geojson"):
        p = f["properties"]
        if (p.get("parking") or "surface") in ("surface", "None", None) and p.get("parking") != "multi-storey":
            areas.append((L._geom_m(f["geometry"]), None, "osm"))
    for f in L._gj(L.REAL / "corridor/reserve_carparks_accessways.geojson"):
        p = f["properties"]
        if "Not carpark" in str(p.get("NOTES")):
            continue
        cap = p.get("PARKINGCAP")
        try:
            cap = int(float(cap))
        except Exception:
            cap = None
        areas.append((L._geom_m(f["geometry"]), cap, "council_reserve"))
    for f in L._gj(L.REAL / "corridor/parking_polygons.geojson"):
        p = f["properties"]
        if p.get("restriction_type") in ("Parking", "Pay & Display", "No Restrictions"):
            try:
                cap = int(p.get("number_of_parks"))
            except Exception:
                cap = None
            areas.append((L._geom_m(f["geometry"]), cap, "council_parking"))
    # dedupe overlapping areas (keep the council one)
    areas.sort(key=lambda a: 0 if a[2] != "osm" else 1)
    lm = _landmark_carparks()
    extra = {"seal": [], "lines": [], "props": {}}
    taken = []
    for g, cap, src in areas:
        g = g if g.is_valid else g.buffer(0)
        for poly in getattr(g, "geoms", [g]):
            if poly.geom_type != "Polygon" or poly.area < 60:
                continue
            if any(t.intersection(poly).area > 0.5 * poly.area for t in taken):
                continue
            taken.append(poly)
            site, ang_ = None, None
            for oid, (key, aisles, lp) in lm.items():
                if lp.intersection(poly).area > 0.5 * min(lp.area, poly.area):
                    site, ang_ = key, _aisle_angle(poly, aisles)
                    stats[f"landmark_{key}_areas"] += 1
                    break
            n = fill_carpark(poly, cap, src, cars, btree, bpolys, nb_at, stats, extra, ang_, site, seal=True)
    out = [[L.cm(c["x"]), L.cm(c["y"]), round(c["yaw"], 1), c["cls"], c["where"]] for c in cars]
    json.dump({"version": 1, "units": "cm, yaw deg (0 = +X east)", "cars": out}, open(L.OUT_DIR / "lots_cars_street.json", "w"), separators=(",", ":"))
    json.dump({"cars": cars}, open(L.WORK / "plan/street_cars.json", "w"))
    json.dump({"version": 1, "units": "cm", "format": "slabs [x0, y0, x1, y1, width_cm]; props [x, y, yaw]",
               "seal": extra["seal"], "lines": extra["lines"], "props": extra["props"]},
              open(L.OUT_DIR / "lots_carparks.json", "w"), separators=(",", ":"))
    stats["carpark_seal_tiles"] = len(extra["seal"])
    stats["carpark_bay_lines"] = len(extra["lines"])
    stats["trolley_shelters"] = len(extra["props"].get("SM_Lot_TrolleyShelter", []))
    stats["total"] = len(cars)
    stats["classes"] = dict(collections.Counter(c["cls"] for c in cars))
    json.dump(stats, open(L.WORK / "plan/street_stats.json", "w"), indent=1)
    L.log("street parking: " + json.dumps(stats))


def _landmark_carparks():
    """landmark sites publish car parks (data/work/landmarks/site/<name>/carpark.json): osm_id -> (site key, aisle lines)."""
    out = {}
    for fp in sorted((L.REPO / "data/work/landmarks/site").glob("*/carpark.json")):
        try:
            d = json.load(open(fp))
        except Exception:
            continue
        aisles = [LineString([(p[0] / 100, p[1] / 100) for p in a["ue_cm"]]) for a in d.get("aisles", []) if len(a.get("ue_cm", [])) >= 2]
        for a in d.get("parking_areas", []):
            out[int(a["osm_id"])] = (d.get("key"), aisles, Polygon([(p[0] / 100, p[1] / 100) for p in a["ue_cm"]]))
    return out


def _aisle_angle(poly, aisles):
    """direction of the longest aisle length inside the area (stall rows run along it)."""
    best, ang = 0.0, None
    for a in aisles:
        g = a.intersection(poly)
        for seg in getattr(g, "geoms", [g]):
            if seg.geom_type != "LineString":
                continue
            cs = list(seg.coords)
            for p0, p1 in zip(cs[:-1], cs[1:]):
                l_ = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
                if l_ > best:
                    best, ang = l_, math.atan2(p1[1] - p0[1], p1[0] - p0[0])
    return ang


def fill_carpark(poly, cap, src, cars, btree, bpolys, nb_at, stats, extra, aisle_ang=None, site=None, seal=True):
    """Lay the car park out in stalls (2.5 x 5.0 m, 6.5 m aisles): a perimeter row, then back-to-back pairs between
    aisles. Fills a believable share with cars (nose in mostly), and emits the asphalt seal tiles, white bay lines and,
    at supermarkets, trolley shelters (extra: {"seal": [...], "lines": [...], "props": {mesh: [...]}})."""
    c = poly.centroid
    nb = nb_at(c.x, c.y)
    occ = {"town_centre": .88, "business": .7, "frankton": .7}.get(nb, .5)
    if site == "paknsave":
        occ = 0.72
    if aisle_ang is None:
        mrr = poly.minimum_rotated_rectangle
        cs = list(mrr.exterior.coords)
        e1 = (cs[1][0] - cs[0][0], cs[1][1] - cs[0][1])
        e2 = (cs[2][0] - cs[1][0], cs[2][1] - cs[1][1])
        ax = e1 if math.hypot(*e1) >= math.hypot(*e2) else e2
        ang = math.atan2(ax[1], ax[0])
    else:
        ang = aisle_ang
    rp = affinity.rotate(poly, -ang, origin=c, use_radians=True)
    inner = rp.buffer(-0.4)
    if inner.is_empty:
        return 0
    bl = [affinity.rotate(bpolys[j], -ang, origin=c, use_radians=True) for j in btree.query(poly)]
    obst = unary_union(bl).buffer(0.5) if bl else None
    x0, y0, x1, y1 = rp.bounds
    # rows: (y_start, facing)  facing = +1 nose towards +y, -1 towards -y
    rows = []
    y = y0 + 0.4
    rows.append((y, -1))                 # perimeter row, nose to the boundary
    y += 5.0 + 6.5
    while y + 5.0 <= y1:
        rows.append((y, +1))
        if y + 10.0 <= y1:
            rows.append((y + 5.0, -1))
        y += 10.0 + 6.5
    placed = []
    lines = set()
    for (ry, facing) in rows:
        x = x0 + 0.4
        run = []
        while x + 2.5 <= x1:
            st = box(x, ry, x + 2.5, ry + 5.0)
            if inner.contains(st) and (obst is None or not obst.intersects(st)):
                placed.append((x + 1.25, ry + 2.5, facing))
                lines.add((round(x, 2), round(ry, 2)))
                lines.add((round(x + 2.5, 2), round(ry, 2)))
                run.append(x)
            elif run:
                if site == "paknsave" and len(run) > 8:
                    extra["props"].setdefault("SM_Lot_TrolleyShelter", []).append(
                        _back(affinity.rotate(Point(run[-1] + 4.0, ry + 2.5), ang, origin=c, use_radians=True), math.degrees(ang)))
                run = []
            x += 2.5
    if cap:
        placed = placed[:max(cap, 1)]
    n = 0
    for k, (sx, sy, facing) in enumerate(placed):
        if L.hfrac("cp", round(c.x), round(c.y), k) >= occ:
            continue
        p = affinity.rotate(Point(sx, sy), ang, origin=c, use_radians=True)
        nose_in = L.hfrac("cpn", round(c.x), k) < 0.85
        yaw = math.degrees(ang) + (90.0 if facing > 0 else -90.0) + (0 if nose_in else 180.0) + 3.0 * (L.hfrac("cpy", k) - 0.5)
        cls = pick(L.hfrac("cpc", round(c.x), round(c.y), k), MIX)
        if cls == "camper" and nb != "town_centre":
            cls = "van"
        cars.append({"x": p.x, "y": p.y, "yaw": yaw, "cls": cls, "where": "carpark", "ev": True, "nb": nb})
        n += 1
    # bay lines (white, 100 mm) and the seal
    for (lx, ly) in lines:
        a = affinity.rotate(Point(lx, ly), ang, origin=c, use_radians=True)
        b = affinity.rotate(Point(lx, ly + 5.0), ang, origin=c, use_radians=True)
        extra["lines"].append([L.cm(a.x), L.cm(a.y), L.cm(b.x), L.cm(b.y), 10.0])
    if seal:
        sh = rp.buffer(-0.2)
        ty = y0
        while ty < y1:
            tx = x0
            while tx < x1:
                cc = Point(tx + 2.0, ty + 2.0)
                if sh.contains(cc):
                    a = affinity.rotate(Point(tx, ty + 2.0), ang, origin=c, use_radians=True)
                    b = affinity.rotate(Point(tx + 4.0, ty + 2.0), ang, origin=c, use_radians=True)
                    extra["seal"].append([L.cm(a.x), L.cm(a.y), L.cm(b.x), L.cm(b.y), 420.0])
                tx += 4.0
            ty += 4.0
    stats[f"carpark_{src}"] += n
    stats["carpark_stalls"] += len(placed)
    return n


def _back(p, yaw):
    return [L.cm(p.x), L.cm(p.y), round(yaw, 1)]


if __name__ == "__main__":
    main()
