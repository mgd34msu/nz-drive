#!/usr/bin/env python3
"""
Fetch OFFICIAL Queenstown Lakes District Council (QLDC) GIS RAMM Streetlights
(exact real-world WGS84 GPS coordinates of every streetlight pole in Queenstown,
Frankton, Five Mile, Remarkables Park, Kelvin Heights, Lake Hayes & Arrowtown)
and project them into exact 1:1 NZ-DRIVE UE5 world coordinates (cm) with
exact Landscape height Z and luminaire arm yaw facing the nearest road!

Source: QLDC Spatial Data Hub / RAMM Streetlights FeatureServer (CC-BY 4.0)
  https://services1.arcgis.com/9YyqaQtDdDR8tupG/arcgis/rest/services/Streetlights/FeatureServer/0
"""
import json
import math
import os
import urllib.parse
import urllib.request
import numpy as np
from PIL import Image

REPO = "/home/buzzkill/Projects/nz-drive"
NZDATA = os.path.join(REPO, "ue5", "NZDrive", "Content", "NZData")
OUT_JSON = os.path.join(NZDATA, "qldc_streetlights.json")
URL_BASE = "https://services1.arcgis.com/9YyqaQtDdDR8tupG/arcgis/rest/services/Streetlights/FeatureServer/0/query"
EARTH_R = 6378137.0


def latlon_to_ue5_cm(lat, lon, c_lat, c_lon):
    x_cm = math.radians(lon - c_lon) * EARTH_R * math.cos(math.radians(c_lat)) * 100.0
    y_cm = -math.radians(lat - c_lat) * EARTH_R * 100.0
    return x_cm, y_cm


def fetch_all_qldc_lamps(lon_min, lat_min, lon_max, lat_max):
    all_feats = []
    offset = 0
    page = 1000
    bbox_str = f"{lon_min},{lat_min},{lon_max},{lat_max}"
    while True:
        params = {
            "where": "1=1",
            "geometry": bbox_str,
            "geometryType": "esriGeometryEnvelope",
            "inSR": "4326",
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": "objectid,pole_id,road_id,pole_purpose,pole_owner,pole_no",
            "outSR": "4326",
            "resultOffset": str(offset),
            "resultRecordCount": str(page),
            "f": "json",
        }
        url = URL_BASE + "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": "NZ-Drive-UE5/1.0"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        feats = data.get("features", [])
        if not feats:
            break
        all_feats.extend(feats)
        print(f"  Fetched {len(all_feats)} official QLDC streetlight poles...", flush=True)
        if not data.get("exceededTransferLimit") and len(feats) < page:
            break
        offset += len(feats)
    return all_feats


