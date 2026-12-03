#!/usr/bin/env python3
"""Instance counts per 200 m Main cell for everything the lots agent spawns (cost budgeting).
Output: data/work/lots/plan/cell_stats.json (+ prints the densest cells)."""
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lots_common as L  # noqa: E402

D = L.OUT_DIR
cells = collections.defaultdict(collections.Counter)
tris = json.load(open(L.REPO / "data/assets/lots/manifest.json"))


def add(cat, x, y, mesh=None, n=1):
    k = L.S.cell_key(*L.S.cell_of(x, y, "Main"), "Main")
    cells[k][cat] += n
    if mesh and mesh in tris:
        cells[k]["tris"] += tris[mesh]["tris"] * n


F = json.load(open(D / "lots_fences.json"))
for mesh, segs in F["bay_meshes"].items():
    for s in segs:
        add("fence_bays", s[0], s[1], mesh)
for mesh, ps in F["posts"].items():
    for p in ps:
        add("posts", p[0], p[1], mesh)
for mesh, gs in F["gates"].items():
    for g in gs:
        add("gates", g[0], g[1], mesh)
for fn in ("lots_props.json", "lots_street_props.json"):
    if (D / fn).exists():
        for mesh, lst in json.load(open(D / fn))["meshes"].items():
            for t in lst:
                add("props", t[0], t[1], mesh)
for surf, segs in json.load(open(D / "lots_slabs.json"))["surfaces"].items():
    for s in segs:
        add("slabs", s[0], s[1], "SM_Lot_Slab")
for w in json.load(open(D / "lots_walls.json"))["walls"]:
    add("wall_segments", w["pts"][0][0], w["pts"][0][1], None, len(w["pts"]) - 1)
for fn in ("lots_cars_lots.json", "lots_cars_street.json"):
    if (D / fn).exists():
        for c in json.load(open(D / fn))["cars"]:
            add("cars", c[0], c[1])
tot = {k: sum(v.values()) - v["tris"] for k, v in cells.items()}
dense = sorted(tot, key=lambda k: -tot[k])[:12]
json.dump({"cells": {k: dict(v) for k, v in cells.items()}, "densest": dense}, open(L.WORK / "plan/cell_stats.json", "w"), indent=0)
for k in dense:
    print(k, dict(cells[k]))
vals = sorted(tot.values())
print("cells with lots content:", len(vals), " median instances", vals[len(vals) // 2], " p95", vals[int(len(vals) * 0.95)], " max", vals[-1])
