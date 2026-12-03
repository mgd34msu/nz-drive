"""The only place the landmarks scripts convert coordinates (GOAL.md section 3, scale rule).

Two frames:
* the GAME frame (Unreal cm, X east, Y south): whatever scripts/nz_frame.py defines. Until that module exists the
  v1 spherical equirectangular formula (map_manifest centre -44.993, 168.772) is used, as everywhere else;
  FRAME_VERSION says which. When nz_frame.py lands, only placements (site.json, landmarks_place.json) are
  regenerated; the models do not change.
* a LANDMARK frame per landmark: transverse Mercator on GRS80, scale factor 1, centred on the landmark's
  origin (lat0, lon0): true metres, x east, y north (grid north = true north at the origin). Every model is
  built in this frame from the real footprint (lat/lon), so it is true scale whatever the game frame is.
"""
import math
import os
import sys

REPO = "/home/buzzkill/Projects/nz-drive"
CLAT, CLON, R = -44.993, 168.772, 6378137.0
COSL = math.cos(math.radians(CLAT))

_nzf = None
try:
    sys.path.insert(0, os.path.join(REPO, "scripts"))
    import nz_frame as _nzf  # noqa: E402
except Exception:  # noqa
    _nzf = None


def _pick(mod, *names):
    for n in names:
        f = getattr(mod, n, None)
        if callable(f):
            return f
    return None


_F = _pick(_nzf, "latlon_to_game_cm", "ll_to_game_cm", "to_game_cm") if _nzf else None
_I = _pick(_nzf, "game_cm_to_latlon", "game_cm_to_ll", "from_game_cm") if _nzf else None
FRAME_VERSION = (getattr(_nzf, "FRAME_VERSION", "v2") if (_F and _I) else "v1-spherical-eqc")


def ll_to_game_cm(lat, lon):
    if _F and _I:
        x, y = _F(lat, lon)
        return float(x), float(y)
    x = math.radians(lon - CLON) * R * COSL * 100.0
    y = -math.radians(lat - CLAT) * R * 100.0
    return x, y


def game_cm_to_ll(x_cm, y_cm):
    if _F and _I:
        lat, lon = _I(x_cm, y_cm)
        return float(lat), float(lon)
    lat = CLAT - math.degrees(y_cm / 100.0 / R)
    lon = CLON + math.degrees(x_cm / 100.0 / (R * COSL))
    return lat, lon


def game_m_to_ll(e, n):
    """Game metres (E = X/100, N = -Y/100; the buildings agent's records frame) -> lat, lon."""
    return game_cm_to_ll(e * 100.0, -n * 100.0)


def ll_to_game_m(lat, lon):
    x, y = ll_to_game_cm(lat, lon)
    return x / 100.0, -y / 100.0


class Local:
    """Transverse Mercator (GRS80, k = 1) centred on one landmark: true metres, x east, y north."""

    def __init__(self, lat0, lon0):
        from pyproj import Transformer   # .venv only; the plain conversions above need nothing
        self.lat0, self.lon0 = lat0, lon0
        crs = f"+proj=tmerc +lat_0={lat0} +lon_0={lon0} +k=1 +x_0=0 +y_0=0 +ellps=GRS80 +units=m +no_defs"
        self._f = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
        self._i = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)

    def fwd(self, lat, lon):
        x, y = self._f.transform(lon, lat)
        return x, y

    def inv(self, x, y):
        lon, lat = self._i.transform(x, y)
        return lat, lon

    def from_game_m(self, e, n):
        return self.fwd(*game_m_to_ll(e, n))

    def to_game_cm(self, x, y):
        return ll_to_game_cm(*self.inv(x, y))

    def placement(self):
        """Game-frame placement of this local frame: origin (cm) and the yaw (deg, Unreal convention: rotation
        about Z that maps local +x onto the game's east-ish axis) plus the measured local->game scale."""
        ox, oy = ll_to_game_cm(self.lat0, self.lon0)
        ex, ey = self.to_game_cm(100.0, 0.0)          # 100 m east in the landmark frame
        nx, ny = self.to_game_cm(0.0, 100.0)          # 100 m north
        # Unreal: X east, Y south; local +x should map to (ex-ox, ey-oy)
        yaw = math.degrees(math.atan2(ey - oy, ex - ox))
        sx = math.hypot(ex - ox, ey - oy) / 10000.0
        sy = math.hypot(nx - ox, ny - oy) / 10000.0
        return dict(origin_ue_cm=[round(ox, 1), round(oy, 1)], yaw_deg=round(yaw, 5),
                    game_metres_per_true_metre=[round(sx, 6), round(sy, 6)], frame=FRAME_VERSION)
