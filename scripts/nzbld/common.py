"""Shared paths, coordinate frames and terrain sampling for the NZ-Drive building generator.

Frames
------
* UE world: centimetres, X east, Y south, Z up (all QLDC *_game.geojson layers use it).
* Local metric frame used by the generator: E = X/100, N = -Y/100, U = Z/100 (right-handed, metres).
* glTF output (right-handed, Y up):  (gx, gy, gz) = (E, U, -N) relative to the tile origin.
  UE's glTF importer maps (gx, gy, gz) -> (X, Y, Z) = (gx, gz, gy) * 100, i.e. back to UE world.
"""
import json
import math
import os
import os as _os
import zlib

import numpy as np

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
NZDATA = os.path.join(REPO, "ue5", "NZDrive", "Content", "NZData")
QLDC = os.path.join(REPO, "data", "real", "vectors", "qldc")
WORK = os.path.join(REPO, "data", "work", "buildings")
FACTS = os.path.join(REPO, "data", "real", "buildings", "building_facts.json")
AERIAL_1M = os.path.join(REPO, "data", "real", "aerial", "aerial_1m.tif")
LIDAR_DIR = os.path.join(REPO, "data", "real", "cache", "lidar")
OSM_ENV = os.path.join(REPO, "data", "cache", "osm", "queenstown_env.json")
MANIFEST = os.path.join(NZDATA, "map_manifest.json")
HEIGHT_PNG = os.path.join(NZDATA, "Queenstown_Height_16bit.png")
ROADS_ENG = os.path.join(NZDATA, "roads_engineered.json")
GEN_OUT = os.path.join(REPO, "data", "assets", "buildings_gen")

# 1 m analysis grid shared by aerial_1m.tif and the LiDAR .npy rasters (see aerial_build.json)
GRID_X0_CM = -944692.56
GRID_Y0_CM = -612257.184
GRID_DX_CM = 99.99921244839632
GRID_DY_CM = 100.00117337688853


def stable_hash(*parts):
    """Deterministic 32-bit hash (independent of PYTHONHASHSEED)."""
    s = "|".join(str(p) for p in parts).encode()
    return zlib.crc32(s) & 0xFFFFFFFF


class Rng:
    """Tiny deterministic RNG seeded from a building id + purpose string."""

    def __init__(self, *parts):
        self.s = stable_hash(*parts) or 1

    def _next(self):
        # xorshift32
        x = self.s
        x ^= (x << 13) & 0xFFFFFFFF
        x ^= x >> 17
        x ^= (x << 5) & 0xFFFFFFFF
        self.s = x & 0xFFFFFFFF
        return self.s

    def random(self):
        return self._next() / 4294967296.0

    def uniform(self, a, b):
        return a + (b - a) * self.random()

    def choice(self, seq):
        return seq[int(self.random() * len(seq)) % len(seq)]

    def weighted(self, items):
        """items: list of (value, weight)."""
        tot = sum(w for _, w in items)
        r = self.random() * tot
        for v, w in items:
            r -= w
            if r <= 0:
                return v
        return items[-1][0]

    def chance(self, p):
        return self.random() < p


_CENTRE = None


def latlon_to_local(lat, lon):
    """THE single lat/lon -> local metres (E, N) conversion of the building pipeline.

    Uses scripts/nz_frame.py (frame v2, transverse Mercator on GRS80) when it exists and NZ_FRAME != "v1";
    otherwise the v1 game frame (equirectangular about the map centre, R = 6378137 m).  Accepts scalars or arrays."""
    import sys as _sys
    if _os.environ.get("NZ_FRAME", "v1") == "v2":  # the game stays in frame v1 (user decision); v2 only on request
        try:
            _sys.path.insert(0, _os.path.join(REPO, "scripts"))
            import nz_frame  # noqa: F401
            for fn in ("latlon_to_game_cm", "lonlat_to_game_cm", "to_game_cm"):
                f = getattr(nz_frame, fn, None)
                if f is not None:
                    if fn == "lonlat_to_game_cm":
                        x, y = f(lon, lat)
                    else:
                        x, y = f(lat, lon)
                    return np.asarray(x) / 100.0, -np.asarray(y) / 100.0
        except ImportError:
            pass
    global _CENTRE
    if _CENTRE is None:
        with open(MANIFEST) as fh:
            m = json.load(fh)
        _CENTRE = (m["center_lat"], m["center_lon"])
    lat0, lon0 = _CENTRE
    k = math.radians(1.0) * 6378137.0
    return (np.asarray(lon) - lon0) * k * math.cos(math.radians(lat0)), (np.asarray(lat) - lat0) * k


def ue_to_local(x_cm, y_cm):
    return x_cm / 100.0, -y_cm / 100.0


def local_to_ue(e, n):
    return e * 100.0, -n * 100.0


class Terrain:
    """Samples the game landscape (Queenstown_Height_16bit.png + manifest transform) in local metres.

    Uses the same triangulation as an Unreal landscape quad (split along the (0,0)-(1,1) diagonal).
    """

    def __init__(self):
        import cv2

        with open(MANIFEST) as f:
            m = json.load(f)
        img = cv2.imread(HEIGHT_PNG, cv2.IMREAD_UNCHANGED)
        if img is None:
            raise RuntimeError("cannot read " + HEIGHT_PNG)
        self.h, self.w = img.shape[:2]
        self.sx = float(m["landscape_scale_x"])
        self.sy = float(m["landscape_scale_y"])
        self.sz = float(m["landscape_scale_z"])
        self.oz = float(m["landscape_origin_z_cm"])
        self.half_x = (self.w - 1) * self.sx * 0.5
        self.half_y = (self.h - 1) * self.sy * 0.5
        self.z_cm = (self.oz + (img.astype(np.float64) - 32768.0) * (self.sz / 128.0)).astype(np.float32)
        self.lake_z_m = float(m["lake_wakatipu_z_cm"]) / 100.0
        self.mtime = os.path.getmtime(HEIGHT_PNG)

    def z(self, e, n):
        """Ground height (m) at local (E, N) metres. Accepts scalars or numpy arrays."""
        x = np.asarray(e, dtype=np.float64) * 100.0
        y = -np.asarray(n, dtype=np.float64) * 100.0
        fx = (x + self.half_x) / self.sx
        fy = (y + self.half_y) / self.sy
        ix = np.clip(np.floor(fx).astype(np.int64), 0, self.w - 2)
        iy = np.clip(np.floor(fy).astype(np.int64), 0, self.h - 2)
        tx = np.clip(fx - ix, 0.0, 1.0)
        ty = np.clip(fy - iy, 0.0, 1.0)
        z00 = self.z_cm[iy, ix]
        z10 = self.z_cm[iy, ix + 1]
        z01 = self.z_cm[iy + 1, ix]
        z11 = self.z_cm[iy + 1, ix + 1]
        upper = tx >= ty
        za = np.where(upper, z00 + (z10 - z00) * tx + (z11 - z10) * ty, z00 + (z11 - z01) * tx + (z01 - z00) * ty)
        return za / 100.0


def polygon_area_signed(pts):
    a = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return 0.5 * a
