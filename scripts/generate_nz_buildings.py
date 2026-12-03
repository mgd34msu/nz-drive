#!/usr/bin/env python3
"""NZ-Drive real building generator: every real building footprint -> Nanite-ready district tile meshes.

Input : data/work/buildings/records.json  (scripts/build_nz_building_records.py: footprint + evidence + type/style)
        the game landscape (Queenstown_Height_16bit.png), road corridors (roads_engineered.json + QLDC carriageways)
Output: data/assets/buildings_gen/tiles/SM_NZB_<tx>_<ty>.glb  one mesh per 500 m district tile, per-material sections
        ue5/NZDrive/Content/NZData/buildings_tiles.json   tile list (mesh name, glb path, origin, counts, hash)
        ue5/NZDrive/Content/NZData/buildings_excl.json    building centres (HUD map / foliage exclusion)
        ue5/NZDrive/Content/NZData/buildings_meta.json    per building: type, floor/eave/ridge z, frontage edge,
                                                          entrance and garage door positions (for the lots step)
        data/work/buildings/report.json                   counts by type/area, failures, road overlaps

Modes:
  generate_nz_buildings.py                       all tiles (parallel)
  generate_nz_buildings.py --preview ID [...]    one GLB per id with its neighbours + a ground patch, for Blender
  generate_nz_buildings.py --tiles tx_ty,...     only these tiles

Deterministic: geometry depends only on the data and the building id.
Memory: each worker holds one tile (~0.3-1 GB peak on the densest tiles); run under scripts/ue_lock.sh with
NZ_MIN_AVAIL_GB=6.
"""
import argparse
import collections
import hashlib
import json
import math
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nzbld import common as C  # noqa: E402
from nzbld.mesh import MeshBuilder, MATERIALS, write_glb_multi  # noqa: E402
from nzbld.building import Building  # noqa: E402

# Streaming cells (ue5/NZDrive/Content/Python/NZ_STREAMING.md): World Partition grid "Main" from map_manifest.json
# -> streaming.grids.Main (origin_cm, cell_cm); defaults 200 m cells from UE (0, 0).  ix = floor((X - ox) / cell),
# iy = floor((Y - oy) / cell) in UE cm (Y south).  Buildings go to the cell of their centroid; a building whose
# bounds would push its cell mesh more than BIG_OVERHANG_M past the cell edge gets its own mesh (bounds centre = its
# own centre, so it still lands in the right cell and stays under 200 m).
CELL_CM = 20000.0
GRID_OX = 0.0
GRID_OY = 0.0
GRID_NAME = "Main"
BIG_OVERHANG_M = 6.0  # footprint overhang; eaves, decks and verandahs add up to ~3.5 m
TILE_DIR = os.path.join(C.GEN_OUT, "tiles")
PREVIEW_DIR = os.path.join(C.WORK, "preview")
GEN_VERSION = "nzb-2"

_TER = None
_ROAD = None


def terrain():
    global _TER
    if _TER is None:
        _TER = C.Terrain()
    return _TER


