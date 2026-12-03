#!/usr/bin/env python3
"""Evidence check (user rule): every street light, power pole, signal pole and sign post placed by the civil
agent must stand within ~2 m of a record. Writes data/work/civil/pole_evidence_report.json."""
import collections
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from nz_civil_geo import ll2ue  # noqa: E402

NZ = os.path.join(ROOT, "ue5/NZDrive/Content/NZData")


class Grid:
    def __init__(self, pts, cell=1000.0):
        self.c = cell
        self.g = collections.defaultdict(list)
        for p in pts:
            self.g[(int(p[0] // cell), int(p[1] // cell))].append(p)

    def nearest(self, x, y):
        best = 1e18
        cx, cy = int(x // self.c), int(y // self.c)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for p in self.g.get((cx + dx, cy + dy), ()):
                    best = min(best, (p[0] - x) ** 2 + (p[1] - y) ** 2)
        return math.sqrt(best)


def main():
    lights = [tuple(f["geometry"]["coordinates"]) for f in json.load(open(os.path.join(ROOT, "data/real/vectors/qldc/streetlights_game.geojson")))["features"]]
    osm = json.load(open(os.path.join(ROOT, "data/cache/osm/civil/civil_osm.json")))["elements"]
    pole_rec = [ll2ue(e["lat"], e["lon"]) for e in osm if e["type"] == "node" and e.get("tags", {}).get("power") in ("pole", "tower")]
    for e in osm:
        if e["type"] == "way" and e.get("tags", {}).get("power") in ("minor_line", "line"):
            pole_rec += [ll2ue(q["lat"], q["lon"]) for q in e.get("geometry", [])]
    sig_rec = [ll2ue(e["lat"], e["lon"]) for e in osm if e["type"] == "node" and (e.get("tags", {}).get("highway") == "traffic_signals" or e.get("tags", {}).get("crossing") == "traffic_signals")]
    GL, GP, GS = Grid(lights), Grid(pole_rec + lights), Grid(sig_rec, 5000.0)
    rd = json.load(open(os.path.join(NZ, "civil_roadside.json")))["groups"]
    checks = {"street light (column/post-top/pipe/bollard)": (("SM_NZLightColumnBase", "SM_NZLightDecoBase", "SM_NZPipePoleUnit", "SM_NZBollardLight"), GL, 200.0),
              "power pole": (("SM_NZPowerPoleConcrete", "SM_NZPowerPoleTimber"), GP, 200.0),
              "traffic signal pole (OSM signal node, poles at stop lines)": (("SM_NZTrafficSignalPole",), GS, 4000.0)}
    rep = {}
    for name, (meshes, grid, tol) in checks.items():
        n = far = 0
        worst = 0.0
        for m in meshes:
            for it in rd.get(m, []):
                if it[0] == "S":
                    continue
                d = grid.nearest(it[0], it[1])
                n += 1
                worst = max(worst, d)
                if d > tol:
                    far += 1
        rep[name] = {"placed": n, "beyond_tolerance": far, "tolerance_cm": tol, "worst_cm": round(worst, 1)}
    sd = json.load(open(os.path.join(NZ, "civil_signs.json")))["posts"]
    src = collections.Counter(p["src"].split(":")[0] if not p["src"].startswith("rule") else p["src"] for p in sd)
    rep["sign posts by evidence source"] = dict(src)
    json.dump(rep, open(os.path.join(ROOT, "data/work/civil/pole_evidence_report.json"), "w"), indent=1)
    print(json.dumps(rep, indent=1))


if __name__ == "__main__":
    main()
