# UNUSED REFERENCE: the game does NOT use this frame. The user decided (2026-12-02) to keep the existing equirectangular frame (frame 1, ~0.17 % scale error) rather than migrate; see data/real/FRAME_MIGRATION.md.
"""NZ-Drive world coordinate frame (single source of truth). Dependency-free; uses numpy when given arrays.

FRAME v2 (true scale, "frame_version": 2)
    Transverse Mercator on the GRS80 ellipsoid (NZGD2000 datum), central meridian 168.772 E, latitude of origin
    -44.993, scale factor 1.0 at the central meridian, no false easting / northing:
        game X_cm =  easting_m  * 100   (east positive)
        game Y_cm = -northing_m * 100   (south positive; Unreal is left-handed with +Y south here)
        game Z_cm = NZVD2016 height_m * 100   (unchanged)
    Implemented with the Krueger series to order n^6 (sub-millimetre over hundreds of km; here the whole map is
    within 10 km of the central meridian, where point scale is 1 + 1.1e-6 at most).
    Equivalent PROJ string: PROJ_V2 below (x = X_cm / 100, y = -Y_cm / 100).

FRAME v1 (legacy, used by every product built before the switch; NOT true scale)
    Spherical equirectangular, R = 6378137 m, one cos(lat0) for the whole extent:
        X_cm = radians(lon - 168.772) * R * cos(radians(-44.993)) * 100
        Y_cm = -radians(lat + 44.993) * R * 100
    It is 0.17 % short east-west and 0.17 % long north-south at this latitude.

The game extent rectangle is numerically identical in both frames: X in +-944 692.56 cm, Y in +-612 257.184 cm.

Usage
    import nz_frame as F
    x_cm, y_cm = F.latlon_to_game(lat, lon)            # frame v2
    lat, lon = F.game_to_latlon(x_cm, y_cm)
    x_cm, y_cm = F.nztm_to_game(e, n)                   # NZTM2000 (EPSG:2193) metres -> v2 game cm
    e, n = F.game_to_nztm(x_cm, y_cm)
    gamma = F.nztm_to_game_rotation_deg(x_cm, y_cm)     # add to an NZTM grid bearing to get a v2 game bearing
    x2, y2 = F.old_cm_to_new_cm(x1, y1)                 # migrate v1 -> v2
    x1, y1 = F.new_cm_to_old_cm(x2, y2)
    yaw2 = F.old_yaw_to_new_yaw(x1, y1, yaw1_deg)       # Unreal yaw (0 = +X, 90 = +Y) at an old position
All functions accept floats or numpy arrays (lat/lon in degrees).
"""
from __future__ import annotations

import math

FRAME_VERSION = 2
LAT0 = -44.993
LON0 = 168.772
K0 = 1.0
HX_CM = 944692.56     # half extent east-west (unchanged from v1)
HY_CM = 612257.184    # half extent north-south (unchanged from v1)

# GRS80
A_GRS80 = 6378137.0
F_GRS80 = 1.0 / 298.257222101

PROJ_V2 = (f"+proj=tmerc +lat_0={LAT0} +lon_0={LON0} +k=1 +x_0=0 +y_0=0 +ellps=GRS80 "
           f"+towgs84=0,0,0,0,0,0,0 +units=m +no_defs")
PROJ_V1 = (f"+proj=eqc +lat_ts={LAT0} +lat_0={LAT0} +lon_0={LON0} +R=6378137 +units=m +no_defs")
NZTM_PARAMS = dict(lat0=0.0, lon0=173.0, k0=0.9996, fe=1600000.0, fn=10000000.0)   # EPSG:2193

FRAME_DEFINITION = {
    "frame_version": 2,
    "name": "NZ-Drive true-scale frame v2",
    "projection": "Transverse Mercator (Krueger series), GRS80 / NZGD2000",
    "lat0_deg": LAT0, "lon0_deg": LON0, "scale_factor": K0, "false_easting_m": 0.0, "false_northing_m": 0.0,
    "game_x_cm": "easting_m * 100 (east positive)",
    "game_y_cm": "-northing_m * 100 (south positive)",
    "game_z_cm": "NZVD2016 height_m * 100",
    "extent_cm": {"x_min": -HX_CM, "x_max": HX_CM, "y_min": -HY_CM, "y_max": HY_CM},
    "proj4": PROJ_V2,
    "module": "scripts/nz_frame.py (editor Python: Content/Python/nz_frame.py shim)",
    "legacy_frame_v1": {"proj4": PROJ_V1, "note": "spherical equirectangular, R=6378137, single cos(lat0); not true scale"},
}


