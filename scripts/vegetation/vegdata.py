"""Data access for the vegetation / ground-cover pipeline (offline, numpy; no Unreal).

Every position the vegetation pipeline uses is read through this module, so a corrected product (trees table,
land cover, terrain) drops in without touching the generators.

Frame (data/real/MANIFEST.md section 0): Unreal cm, +X east, +Y south, extent [-HX, HX] x [-HY, HY].
Rasters are north-up, row = +Y, col = +X, covering exactly the extent; pixel centres at (col + 0.5) * d.
The landscape heightmap is a vertex grid: vertex (i, j) at X = -HX + i * sx, Y = -HY + j * sy.

Memory: every loader is <= ~250 MB; large rasters are memory-mapped where possible.
"""
from __future__ import annotations

import csv
import json
import math
import os
from functools import lru_cache
from pathlib import Path

import numpy as np

REPO = Path("/home/buzzkill/Projects/nz-drive")
NZDATA = REPO / "ue5/NZDrive/Content/NZData"
REAL = REPO / "data/real"
WORK = REPO / "data/work/vegetation"
WORK.mkdir(parents=True, exist_ok=True)

HX = 944692.56
HY = 612257.184
EXTENT = (-HX, -HY, HX, HY)

LC_NAMES = {
    0: "none", 1: "grazed_pasture", 2: "lawn_sports_turf", 3: "tussock_dry_grassland", 4: "scrub",
    5: "conifer_forest", 6: "broadleaf_willow", 7: "bare_rock", 8: "scree", 9: "gravel_riverbed_beach",
    10: "water", 11: "snow", 12: "sealed_surface", 13: "building",
}
LC = {v: k for k, v in LC_NAMES.items()}


def manifest():
    with open(NZDATA / "map_manifest.json") as f:
        return json.load(f)


# ----------------------------------------------------------------------------------------- raster georef
class Grid:
    """Pixel-centre raster over the full extent."""

    def __init__(self, w, h):
        self.w, self.h = int(w), int(h)
        self.dx = 2 * HX / self.w
        self.dy = 2 * HY / self.h

    def colrow(self, x, y):
        return (np.asarray(x) + HX) / self.dx - 0.5, (np.asarray(y) + HY) / self.dy - 0.5

    def ij(self, x, y):
        c, r = self.colrow(x, y)
        return (np.clip(np.round(c), 0, self.w - 1).astype(np.int64),
                np.clip(np.round(r), 0, self.h - 1).astype(np.int64))

    def xy(self, col, row):
        return -HX + (np.asarray(col) + 0.5) * self.dx, -HY + (np.asarray(row) + 0.5) * self.dy


class VertexGrid:
    """Landscape vertex grid (heightmaps and landscape-resolution masks)."""

    def __init__(self, w, h, sx=None, sy=None):
        self.w, self.h = int(w), int(h)
        self.sx = sx if sx else 2 * HX / (self.w - 1)
        self.sy = sy if sy else 2 * HY / (self.h - 1)

    def fij(self, x, y):
        return (np.asarray(x) + HX) / self.sx, (np.asarray(y) + HY) / self.sy

    def ij(self, x, y):
        fi, fj = self.fij(x, y)
        return (np.clip(np.round(fi), 0, self.w - 1).astype(np.int64),
                np.clip(np.round(fj), 0, self.h - 1).astype(np.int64))

    def xy(self, i, j):
        return -HX + np.asarray(i) * self.sx, -HY + np.asarray(j) * self.sy


def bilinear(arr, fi, fj):
    """arr[row=j, col=i] sampled at fractional (fi, fj); clamps at the edges."""
    h, w = arr.shape
    fi = np.clip(np.asarray(fi, dtype=np.float64), 0, w - 1.0001)
    fj = np.clip(np.asarray(fj, dtype=np.float64), 0, h - 1.0001)
    i0 = np.floor(fi).astype(np.int64)
    j0 = np.floor(fj).astype(np.int64)
    ti, tj = fi - i0, fj - j0
    a = arr[j0, i0].astype(np.float64)
    b = arr[j0, i0 + 1].astype(np.float64)
    c = arr[j0 + 1, i0].astype(np.float64)
    d = arr[j0 + 1, i0 + 1].astype(np.float64)
    return (a * (1 - ti) + b * ti) * (1 - tj) + (c * (1 - ti) + d * ti) * tj