class RoadIndex:
    """Point-in-road test against game road corridors and real carriageways (local metres)."""

    def __init__(self):
        from shapely import STRtree
        from shapely.geometry import LineString, shape
        import shapely
        import numpy as np
        geoms = []
        with open(C.ROADS_ENG) as f:
            eng = json.load(f)
        for rd in eng["roads"]:
            pts = [(p[0] / 100.0, -p[1] / 100.0) for p in rd["points_cm"]]
            if len(pts) < 2:
                continue
            if rd.get("closed_loop"):
                pts = pts + [pts[0]]
            geoms.append(LineString(pts).buffer(float(rd.get("width_cm", 760.0)) / 200.0 + 0.3, cap_style="flat"))
        path = os.path.join(C.QLDC, "carriageways_game.geojson")
        if os.path.exists(path):
            with open(path) as f:
                for ft in json.load(f)["features"]:
                    g = ft["geometry"]
                    if not g:
                        continue
                    sg = shapely.transform(shape(g), lambda a: np.column_stack([a[:, 0] / 100.0, -a[:, 1] / 100.0]))
                    geoms.append(sg.buffer(float(ft["properties"].get("cway_width") or 6.0) * 0.5, cap_style="flat"))
        self.geoms = geoms
        self.tree = STRtree(geoms)
        self._pt = shapely.points

    def hit(self, x, y):
        p = self._pt(x, y)
        return len(self.tree.query(p, predicate="intersects")) > 0

    def set_footprints(self, recs):
        from shapely import STRtree
        from shapely.geometry import Polygon
        self.fp = [Polygon(r["poly"]) for r in recs]
        self.fp_ids = [r["id"] for r in recs]
        self.fptree = STRtree(self.fp)

    def area_free(self, pts, own_id):
        """True when the polygon pts touches no road and no other building footprint."""
        from shapely.geometry import Polygon
        pg = Polygon(pts)
        if not pg.is_valid or pg.area < 1e-6:
            return False
        if len(self.tree.query(pg, predicate="intersects")):
            return False
        if hasattr(self, "fptree"):
            for i in self.fptree.query(pg.buffer(0.3), predicate="intersects"):
                if self.fp_ids[i] != own_id:
                    return False
        return True


def road_index():
    global _ROAD
    if _ROAD is None:
        _ROAD = RoadIndex()
    return _ROAD


def configure_grid(cell_m=None, origin_cm=None):
    global CELL_CM, GRID_OX, GRID_OY
    try:
        with open(C.MANIFEST) as f:
            g = json.load(f)["streaming"]["grids"][GRID_NAME]
        CELL_CM = float(g["cell_cm"])
        GRID_OX, GRID_OY = float(g["origin_cm"][0]), float(g["origin_cm"][1])
    except Exception:
        pass
    if cell_m:
        CELL_CM = float(cell_m) * 100.0
    if origin_cm:
        GRID_OX, GRID_OY = float(origin_cm[0]), float(origin_cm[1])


def cell_of_xy(x_cm, y_cm):
    return (int(math.floor((x_cm - GRID_OX) / CELL_CM)), int(math.floor((y_cm - GRID_OY) / CELL_CM)))


def tile_key(r):
    return cell_of_xy(r["cx"] * 100.0, -r["cy"] * 100.0)


def cell_bounds_m(key):
    """(E0, N0, E1, N1) local metres of a cell."""
    ix, iy = key
    x0, y0 = GRID_OX + ix * CELL_CM, GRID_OY + iy * CELL_CM
    return x0 / 100.0, -(y0 + CELL_CM) / 100.0, (x0 + CELL_CM) / 100.0, -y0 / 100.0


def tile_centre(key):
    ix, iy = key
    return (GRID_OX + (ix + 0.5) * CELL_CM) / 100.0, -(GRID_OY + (iy + 0.5) * CELL_CM) / 100.0


def cell_name(key):
    ix, iy = key
    return f"x{ix}_y{iy}".replace("-", "m")


def build_set(recs, mb, mbc=None, mbp=None):
    ter = terrain()
    rd = road_index()
    metas, fails = [], []
    for r in recs:
        try:
            b = Building(r, ter, mb, road_hit=rd.hit, mbc=mbc, mbp=mbp, area_free=rd.area_free)
            m = b.build()
            metas.append(m)
        except Exception as ex:  # keep going; report
            fails.append({"id": r["id"], "type": r.get("type"), "error": f"{type(ex).__name__}: {ex}", "trace": traceback.format_exc()[-600:]})
        mb.flush()
        if mbc is not None:
            mbc.flush()
        if mbp is not None:
            mbp.flush()
    return metas, fails


