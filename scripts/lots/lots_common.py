"""NZ-Drive lots and street dressing: shared readers and helpers (lots agent).

Every position this pipeline uses is read through the functions here, so a corrected or regenerated input
(parcels, roads, buildings, hedges, terrain) drops in without touching the plan code.

Frames
  * Unreal world cm (X east, Y south) for everything published to the game (NZData/*.json).
  * Plan geometry is held in METRES of the same frame (x_m = X_cm / 100, y_m = Y_cm / 100) so shapely
    tolerances read naturally. `cm()` / `m()` convert.
Inputs (all optional except parcels; missing files degrade to rules, never crash):
  data/real/towns/parcel_facts.geojson           title lots with imagery facts (lawn, driveway, boundary type)
  data/real/vectors/qldc/parcels_all_game.geojson   all parcels (large rural lots missing from parcel_facts)
  data/real/corridor/parcel_frontages.geojson    road-frontage edge per parcel
  data/real/vectors/qldc/addresses_game.geojson  address points
  NZData/building_access.json (buildings agent; preferred) else data/work/buildings/records.json
  NZData/road_edges.json, NZData/road_corridor.geojson (roads agent)
  hedges: NZData/vegetation hedge lines if published, else data/real/vegetation/hedges_shelterbelts.geojson +
          council + OSM hedges
  terrain: data/real/terrain/terrain_base_2m.npy (vertex grid, memory-mapped), 1 m LiDAR DEM for wall evidence
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
NZDATA = REPO / "ue5/NZDrive/Content/NZData"
REAL = REPO / "data/real"
WORK = REPO / "data/work/lots"
OUT_DIR = NZDATA / "lots"
sys.path.insert(0, str(REPO / "ue5/NZDrive/Content/Python"))
import nz_streaming as S  # noqa: E402  (pure-geometry part works offline)

MAP_EXT_CM = (-944692.56, -612257.184, 944692.56, 612257.184)


def latlon_to_m(lat, lon):
    """The one place the lots pipeline converts geographic coordinates (previews only; every data product is read
    already in the game frame). Uses the project's frame module (scripts/nz_frame.py, frame v2) when present, else
    the current spherical equirectangular game frame."""
    try:
        sys.path.insert(0, str(REPO / "scripts"))
        import nz_frame  # noqa: F401
        for fn in ("latlon_to_game_cm", "ll_to_game_cm", "to_game_cm"):
            if hasattr(nz_frame, fn):
                x, y = getattr(nz_frame, fn)(lat, lon)[:2]
                return x / 100.0, y / 100.0
    except Exception:
        pass
    x = math.radians(lon - 168.772) * 6378137 * math.cos(math.radians(-44.993))
    y = -math.radians(lat - (-44.993)) * 6378137
    return x, y


def mem():
    try:
        st = open("/proc/self/status").read()
        g = {l.split(":")[0]: l.split(":")[1].strip() for l in st.splitlines() if ":" in l}
        return f"rss {int(g['VmRSS'].split()[0]) / 1048576:.2f} GB (anon {int(g['RssAnon'].split()[0]) / 1048576:.2f}, peak {int(g['VmHWM'].split()[0]) / 1048576:.2f})"
    except Exception:
        return ""


def log(*a):
    import time
    print(time.strftime("%H:%M:%S"), *a, mem(), flush=True)


def cm(v):
    return round(float(v) * 100.0, 1)


def rng_for(*keys):
    """Deterministic RNG from any keys (ids), so re-runs give identical lots."""
    h = hashlib.sha1("|".join(str(k) for k in keys).encode()).digest()
    return np.random.default_rng(int.from_bytes(h[:8], "little"))


def hfrac(*keys):
    h = hashlib.sha1("|".join(str(k) for k in keys).encode()).digest()
    return int.from_bytes(h[:4], "little") / 2 ** 32


def _gj(path):
    with open(path) as f:
        return json.load(f)["features"]


def _to_m(coords):
    return [(c[0] / 100.0, c[1] / 100.0) for c in coords]


def _geom_m(g):
    """GeoJSON geometry in Unreal cm -> shapely geometry in metres."""
    from shapely.geometry import shape
    from shapely import affinity
    s = shape(g)
    return affinity.scale(s, 0.01, 0.01, origin=(0, 0))


# ------------------------------------------------------------------------------------------- parcels
def read_parcels():
    """{parcel_id: dict(geom (m), props, source)} for every title lot with facts (parcel_facts)."""
    out = {}
    for f in _gj(REAL / "towns/parcel_facts.geojson"):
        p = f["properties"]
        g = _geom_m(f["geometry"])
        if not g.is_valid:
            g = g.buffer(0)
        out[int(p["parcel_id"])] = {"geom": g, "props": p, "source": "parcel_facts"}
    return out


def read_parcels_all_index():
    """STRtree over primary parcels_all (for lots not in parcel_facts, e.g. > 2 ha farms)."""
    from shapely.strtree import STRtree
    geoms, props = [], []
    for f in _gj(REAL / "vectors/qldc/parcels_all_game.geojson"):
        p = f["properties"]
        if p.get("topology_type") != "Primary" or not f.get("geometry"):
            continue
        if (p.get("parcel_intent") or "") in ("Road", "Hydro", "Railway"):
            continue
        g = _geom_m(f["geometry"])
        if not g.is_valid:
            g = g.buffer(0)
        geoms.append(g)
        props.append(p)
    return STRtree(geoms), geoms, props


def read_frontages():
    """{parcel_id: [LineString (m), ...]} + attributes."""
    out = {}
    for f in _gj(REAL / "corridor/parcel_frontages.geojson"):
        p = f["properties"]
        out.setdefault(int(p["parcel_id"]), []).append((_geom_m(f["geometry"]), p))
    return out


def read_addresses():
    """[(x_m, y_m, full_address, road_name, number)]"""
    out = []
    for f in _gj(REAL / "vectors/qldc/addresses_game.geojson"):
        p = f["properties"]
        if (p.get("address_lifecycle") or "Current") != "Current":
            continue
        x, y = f["geometry"]["coordinates"][:2]
        out.append((x / 100.0, y / 100.0, p.get("full_address"), p.get("full_road_name"), p.get("full_address_number")))
    return out


# ------------------------------------------------------------------------------------------- buildings
RESIDENTIAL = {"house_classic", "house_modern", "house_hillside", "cottage", "townhouse", "farm_house", "apartment"}
FARM = {"woolshed", "hay_barn", "implement_shed"}
OUTBUILDING = {"garage", "shed"}


def read_buildings():
    """[dict(id, type, poly (m), floor_z (m or None), entrance, garage_doors, frontage, parcel_id, zone, suburb,
    era, osm_id, source)]  from building_access.json (buildings agent) when published, else records.json."""
    acc = NZDATA / "building_access.json"
    rec_path = REPO / "data/work/buildings/records.json"
    recs = {}
    if rec_path.exists():
        with open(rec_path) as f:
            for r in json.load(f)["records"]:
                recs[str(r["id"])] = r
    out = []
    if acc.exists():
        with open(acc) as f:
            A = json.load(f)
        for bid, b in A["buildings"].items():
            r = recs.get(str(bid)) or {}
            ent = b.get("entrance")
            out.append({
                "id": str(bid), "type": b.get("type") or r.get("type"),
                "poly": [(p[0] / 100.0, p[1] / 100.0) for p in b["footprint_cm"]],
                "floor_z": (b["floor_z_cm"] / 100.0) if b.get("floor_z_cm") is not None else None,
                "entrance": None if not ent else {"pos": (ent["pos_cm"][0] / 100.0, ent["pos_cm"][1] / 100.0, ent["pos_cm"][2] / 100.0),
                                                  "normal": tuple(ent["normal"])},
                "garage_doors": [{"pos": (g["pos_cm"][0] / 100.0, g["pos_cm"][1] / 100.0, g["pos_cm"][2] / 100.0),
                                  "width": g["width_cm"] / 100.0, "normal": tuple(g["normal"])} for g in b.get("garage_doors") or []],
                "parcel_id": b.get("parcel_id"), "zone": r.get("zone"), "suburb": r.get("suburb"), "town": r.get("town"),
                "era": r.get("era"), "osm_id": b.get("osm_id"), "source": "building_access",
                "front_road": (b.get("frontage") or {}).get("road") or r.get("front_road"),
            })
        return out
    for bid, r in recs.items():
        out.append({
            # records.json polygons are local metres E = X/100, N = -Y/100
            "id": bid, "type": r["type"], "poly": [(p[0], -p[1]) for p in r["poly"]],
            "floor_z": None, "entrance": None, "garage_doors": [],
            "parcel_id": (r.get("lot") or {}).get("pid"), "zone": r.get("zone"), "suburb": r.get("suburb"),
            "town": r.get("town"), "era": r.get("era"), "osm_id": None, "source": "records",
            "garage_attached": (r.get("style") or {}).get("garage_attached"), "front_road": r.get("front_road"),
            "gz_min": (r.get("gz") or {}).get("min"), "gz_max": (r.get("gz") or {}).get("max"),
        })
    return out


# ------------------------------------------------------------------------------------------- roads
def read_road_edges():
    p = NZDATA / "road_edges.json"
    if not p.exists():
        return []
    with open(p) as f:
        return json.load(f)["roads"]


def read_road_corridor():
    """shapely (m) union-able list of corridor polygons [(geom, band, name)]"""
    p = NZDATA / "road_corridor.geojson"
    if not p.exists():
        return []
    out = []
    for f in _gj(p):
        g = _geom_m(f["geometry"])
        if not g.is_valid:
            g = g.buffer(0)
        out.append((g, f["properties"].get("band"), f["properties"].get("name")))
    return out


def read_osm_driveways():
    out = []
    for f in _gj(REAL / "corridor/osm_driveways_service.geojson"):
        if f["geometry"]["type"] == "LineString":
            out.append((_geom_m(f["geometry"]), f["properties"]))
    return out


# ------------------------------------------------------------------------------------------- hedges
def read_hedges():
    """[(LineString m, half_width_m, height_m, source)] from the vegetation agent's published lines if present,
    else the CHM-traced hedges + council + OSM hedges."""
    out = []
    pub = NZDATA / "vegetation_hedges.geojson"
    if pub.exists():
        for f in _gj(pub):
            p = f["properties"]
            out.append((_geom_m(f["geometry"]), 0.5 * float(p.get("width_m") or 1.5), float(p.get("height_m") or 2.0), "vegetation"))
        return out
    for f in _gj(REAL / "vegetation/hedges_shelterbelts.geojson"):
        p = f["properties"]
        w = float(p.get("width_median_m") or 2.0)
        out.append((_geom_m(f["geometry"]), 0.5 * min(w, 8.0), float(p.get("height_median_m") or 3.0), "chm_" + p["class"]))
    for f in _gj(REAL / "corridor/hedges_council.geojson"):
        g = _geom_m(f["geometry"])
        h = f["properties"].get("HEIGHTM")
        out.append((g, 0.75, float(h) if h not in (None, "None") else 1.5, "council"))
    for f in _gj(REAL / "corridor/osm_fences_walls_hedges.geojson"):
        if f["properties"].get("barrier") == "hedge" and f["geometry"]["type"] in ("LineString", "MultiLineString", "MultiPolygon"):
            g = _geom_m(f["geometry"])
            if g.geom_type == "MultiPolygon":
                g = g.boundary
            out.append((g, 0.75, 1.8, "osm"))
    return out


def read_civil_fence_posts():
    """Civil agent's rural road-reserve fence posts (x_m, y_m), so lot frontages do not double them."""
    p = NZDATA / "civil_roadside.json"
    if not p.exists():
        return np.zeros((0, 2))
    with open(p) as f:
        g = json.load(f)["groups"]
    pts = [(it[0] / 100.0, it[1] / 100.0) for it in g.get("SM_NZFencePost", []) if it[0] != "S"]
    return np.array(pts) if pts else np.zeros((0, 2))


