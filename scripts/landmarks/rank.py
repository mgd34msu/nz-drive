"""Rank landmark candidates by how much a driver sees them.

Inputs: the buildings agent's records.json (footprints, heights) and the game roads
(roads_engineered.json = main roads the game builds today; queenstown_roads.json = every OSM street).
Output: data/work/landmarks/ranking.json and a printed table.

Score = recognisability (1-5, judged from the reference photos and what the place is known for)
        x exposure (main-road frontage distance and road class)
        x size (sqrt of the visible facade: footprint perimeter x height).
"""
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import find  # noqa: E402

REPO = find.REPO
ROADS_ENG = os.path.join(REPO, "ue5", "NZDrive", "Content", "NZData", "roads_engineered.json")
ROADS_OSM = os.path.join(REPO, "data", "cache", "osm", "queenstown_roads.json")
OUT = os.path.join(REPO, "data", "work", "landmarks", "ranking.json")

# key: (name, [record ids] or (lat, lon), recognisability 1-5, area, note)
C = {
    "qt_shotover_camp": ("Shotover St / Camp St corner blocks", ["4734935", "4734928", "4735622", "4734915", "4734916"], 4, "qt", "streetscape: four corners of Shotover/Camp"),
    "qt_beach": ("Beach Street block faces", ['4725485', '4725486', '4725633', '4725748', '4726061', '4726063', '4726064', '4726065', '4734679', '4734768', '4734769', '4734992', '4734994', '4734995', '4734996', '4735234', '4735235', '4735237', '4735607', '4735608'], 4, "qt", "streetscape: Beach St shared zone, both sides"),
    "at_buckingham": ("Buckingham Street, Arrowtown (central block faces)", ['4719503', '4719981', '4719994', '4719993', '4719995', '4720010', '4720012', '4719972', '4719970', '4719521', '4719520', '4719519', '4719518', '4719516', '4719522', '4719517'], 5, "arrowtown", "streetscape: historic main street"),
    "eichardts": ("Eichardt's Private Hotel", ["4726060"], 5, "qt", "1860s/1870s white Victorian, balustraded balcony, Marine Parade / Mall end"),
    "st_peters": ("St Peter's Anglican Church", ["4726049"], 5, "qt", "1932 stone Gothic church, Camp St / Church St"),
    "skyline_base": ("Skyline Gondola base station", ["4733095"], 4, "qt", "Brecon St, cable-car terminal"),
    "skyline_upper": ("Skyline complex, Bobs Peak", (-45.0303, 168.6497), 5, "qt", "visible from the whole town; 400+ m from roads"),
    "steamer_wharf": ("Steamer Wharf", ["4725627"], 4, "qt", "timber-and-glass wharf building, Beach St / Lake Esplanade"),
    "memorial_centre": ("Queenstown Memorial Centre", ["4734772"], 3, "qt", "Memorial St / Gorge Rd"),
    "qldc_offices": ("QLDC offices (Gorge Rd)", ["4735272"], 2, "qt", "Gorge Rd"),
    "police": ("Queenstown Police Station", ["4735274"], 3, "qt", "Camp St, historic courthouse group"),
    "st_josephs": ("St Joseph's Church", ["4735371"], 4, "qt", "1928 stone church, Melbourne St / Stanley St"),
    "oconnells": ("O'Connells Shopping Centre", ["4735239"], 3, "qt", "Camp St / Beach St corner"),
    "bathhouse": ("The Bath House", ["4726046"], 4, "qt", "1911 timber bathing pavilion on the beach, Marine Parade"),
    "williams_cottage": ("Williams Cottage", ["4726054"], 3, "qt", "1864 timber cottage, Marine Parade"),
    "millennium": ("Millennium Hotel", ["4725584"], 2, "qt", "Frankton Rd / Stanley St"),
    "crowne_plaza": ("Crowne Plaza (93 Beach St)", ["4725633"], 2, "qt", "Beach St lakefront"),
    "novotel": ("Novotel Lakeside (Earl St)", ["4726050"], 2, "qt", "Earl St / Marine Parade"),
    "ramada_central": ("Ramada Queenstown Central", ["q33582"], 2, "qt", "Frankton Rd"),
    "voco": ("voco Queenstown", ["q33583"], 2, "qt", "Stanley St"),
    "oaks_shores": ("Oaks Queenstown Shores", ["4740325"], 3, "qt", "Frankton Rd, tall block above the lake"),
    "airport_terminal": ("Queenstown Airport terminal", ["4722059"], 5, "frankton", "SH6 Frankton; long gabled terminal"),
    "airport_tower": ("Airport control tower", ["4722056"], 3, "frankton", "Airways NZ"),
    "heli_hangars": ("Helicopter / scenic hangars", ["4721852", "4721863", "4721859"], 2, "frankton", "Lucas Place apron"),
    "paknsave": ("PAK'nSAVE Queenstown", ["4679045"], 5, "frankton", "yellow-and-black big box, Hawthorne Dr / Five Mile"),
    "mitre10": ("Mitre 10 MEGA", ["4749397"], 4, "frankton", "Brookes Rd / SH6"),
    "bunnings": ("Bunnings Warehouse", ["q32962"], 4, "frankton", "SH6 Frankton-Ladies Mile Hwy frontage"),
    "new_world": ("New World Remarkables Park", ["4679079"], 4, "frankton", "Hawthorne Dr"),
    "aqualand": ("Alpine Aqualand", ["4744123"], 3, "frankton", "Joe O'Connell Dr"),
    "events_centre": ("Queenstown Events Centre", (-45.0153, 168.7368), 3, "frankton", "sheds beside Aqualand"),
    "remarkables_park": ("Remarkables Park town centre", ["4730570", "4730548", "4730583", "4730605"], 4, "frankton", "ochre retail with domed corner tower"),
    "hilton": ("Hilton Queenstown / Kawarau Village", ["4743917"], 4, "frankton", "schist-and-cedar hotel by Kawarau Falls bridge"),
    "bp_frankton": ("BP 2go Frankton", ["4722620"], 4, "frankton", "service station at the BP roundabout (fixed camera)"),
    "hospital": ("Lakes District Hospital", ["4722060"], 2, "frankton", "Douglas St"),
    "frankton_library": ("Ramada Suites / Frankton Library", ["4723751", "4723751_4"], 2, "frankton", "Hawthorne Dr"),
    "lakes_museum": ("Lakes District Museum (old BNZ)", ["4720008"], 5, "arrowtown", "1875 stone bank, Buckingham St"),
    "royal_oak": ("Royal Oak Hotel", ["4719972"], 4, "arrowtown", "Buckingham St"),
    "new_orleans": ("New Orleans Hotel", ["4719521"], 4, "arrowtown", "Buckingham St"),
    "st_patricks": ("St Patrick's Church, Arrowtown", ["4719633"], 4, "arrowtown", "1874 stone church, Hertford St"),
    "st_pauls": ("St Paul's, Arrowtown", ["4719496"], 3, "arrowtown", "Berkshire St"),
    "arrowtown_gaol": ("Arrowtown Gaol", ["4719798"], 3, "arrowtown", "1876 schist gaol"),
    "shotover_jet": ("Shotover Jet base", ["4721781"], 4, "arthurs", "by Edith Cavell bridge (test area arthurs_point)"),
    "ayrburn": ("Ayrburn woolshed", ["4739146"], 3, "rural", "Arrowtown-Lake Hayes Rd"),
    "chard_farm": ("Chard Farm winery", ["4735536"], 3, "rural", "Chard Rd, off SH6"),
    "lake_hayes_pavilion": ("Lake Hayes Pavilion", ["4743388"], 3, "rural", "SH6 lakeside"),
    "millbrook": ("Millbrook clubhouse", ["4742513"], 2, "rural", "Malaghans Rd"),
}


def seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 < 1e-9 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def load_roads():
    eng = []
    with open(ROADS_ENG) as f:
        for r in json.load(f)["roads"]:
            pts = [(p[0] / 100.0, -p[1] / 100.0) for p in r["points_cm"]]
            eng.append((r.get("name") or "", r.get("kind") or "", r.get("width_cm", 700) / 100.0, pts))
    osm = []
    with open(ROADS_OSM) as f:
        d = json.load(f)
    for e in d.get("elements", []):
        if e.get("type") != "way" or "geometry" not in e:
            continue
        t = e.get("tags", {})
        pts = [find.ll_to_local(g["lat"], g["lon"]) for g in e["geometry"]]
        osm.append((t.get("name", ""), t.get("highway", ""), 7.0, pts))
    return eng, osm


def nearest(poly, roads, maxd=600.0):
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    bx0, bx1, by0, by1 = min(xs) - maxd, max(xs) + maxd, min(ys) - maxd, max(ys) + maxd
    best = (1e9, "", "")
    for name, kind, w, pts in roads:
        for i in range(len(pts) - 1):
            ax, ay = pts[i]
            bx, by = pts[i + 1]
            if max(ax, bx) < bx0 or min(ax, bx) > bx1 or max(ay, by) < by0 or min(ay, by) > by1:
                continue
            for px, py in poly:
                d = seg_dist(px, py, ax, ay, bx, by) - w / 2
                if d < best[0]:
                    best = (d, name, kind)
    return best