def do_tile(args):
    """One streaming cell -> one .glb with every actor mesh of the cell: the cell mesh of its ordinary buildings and
    one mesh per large building, each with its collision proxy (SM_NZBC_) and HLOD proxy (SM_NZBP_).
    Returns one result per actor."""
    key, small, bigs, grid = args
    configure_grid(grid[0], grid[1])
    t0 = time.time()
    cname = f"SM_NZB_{cell_name(key)}"
    groups = []
    if small:
        groups.append((cname, tile_centre(key), small, False))
    for r in bigs:
        groups.append((f"{cname}_b{r['id']}", (r["cx"], r["cy"]), [r], True))
    named, results, metas, fails = [], [], [], []
    for name, (oe, on), recs, big in groups:
        mb, mbc, mbp = MeshBuilder(oe, on), MeshBuilder(oe, on), MeshBuilder(oe, on)
        m, f = build_set(recs, mb, mbc, mbp)
        metas += m
        fails += f
        if mb.tris == 0:
            continue
        cn, pn = name.replace("SM_NZB_", "SM_NZBC_"), name.replace("SM_NZB_", "SM_NZBP_")
        named += [(name, mb), (cn, mbc), (pn, mbp)]
        results.append({"key": key, "big": big, "name": name, "col_name": cn, "proxy_name": pn,
                        "origin_cm": [oe * 100.0, -on * 100.0, 0.0], "count": len(m), "tris": mb.tris, "proxy_tris": mbp.tris})
    path = os.path.join(TILE_DIR, cname + ".glb")
    ok = write_glb_multi(path, named) if named else False
    # kit placements of this cell, in UE world cm / degrees (part +X along the wall, -Y local out of the wall)
    kit = []
    for m_ in metas:
        for k in m_.get("kit", []):
            kit.append({"part": k["part"], "colour": k["colour"], "rgb": [round(c, 3) for c in k["rgb"]],
                        "loc": [round(k["pos"][0] * 100.0, 1), round(-k["pos"][1] * 100.0, 1), round(k["pos"][2] * 100.0, 1)],
                        "yaw": round(-k["yaw_en"], 2)})
    kpath = os.path.join(TILE_DIR, cname + "_kit.json")
    with open(kpath, "w") as f:
        json.dump(kit, f, separators=(",", ":"))
    h = hashlib.sha1(open(path, "rb").read()).hexdigest()[:16] if ok else None
    for res in results:
        res.update({"path": path if ok else None, "kit_path": kpath, "hash": h, "secs": round(time.time() - t0, 1)})
    return results, metas, fails


def _cm(e, n, z=None):
    out = [round(e * 100.0, 1), round(-n * 100.0, 1)]
    if z is not None:
        out.append(round(z * 100.0, 1))
    return out


def _dir_cm(v):
    """local (E, N) unit vector -> UE (X, Y) and Unreal yaw (deg, 0 = +X east, 90 = +Y south)."""
    x, y = v[0], -v[1]
    return [round(x, 4), round(y, 4)], round(math.degrees(math.atan2(y, x)), 1)


