"""Shared helpers for the geography pipeline (terrain audit, terrain build, water, far terrain).

Reuses scripts/real_data/common.py for the game frame (lat/lon <-> game cm, extent HX/HY, landscape encoding).
Game frame: X_cm east, Y_cm south, extent [-HX, HX] x [-HY, HY] (cm).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "real_data"))
import numpy as np  # noqa: E402

import common as C  # noqa: E402,F401
import os as _os
from common import (REPO, NZDATA, REAL, SX, SY, SZ, ORIGIN_Z, MANIFEST)  # noqa: E402,F401

# ---- THE game frame for every geography script (one switch point). Frame v2 (true-scale transverse Mercator,
# scripts/nz_frame.py) is used when NZ_FRAME=v2 or the manifest says so; until then the v54 frame from common.py.
FRAME = _os.environ.get("NZ_FRAME") or str((MANIFEST.get("frame") or {}).get("version", "v1"))
if FRAME == "v2":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import nz_frame as _F  # noqa: E402
    latlon_to_game_cm = _F.latlon_to_game_cm
    game_cm_to_latlon = _F.game_cm_to_latlon
    game_crs = _F.game_crs
else:
    from common import latlon_to_game_cm, game_cm_to_latlon, game_crs  # noqa: E402,F401

# extent from world size (grid-independent); identical to common.HX/HY for the v54 2017 grid
_EXT = MANIFEST.get("streaming", {}).get("map_extent_cm") or [-MANIFEST["world_width_m"] * 50.0, -MANIFEST["world_depth_m"] * 50.0]
HX = -float(_EXT[0])
HY = -float(_EXT[1])

WORK = REPO / "data/work/geography"
WORK.mkdir(parents=True, exist_ok=True)
TER = REAL / "terrain"
TER.mkdir(parents=True, exist_ok=True)
LID = REAL / "cache" / "lidar"
FAR = TER / "far"


def log(*a):
    import time
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ----------------------------------------------------------------------------- rasters
def lidar_1m():
    """(dem, src) memory-mapped, 18894 x 12245 game grid (cell centres), NaN = no data."""
    return (np.load(LID / "lidar_dem_1m.npy", mmap_mode="r"), np.load(LID / "lidar_src_1m.npy", mmap_mode="r"))


def lidar_dsm_1m():
    return np.load(LID / "lidar_dsm_1m.npy", mmap_mode="r")


def decode_u16(a, sz=SZ, oz=ORIGIN_Z):
    return ((oz + (np.asarray(a, np.float64) - 32768.0) * (sz / 128.0)) / 100.0).astype(np.float32)


def load_game_hm(name="Queenstown_Height_16bit.png"):
    from PIL import Image
    return decode_u16(np.array(Image.open(NZDATA / name)))


def sample_vertex_grid(hm, X_cm, Y_cm, sx=SX, sy=SY):
    """Bilinear sample of a landscape vertex grid (vertex (i,j) at -HX+i*sx, -HY+j*sy) at points (cm)."""
    from scipy.ndimage import map_coordinates
    fi = (np.asarray(X_cm) + HX) / sx
    fj = (np.asarray(Y_cm) + HY) / sy
    return map_coordinates(hm, [fj, fi], order=1, mode="nearest")


def sample_vertex_grid_rows(hm, X_cm, Y_cm, sx=SX, sy=SY):
    """Sample on the outer product grid Y (rows) x X (cols)."""
    from scipy.ndimage import map_coordinates
    fi = (np.asarray(X_cm) + HX) / sx
    fj = (np.asarray(Y_cm) + HY) / sy
    JJ, II = np.meshgrid(fj, fi, indexing="ij")
    return map_coordinates(hm, [JJ, II], order=1, mode="nearest")


def centres(W, H):
    dx, dy = 2 * HX / W, 2 * HY / H
    return -HX + (np.arange(W) + 0.5) * dx, -HY + (np.arange(H) + 0.5) * dy


def lidar_2m(force=False):
    """LiDAR DEM box-averaged to the 2 m audit grid (cell centres, 9447 x 6123), cached memmap; NaN = no data."""
    p = WORK / "lidar_2m.npy"
    if p.exists() and not force:
        return np.load(p, mmap_mode="r")
    dem1, _ = lidar_1m()
    H1, W1 = dem1.shape
    W, H = W1 // 2, H1 // 2
    out = np.lib.format.open_memmap(p, mode="w+", dtype=np.float32, shape=(H, W))
    for r0 in range(0, H, 256):
        r1 = min(H, r0 + 256)
        a = np.asarray(dem1[2 * r0:2 * r1, :2 * W], np.float32).reshape(r1 - r0, 2, W, 2)
        v = np.isfinite(a)
        s = np.where(v, a, 0).sum(axis=(1, 3))
        n = v.sum(axis=(1, 3))
        out[r0:r1] = np.where(n >= 3, s / np.maximum(n, 1), np.nan)
    out.flush()
    return np.load(p, mmap_mode="r")


def hillshade(z, cell_x, cell_y, az=315.0, alt=40.0, zf=1.0):
    gs, ge = np.gradient(z * zf, cell_y, cell_x)
    nx, ny = -ge, gs
    nrm = np.sqrt(nx * nx + ny * ny + 1.0)
    azr, altr = np.radians(az), np.radians(alt)
    lx, ly, lz = np.sin(azr) * np.cos(altr), np.cos(azr) * np.cos(altr), np.sin(altr)
    return np.clip((nx * lx + ny * ly + lz) / nrm, 0, 1)


# ----------------------------------------------------------------------------- vectors
def _conv_game(c):
    if c and isinstance(c[0], (int, float)):
        return (c[0], c[1])
    return [_conv_game(cc) for cc in c]


def osm_features():
    return json.loads((REAL / "vectors/osm/osm_features_game.geojson").read_text())["features"]


def water_polygons():
    """List of dicts {name, kind, geom (shapely, game cm), source} for every water area in the extent."""
    from shapely.geometry import shape
    from shapely.validation import make_valid
    out = []
    for ft in osm_features():
        p = ft["properties"]
        if p.get("osm_kind") != "area":
            continue
        if not (p.get("natural") == "water" or "water" in p or p.get("waterway") == "riverbank"
                or p.get("landuse") == "reservoir"):
            continue
        g = make_valid(shape(ft["geometry"]))
        if g.is_empty:
            continue
        kind = p.get("water") or ("riverbank" if p.get("waterway") == "riverbank" else "water")
        out.append({"name": p.get("name"), "kind": kind, "geom": g, "source": f"OSM {p.get('osm_type')}/{p.get('osm_id')}"})
    return out


def waterway_lines():
    from shapely.geometry import shape
    out = []
    for ft in osm_features():
        p = ft["properties"]
        if "waterway" in p and ft["geometry"]["type"] in ("LineString", "MultiLineString"):
            out.append({"name": p.get("name"), "kind": p["waterway"], "geom": shape(ft["geometry"]),
                        "source": f"OSM {p.get('osm_type')}/{p.get('osm_id')}"})
    return out


def qldc(name):
    return json.loads((REAL / f"vectors/qldc/{name}_game.geojson").read_text())["features"]


def road_formation_mask(shape, transform, buffer_cm=200.0, exclude_bridges=False):
    """Boolean raster of every road formation band (seal, shoulder, kerb, berm, footpath) from road_corridor.geojson,
    grown by buffer_cm. With exclude_bridges, bridge decks (road_edges.json bridges[]) are removed (water under them)."""
    from rasterio.features import rasterize
    from shapely.geometry import shape as shp, LineString
    feats = json.loads((NZDATA / "road_corridor.geojson").read_text())["features"]
    geoms = [shp(f["geometry"]).buffer(buffer_cm) for f in feats if f["properties"].get("band") != "no_growth_union"]
    m = rasterize([(g, 1) for g in geoms], out_shape=shape, transform=transform, fill=0, dtype="uint8").astype(bool)
    if exclude_bridges:
        br = json.loads((NZDATA / "road_edges.json").read_text()).get("bridges", [])
        bg = [LineString([(p[0], p[1]) for p in b["deck_alignment"]]).buffer(b.get("carriageway_width_cm", 800) / 2 + 300, cap_style=2) for b in br]
        if bg:
            m &= ~rasterize([(g, 1) for g in bg], out_shape=shape, transform=transform, fill=0, dtype="uint8").astype(bool)
    return m
