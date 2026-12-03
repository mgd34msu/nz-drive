"""Shared georeferencing, paths and HTTP caching for the NZ-Drive real-data pipeline.

Game frame (established from scripts/generate_nz_buildings.py, scripts/fetch_qldc_streetlights.py,
scripts/engineer_nz_roads.py, NZLandscapeBuilder.cpp and setup_nz_world.py):

  Projection: spherical equirectangular centred on (center_lat, center_lon) from map_manifest.json,
              R = 6378137 m, x scaled by cos(center_lat).
      X_cm = radians(lon - center_lon) * R * cos(radians(center_lat)) * 100      (+X = east)
      Y_cm = -radians(lat - center_lat) * R * 100                                 (+Y = south)
  Equivalent PROJ string (eqc_y = -Y_cm/100):
      +proj=eqc +lat_ts=C +lat_0=C +lon_0=L +R=6378137 +units=m +no_defs
  v54 landscape: 2017x2017 vertices, vertex (i, j) at X = -HX + i*sx, Y = -HY + j*sy (sx=937.195, sy=607.398),
      HX = 2016*sx/2, HY = 2016*sy/2, Z_cm = origin_z + (u16 - 32768) * sz / 128.

All rasters produced here are north-up images whose rows run +Y (south) and columns run +X (east)
and that cover exactly [-HX, HX] x [-HY, HY]:
      X_cm = -HX + (col + 0.5) * (2*HX / W)
      Y_cm = -HY + (row + 0.5) * (2*HY / H)
"""
from __future__ import annotations

import json
import math
import os
import time
import hashlib
import threading
from pathlib import Path

REPO = Path("/home/buzzkill/Projects/nz-drive")
NZDATA = REPO / "ue5/NZDrive/Content/NZData"
MANIFEST = json.loads((NZDATA / "map_manifest.json").read_text())
REAL = REPO / "data/real"
CACHE = REAL / "cache"
QA = REAL / "qa"
for _d in (REAL, CACHE, QA):
    _d.mkdir(parents=True, exist_ok=True)

R_EARTH = 6378137.0
C_LAT = float(MANIFEST["center_lat"])
C_LON = float(MANIFEST["center_lon"])
SX = float(MANIFEST["landscape_scale_x"])
SY = float(MANIFEST["landscape_scale_y"])
SZ = float(MANIFEST["landscape_scale_z"])
ORIGIN_Z = float(MANIFEST["landscape_origin_z_cm"])
HM_N = int(MANIFEST["heightmap_size"])  # 2017 in v54 (square vertex grid with sx != sy)
# World extent = the georeferencing frame of every data/real product. It is pinned to the v54 landscape extent
# (2016 * 937.195 / 2 and 2016 * 607.398 / 2 cm) and checked against world_width_m / world_depth_m, so that switching
# the manifest to a different heightmap grid (e.g. the 2 m LiDAR terrain, 9399 x 6097) can never move it.
HX = 944692.56   # cm, half extent east-west  (world_width_m 18893.852 / 2)
HY = 612257.184  # cm, half extent north-south (world_depth_m 12245.144 / 2)
assert abs(HX - float(MANIFEST["world_width_m"]) * 50.0) < 1.0, "world_width_m changed: data/real frame differs"
assert abs(HY - float(MANIFEST["world_depth_m"]) * 50.0) < 1.0, "world_depth_m changed: data/real frame differs"
COS_C = math.cos(math.radians(C_LAT))

GAME_PROJ4 = (f"+proj=eqc +lat_ts={C_LAT} +lat_0={C_LAT} +lon_0={C_LON} "
              f"+R={R_EARTH} +units=m +no_defs")

USER_AGENT = "Mozilla/5.0 (compatible; open-data-fetch/1.0)"

IMG_BUCKET = "https://nz-imagery.s3.ap-southeast-2.amazonaws.com"
ELEV_BUCKET = "https://nz-elevation.s3.ap-southeast-2.amazonaws.com"


# ----------------------------------------------------------------------------- georef
def latlon_to_game_cm(lat, lon):
    """Works on floats or numpy arrays."""
    import numpy as np
    x = np.radians(np.asarray(lon) - C_LON) * R_EARTH * COS_C * 100.0
    y = -np.radians(np.asarray(lat) - C_LAT) * R_EARTH * 100.0
    return x, y