# ----------------------------------------------------------------------------- array/scalar namespace
class _M:
    sin = staticmethod(math.sin); cos = staticmethod(math.cos); tan = staticmethod(math.tan)
    sinh = staticmethod(math.sinh); cosh = staticmethod(math.cosh); atanh = staticmethod(math.atanh)
    asinh = staticmethod(math.asinh); atan = staticmethod(math.atan); atan2 = staticmethod(math.atan2)
    asin = staticmethod(math.asin); sqrt = staticmethod(math.sqrt); hypot = staticmethod(math.hypot)
    radians = staticmethod(math.radians); degrees = staticmethod(math.degrees)
    abs = staticmethod(abs)
    @staticmethod
    def asarray(x):
        return float(x)


def _ns(*args):
    try:
        import numpy as np
    except ImportError:  # pragma: no cover
        return _M
    if any(isinstance(a, (np.ndarray, list, tuple)) for a in args):
        class _N:
            sin = np.sin; cos = np.cos; tan = np.tan; sinh = np.sinh; cosh = np.cosh; atanh = np.arctanh
            asinh = np.arcsinh; atan = np.arctan; atan2 = np.arctan2; asin = np.arcsin; sqrt = np.sqrt
            hypot = np.hypot; radians = np.radians; degrees = np.degrees; abs = np.abs
            @staticmethod
            def asarray(x):
                return np.asarray(x, dtype=float)
        return _N
    return _M