def main():
    with open(os.path.join(NZDATA, "map_manifest.json")) as f:
        m = json.load(f)
    with open(os.path.join(NZDATA, "roads_engineered.json")) as f:
        er = json.load(f)

    c_lat, c_lon = float(m["center_lat"]), float(m["center_lon"])
    sx = float(m["landscape_scale_x"])
    sy = float(m["landscape_scale_y"])
    sz = float(m["landscape_scale_z"])
    orig_z = float(m["landscape_origin_z_cm"])
    lake_z = float(m["lake_wakatipu_z_cm"])

    hm = np.array(Image.open(os.path.join(NZDATA, "Queenstown_Height_16bit.png")), dtype=np.float64)
    h, w = hm.shape
    half_x = (w - 1) * sx * 0.5
    half_y = (h - 1) * sy * 0.5

    # Compute exact WGS84 bbox matching our 18.9km x 12.2km map
    dlat = math.degrees((half_y / 100.0) / EARTH_R)
    dlon = math.degrees((half_x / 100.0) / (EARTH_R * math.cos(math.radians(c_lat))))
    lon_min, lon_max = c_lon - dlon, c_lon + dlon
    lat_min, lat_max = c_lat - dlat, c_lat + dlat

    print(f"[QLDC] Querying official RAMM Streetlights in map bbox lon=[{lon_min:.4f},{lon_max:.4f}] lat=[{lat_min:.4f},{lat_max:.4f}]")
    feats = fetch_all_qldc_lamps(lon_min, lat_min, lon_max, lat_max)
    print(f"[QLDC] Returned {len(feats)} official QLDC streetlight features!")

    def sample_z(wx, wy):
        fx = (wx + half_x) / sx
        fy = (wy + half_y) / sy
        if not (2 <= fx <= w - 3 and 2 <= fy <= h - 3):
            return None
        ix = int(math.floor(fx))
        iy = int(math.floor(fy))
        tx = fx - ix
        ty = fy - iy
        z00 = orig_z + (hm[iy, ix] - 32768.0) * (sz / 128.0)
        z10 = orig_z + (hm[iy, ix + 1] - 32768.0) * (sz / 128.0)
        z01 = orig_z + (hm[iy + 1, ix] - 32768.0) * (sz / 128.0)
        z11 = orig_z + (hm[iy + 1, ix + 1] - 32768.0) * (sz / 128.0)
        return (z00 * (1 - tx) + z10 * tx) * (1 - ty) + (z01 * (1 - tx) + z11 * tx) * ty

    # Build fast spatial grid of engineered road segments (25m cells)
    CELL = 2500.0
    road_grid = {}
    road_segs = []
    for r in er.get("roads", []):
        pts = r.get("points_cm", [])
        hw = float(r.get("width_cm", 760.0)) * 0.5
        for i in range(len(pts) - 1):
            ax, ay = float(pts[i][0]), float(pts[i][1])
            bx, by = float(pts[i + 1][0]), float(pts[i + 1][1])
            sidx = len(road_segs)
            road_segs.append((ax, ay, bx, by, hw))
            x0 = int(math.floor(min(ax, bx) / CELL)) - 1
            x1 = int(math.floor(max(ax, bx) / CELL)) + 1
            y0 = int(math.floor(min(ay, by) / CELL)) - 1
            y1 = int(math.floor(max(ay, by) / CELL)) + 1
            for cx in range(x0, x1 + 1):
                for cy in range(y0, y1 + 1):
                    road_grid.setdefault((cx, cy), []).append(sidx)

    lamps = []
    seen = set()
    skipped_far_or_oob = 0

    for ft in feats:
        geom = ft.get("geometry") or {}
        lon, lat = geom.get("x"), geom.get("y")
        if lon is None or lat is None:
            continue
        x_cm, y_cm = latlon_to_ue5_cm(float(lat), float(lon), c_lat, c_lon)
        key = (int(round(x_cm / 150.0)), int(round(y_cm / 150.0)))
        if key in seen:
            continue
        seen.add(key)

        z_cm = sample_z(x_cm, y_cm)
        if z_cm is None or z_cm < lake_z + 50.0:
            skipped_far_or_oob += 1
            continue

        # Find nearest road segment to orient luminaire arm toward the road & guarantee zero carriageway intrusion!
        cx, cy = int(math.floor(x_cm / CELL)), int(math.floor(y_cm / CELL))
        best_d = 1e18
        best_px, best_py = x_cm, y_cm
        best_hw = 380.0
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for sidx in road_grid.get((cx + dx, cy + dy), ()):
                    ax, ay, bx, by, hw = road_segs[sidx]
                    vx, vy = bx - ax, by - ay
                    l2 = vx * vx + vy * vy
                    t = 0.0 if l2 < 1.0 else max(0.0, min(1.0, ((x_cm - ax) * vx + (y_cm - ay) * vy) / l2))
                    px, py = ax + vx * t, ay + vy * t
                    d = math.hypot(x_cm - px, y_cm - py)
                    if d < best_d:
                        best_d = d
                        best_px, best_py = px, py
                        best_hw = hw

        # Only keep poles near our modeled road network (within 22m of an engineered road, never floating in unmodeled alleys!)
        if best_d > 2200.0:
            skipped_far_or_oob += 1
            continue

        # Ensure zero pole ever clips inside modeled asphalt lane (keep >= 1.5m outside white edge line!)
        min_edge = best_hw + 165.0
        if best_d < min_edge:
            if best_d < 10.0:
                skipped_far_or_oob += 1
                continue
            nx = (x_cm - best_px) / best_d
            ny = (y_cm - best_py) / best_d
            x_cm = best_px + nx * min_edge
            y_cm = best_py + ny * min_edge
            # Re-verify didn't push into another adjacent lane (Y-split / roundabout merge!)
            too_close_other = False
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for sidx in road_grid.get((cx + dx, cy + dy), ()):
                        ax, ay, bx, by, hw = road_segs[sidx]
                        vx, vy = bx - ax, by - ay
                        l2 = vx * vx + vy * vy
                        t = 0.0 if l2 < 1.0 else max(0.0, min(1.0, ((x_cm - ax) * vx + (y_cm - ay) * vy) / l2))
                        if math.hypot(x_cm - (ax + vx * t), y_cm - (ay + vy * t)) < hw + 130.0:
                            too_close_other = True
                            break
                    if too_close_other:
                        break
            if too_close_other:
                skipped_far_or_oob += 1
                continue
            z2 = sample_z(x_cm, y_cm)
            if z2 is not None:
                z_cm = z2

        yaw_deg = math.degrees(math.atan2(best_py - y_cm, best_px - x_cm)) % 360.0
        lamps.append({
            "x": round(x_cm, 1),
            "y": round(y_cm, 1),
            "z": round(z_cm - 14.0, 1),
            "yaw": round(yaw_deg, 1),
        })

    out = {
        "source": "Queenstown Lakes District Council (QLDC) GIS RAMM Streetlights FeatureServer (CC-BY 4.0)",
        "count": len(lamps),
        "lamps": lamps,
    }
    with open(OUT_JSON, "w") as f:
        json.dump(out, f)
    print(f"[QLDC] SAVED {len(lamps):,} OFFICIAL REAL-WORLD QLDC STREETLIGHT POLES -> {OUT_JSON} (filtered={skipped_far_or_oob})")


if __name__ == "__main__":
    main()
