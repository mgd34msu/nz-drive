#!/usr/bin/env python3
"""Check the LiDAR terrain (and the current game heightmap) against LINZ geodetic marks / trig stations inside the
game extent.

Mark codes come from OpenStreetMap survey points (man_made=survey_point, ref = LINZ geodetic code) in the Geofabrik
NZ extract plus a sweep of the LINZ code block A3xx used in this district (args: other 2-char prefixes); each mark's official record (NZGD2000 position, NZVD2016 height) is then read from the LINZ geodetic
database API (https://www.geodesy.linz.govt.nz/api/gdbweb/mark?code=CODE). Positions go into the EXISTING game frame
(frame 1, scripts/real_data/common.py latlon_to_game_cm); terrain heights are sampled at that point from:
  * the 1 m LiDAR DEM (bare earth) and DSM, nearest pixel and bilinear, plus the min/max in a 3 m window
  * the game heightmap currently in NZData (map_manifest.json grid and Z encoding)
Output: data/real/qa/geodetic_marks_check.json (+ .csv). Light job.
Note: many trig stations stand on a pillar or beacon, so the mark (top of pillar / ground mark) can be above or below
bare earth by up to ~1.5 m; marks on summits are compared with the 3 m window maximum as well.
"""
from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import osmium
from scipy.ndimage import map_coordinates

from common import CACHE, REAL, QA, NZDATA, MANIFEST, HX, HY, grid, latlon_to_game_cm, game_bounds_latlon, cached_json

PBF = CACHE / "osm" / "nz-latest.osm.pbf"
API = "https://www.geodesy.linz.govt.nz/api/gdbweb/mark"


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def osm_marks():
    lon0, lat0, lon1, lat1 = game_bounds_latlon(pad_m=0)
    out = []
    for o in osmium.FileProcessor(str(PBF), osmium.osm.NODE).with_filter(osmium.filter.KeyFilter("man_made")):
        if o.tags.get("man_made") != "survey_point":
            continue
        l = o.location
        if lon0 <= l.lon <= lon1 and lat0 <= l.lat <= lat1:
            out.append({"osm_id": o.id, "ref": o.tags.get("ref"), "name": o.tags.get("name"),
                        "osm_lat": l.lat, "osm_lon": l.lon, "osm_ele": o.tags.get("ele"),
                        "survey_point_structure": o.tags.get("survey_point:structure")})
    return out


def fetch_mark(code):
    """GDB record for a code, cached (negative results cached as {})."""
    f = CACHE / "linz_gdb" / f"{code}.json"
    if f.exists():
        return json.loads(f.read_text())
    from common import session
    f.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(3):
        try:
            r = session().get(API, params={"code": code}, timeout=30)
            if r.status_code == 200:
                f.write_text(r.text); return r.json()
            if r.status_code in (400, 404):
                f.write_text("{}"); return {}
        except Exception:  # noqa
            time.sleep(2)
    return {}


def local_height(rec):
    """Authoritative height in any other vertical datum (e.g. DUNEHT1958) when NZVD2016 is absent."""
    for vd in rec.get("vdatum") or []:
        for h in vd.get("height") or []:
            if h.get("status") == "AUTH" and isinstance(h.get("height"), (int, float)):
                return float(h["height"]), vd.get("coordsys"), h.get("hgt_order")
    return None


def nzvd2016(rec):
    """Pull the NZVD2016 height from a GDB mark record (searching the vdatum/datum lists)."""
    best = None
    def scan(o):
        nonlocal best
        if isinstance(o, dict):
            cs = str(o.get("coordsys") or o.get("cos_name") or "")
            if "NZVD2016" in cs.upper() and o.get("status", "AUTH") == "AUTH":
                for k in ("height", "value", "orthometric_height"):
                    if isinstance(o.get(k), (int, float)):
                        best = (float(o[k]), o.get("crd_order"), cs)
                        return
            for v in o.values():
                scan(v)
        elif isinstance(o, list):
            for v in o:
                scan(v)
    scan(rec.get("vdatum"))
    if best is None:
        scan(rec)
    return best


