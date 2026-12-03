#!/usr/bin/env python3
"""Fetch OpenStreetMap civil features for the NZ-Drive map extent (ODbL, cached under data/cache/osm/civil/).

Bridges of every kind (road, cycle, foot, disused), power poles/lines/transformers, barriers (guard rails, fences,
walls, bollards), culverts, street lamps and traffic-sign / highway control nodes. Re-runnable: an existing cache is
kept unless --refresh is given. Uses public Overpass mirrors with exponential backoff; sends only the bbox query.
"""
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "data/cache/osm/civil")
OUT = os.path.join(OUT_DIR, "civil_osm.json")
MIRRORS = (
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
)


def bbox():
    m = json.load(open(os.path.join(ROOT, "ue5/NZDrive/Content/NZData/map_manifest.json")))
    c_lat, c_lon = m["center_lat"], m["center_lon"]
    r = 6378137.0
    dlat = m["world_depth_m"] / 2 / r * 180 / math.pi
    dlon = m["world_width_m"] / 2 / (r * math.cos(math.radians(c_lat))) * 180 / math.pi
    return c_lat - dlat, c_lon - dlon, c_lat + dlat, c_lon + dlon


def main():
    if os.path.exists(OUT) and "--refresh" not in sys.argv:
        try:
            json.load(open(OUT))["elements"]
            print("cached", OUT)
            return
        except Exception:
            pass
    s, w, n, e = bbox()
    bb = f"{s:.5f},{w:.5f},{n:.5f},{e:.5f}"
    q = (f"[out:json][timeout:170];("
         f"way[bridge][bridge!=no]({bb});way[man_made=bridge]({bb});"
         f"node[power~\"^(pole|tower|transformer|portal)$\"]({bb});way[power~\"^(line|minor_line|cable)$\"]({bb});"
         f"way[barrier~\"^(guard_rail|fence|wall|retaining_wall|jersey_barrier|cable_barrier|kerb)$\"]({bb});"
         f"node[barrier~\"^(bollard|gate|cattle_grid)$\"]({bb});way[tunnel=culvert]({bb});way[man_made=embankment]({bb});"
         f"node[highway~\"^(street_lamp|give_way|stop|traffic_signals|crossing|milestone)$\"]({bb});node[traffic_sign]({bb});"
         f");out geom;")
    data = urllib.parse.urlencode({"data": q}).encode()
    os.makedirs(OUT_DIR, exist_ok=True)
    delay = 20
    for attempt in range(8):
        url = MIRRORS[attempt % len(MIRRORS)]
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": "osm-civil-fetch/1.0"})
            with urllib.request.urlopen(req, timeout=200) as resp:
                raw = resp.read()
            d = json.loads(raw)
            if "elements" not in d:
                raise ValueError("no elements")
            json.dump(d, open(OUT, "w"))
            print(f"fetched {len(d['elements'])} elements from {url} -> {OUT}")
            return
        except Exception as ex:
            print(f"attempt {attempt} {url}: {ex}; retry in {delay}s")
            time.sleep(delay)
            delay = min(240, delay * 2)
    sys.exit(1)


if __name__ == "__main__":
    main()
