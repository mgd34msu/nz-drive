"""NZ road cross-section rules (v55). Pure Python: imported by the UE world assembly (nz_roads.py)
and by the offline grass-mask step (scripts/engineer_nz_roads.py --mask-only).

DATA CONTRACT for real council data
-----------------------------------
A road record in roads_engineered.json may carry an optional "cross_section" dict. Any key present
overrides the rule-based default below. Left/right are relative to the order of the road's points.

    "cross_section": {
        "seal_half_m":      4.1,     # centreline to edge of seal (lanes + sealed shoulder)
        "edge_line_m":      3.6,     # edge line offset from centreline, 0 = none
        "gravel_shoulder":  true,    # unsealed shoulder beyond the seal (rural)
        "kerb_left":        true,    # kerb and channel on the left
        "kerb_right":       true,
        "berm_left_m":      0.9,     # grass berm between kerb and footpath (snapped to 0 / 0.9 / 1.8)
        "berm_right_m":     0.0,
        "footpath_left_m":  1.5,     # concrete footpath width (snapped to 0 / 1.5 / 1.8 / 2.4)
        "footpath_right_m": 1.8,
        "maintenance":      0.1,     # 0 = state highway .. 1 = back road (wear, patching, cracks, edge break)
        "asphalt":          false,   # asphaltic concrete instead of chip seal
        "rrpm":             true,    # white RRPMs on the centreline
        "edge_marker_posts": true
    }

Per-station variation (e.g. a footpath on one block only) is not modelled yet; a later step can split a
road into several records at the stations where the cross-section changes.
"""
import math

# Town zones (cm): centre x, centre y, radius
TOWN_ZONES = (
    (-845000.0, 425000.0, 115000.0),   # Queenstown CBD & Fernhill
    (-285000.0, 255000.0, 95000.0),    # Frankton / Five Mile / Remarkables Park
    (522000.0, -552000.0, 95000.0),    # Arrowtown
    (-620000.0, 560000.0, 75000.0),    # Kelvin Heights
    (135000.0, 155000.0, 75000.0),     # Lake Hayes Estate / Shotover Country
)
# Town centres with wide footpaths and no berm (cm)
CENTRE_ZONES = (
    (-856458.0, 415409.0, 42000.0),    # Queenstown: Shotover St / Beach St / Marine Parade / The Mall
    (523800.0, -551200.0, 26000.0),    # Arrowtown: Buckingham St
)

BERM_STEPS_CM = (0, 90, 180)
PATH_STEPS_CM = (0, 150, 180, 240)


_SC = None


def _sign_caps():
    global _SC
    if _SC is None:
        import json
        import os
        f = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "NZData", "road_widths_signcap.json")
        try:
            _SC = json.load(open(f)).get("seal_half_cap_m", {})
        except Exception:
            _SC = {}
    return _SC


_MW = None


def _measured_widths():
    global _MW
    if _MW is None:
        import json
        import os
        f = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "NZData", "road_widths_measured.json")
        try:
            _MW = json.load(open(f)).get("kerb_to_kerb_m", {})
        except Exception:
            _MW = {}
    return _MW


def _in_zone(x, y, zones):
    for cx, cy, r in zones:
        if (x - cx) ** 2 + (y - cy) ** 2 < r * r:
            return True
    return False


def _snap(v_cm, steps):
    return min(steps, key=lambda s: abs(s - v_cm))