def main():
    marks = osm_marks()
    log(f"{len(marks)} OSM survey points in the extent ({sum(1 for m in marks if m['ref'])} with a ref)")
    # OSM only knows a few marks; sweep the LINZ code blocks used in this district (all OSM codes here are A3xx)
    known = {(m["ref"] or "").strip().upper() for m in marks}
    alnum = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    sweep = [p + a + b for p in sys.argv[1:] or ["A3"] for a in alnum for b in alnum]
    lon0, lat0, lon1, lat1 = game_bounds_latlon(pad_m=0)
    added = 0
    for i, code in enumerate(sweep):
        if code in known:
            continue
        rec = fetch_mark(code)
        c = rec.get("coordinate") if rec else None
        if c and c.get("latitude") is not None and lat0 <= c["latitude"] <= lat1 and lon0 <= c["longitude"] <= lon1:
            marks.append({"osm_id": None, "ref": code, "name": rec.get("name"), "osm_lat": c["latitude"],
                          "osm_lon": c["longitude"], "osm_ele": None, "survey_point_structure": None})
            added += 1
        if i % 200 == 0:
            log(f"  sweep {i}/{len(sweep)}: {added} extra marks in extent")
    log(f"{len(marks)} candidate marks after sweep")
    W, H, tr = grid(1.0)
    dem = np.load(CACHE / "lidar/lidar_dem_1m.npy", mmap_mode="r")
    dsm = np.load(CACHE / "lidar/lidar_dsm_1m.npy", mmap_mode="r")
    from common import load_heightmap_m, SX, SY
    hm = load_heightmap_m()
    rows = []
    for m in marks:
        code = (m["ref"] or "").strip().upper()
        if not code or len(code) > 6:
            continue
        rec = fetch_mark(code)
        if not rec or "coordinate" not in rec or rec["coordinate"].get("latitude") is None:
            continue
        c = rec["coordinate"]
        lat, lon = float(c["latitude"]), float(c["longitude"])
        h = nzvd2016(rec)
        x, y = latlon_to_game_cm(lat, lon)
        x, y = float(x), float(y)
        col = (x + HX) / (2 * HX / W) - 0.5
        row = (y + HY) / (2 * HY / H) - 0.5
        r = {"code": code, "name": rec.get("name"), "mark_type": rec["mark_data"].get("mark_type"),
             "beacon_type": rec["mark_data"].get("beacon_type"), "status": rec["mark_data"].get("status"),
             "lat": lat, "lon": lon, "game_x_cm": round(x, 1), "game_y_cm": round(y, 1),
             "nzgd2000_ellipsoidal_h_m": c.get("height"), "coord_order": c.get("crd_order"),
             "nzvd2016_h_m": h[0] if h else None, "nzvd2016_order": h[1] if h else None,
             "local_vd_h_m": (local_height(rec) or (None,))[0] if not h else None,
             "local_vd": (local_height(rec) or (None, None))[1] if not h else None,
             "osm_ele_tag_m": m["osm_ele"],
             "osm_vs_linz_position_m": round(float(np.hypot(*(np.array(latlon_to_game_cm(m["osm_lat"], m["osm_lon"])) - np.array([x, y])))) / 100, 2)}
        if 1 <= col < W - 2 and 1 <= row < H - 2:
            ic, ir = int(round(col)), int(round(row))
            win_dem = np.asarray(dem[ir - 1:ir + 2, ic - 1:ic + 2])
            win_dsm = np.asarray(dsm[ir - 1:ir + 2, ic - 1:ic + 2])
            blk = np.asarray(dem[int(row) - 1:int(row) + 3, int(col) - 1:int(col) + 3], dtype=np.float64)
            bil = float(map_coordinates(np.nan_to_num(blk, nan=np.nan), [[row - (int(row) - 1)], [col - (int(col) - 1)]], order=1)[0]) \
                if np.isfinite(blk).all() else None
            r.update({"lidar_dem_nearest_m": None if not np.isfinite(dem[ir, ic]) else round(float(dem[ir, ic]), 3),
                      "lidar_dem_bilinear_m": None if bil is None else round(bil, 3),
                      "lidar_dem_3m_max_m": None if not np.isfinite(win_dem).any() else round(float(np.nanmax(win_dem)), 3),
                      "lidar_dsm_3m_max_m": None if not np.isfinite(win_dsm).any() else round(float(np.nanmax(win_dsm)), 3)})
        fi = (x + HX) / SX; fj = (y + HY) / SY
        r["game_heightmap_m"] = round(float(map_coordinates(hm, [[fj], [fi]], order=1)[0]), 3)
        if r["nzvd2016_h_m"] is not None:
            for k in ("lidar_dem_bilinear_m", "lidar_dem_3m_max_m", "game_heightmap_m"):
                if r.get(k) is not None:
                    r["diff_" + k[:-2] + "_minus_mark_m"] = round(r[k] - r["nzvd2016_h_m"], 3)
        elif r.get("local_vd_h_m") is not None and r.get("lidar_dem_bilinear_m") is not None:
            # local datum (e.g. Dunedin-Bluff / DUNEHT1958): offset to NZVD2016 is a few decimetres; reported separately
            r["diff_lidar_dem_bilinear_minus_local_vd_mark_m"] = round(r["lidar_dem_bilinear_m"] - r["local_vd_h_m"], 3)
        if r.get("nzvd2016_h_m") is None and r.get("local_vd_h_m") is not None:
            r["diff_game_heightmap_minus_local_vd_mark_m"] = round(r["game_heightmap_m"] - r["local_vd_h_m"], 3)
        rows.append(r)
        log(f"  {code:6s} {str(r['name'])[:18]:18s} NZVD2016 {r['nzvd2016_h_m']}  LiDAR {r.get('lidar_dem_bilinear_m')}  heightmap {r['game_heightmap_m']}")
    def st(key):
        a = np.array([r[key] for r in rows if r.get(key) is not None])
        if len(a) == 0:
            return None
        return {"n": int(len(a)), "mean_m": round(float(a.mean()), 3), "median_m": round(float(np.median(a)), 3),
                "rms_m": round(float(np.sqrt((a ** 2).mean())), 3), "min_m": round(float(a.min()), 3), "max_m": round(float(a.max()), 3)}
    out = {"note": __doc__.strip(), "frame": "existing game frame (frame 1, equirectangular); heights NZVD2016 m",
           "summary": {"marks_in_extent_osm": len(marks), "marks_with_linz_record": len(rows),
                       "marks_with_nzvd2016": sum(1 for r in rows if r["nzvd2016_h_m"] is not None),
                       "lidar_dem_minus_mark": st("diff_lidar_dem_bilinear_minus_mark_m"),
                       "lidar_dem_3m_max_minus_mark": st("diff_lidar_dem_3m_max_minus_mark_m"),
                       "game_heightmap_minus_mark": st("diff_game_heightmap_minus_mark_m"),
                       "lidar_dem_minus_local_datum_mark (not NZVD2016)": st("diff_lidar_dem_bilinear_minus_local_vd_mark_m"),
                       "game_heightmap_minus_local_datum_mark (not NZVD2016)": st("diff_game_heightmap_minus_local_vd_mark_m"),
                       "game_heightmap_used": f"{MANIFEST['heightmap_file']} ({MANIFEST['heightmap_size']} grid) as in NZData at run time"},
           "marks": sorted(rows, key=lambda r: -(r["nzvd2016_h_m"] or 0))}
    (QA / "geodetic_marks_check.json").write_text(json.dumps(out, indent=1))
    if rows:
        keys = list(dict.fromkeys(k for r in rows for k in r))
        with open(QA / "geodetic_marks_check.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=keys); w.writeheader(); w.writerows(rows)
    log(json.dumps(out["summary"]))


if __name__ == "__main__":
    main()