# ----------------------------------------------------------------------------------------- terrain
class Terrain:
    """Height of the landscape the game imports (the manifest's heightmap file, or terrain_base if asked).

    z_cm(x, y): bilinear on the vertex grid.  z_min_cm(x, y, r): min over a small ring (trunk footprint).
    """

    def __init__(self, which="game"):
        m = manifest()
        self.which = which
        if which == "base":
            tb = m["terrain_base"]
            f, sx, sy, sz, oz = tb["file"], tb["landscape_scale_x"], tb["landscape_scale_y"], tb["landscape_scale_z"], tb["landscape_origin_z_cm"]
        else:
            f, sx, sy, sz, oz = (m["heightmap_file"], m["landscape_scale_x"], m["landscape_scale_y"],
                                 m["landscape_scale_z"], m["landscape_origin_z_cm"])
        import cv2
        self.file = str(NZDATA / f)
        u16 = cv2.imread(self.file, cv2.IMREAD_UNCHANGED)
        if u16 is None or u16.dtype != np.uint16:
            raise RuntimeError(f"cannot read 16-bit heightmap {self.file}")
        self.h16 = u16
        self.vg = VertexGrid(u16.shape[1], u16.shape[0], sx, sy)
        self.sz, self.oz = float(sz), float(oz)
        self.mtime = os.path.getmtime(self.file)

    def z_cm(self, x, y):
        fi, fj = self.vg.fij(x, y)
        return self.oz + (bilinear(self.h16, fi, fj) - 32768.0) * self.sz / 128.0

    def z_min_cm(self, x, y, r_cm):
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        z = self.z_cm(x, y)
        r = np.broadcast_to(np.asarray(r_cm, dtype=np.float64), x.shape)
        for k in range(6):
            a = k * math.pi / 3
            z = np.minimum(z, self.z_cm(x + r * math.cos(a), y + r * math.sin(a)))
        return z

    def slope_deg(self, x, y, d_cm=300.0):
        zx = self.z_cm(np.asarray(x) + d_cm, y) - self.z_cm(np.asarray(x) - d_cm, y)
        zy = self.z_cm(x, np.asarray(y) + d_cm) - self.z_cm(x, np.asarray(y) - d_cm)
        return np.degrees(np.arctan(np.hypot(zx, zy) / (2 * d_cm)))


# ----------------------------------------------------------------------------------------- rasters
@lru_cache(maxsize=1)
def landcover():
    """uint8 class raster (2 m), plus its Grid."""
    import cv2
    a = cv2.imread(str(REAL / "landcover/landcover_2m.png"), cv2.IMREAD_UNCHANGED)
    if a.ndim == 3:
        a = a[..., 0]
    return a, Grid(a.shape[1], a.shape[0])


@lru_cache(maxsize=1)
def growth_mask():
    """road_grass_mask_2m.png: 255 = growth allowed (landscape vertex grid). Returns (mask, VertexGrid)."""
    import cv2
    a = cv2.imread(str(NZDATA / "road_grass_mask_2m.png"), cv2.IMREAD_UNCHANGED)
    return a, VertexGrid(a.shape[1], a.shape[0])


@lru_cache(maxsize=1)
def water_class():
    """0 dry, 1 lake, 2 river, 3 stream, 4 pond (landscape vertex grid)."""
    import cv2
    a = cv2.imread(str(REAL / "terrain/water_class_2m.png"), cv2.IMREAD_UNCHANGED)
    return a, VertexGrid(a.shape[1], a.shape[0])


@lru_cache(maxsize=1)
def cliff_sink():
    a = np.load(REAL / "terrain/cliff_sink_delta_2m.npy", mmap_mode="r")
    return a, VertexGrid(a.shape[1], a.shape[0])


@lru_cache(maxsize=1)
def water_level():
    a = np.load(REAL / "terrain/water_level_2m.npy", mmap_mode="r")
    return a, VertexGrid(a.shape[1], a.shape[0])


@lru_cache(maxsize=1)
def structure_mask():
    """1 m structure mask (buildings + bridges), Grid."""
    import cv2
    a = cv2.imread(str(REAL / "vegetation/structure_mask_1m.png"), cv2.IMREAD_UNCHANGED)
    if a.ndim == 3:
        a = a[..., 0]
    return a, Grid(a.shape[1], a.shape[0])