# ------------------------------------------------------------------------------------------- terrain
class Terrain:
    """Bilinear sampler of the 2 m LiDAR terrain vertex grid (metres), memory-mapped."""

    def __init__(self):
        st = json.load(open(REAL / "terrain/terrain_base_stats.json"))
        self.sx = st["landscape_scale_x"] / 100.0
        self.sy = st["landscape_scale_y"] / 100.0
        self.x0 = st["extent_cm"][0] / 100.0
        self.y0 = st["extent_cm"][1] / 100.0
        # snapshot: the geography agent rewrites terrain_base_2m.npy in place; reading a memory map while it is
        # rewritten raises SIGBUS, so map a private copy refreshed when the source changes
        src = REAL / "terrain/terrain_base_2m.npy"
        snap = WORK / "cache/terrain_base_2m.npy"
        snap.parent.mkdir(parents=True, exist_ok=True)
        if not snap.exists() or snap.stat().st_mtime < src.stat().st_mtime:
            import shutil
            tmp = snap.with_suffix(".tmp")
            shutil.copyfile(src, tmp)
            os.replace(tmp, snap)
        self.snap = snap
        a = np.load(snap, mmap_mode="r")
        self.h, self.w = a.shape
        del a
        dem = REAL / "cache/lidar/lidar_dem_1m.npy"
        self.dem1_path = dem if dem.exists() else None
        self.dem1 = self.dem1_path

    # Each query maps the file and unmaps it again, so pages read at random do not pile up in this process's
    # resident set (the machine-wide memory rule: stay well under 2 GB resident without the heavy-job lock).

    def z(self, x, y):
        x = np.asarray(x, float)
        y = np.asarray(y, float)
        fi = np.clip((x - self.x0) / self.sx, 0, self.w - 1.001)
        fj = np.clip((y - self.y0) / self.sy, 0, self.h - 1.001)
        i0 = np.floor(fi).astype(int)
        j0 = np.floor(fj).astype(int)
        ti, tj = fi - i0, fj - j0
        a = np.load(self.snap, mmap_mode="r")
        z00 = a[j0, i0]
        z10 = a[j0, i0 + 1]
        z01 = a[j0 + 1, i0]
        z11 = a[j0 + 1, i0 + 1]
        out = (z00 * (1 - ti) * (1 - tj) + z10 * ti * (1 - tj) + z01 * (1 - ti) * tj + z11 * ti * tj).astype(float)
        del a
        return out

    def z1(self, x, y):
        """1 m LiDAR DEM (cell centres), NaN where missing; falls back to the 2 m grid."""
        if self.dem1 is None:
            return self.z(x, y)
        x = np.asarray(x, float)
        y = np.asarray(y, float)
        dx = 1889385.12 / 18894 / 100.0
        dy = 1224514.368 / 12245 / 100.0
        c = np.clip(np.round((x - self.x0) / dx - 0.5).astype(int), 0, 18893)
        r = np.clip(np.round((y - self.y0) / dy - 0.5).astype(int), 0, 12244)
        dem1 = np.load(self.dem1_path, mmap_mode="r")
        v = np.asarray(dem1[r, c], float)
        del dem1
        bad = ~np.isfinite(v)
        if bad.any():
            v[bad] = self.z(x[bad] if x.ndim else x, y[bad] if y.ndim else y)
        return v


