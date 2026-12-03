"""Single lat/lon -> game-frame conversion for every civil script (frame switch = one environment variable).

NZ_FRAME=2 uses frame v2 (true-scale transverse Mercator, scripts/nz_frame.py); anything else keeps the legacy
frame v1 (spherical equirectangular) that every current product is built in. When the coordinator announces the
switch, set NZ_FRAME=2 and regenerate: extract_nz_signage.py, place_nz_roadside.py, generate_nz_bridges.py.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nz_frame as _F  # noqa: E402

FRAME = 2 if os.environ.get("NZ_FRAME", "1") == "2" else 1


def ll2ue(lat, lon):
    """Degrees (NZGD2000/WGS84) -> game (X_cm east, Y_cm south) in the active frame."""
    if FRAME == 2:
        x, y = _F.latlon_to_game(lat, lon)
    else:
        x, y = _F.v1_latlon_to_game(lat, lon)
    return float(x), float(y)