# ----------------------------------------------------------------------------- Krueger transverse Mercator
class TransverseMercator:
    def __init__(self, lat0, lon0, k0=1.0, fe=0.0, fn=0.0, a=A_GRS80, f=F_GRS80):
        self.lat0, self.lon0, self.k0, self.fe, self.fn = lat0, lon0, k0, fe, fn
        self.a, self.f = a, f
        n = f / (2 - f)
        self.e = math.sqrt(f * (2 - f))
        self.A = a / (1 + n) * (1 + n ** 2 / 4 + n ** 4 / 64 + n ** 6 / 256)
        self.alpha = [
            n / 2 - 2 / 3 * n ** 2 + 5 / 16 * n ** 3 + 41 / 180 * n ** 4 - 127 / 288 * n ** 5 + 7891 / 37800 * n ** 6,
            13 / 48 * n ** 2 - 3 / 5 * n ** 3 + 557 / 1440 * n ** 4 + 281 / 630 * n ** 5 - 1983433 / 1935360 * n ** 6,
            61 / 240 * n ** 3 - 103 / 140 * n ** 4 + 15061 / 26880 * n ** 5 + 167603 / 181440 * n ** 6,
            49561 / 161280 * n ** 4 - 179 / 168 * n ** 5 + 6601661 / 7257600 * n ** 6,
            34729 / 80640 * n ** 5 - 3418889 / 1995840 * n ** 6,
            212378941 / 319334400 * n ** 6,
        ]
        self.beta = [
            n / 2 - 2 / 3 * n ** 2 + 37 / 96 * n ** 3 - 1 / 360 * n ** 4 - 81 / 512 * n ** 5 + 96199 / 604800 * n ** 6,
            1 / 48 * n ** 2 + 1 / 15 * n ** 3 - 437 / 1440 * n ** 4 + 46 / 105 * n ** 5 - 1118711 / 3870720 * n ** 6,
            17 / 480 * n ** 3 - 37 / 840 * n ** 4 - 209 / 4480 * n ** 5 + 5569 / 90720 * n ** 6,
            4397 / 161280 * n ** 4 - 11 / 504 * n ** 5 - 830251 / 7257600 * n ** 6,
            4583 / 161280 * n ** 5 - 108847 / 3991680 * n ** 6,
            20648693 / 638668800 * n ** 6,
        ]
        self._N0 = 0.0
        self._N0 = self._xi_scaled(math.radians(lat0), 0.0)

    def _xi_scaled(self, phi, lam):
        """k0*A*xi for a scalar point (used for the latitude of origin)."""
        e = self.e
        t = math.sinh(math.atanh(math.sin(phi)) - e * math.atanh(e * math.sin(phi)))
        xi_p = math.atan2(t, math.cos(lam))
        eta_p = math.atanh(math.sin(lam) / math.sqrt(1 + t * t))
        xi = xi_p + sum(al * math.sin(2 * j * xi_p) * math.cosh(2 * j * eta_p) for j, al in enumerate(self.alpha, 1))
        return self.k0 * self.A * xi

    def forward(self, lat, lon):
        """degrees -> (easting_m, northing_m)."""
        X = _ns(lat, lon)
        phi = X.radians(X.asarray(lat))
        lam = X.radians(X.asarray(lon) - self.lon0)
        e = self.e
        sp = X.sin(phi)
        t = X.sinh(X.atanh(sp) - e * X.atanh(e * sp))
        xi_p = X.atan2(t, X.cos(lam))
        eta_p = X.atanh(X.sin(lam) / X.sqrt(1 + t * t))
        xi, eta = xi_p, eta_p
        for j, al in enumerate(self.alpha, 1):
            xi = xi + al * X.sin(2 * j * xi_p) * X.cosh(2 * j * eta_p)
            eta = eta + al * X.cos(2 * j * xi_p) * X.sinh(2 * j * eta_p)
        E = self.fe + self.k0 * self.A * eta
        N = self.fn + self.k0 * self.A * xi - self._N0
        return E, N

    def inverse(self, E, N):
        """(easting_m, northing_m) -> degrees (lat, lon)."""
        X = _ns(E, N)
        xi = (X.asarray(N) - self.fn + self._N0) / (self.k0 * self.A)
        eta = (X.asarray(E) - self.fe) / (self.k0 * self.A)
        xi_p, eta_p = xi, eta
        for j, be in enumerate(self.beta, 1):
            xi_p = xi_p - be * X.sin(2 * j * xi) * X.cosh(2 * j * eta)
            eta_p = eta_p - be * X.cos(2 * j * xi) * X.sinh(2 * j * eta)
        tau_p = X.sin(xi_p) / X.sqrt(X.sinh(eta_p) ** 2 + X.cos(xi_p) ** 2)
        lam = X.atan2(X.sinh(eta_p), X.cos(xi_p))
        # tau from tau' (Karney 2011, Newton iteration)
        e = self.e
        e2 = e * e
        tau = tau_p
        for _ in range(6):
            sig = X.sinh(e * X.atanh(e * tau / X.sqrt(1 + tau * tau)))
            tp_i = tau * X.sqrt(1 + sig * sig) - sig * X.sqrt(1 + tau * tau)
            dtau = (tau_p - tp_i) / X.sqrt(1 + tp_i * tp_i) * (1 + (1 - e2) * tau * tau) / \
                ((1 - e2) * X.sqrt(1 + tau * tau))
            tau = tau + dtau
        lat = X.degrees(X.atan(tau))
        lon = self.lon0 + X.degrees(lam)
        return lat, lon

    def convergence_deg(self, lat, lon, d=1e-6):
        """Grid convergence: angle from true north to grid north, degrees, + = grid north is east of true north
        (computed numerically from the projection itself)."""
        X = _ns(lat, lon)
        e0, n0 = self.forward(lat, lon)
        e1, n1 = self.forward(X.asarray(lat) + d, lon)
        # a northward step on the ellipsoid points at bearing -gamma from grid north
        return -X.degrees(X.atan2(e1 - e0, n1 - n0))

    def point_scale(self, lat, lon, d=1e-6):
        """Point scale factor (grid distance / ellipsoid distance) along the meridian, numerically."""
        X = _ns(lat, lon)
        e0, n0 = self.forward(lat, lon)
        e1, n1 = self.forward(X.asarray(lat) + d, lon)
        phi = X.radians(X.asarray(lat))
        e2 = self.e ** 2
        M = self.a * (1 - e2) / (1 - e2 * X.sin(phi) ** 2) ** 1.5   # meridional radius of curvature
        return X.hypot(e1 - e0, n1 - n0) / (M * math.radians(d))


V2 = TransverseMercator(LAT0, LON0, K0)
NZTM = TransverseMercator(NZTM_PARAMS["lat0"], NZTM_PARAMS["lon0"], NZTM_PARAMS["k0"],
                          NZTM_PARAMS["fe"], NZTM_PARAMS["fn"])


