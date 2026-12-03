"""Game road frame helpers: distances from arbitrary points to the game roads.

engineered = ue5/NZDrive/Content/NZData/roads_engineered.json (145 roads built today)
street     = every way in the project's own OSM road file data/cache/osm/queenstown_roads.json (being built by the
             roads agent); width = roads_ue5.json width where the way id matches, else the project's class median.
"""
from __future__ import annotations

import json

import numpy as np
import shapely
from shapely.geometry import LineString
from shapely.strtree import STRtree

from common import REPO, NZDATA, latlon_to_game_cm

STREET_W_DEFAULT_CM = {"trunk": 760, "primary": 760, "secondary": 720, "tertiary": 720, "secondary_link": 520,
                       "tertiary_link": 520, "trunk_link": 520, "residential": 580, "unclassified": 580, "track": 520}


def _lines():
    eng = json.loads((NZDATA / "roads_engineered.json").read_text())["roads"]
    ue5 = {r["id"]: r for r in json.loads((NZDATA / "roads_ue5.json").read_text())}
    osm = json.loads((REPO / "data/cache/osm/queenstown_roads.json").read_text())["elements"]
    el = [LineString([(p[0], p[1]) for p in r["points_cm"]]) for r in eng]
    ew = np.array([r.get("width_cm", 700) for r in eng], float)
    sl, sw, sid, sname = [], [], [], []
    for e in osm:
        g = e.get("geometry") or []
        if len(g) < 2:
            continue
        xs, ys = latlon_to_game_cm(np.array([p["lat"] for p in g]), np.array([p["lon"] for p in g]))
        sl.append(LineString(np.c_[xs, ys]))
        hw = e.get("tags", {}).get("highway")
        sw.append(ue5[e["id"]]["width_cm"] if e["id"] in ue5 else STREET_W_DEFAULT_CM.get(hw, 580))
        sid.append(e["id"]); sname.append(e.get("tags", {}).get("name") or hw)
    return el, ew, sl, np.array(sw, float), sid, sname


class RoadFrame:
    def __init__(self):
        self.el, self.ew, self.sl, self.sw, self.sid, self.sname = _lines()
        self.et, self.st = STRtree(self.el), STRtree(self.sl)

    def distances(self, x_cm, y_cm, chunk=200000):
        """Returns dict of arrays (metres): d_eng_centre, d_street_centre, d_street_edge, street_idx."""
        x_cm = np.asarray(x_cm, float); y_cm = np.asarray(y_cm, float)
        n = len(x_cm)
        out = {k: np.empty(n) for k in ("d_eng_centre", "d_street_centre", "d_street_edge")}
        out["street_idx"] = np.empty(n, int)
        for a in range(0, n, chunk):
            b = min(n, a + chunk)
            pts = shapely.points(x_cm[a:b], y_cm[a:b])
            (pi, li), d = self.et.query_nearest(pts, return_distance=True, all_matches=False)
            o = np.empty(b - a); o[pi] = d; out["d_eng_centre"][a:b] = o / 100
            (pi, li), d = self.st.query_nearest(pts, return_distance=True, all_matches=False)
            o = np.empty(b - a); o[pi] = d
            si = np.empty(b - a, int); si[pi] = li
            out["d_street_centre"][a:b] = o / 100
            out["d_street_edge"][a:b] = (o - self.sw[si] / 2) / 100
            out["street_idx"][a:b] = si
        return out