def game_cm_to_latlon(x_cm, y_cm):
    import numpy as np
    lon = C_LON + np.degrees(np.asarray(x_cm) / 100.0 / (R_EARTH * COS_C))
    lat = C_LAT - np.degrees(np.asarray(y_cm) / 100.0 / R_EARTH)
    return lat, lon


def game_bounds_latlon(pad_m=0.0):
    lat_n, lon_w = game_cm_to_latlon(-HX - pad_m * 100, -HY - pad_m * 100)
    lat_s, lon_e = game_cm_to_latlon(HX + pad_m * 100, HY + pad_m * 100)
    return float(lon_w), float(lat_s), float(lon_e), float(lat_n)


def game_crs():
    from rasterio.crs import CRS
    return CRS.from_proj4(GAME_PROJ4)


def grid(res_m: float):
    """Return (W, H, transform) of a raster covering exactly the landscape at ~res_m."""
    from affine import Affine
    W = int(round(2 * HX / 100.0 / res_m))
    H = int(round(2 * HY / 100.0 / res_m))
    dx = 2 * HX / 100.0 / W
    dy = 2 * HY / 100.0 / H
    # eqc metres: x = X_cm/100, y = -Y_cm/100 ; top-left corner is (-HX, -HY) in game cm
    tr = Affine(dx, 0, -HX / 100.0, 0, -dy, HY / 100.0)
    return W, H, tr


def grid_info(W, H):
    return {
        "width": W, "height": H,
        "x0_cm": -HX, "y0_cm": -HY,
        "dx_cm": 2 * HX / W, "dy_cm": 2 * HY / H,
    }


def game_bounds_nztm(pad_m=50.0):
    """Axis-aligned NZTM bbox containing the whole game extent (+pad)."""
    from pyproj import Transformer
    import numpy as np
    t = Transformer.from_crs(GAME_PROJ4, 2193, always_xy=True)
    xs = np.linspace(-HX / 100, HX / 100, 41)
    ys = np.linspace(-HY / 100, HY / 100, 41)
    X, Y = np.meshgrid(xs, ys)
    e, n = t.transform(X.ravel(), Y.ravel())
    return (float(e.min()) - pad_m, float(n.min()) - pad_m, float(e.max()) + pad_m, float(n.max()) + pad_m)


def nztm_to_game_cm(e, n):
    from pyproj import Transformer
    import numpy as np
    t = _tf("2193", GAME_PROJ4)
    x, y = t.transform(np.asarray(e, dtype=float), np.asarray(n, dtype=float))
    return np.asarray(x) * 100.0, -np.asarray(y) * 100.0


def game_cm_to_nztm(x_cm, y_cm):
    import numpy as np
    t = _tf(GAME_PROJ4, "2193")
    e, n = t.transform(np.asarray(x_cm, dtype=float) / 100.0, -np.asarray(y_cm, dtype=float) / 100.0)
    return np.asarray(e), np.asarray(n)


_TF = {}


def _tf(a, b):
    from pyproj import Transformer
    k = (a, b)
    if k not in _TF:
        src = int(a) if a.isdigit() else a
        dst = int(b) if b.isdigit() else b
        _TF[k] = Transformer.from_crs(src, dst, always_xy=True)
    return _TF[k]


# ----------------------------------------------------------------------------- existing heightmap
def load_heightmap_m():
    """Existing game heightmap (2017x2017) as metres float32, rows = +Y (south)."""
    import numpy as np
    from PIL import Image
    im = Image.open(NZDATA / "Queenstown_Height_16bit.png")
    a = np.array(im).astype(np.float64)
    return ((ORIGIN_Z + (a - 32768.0) * (SZ / 128.0)) / 100.0).astype(np.float32)


# ----------------------------------------------------------------------------- HTTP cache
_session_lock = threading.Lock()
_session = None


def session():
    global _session
    with _session_lock:
        if _session is None:
            import requests
            from requests.adapters import HTTPAdapter
            s = requests.Session()
            s.headers["User-Agent"] = USER_AGENT
            s.mount("https://", HTTPAdapter(pool_connections=32, pool_maxsize=32, max_retries=3))
            _session = s
        return _session