# ----------------------------------------------------------------------------- frame v2 public API
def latlon_to_game(lat, lon):
    """NZGD2000 / WGS84 degrees -> frame v2 game (X_cm, Y_cm)."""
    E, N = V2.forward(lat, lon)
    return E * 100.0, -N * 100.0


def game_to_latlon(x_cm, y_cm):
    X = _ns(x_cm, y_cm)
    return V2.inverse(X.asarray(x_cm) / 100.0, -X.asarray(y_cm) / 100.0)


def nztm_to_game(e, n):
    lat, lon = NZTM.inverse(e, n)
    return latlon_to_game(lat, lon)


def game_to_nztm(x_cm, y_cm):
    lat, lon = game_to_latlon(x_cm, y_cm)
    return NZTM.forward(lat, lon)


def nztm_to_game_rotation_deg(x_cm, y_cm):
    """Angle (deg) to ADD to a bearing measured from NZTM grid north to get the bearing from v2 grid north
    (= NZTM convergence - v2 convergence at that point; about -2.99 deg here)."""
    lat, lon = game_to_latlon(x_cm, y_cm)
    return NZTM.convergence_deg(lat, lon) - V2.convergence_deg(lat, lon)


# ----------------------------------------------------------------------------- legacy frame v1 + migration
R_V1 = 6378137.0
COS_V1 = math.cos(math.radians(LAT0))


def v1_latlon_to_game(lat, lon):
    X = _ns(lat, lon)
    x = X.radians(X.asarray(lon) - LON0) * R_V1 * COS_V1 * 100.0
    y = -X.radians(X.asarray(lat) - LAT0) * R_V1 * 100.0
    return x, y


def v1_game_to_latlon(x_cm, y_cm):
    X = _ns(x_cm, y_cm)
    lon = LON0 + X.degrees(X.asarray(x_cm) / 100.0 / (R_V1 * COS_V1))
    lat = LAT0 - X.degrees(X.asarray(y_cm) / 100.0 / R_V1)
    return lat, lon


def old_cm_to_new_cm(x_cm, y_cm):
    """Frame v1 game cm -> frame v2 game cm (same physical point)."""
    return latlon_to_game(*v1_game_to_latlon(x_cm, y_cm))


def new_cm_to_old_cm(x_cm, y_cm):
    """Frame v2 game cm -> frame v1 game cm (same physical point)."""
    return v1_latlon_to_game(*game_to_latlon(x_cm, y_cm))


def old_yaw_to_new_yaw(x_old_cm, y_old_cm, yaw_deg, step_cm=100.0):
    """Re-express an Unreal yaw (deg, 0 = +X, 90 = +Y) given at a v1 position in frame v2 (handles the local
    rotation and shear between the frames; the change is below 0.3 deg anywhere on the map)."""
    X = _ns(x_old_cm, y_old_cm, yaw_deg)
    yr = X.radians(X.asarray(yaw_deg))
    x0, y0 = old_cm_to_new_cm(x_old_cm, y_old_cm)
    x1, y1 = old_cm_to_new_cm(X.asarray(x_old_cm) + step_cm * X.cos(yr), X.asarray(y_old_cm) + step_cm * X.sin(yr))
    return X.degrees(X.atan2(y1 - y0, x1 - x0))


def frame_stamp(extra=None):
    """Metadata block to embed in JSON / GeoJSON products or write as a sidecar."""
    d = {"frame_version": FRAME_VERSION, "frame": "NZ-Drive v2 transverse Mercator GRS80",
         "proj4": PROJ_V2, "units": "Unreal cm, X east, Y south"}
    if extra:
        d.update(extra)
    return d


if __name__ == "__main__":
    import json
    print(json.dumps(FRAME_DEFINITION, indent=1))
    for name, (x, y) in {"centre": (0, 0), "NW corner": (-HX_CM, -HY_CM), "SE corner": (HX_CM, HY_CM)}.items():
        x2, y2 = old_cm_to_new_cm(x, y)
        print(f"{name:10s} v1 ({x:.0f},{y:.0f}) -> v2 ({x2:.1f},{y2:.1f})  moves {math.hypot(x2 - x, y2 - y) / 100:.2f} m")