def sample_nearest(arr_grid, x, y):
    arr, g = arr_grid
    i, j = g.ij(x, y)
    return np.asarray(arr[j, i])


# ----------------------------------------------------------------------------------------- trees table
TREE_COLS = ("id", "x_cm", "y_cm", "ground_z_cm", "height_m", "crown_diam_m", "type", "type_conf",
             "imagery_green", "lidar_survey", "d_road_centre_m", "d_road_edge_m", "d_engineered_centre_m", "road")
TYPE_CODES = {"conifer": 0, "columnar": 1, "broadleaf": 2, "shrub": 3}
TYPE_NAMES = {v: k for k, v in TYPE_CODES.items()}


def load_trees(path=None, cache=True):
    """data/real/vegetation/trees.csv -> dict of numpy arrays (type as int code). Cached as .npz in WORK."""
    path = Path(path or REAL / "vegetation/trees.csv")
    npz = WORK / "cache_trees.npz"
    if cache and npz.exists() and npz.stat().st_mtime > path.stat().st_mtime:
        d = np.load(npz, allow_pickle=False)
        return {k: d[k] for k in d.files}
    cols = {k: [] for k in TREE_COLS if k != "road"}
    roads = []
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            for k in cols:
                v = row[k]
                cols[k].append(TYPE_CODES[v] if k == "type" else (float(v) if v not in ("", "nan") else np.nan))
            roads.append(row["road"])
    out = {
        "id": np.asarray(cols["id"], dtype=np.int64),
        "x": np.asarray(cols["x_cm"], dtype=np.float64),
        "y": np.asarray(cols["y_cm"], dtype=np.float64),
        "gz": np.asarray(cols["ground_z_cm"], dtype=np.float64),
        "h": np.asarray(cols["height_m"], dtype=np.float32),
        "cd": np.asarray(cols["crown_diam_m"], dtype=np.float32),
        "type": np.asarray(cols["type"], dtype=np.int8),
        "conf": np.asarray(cols["type_conf"], dtype=np.float32),
        "green": np.asarray(cols["imagery_green"], dtype=np.int8),
        "survey": np.asarray(cols["lidar_survey"], dtype=np.int8),
        "d_edge": np.asarray(cols["d_road_edge_m"], dtype=np.float32),
        "d_centre": np.asarray(cols["d_road_centre_m"], dtype=np.float32),
    }
    if cache:
        np.savez(npz, **out)
    return out


# ----------------------------------------------------------------------------------------- vectors
def load_geojson(path):
    with open(path) as f:
        return json.load(f)["features"]


def road_centrelines():
    """[(name, kind, seal_half_cm, np.array Nx3)] from road_edges.json (the game road frame)."""
    with open(NZDATA / "road_edges.json") as f:
        d = json.load(f)
    out = []
    for r in d["roads"]:
        c = np.asarray(r["centreline"], dtype=np.float64)
        if len(c) >= 2:
            out.append((r.get("name", ""), r.get("kind", ""), float(r.get("seal_half_cm", 300.0)), c, bool(r.get("bridge"))))
    return out


def latlon_to_game_cm(lat, lon):
    """The one geographic conversion of the vegetation pipeline: uses scripts/nz_frame.py (frame v2) when it exists,
    else the frame-v1 spherical formula of data/real/MANIFEST.md section 0."""
    try:
        sys_path = str(REPO / "scripts")
        import sys as _s
        if sys_path not in _s.path:
            _s.path.insert(0, sys_path)
        import nz_frame  # noqa
        for name in ("latlon_to_game_cm", "latlon_to_game", "to_game_cm"):
            if hasattr(nz_frame, name):
                return getattr(nz_frame, name)(lat, lon)
    except ImportError:
        pass
    m = manifest()
    c_lat, c_lon = float(m["center_lat"]), float(m["center_lon"])
    x = np.radians(np.asarray(lon) - c_lon) * 6378137.0 * math.cos(math.radians(c_lat)) * 100.0
    y = -np.radians(np.asarray(lat) - c_lat) * 6378137.0 * 100.0
    return x, y


def cell_of(x, y, cell_cm=20000.0):
    return np.floor(np.asarray(x) / cell_cm).astype(np.int64), np.floor(np.asarray(y) / cell_cm).astype(np.int64)
