#!/usr/bin/env python3
"""Extract OpenStreetMap features inside the game extent from the Geofabrik New Zealand extract.

(The public Overpass servers were at capacity when this was written, so the extract is used instead.)
Light job (file-backed node index, < 1.5 GB): run via scripts/real_data/light.sh. Downloads https://download.geofabrik.de/australia-oceania/new-zealand-latest.osm.pbf once into
data/real/cache/osm/ and writes:
  data/real/vectors/osm/osm_features_4326.geojson   polygons (landuse, natural, leisure, water, aeroway,
                                                     parking, buildings, ...), lines (barriers, power,
                                                     tree rows, waterways) and points (trees, power poles)
  data/real/vectors/osm/osm_features_game.geojson   same in Unreal world cm (X east, Y south)
Data (c) OpenStreetMap contributors, ODbL 1.0.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import osmium

from common import CACHE, REAL, WORK, game_bounds_latlon, latlon_to_game_cm, session

PBF_URL = "https://download.geofabrik.de/australia-oceania/new-zealand-latest.osm.pbf"
PBF = CACHE / "osm" / "nz-latest.osm.pbf"
OUT = REAL / "vectors" / "osm"
OUT.mkdir(parents=True, exist_ok=True)

# Buildings are deliberately not extracted here: the project already caches OSM building footprints in
# data/cache/osm/queenstown_env.json and LINZ outlines come from the council server.
AREA_KEYS = ("landuse", "natural", "leisure", "water", "waterway", "aeroway", "amenity", "golf", "man_made",
             "area:highway", "surface", "wetland", "highway")
LINE_KEYS = {"barrier", "power", "waterway", "natural", "aerialway", "railway", "highway"}
MINOR_HIGHWAYS = {"service", "footway", "path", "cycleway", "pedestrian", "steps", "track", "bridleway", "corridor"}
LINE_NATURAL = {"tree_row", "cliff", "ridge", "arete", "coastline"}
POINT_TAGS = {("natural", "tree"), ("power", "pole"), ("power", "tower"), ("highway", "street_lamp"),
              ("highway", "bus_stop"), ("amenity", "bench"), ("amenity", "waste_basket"), ("man_made", "utility_pole"),
              ("highway", "traffic_signals"), ("highway", "stop"), ("highway", "give_way"), ("natural", "peak"),
              ("natural", "rock"), ("natural", "stone")}
NODE_KEYS_ANY = {"kerb", "crossing", "traffic_calming", "barrier", "traffic_sign", "street_lamp"}
NODE_TAGS = {("highway", "crossing"), ("highway", "speed_camera"), ("highway", "turning_circle"), ("highway", "mini_roundabout"),
             ("highway", "milestone"), ("man_made", "street_cabinet"), ("man_made", "flagpole"), ("amenity", "post_box"),
             ("amenity", "bicycle_parking"), ("amenity", "drinking_water"), ("amenity", "parking_entrance"),
             ("tourism", "information"), ("power", "transformer"), ("power", "catenary_mast"), ("emergency", "fire_hydrant")}


def node_wanted(tags):
    if any((k, tags.get(k)) in POINT_TAGS or (k, tags.get(k)) in NODE_TAGS for k in tags):
        return True
    return any(k in NODE_KEYS_ANY for k in tags)


def download():
    if PBF.exists():
        return
    PBF.parent.mkdir(parents=True, exist_ok=True)
    tmp = PBF.with_suffix(".part")
    with session().get(PBF_URL, stream=True, timeout=600) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for ch in r.iter_content(1 << 20):
                f.write(ch)
    tmp.rename(PBF)


def main():
    download()
    lon0, lat0, lon1, lat1 = game_bounds_latlon(pad_m=300)

    def env_hits(locs):
        mnx = mny = 1e9
        mxx = mxy = -1e9
        for l in locs:
            if not l.valid():
                continue
            x, y = l.lon, l.lat
            mnx, mxx, mny, mxy = min(mnx, x), max(mxx, x), min(mny, y), max(mxy, y)
        return not (mxx < lon0 or mnx > lon1 or mxy < lat0 or mny > lat1)

    fab = osmium.geom.GeoJSONFactory()
    idx_file = WORK / "osm_node_locations.idx"   # file-backed node index keeps RAM low
    if idx_file.exists():
        idx_file.unlink()
    feats = []
    fp = (osmium.FileProcessor(str(PBF))
          .with_locations(osmium.index.create_map(f"sparse_file_array,{idx_file}"))
          .with_areas(osmium.filter.KeyFilter(*AREA_KEYS)))
    n = 0
    for o in fp:
        n += 1
        tags = {t.k: t.v for t in o.tags}
        if not tags:
            continue
        try:
            if o.is_node():
                if not node_wanted(tags):
                    continue
                l = o.location
                if not (lon0 <= l.lon <= lon1 and lat0 <= l.lat <= lat1):
                    continue
                g = json.loads(fab.create_point(o))
                kind = "point"
            elif o.is_way():
                is_line_feat = bool(LINE_KEYS & tags.keys()) and (
                    "barrier" in tags or "power" in tags or "railway" in tags or "aerialway" in tags
                    or tags.get("natural") in LINE_NATURAL
                    or tags.get("highway") in MINOR_HIGHWAYS          # driveways, footways, paths, tracks
                    or tags.get("waterway") in ("river", "stream", "ditch", "drain", "canal"))
                if not is_line_feat:
                    continue  # closed ways with area tags come back as areas; main roads are in the project
                if not env_hits(nd.location for nd in o.nodes):
                    continue
                g = json.loads(fab.create_linestring(o))
                kind = "line"
            elif o.is_area():
                if not any(k in tags for k in AREA_KEYS):
                    continue
                if "highway" in tags and not (tags.get("area") == "yes" or "area:highway" in tags
                                              or tags.get("highway") in ("pedestrian", "services", "rest_area")):
                    continue
                locs = []
                for outer in o.outer_rings():
                    locs.extend(nd.location for nd in outer)
                if not env_hits(locs):
                    continue
                g = json.loads(fab.create_multipolygon(o))
                kind = "area"
            else:
                continue
        except Exception:  # noqa  (broken geometry)
            continue
        props = {"osm_kind": kind, "osm_id": o.orig_id() if o.is_area() else o.id,
                 "osm_type": ("way" if o.from_way() else "relation") if o.is_area() else ("node" if o.is_node() else "way"),
                 **tags}
        feats.append({"type": "Feature", "properties": props, "geometry": g})
    print(f"scanned {n} objects -> {len(feats)} features in extent")
    if idx_file.exists():
        idx_file.unlink()

    # clip large polygons (Lake Wakatipu etc.) to the padded extent to keep files small
    from shapely.geometry import shape, mapping, box
    clipbox = box(lon0, lat0, lon1, lat1)
    for f in feats:
        if f["properties"]["osm_kind"] == "area":
            s = shape(f["geometry"])
            b = s.bounds
            if b[0] < lon0 or b[1] < lat0 or b[2] > lon1 or b[3] > lat1:
                f["geometry"] = mapping(s.buffer(0).intersection(clipbox))
                f["properties"]["clipped_to_extent"] = True

    fc = {"type": "FeatureCollection", "name": "osm_features", "crs_note": "EPSG:4326",
          "attribution": "(c) OpenStreetMap contributors, ODbL 1.0", "source": PBF_URL, "features": feats}
    (OUT / "osm_features_4326.geojson").write_text(json.dumps(fc))

    def conv(c):
        if c and isinstance(c[0], (int, float)):
            x, y = latlon_to_game_cm(c[1], c[0])
            return [round(float(x), 1), round(float(y), 1)]
        return [conv(cc) for cc in c]
    gf = []
    for f in feats:
        g = f["geometry"]
        if g.get("type") == "GeometryCollection":
            g = {"type": "GeometryCollection", "geometries": [{"type": gg["type"], "coordinates": conv(gg["coordinates"])}
                                                             for gg in g["geometries"] if "coordinates" in gg]}
        else:
            g = {"type": g["type"], "coordinates": conv(g["coordinates"])}
        gf.append({**f, "geometry": g})
    (OUT / "osm_features_game.geojson").write_text(json.dumps({**fc, "crs_note": "Unreal world cm, X east, Y south",
                                                               "features": gf}))
    c = Counter()
    for f in feats:
        p = f["properties"]
        for k in ("landuse", "natural", "leisure", "water", "waterway", "aeroway", "amenity", "golf", "man_made",
                  "barrier", "power", "surface"):
            if k in p:
                c[f"{p['osm_kind']}:{k}={p[k]}"] += 1
    for k, v in c.most_common(90):
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