# ------------------------------------------------------------------------------------------- neighbourhoods
NEW_SUBDIVISION_ZONES = {"Shotover Country Special Zone", "Quail Rise Zone", "Remarkables Park Zone", "Meadow Park Zone",
                         "Frankton Flats B", "Bendemeer Zone", "Arrowtown South", "Resort Zone"}
TOWN_CENTRE_ZONES = {"Queenstown Town Centre Zone", "Arrowtown Town Centre Zone", "Corner Shopping Centre Zone"}
BUSINESS_ZONES = {"Industrial A Zone", "Business Zone", "Airport Mixed Use Zone", "Frankton Flats Zone", "Rural Visitor Zone"}
LIFESTYLE_ZONES = {"Rural Residential Zone", "Rural Lifestyle Zone", "Ferry Hill Rural Residential Subzone",
                   "Deferred Rural Lifestyle Zone", "Deferred Rural Lifestyle Buffer Zone", "Gibbston Character Zone"}


def neighbourhood(zone, suburb, town, era, area_m2, btypes):
    """One of: qt_hill, qt_suburb, frankton, kelvin, new_sub, arrowtown_hist, arrowtown, arthurs_point,
    lifestyle, rural, town_centre, business."""
    zone = zone or ""
    suburb = suburb or ""
    if zone in TOWN_CENTRE_ZONES:
        return "town_centre"
    if zone in BUSINESS_ZONES and not (btypes & RESIDENTIAL):
        return "business"
    if zone == "Rural General Zone" or (btypes & FARM and area_m2 > 15000):
        return "rural" if (btypes & FARM or area_m2 > 20000 or not btypes & RESIDENTIAL) else "lifestyle"
    if zone in LIFESTYLE_ZONES or area_m2 > 4000:
        return "lifestyle"
    if zone == "Residential Arrowtown Historic Management Zone":
        return "arrowtown_hist"
    if suburb == "Arrowtown" or town == "Arrowtown":
        return "arrowtown"
    if zone in NEW_SUBDIVISION_ZONES or suburb in ("Lower Shotover", "Lake Hayes", "Kawarau Falls") or era == "new":
        return "new_sub"
    if suburb == "Arthurs Point":
        return "arthurs_point"
    if suburb == "Kelvin Heights":
        return "kelvin"
    if suburb == "Frankton":
        return "frankton"
    if suburb in ("Queenstown", "Queenstown Hill"):
        return "qt_hill"
    return "qt_suburb"


def cell_key_m(x_m, y_m):
    ix, iy = S.cell_of(x_m * 100.0, y_m * 100.0, "Main")
    return S.cell_key(ix, iy, "Main")


def split_m(points_m):
    """Cut a 2D/3D polyline (metres) at Main cell boundaries -> [(cellkey, [pts m])]."""
    pts = [(p[0] * 100.0, p[1] * 100.0, (p[2] * 100.0 if len(p) > 2 else 0.0)) for p in points_m]
    out = []
    for (ix, iy), ps in S.split_polyline(pts, "Main"):
        out.append((S.cell_key(ix, iy, "Main"), [(q[0] / 100.0, q[1] / 100.0, q[2] / 100.0) for q in ps]))
    return out