def write_access(metas, byid, path):
    """building_access.json for the lots step: per building, UE world cm.

    {"frame": ..., "buildings": {id: {
        "osm_id", "parcel_id", "type",
        "footprint_cm": [[x, y], ...],                  # exact walls, CCW seen from above in E/N
        "floor_z_cm":  finished floor level of the ground storey,
        "eave_z_cm", "ridge_z_cm",
        "frontage": {"edge": i, "p0_cm": [x, y], "p1_cm": [x, y], "normal": [x, y], "yaw": deg, "road": name, "road_pt_cm": [x, y]},
        "entrance": {"pos_cm": [x, y, z_threshold], "normal": [x, y], "yaw": deg, "edge": i} | null,
        "garage_doors": [{"pos_cm": [x, y, z_bottom], "width_cm": w, "normal": [x, y], "yaw": deg, "edge": i}],
        "deck_edge": i | null}}}
    """
    out = {}
    for m in metas:
        r = byid[m["id"]]
        poly = r["poly"]
        fe = m.get("frontage_edge")
        fr = None
        if fe is not None:
            p0, p1 = poly[fe], poly[(fe + 1) % len(poly)]
            nrm, yaw = _dir_cm(m.get("frontage_normal", [0, 1]))
            fr = {"edge": fe, "p0_cm": _cm(*p0), "p1_cm": _cm(*p1), "normal": nrm, "yaw": yaw, "road": r.get("front_road"),
                  "road_pt_cm": _cm(*r["front_pt"]) if r.get("front_pt") else None}
        ent = None
        if m.get("entrance"):
            en = m["entrance"]
            nrm, yaw = _dir_cm(en["normal"])
            ent = {"pos_cm": _cm(*en["pos"]), "normal": nrm, "yaw": yaw, "edge": en["edge"]}
        gds = []
        for g in m.get("garage_doors", []):
            nrm, yaw = _dir_cm(g["normal"])
            gds.append({"pos_cm": _cm(*g["pos"]), "width_cm": round(g["width"] * 100.0, 1), "normal": nrm, "yaw": yaw, "edge": g["edge"]})
        out[m["id"]] = {
            "osm_id": r.get("osm_id"), "parcel_id": (r.get("lot") or {}).get("pid"), "type": m["type"],
            "footprint_cm": [_cm(*p) for p in poly],
            "floor_z_cm": round(m["floor_z"] * 100.0, 1), "eave_z_cm": round(m["eave_z"] * 100.0, 1), "ridge_z_cm": round(m["ridge_z"] * 100.0, 1),
            "frontage": fr, "entrance": ent, "garage_doors": gds, "deck_edge": m.get("deck_edge"),
        }
    with open(path, "w") as f:
        json.dump({"frame": "Unreal world cm (X east, Y south, Z up); yaw degrees, 0 = +X, 90 = +Y; normals point out of the building",
                   "generator": "scripts/generate_nz_buildings.py", "count": len(out), "buildings": out}, f, separators=(",", ":"))


def load_records():
    with open(os.path.join(C.WORK, "records.json")) as f:
        d = json.load(f)
    road_index().set_footprints(d["records"])
    return d