def main():
    recs = {r["id"]: r for r in find.load()}
    eng, osm = load_roads()
    rows = []
    for key, (name, ids, recog, area, note) in C.items():
        if isinstance(ids, tuple):
            e, n = find.ll_to_local(*ids)
            cand = sorted(recs.values(), key=lambda r: math.hypot(r["cx"] - e, r["cy"] - n))[:1]
            located = "approx"
        else:
            cand = [recs[i] for i in ids if i in recs]
            located = "id"
        if not cand:
            print("missing", key)
            continue
        polys = [r["poly"] for r in cand]
        A = sum(r["area"] for r in cand)
        H = max(float(r.get("H") or 0) for r in cand)
        per = sum(sum(math.dist(p[i], p[(i + 1) % len(p)]) for i in range(len(p))) for p in polys)
        allpts = [pt for p in polys for pt in p]
        de, rn_e, rk_e = nearest(allpts, eng)
        do, rn_o, rk_o = nearest(allpts, osm)
        # exposure: main (engineered) roads count fully, other streets 0.6; falls off with distance
        ex_e = 1.0 / (1.0 + max(de, 0) / 40.0)
        ex_o = 0.6 / (1.0 + max(do, 0) / 25.0)
        expo = max(ex_e, ex_o)
        size = math.sqrt(per * 0.5 * H) / 10.0
        score = recog * expo * min(size, 4.0)
        rows.append(dict(key=key, name=name, ids=[r["id"] for r in cand], located=located, area=area,
                         footprint_m2=round(A, 1), height_m=H, perimeter_m=round(per, 1),
                         main_road=rn_e, main_road_kind=rk_e, main_road_d_m=round(de, 1),
                         street=rn_o, street_d_m=round(do, 1), recognisability=recog,
                         exposure=round(expo, 3), size=round(size, 2), score=round(score, 3), note=note))
    rows.sort(key=lambda r: -r["score"])
    for i, r in enumerate(rows):
        r["rank"] = i + 1
        print(f"{i + 1:2d} {r['score']:5.2f} {r['key']:<20} rec={r['recognisability']} A={r['footprint_m2']:7.0f} H={r['height_m']:5.1f} "
              f"main={r['main_road'][:22]:<22} {r['main_road_d_m']:6.1f}m street={r['street'][:20]:<20} {r['street_d_m']:5.1f}m")
    with open(OUT, "w") as f:
        json.dump({"doc": __doc__, "rows": rows}, f, indent=1)


if __name__ == "__main__":
    main()