def road_midpoint(r):
    pts = r.get("points_cm", [])
    if not pts:
        return 0.0, 0.0
    p = pts[len(pts) // 2]
    return p[0], p[1]


def road_seed(r):
    h = (int(r.get("id", 0)) * 2654435761) & 0xFFFFFFFF
    return (h % 100000) / 100000.0


def cross_section(r):
    """Return the resolved cross-section dict for a road record (all keys present)."""
    kind = r.get("kind", "Tertiary")
    width_m = float(r.get("width_cm", 760.0)) / 100.0
    speed = int(r.get("speed_limit_kph", 100))
    ring = bool(r.get("closed_loop", False))
    bridge = bool(r.get("bridge", False))
    oneway = bool(r.get("oneway", False))
    mx, my = road_midpoint(r)
    in_town = _in_zone(mx, my, TOWN_ZONES)
    in_centre = _in_zone(mx, my, CENTRE_ZONES)
    urban = speed <= 60 and in_town
    seed = road_seed(r)

    maint = {"Highway": 0.08, "Secondary": 0.42, "Tertiary": 0.78}.get(kind, 0.6)
    if urban:
        maint = max(0.0, maint - 0.1)

    kerb = urban and not bridge and not ring
    if ring:
        seal_half = width_m * 0.5 + 0.2
    elif oneway:
        seal_half = width_m * 0.5 + 0.3
    elif kerb:
        seal_half = width_m * 0.5 + (0.0 if kind == "Highway" else 0.5)   # town streets: parking width at the kerb
    else:
        # rural local roads are narrower than the OSM width suggests: STYLE_GUIDE 2.4 (5.5-6.5 m seal for local roads,
        # 6.5-7 m on the Crown Range); state highways keep 3.5 m lanes plus sealed shoulder
        seal_half = {"Highway": width_m * 0.5 + 0.6, "Secondary": 3.3, "Tertiary": 3.1}.get(kind, 3.1)
    if bridge:
        seal_half = max(seal_half, width_m * 0.5 + 0.6)

    if ring:
        edge = 0.0
    elif oneway:
        edge = max(1.0, seal_half - 0.35)
    elif kerb:
        edge = min(3.55, width_m * 0.5) if kind == "Highway" else 0.0
    elif kind == "Tertiary":
        edge = (min(3.5, width_m * 0.5) + 0.05) if seed < 0.6 else 0.0
    else:
        edge = min(3.55, width_m * 0.5) + 0.05

    if in_centre:
        berm, path = 0, 240
    elif kind == "Highway":
        berm, path = 0, 180
    else:
        berm, path = 90, 150

    xs = {
        "seal_half_m": round(seal_half, 3),
        "edge_line_m": round(edge, 3),
        "gravel_shoulder": (not kerb) and (not bridge) and (not ring),
        "kerb_left": kerb,
        "kerb_right": kerb,
        "berm_left_m": berm / 100.0 if kerb else 0.0,
        "berm_right_m": berm / 100.0 if kerb else 0.0,
        "footpath_left_m": path / 100.0 if kerb else 0.0,
        "footpath_right_m": path / 100.0 if kerb else 0.0,
        "maintenance": maint,
        "asphalt": bool(bridge or ring or in_centre),
        "rrpm": (kind in ("Highway", "Secondary")) and speed >= 70 and not oneway and not ring,
        "edge_marker_posts": speed >= 70 and not kerb and not ring and not bridge,
        "seed": seed,
    }
    # measured kerb-to-kerb width (council kerb survey via build_road_network.py) wins on kerbed roads
    mw = _measured_widths().get(str(r.get("id")))
    if mw and kerb and 4.0 <= mw <= 20.0:
        xs["seal_half_m"] = round(mw * 0.5, 3)
    # roadside posts recorded by the council stand outside the seal: cap the half-width where runs of them fall inside
    capv = _sign_caps().get(str(r.get("id")))
    if capv and not bridge:
        xs["seal_half_m"] = round(min(float(xs["seal_half_m"]), float(capv)), 3)
        if xs["edge_line_m"] > 0:
            xs["edge_line_m"] = round(min(float(xs["edge_line_m"]), float(xs["seal_half_m"]) - 0.3), 3)
    ov = r.get("cross_section") or {}
    for k, v in ov.items():
        if k in xs:
            xs[k] = v
    # snap kerb strip widths to the modelled variants
    for k in ("berm_left_m", "berm_right_m"):
        xs[k] = _snap(float(xs[k]) * 100.0, BERM_STEPS_CM) / 100.0
    for k in ("footpath_left_m", "footpath_right_m"):
        xs[k] = _snap(float(xs[k]) * 100.0, PATH_STEPS_CM) / 100.0
    return xs


def clear_half_width_m(r, xs=None):
    """Distance from centreline inside which nothing may grow (seal + kerb + berm + footpath)."""
    xs = xs or cross_section(r)
    base = float(xs["seal_half_m"])
    extra = 0.0
    for side in ("left", "right"):
        if xs[f"kerb_{side}"]:
            extra = max(extra, 0.45 + float(xs[f"berm_{side}_m"]) + float(xs[f"footpath_{side}_m"]) + 0.3)
    return base + extra


# ---------------------------------------------------------------------------------------------
# The ONE lat/lon -> game-frame conversion used by every roads-agent script (build_road_network.py,
# engineer_nz_roads.py, measure_centreline_offsets.py). Frame v1 = spherical equirectangular about the map centre.
# Switching to frame v2 (scripts/nz_frame.py, transverse Mercator on GRS80) is a change to this function only.
# ---------------------------------------------------------------------------------------------
FRAME_VERSION = 1
_C_LAT, _C_LON = -44.993, 168.772


def latlon_to_game_cm(lat, lon):
    k = math.cos(math.radians(_C_LAT))
    return (math.radians(lon - _C_LON) * 6378137.0 * k * 100.0, -math.radians(lat - _C_LAT) * 6378137.0 * 100.0)


def game_cm_to_latlon(x_cm, y_cm):
    """Inverse of latlon_to_game_cm (frame v1): used to re-project existing game-frame geometry pointwise."""
    k = math.cos(math.radians(_C_LAT))
    return (_C_LAT - math.degrees(y_cm / 100.0 / 6378137.0), _C_LON + math.degrees(x_cm / 100.0 / (6378137.0 * k)))