def preview(ids, radius=80.0, ground=95.0):
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    d = load_records()
    recs = d["records"]
    byid = {r["id"]: r for r in recs}
    ter = terrain()
    out = []
    for pid in ids:
        r = byid.get(pid)
        if r is None:
            print("no record", pid)
            continue
        near = [q for q in recs if abs(q["cx"] - r["cx"]) < radius and abs(q["cy"] - r["cy"]) < radius]
        mb = MeshBuilder(r["cx"], r["cy"])
        metas, fails = build_set(near, mb)
        for f in fails:
            print("FAIL", f["id"], f["error"])
            print(f["trace"])
        # ground patch (game landscape) for context
        g = MeshBuilder(r["cx"], r["cy"])
        step = 1.0
        n = int(ground / step)
        import numpy as np
        xs = r["cx"] + (np.arange(-n, n + 1) * step)
        ys = r["cy"] + (np.arange(-n, n + 1) * step)
        X, Y = np.meshgrid(xs, ys)
        Z = ter.z(X, Y)
        rd = road_index()
        for i in range(2 * n):
            for j in range(2 * n):
                a = (X[i, j], Y[i, j], Z[i, j])
                b = (X[i, j + 1], Y[i, j + 1], Z[i, j + 1])
                c = (X[i + 1, j + 1], Y[i + 1, j + 1], Z[i + 1, j + 1])
                dd = (X[i + 1, j], Y[i + 1, j], Z[i + 1, j])
                road = rd.hit((a[0] + c[0]) * 0.5, (a[1] + c[1]) * 0.5)
                col = (0.12, 0.12, 0.12, 1.0) if road else (0.30, 0.38, 0.18, 0.0)
                g.poly("roof_membrane" if road else "foundation", [a, b, c, dd], [(a[0], a[1]), (b[0], b[1]), (c[0], c[1]), (dd[0], dd[1])], color=col)
        g.flush()
        path = os.path.join(PREVIEW_DIR, f"bld_{pid}.glb")
        mb.write_glb(path, f"bld_{pid}")
        gpath = os.path.join(PREVIEW_DIR, f"ground_{pid}.glb")
        g.write_glb(gpath, f"ground_{pid}")
        meta = next((m for m in metas if m["id"] == pid), {})
        # cameras: 5 m and 20 m from the frontage, driver eye height
        fe = meta.get("frontage_edge")
        poly = r["poly"]
        if fe is not None:
            p0, p1 = poly[fe], poly[(fe + 1) % len(poly)]
        else:
            p0, p1 = poly[0], poly[1]
        mx, my = (p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2
        L = math.hypot(p1[0] - p0[0], p1[1] - p0[1]) or 1
        dx, dy = (p1[0] - p0[0]) / L, (p1[1] - p0[1]) / L
        nx, ny = dy, -dx
        # street cameras: on the line from the facade to the road, at driver eye height, looking at the building
        fp = r.get("front_pt")
        fd = float(r.get("front_dist") or 6.0)
        if fp:
            vx, vy = fp[0] - mx, fp[1] - my
            vl = math.hypot(vx, vy)
            if vl > 0.5:
                nx, ny = vx / vl, vy / vl
        ax, ay = -ny, nx  # along the street
        from shapely.geometry import Point
        fps = road_index()
        cams = {}
        for tag, dist, side in (("5m", max(5.0, min(fd + 2.0, 9.0)), 3.0), ("20m", max(8.0, fd + 3.0), 17.0)):
            cxp, cyp = mx + nx * dist + ax * side, my + ny * dist + ay * side
            for dd in (dist, dist + 2, dist + 4, dist - 2, dist + 7):
                found = False
                for sd in (side, side * 0.5, -side, -side * 0.5, 0.0):
                    qx, qy = mx + nx * dd + ax * sd, my + ny * dd + ay * sd
                    if not len(fps.fptree.query(Point(qx, qy).buffer(2.0), predicate="intersects")):
                        cxp, cyp, found = qx, qy, True
                        break
                if found:
                    break
            if not found:
                # ring search around the building for the first open spot at street-ish distance
                ext = max(math.hypot(p[0] - r["cx"], p[1] - r["cy"]) for p in poly)
                for rad in (ext + dist * 0.5, ext + dist, ext + dist * 1.5):
                    for k in range(24):
                        ang = 2 * math.pi * k / 24
                        qx, qy = r["cx"] + math.cos(ang) * rad, r["cy"] + math.sin(ang) * rad
                        if not len(fps.fptree.query(Point(qx, qy).buffer(2.0), predicate="intersects")):
                            cxp, cyp, found = qx, qy, True
                            break
                    if found:
                        break
            cz = float(ter.z(cxp, cyp)) + 1.15
            tz = meta.get("floor_z", cz) + 1.8
            cams[tag] = {"pos": [cxp - r["cx"], cyp - r["cy"], cz], "target": [mx - r["cx"], my - r["cy"], tz]}
        kit = []
        for m_ in metas:
            for k in m_.get("kit", []):
                kit.append(dict(k, pos=[k["pos"][0] - r["cx"], k["pos"][1] - r["cy"], k["pos"][2]]))
        out.append({"kit": kit, "id": pid, "type": r["type"], "suburb": r.get("suburb"), "zone": r.get("zone"), "glb": path, "ground": gpath,
                    "cams": cams, "meta": meta, "tris": mb.tris, "near": len(near)})
        print(pid, r["type"], r.get("suburb"), "near", len(near), "tris", mb.tris)
    with open(os.path.join(PREVIEW_DIR, "preview_set.json"), "w") as f:
        json.dump(out, f, indent=1)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", nargs="*")
    ap.add_argument("--tiles", default="")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--bbox", default="", help="E0,N0,E1,N1 local metres: only buildings inside")
    ap.add_argument("--cell-size", type=float, default=None, help="streaming cell size in metres")
    ap.add_argument("--out", default="", help="write tiles + manifests here instead of the game (tests)")
    ap.add_argument("--grid-origin-cm", default="", help="UE X,Y (cm) of the cell grid origin (NW corner)")
    a = ap.parse_args()
    origin = [float(v) for v in a.grid_origin_cm.split(",")] if a.grid_origin_cm else None
    configure_grid(a.cell_size, origin)
    grid = (CELL_CM / 100.0, [GRID_OX, GRID_OY])
    if a.preview:
        preview(a.preview)
        return
    global TILE_DIR
    man_dir = C.NZDATA
    if a.out:
        TILE_DIR = os.path.join(os.path.abspath(a.out), "tiles")
        man_dir = a.out
    os.makedirs(TILE_DIR, exist_ok=True)
    d = load_records()
    recs = d["records"]
    if a.bbox:
        e0, n0, e1, n1 = [float(v) for v in a.bbox.split(",")]
        recs = [r for r in recs if e0 <= r["cx"] <= e1 and n0 <= r["cy"] <= n1]
    # footprints built individually by the landmarks agent are left out here
    lm_path = os.path.join(C.NZDATA, "landmark_buildings.json")
    skipped = []
    if os.path.exists(lm_path):
        with open(lm_path) as f:
            lm = json.load(f)
        items = lm.get("buildings", lm) if isinstance(lm, dict) else lm
        ids = set(str(k) for k in (items.keys() if isinstance(items, dict) else
                                   [(it.get("id") if isinstance(it, dict) else it) for it in items]))
        skipped = [r["id"] for r in recs if r["id"] in ids]
        recs = [r for r in recs if r["id"] not in ids]
        print(f"skipping {len(skipped)} landmark footprints listed in landmark_buildings.json", flush=True)
    tiles = collections.defaultdict(list)
    bigs = []
    for r in recs:
        k = tile_key(r)
        e0, n0, e1, n1 = cell_bounds_m(k)
        xs = [p[0] for p in r["poly"]]
        ys = [p[1] for p in r["poly"]]
        over = max(e0 - min(xs), max(xs) - e1, n0 - min(ys), max(ys) - n1)
        if over > BIG_OVERHANG_M:
            bigs.append((k, [r]))
        else:
            tiles[k].append(r)
    keys = sorted(tiles)
    if a.tiles:
        want = set(a.tiles.split(","))
        keys = [k for k in keys if cell_name(k) in want]
        bigs = [b for b in bigs if cell_name(b[0]) in want]
    print(f"{len(recs)} buildings in {len(keys)} cells + {len(bigs)} large buildings with their own mesh "
          f"(cell {CELL_CM / 100:.0f} m, origin {GRID_OX:.0f},{GRID_OY:.0f} cm)", flush=True)
    t0 = time.time()
    results, metas, fails = [], [], []
    bigby = collections.defaultdict(list)
    for k, rs in bigs:
        bigby[k] += rs
    allkeys = sorted(set(keys) | set(bigby))
    jobs = [(k, tiles.get(k, []), bigby.get(k, []), grid) for k in allkeys]
    # biggest tiles first for load balance
    jobs.sort(key=lambda j: -(len(j[1]) + len(j[2])))
    if a.workers > 1:
        import multiprocessing as mp
        ctx = mp.get_context("fork")
        with ctx.Pool(a.workers, maxtasksperchild=4) as pool:
            for rr, m, f in pool.imap_unordered(do_tile, jobs):
                results += rr
                res = rr[0] if rr else {"name": "-", "count": 0, "tris": 0, "secs": 0}
                metas += m
                fails += f
                print(f"  {res['name']}: {res['count']} bldgs, {res['tris']:,} tris, {res['secs']}s  [{len(results)}/{len(jobs)}  {time.time() - t0:.0f}s]", flush=True)
    else:
        for j in jobs:
            rr, m, f = do_tile(j)
            results += rr
            res = rr[0] if rr else {"name": "-", "count": 0, "tris": 0, "secs": 0}
            metas += m
            fails += f
            print(f"  {res['name']}: {res['count']} bldgs, {res['tris']:,} tris, {res['secs']}s", flush=True)
    if a.tiles or a.bbox:
        # partial run: merge into the existing manifests
        old = {}
        p = os.path.join(man_dir, "buildings_tiles.json")
        if os.path.exists(p):
            try:
                for t in json.load(open(p)):
                    if "glb_path" in t:
                        old[t["mesh_name"]] = t
            except Exception:
                pass
        for res in results:
            old.pop(res["name"], None)
        tiles_out = list(old.values())
    else:
        tiles_out = []
    for res in sorted(results, key=lambda q: q["name"]):
        if res["path"]:
            tiles_out.append({"mesh_name": res["name"], "cell": list(res["key"]), "cell_key": f"{GRID_NAME}_x{res['key'][0]}_y{res['key'][1]}",
                              "grid": GRID_NAME, "single_building": res["big"], "cell_size_cm": grid[0] * 100.0, "grid_origin_cm": grid[1],
                              "glb_path": res["path"], "col_mesh": res["col_name"], "proxy_mesh": res["proxy_name"],
                              "proxy_triangles": res["proxy_tris"], "origin_cm": res["origin_cm"], "kit_path": res.get("kit_path"),
                              "building_count": res["count"], "triangles": res["tris"], "hash": res["hash"], "gen": GEN_VERSION})
    with open(os.path.join(man_dir, "buildings_tiles.json"), "w") as f:
        json.dump(tiles_out, f, indent=0)
    # building centres (HUD map, foliage exclusion) and lot metadata
    byid = {r["id"]: r for r in recs}
    if not (a.tiles or a.bbox):
        excl = []
        for m in metas:
            r = byid[m["id"]]
            excl.append([round(r["cx"] * 100.0, 1), round(-r["cy"] * 100.0, 1), round(m["floor_z"] * 100.0, 1)])
        with open(os.path.join(man_dir, "buildings_excl.json"), "w") as f:
            json.dump(excl, f, separators=(",", ":"))
        write_access(metas, byid, os.path.join(man_dir, "building_access.json"))
        with open(os.path.join(man_dir, "buildings_meta.json"), "w") as f:
            json.dump({"frame": "local metres: E = X/100, N = -Y/100, z = Z/100", "buildings": metas}, f, separators=(",", ":"))
    tot = sum(r["tris"] for r in results)
    rep = {
        "buildings_in_map": len(recs), "built": len(metas), "failed": len(fails), "tiles": len(results), "triangles": tot,
        "by_type": dict(collections.Counter(m["type"] for m in metas).most_common()),
        "by_suburb": dict(collections.Counter((byid[m["id"]].get("suburb") or "rural/unnamed") for m in metas).most_common()),
        "failures": fails[:200],
        "road_overlaps": [{"id": r["id"], "carriageway_m2": r.get("ovl_carriageway_m2"), "game_road_m2": r.get("ovl_game_road_m2"),
                           "E": r["cx"], "N": r["cy"], "suburb": r.get("suburb")} for r in recs if r.get("ovl_carriageway_m2") or r.get("ovl_game_road_m2")],
        "landmarks_skipped": skipped,
        "not_in_lidar": {"count": sum(1 for r in recs if r.get("not_in_lidar")),
                         "by_suburb": dict(collections.Counter((r.get("suburb") or "rural/unnamed") for r in recs if r.get("not_in_lidar")).most_common()),
                         "ids": [r["id"] for r in recs if r.get("not_in_lidar")]},
        "height_source": dict(collections.Counter(r.get("h_src") for r in recs).most_common()),
        "roof_form": dict(collections.Counter(r.get("FORM") for r in recs).most_common()),
        "secs": round(time.time() - t0, 1),
    }
    with open(os.path.join(man_dir if a.out else C.WORK, "report.json" if not (a.tiles or a.bbox) else "report_partial.json"), "w") as f:
        json.dump(rep, f, indent=1)
    print(f"built {len(metas)}  failed {len(fails)}  triangles {tot:,}  in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