def cached_get(url: str, path: Path, params=None, retries=4, binary=False, timeout=120):
    """GET url once and cache at path. Returns bytes (binary) or text."""
    path = Path(path)
    if path.exists() and path.stat().st_size > 0:
        return path.read_bytes() if binary else path.read_text()
    path.parent.mkdir(parents=True, exist_ok=True)
    last = None
    for i in range(retries):
        try:
            r = session().get(url, params=params, timeout=timeout)
            if r.status_code == 200:
                tmp = path.with_suffix(path.suffix + ".part")
                tmp.write_bytes(r.content)
                tmp.rename(path)
                return r.content if binary else r.text
            last = f"HTTP {r.status_code}"
            if r.status_code in (403, 404):
                break
        except Exception as e:  # noqa
            last = repr(e)
        time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"GET failed {url}: {last}")


def cached_json(url: str, path: Path, params=None):
    return json.loads(cached_get(url, path, params=params))


def url_key(url: str, params=None) -> str:
    s = url + (json.dumps(params, sort_keys=True) if params else "")
    return hashlib.sha1(s.encode()).hexdigest()[:16]


def setup_gdal_env():
    """Environment for efficient remote COG reads through /vsicurl/."""
    os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
    os.environ.setdefault("CPL_VSIL_CURL_ALLOWED_EXTENSIONS", ".tif,.tiff")
    os.environ.setdefault("GDAL_HTTP_MULTIRANGE", "YES")
    os.environ.setdefault("GDAL_HTTP_MERGE_CONSECUTIVE_RANGES", "YES")
    os.environ.setdefault("VSI_CACHE", "TRUE")
    os.environ.setdefault("VSI_CACHE_SIZE", str(256 * 1024 * 1024))
    os.environ.setdefault("GDAL_CACHEMAX", "512")
    os.environ.setdefault("GDAL_HTTP_USERAGENT", USER_AGENT)
    os.environ.setdefault("GDAL_HTTP_MAX_RETRY", "5")
    os.environ.setdefault("GDAL_HTTP_RETRY_DELAY", "2")
    os.environ.setdefault("GDAL_HTTP_TIMEOUT", "60")
    os.environ.setdefault("GDAL_HTTP_CONNECTTIMEOUT", "20")
    os.environ.setdefault("GDAL_HTTP_LOW_SPEED_TIME", "30")
    os.environ.setdefault("GDAL_HTTP_LOW_SPEED_LIMIT", "1000")


# ----------------------------------------------------------------------------- peak-memory reporting
WORK = REPO / "data/work/real_data"
WORK.mkdir(parents=True, exist_ok=True)
_PEAK = {"anon_kb": 0, "rss_kb": 0}


def _mem_sampler():
    while True:
        try:
            with open("/proc/self/status") as f:
                for line in f:
                    if line.startswith("RssAnon:"):
                        _PEAK["anon_kb"] = max(_PEAK["anon_kb"], int(line.split()[1]))
                    elif line.startswith("VmRSS:"):
                        _PEAK["rss_kb"] = max(_PEAK["rss_kb"], int(line.split()[1]))
        except Exception:  # noqa
            pass
        time.sleep(0.25)


def _report_peak():
    import sys as _s
    name = Path(_s.argv[0]).stem if _s.argv and _s.argv[0] else "interactive"
    rec = {"peak_anon_gb": round(_PEAK["anon_kb"] / 1048576, 2), "peak_rss_gb": round(_PEAK["rss_kb"] / 1048576, 2),
           "args": _s.argv[1:], "finished": time.strftime("%Y-%m-%d %H:%M:%S")}
    print(f"[peak-mem] {name}: anonymous {rec['peak_anon_gb']} GB, RSS incl. mapped files {rec['peak_rss_gb']} GB", flush=True)
    p = WORK / "peak_mem.json"
    try:
        d = json.loads(p.read_text()) if p.exists() else {}
    except Exception:  # noqa
        d = {}
    d.setdefault(name, []).append(rec)
    p.write_text(json.dumps(d, indent=1))


import atexit as _atexit
threading.Thread(target=_mem_sampler, daemon=True).start()
_atexit.register(_report_peak)
