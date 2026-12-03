"""Car-park extent and vehicle entrances around a landmark, for the lots agent to dress (.venv, light).

  .venv/bin/python -I scripts/landmarks/carpark.py <key> [radius_m]

Sources: OpenStreetMap amenity=parking areas and highway=service ways (parking aisles, driveways) from
data/real/vectors/osm/osm_features_4326.geojson; public roads from the project road file. An entrance is where
a service way that reaches the car park meets a public road. Writes data/work/landmarks/site/<key>/carpark.json
(polygons and points in Unreal cm in the game frame and in the landmark frame).
"""
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import lmframe  # noqa: E402
import rank  # noqa: E402

REPO = lmframe.REPO
W = os.path.join(REPO, "data", "work", "landmarks", "site")


def main(key, radius=160.0):
    S = json.load(open(os.path.join(W, key, "site.json")))
    LF = lmframe.Local(*S["origin_ll"])
    d = json.load(open(os.path.join(REPO, "data", "real", "vectors", "osm", "osm_features_4326.geojson")))

    def loc(lon, lat):
        return LF.fwd(lat, lon)
    lots, aisles = [], []
    for f in d["features"]:
        p = f["properties"]
        g = f["geometry"]
        if not g:
            continue
        if p.get("amenity") == "parking" and g["type"] in ("Polygon", "MultiPolygon"):
            rings = [g["coordinates"][0]] if g["type"] == "Polygon" else [pp[0] for pp in g["coordinates"]]
            for r in rings:
                q = [loc(*c[:2]) for c in r]
                if min(math.hypot(x, y) for x, y in q) < radius:
                    lots.append(dict(osm_id=p.get("osm_id"), parking=p.get("parking"), poly=q))
        elif p.get("highway") == "service" and g["type"] == "LineString":
            q = [loc(*c[:2]) for c in g["coordinates"]]
            if min(math.hypot(x, y) for x, y in q) < radius:
                aisles.append(dict(osm_id=p.get("osm_id"), service=p.get("service"), line=q))
    _, osm = rank.load_roads()
    pub = []
    for name, kind, w, pts in osm:
        if kind == "service":
            continue
        q = [LF.from_game_m(x, y) for x, y in pts]
        if min(math.hypot(x, y) for x, y in q) < radius + 100:
            pub.append((name, q))

    def near_pub(p, tol=6.0):
        best = (1e9, None)
        for name, q in pub:
            for i in range(len(q) - 1):
                a, b = q[i], q[i + 1]
                dx, dy = b[0] - a[0], b[1] - a[1]
                L2 = dx * dx + dy * dy or 1e-9
                t = max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
                dd = math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)
                if dd < best[0]:
                    best = (dd, name)
        return best if best[0] < tol else None
    entrances = []
    for a in aisles:
        for end in (a["line"][0], a["line"][-1]):
            hit = near_pub(end)
            if hit:
                entrances.append(dict(road=hit[1], local_m=[round(end[0], 2), round(end[1], 2)],
                                      ue_cm=[round(v, 1) for v in LF.to_game_cm(*end)], aisle_osm_id=a["osm_id"]))

    def both(poly):
        return dict(local_m=[[round(x, 2), round(y, 2)] for x, y in poly],
                    ue_cm=[[round(v, 1) for v in LF.to_game_cm(x, y)] for x, y in poly])
    out = dict(key=key, frame=lmframe.FRAME_VERSION, source="OpenStreetMap (ODbL)",
               note="car-park areas, aisles and vehicle entrances around the landmark, for the lots agent to dress "
                    "(markings, light columns, parked cars, trolley shelters, planting islands)",
               parking_areas=[dict(osm_id=l["osm_id"], parking=l["parking"], **both(l["poly"])) for l in lots],
               aisles=[dict(osm_id=a["osm_id"], service=a["service"], **both(a["line"])) for a in aisles],
               entrances=entrances)
    with open(os.path.join(W, key, "carpark.json"), "w") as f:
        json.dump(out, f, indent=1)
    print(key, len(lots), "parking areas,", len(aisles), "service ways,", len(entrances), "entrances")


if __name__ == "__main__":
    main(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 160.0)
