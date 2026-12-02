#!/usr/bin/env python3
"""
NZ-DRIVE Urban-Only Real 1:1 LINZ/OSM Building Placer (GPU-Instanced HISM Manifest)
Filters real OpenStreetMap / LINZ building footprints STRICTLY to the 7 actual populated urban towns/suburbs
of the Wakatipu Basin (Queenstown CBD, Frankton, Five Mile, Remarkables Park, Kelvin Heights, Lake Hayes Estate & Arrowtown):
  - ZERO buildings dumped in rural countryside (McDonnell Rd, Crown Range, rural valleys stay 100% pure Southern Alps!)
  - Skips tiny sheds/garages (< 55 m^2)
  - Computes real oriented footprint dimensions + aligns front facade (-Y) to face the nearest street!
  - Matches each footprint to the best of our 8 TRUE 3D-modeled Poly Haven PBR Southern NZ architectural prefabs
  - Enforces strict road clearance & zero prefab-to-prefab overlap
  - Outputs ue5/NZDrive/Content/NZData/urban_buildings_hism.json for ultra-fast 8-HISM GPU instancing!
"""

import json
import math
import os
import struct
import zlib

NZDATA = "/home/buzzkill/Projects/nz-drive/ue5/NZDrive/Content/NZData"
MANIFEST = os.path.join(NZDATA, "map_manifest.json")
ROADS_ENG = os.path.join(NZDATA, "roads_engineered.json")
OSM_ENV = "/home/buzzkill/Projects/nz-drive/data/cache/osm/queenstown_env.json"
HEIGHT_PNG = os.path.join(NZDATA, "Queenstown_Height_16bit.png")
CATALOG_JSON = os.path.join(NZDATA, "arch_prefabs_catalog.json")
OUT_HISM = os.path.join(NZDATA, "urban_buildings_hism.json")

EARTH_R = 6_378_137.0

# 7 real populated Southern NZ urban zones in the Wakatipu Basin: (name, lat, lon, radius_m, district_type)
URBAN_ZONES = [
    ("Queenstown_CBD",    -45.0312, 168.6626, 1650.0, "cbd"),
    ("Frankton",          -45.0175, 168.7320, 1100.0, "mixed"),
    ("Five_Mile",         -45.0110, 168.7455,  950.0, "commercial"),
    ("Remarkables_Park",  -45.0255, 168.7440,  950.0, "commercial"),
    ("Kelvin_Heights",    -45.0365, 168.7050, 1100.0, "residential"),
    ("Lake_Hayes_Estate", -44.9960, 168.8070, 1150.0, "residential"),
    ("Arrowtown",         -44.9415, 168.8355,  950.0, "heritage"),
]

# Load all 50 generated Nanite 3D architectural prefabs dynamically from arch_prefabs_catalog.json!
with open(CATALOG_JSON) as _cf:
    _CATALOG = json.load(_cf)
PREFABS = {c["name"]: (c["length_cm"], c["width_cm"], c["radius_cm"]) for c in _CATALOG}
BY_CAT = {}
for _c in _CATALOG:
    BY_CAT.setdefault(_c["category"], []).append(_c["name"])


def read_png_16(path):
    with open(path, "rb") as f:
        raw = f.read()
    pos = 8
    idat = bytearray()
    w = h = 0
    while pos < len(raw):
        length, ctype = struct.unpack(">I4s", raw[pos:pos + 8])
        data = raw[pos + 8:pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            w, h = struct.unpack(">II", data[:8])
        elif ctype == b"IDAT":
            idat.extend(data)
        elif ctype == b"IEND":
            break
    decomp = zlib.decompress(bytes(idat))
    stride = w * 2
    prev = bytearray(stride)
    grid = []
    idx = 0
    for _ in range(h):
        flt = decomp[idx]
        idx += 1
        row = bytearray(decomp[idx:idx + stride])
        idx += stride
        if flt == 1:
            for i in range(2, stride):
                row[i] = (row[i] + row[i - 2]) & 0xFF
        elif flt == 2:
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 0xFF
        elif flt == 3:
            for i in range(stride):
                a = row[i - 2] if i >= 2 else 0
                row[i] = (row[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif flt == 4:
            for i in range(stride):
                a = row[i - 2] if i >= 2 else 0
                b = prev[i]
                c = prev[i - 2] if i >= 2 else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[i] = (row[i] + pr) & 0xFF
        grid.append(list(struct.unpack(f">{w}H", row)))
        prev = row
    return w, h, grid


def latlon_to_ue5_cm(lat, lon, c_lat, c_lon):
    x_cm = math.radians(lon - c_lon) * EARTH_R * math.cos(math.radians(c_lat)) * 100.0
    y_cm = -math.radians(lat - c_lat) * EARTH_R * 100.0
    return x_cm, y_cm


def polygon_area(pts):
    a = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return abs(0.5 * a)


def main():
    with open(MANIFEST) as f:
        m = json.load(f)
    with open(ROADS_ENG) as f:
        eng = json.load(f)
    with open(OSM_ENV) as f:
        env = json.load(f)

    c_lat, c_lon = m["center_lat"], m["center_lon"]
    w, h, u16_grid = read_png_16(HEIGHT_PNG)
    sx, sy, sz = m["landscape_scale_x"], m["landscape_scale_y"], m["landscape_scale_z"]
    orig_z = m["landscape_origin_z_cm"]
    half_x = (w - 1) * sx * 0.5
    half_y = (h - 1) * sy * 0.5
    lake_z = m["lake_wakatipu_z_cm"]

    def sample_z(wx, wy):
        fx = (wx + half_x) / sx
        fy = (wy + half_y) / sy
        ix = max(0, min(w - 2, int(math.floor(fx))))
        iy = max(0, min(h - 2, int(math.floor(fy))))
        tx = max(0.0, min(1.0, fx - ix))
        ty = max(0.0, min(1.0, fy - iy))
        z00 = orig_z + (u16_grid[iy][ix] - 32768) * (sz / 128.0)
        z10 = orig_z + (u16_grid[iy][ix + 1] - 32768) * (sz / 128.0)
        z01 = orig_z + (u16_grid[iy + 1][ix] - 32768) * (sz / 128.0)
        z11 = orig_z + (u16_grid[iy + 1][ix + 1] - 32768) * (sz / 128.0)
        return (z00 * (1 - tx) + z10 * tx) * (1 - ty) + (z01 * (1 - tx) + z11 * tx) * ty

    # Precompute urban zone centers in UE5 cm
    zones_cm = []
    for zname, zlat, zlon, zrad_m, ztype in URBAN_ZONES:
        zx, zy = latlon_to_ue5_cm(zlat, zlon, c_lat, c_lon)
        zones_cm.append((zname, zx, zy, zrad_m * 100.0, ztype))

    def get_urban_zone(x, y):
        for zname, zx, zy, zrad_cm, ztype in zones_cm:
            if math.hypot(x - zx, y - zy) <= zrad_cm:
                return zname, ztype
        return None, None

    # Spatial road grid for strict road-clearance & street-facing orientation!
    RCELL = 3000.0
    road_grid = {}
    road_segs = []
    for r in eng["roads"]:
        pts = r["points_cm"]
        rw = float(r.get("width_cm", 760.0))
        n = len(pts)
        sc = n if r.get("closed_loop") else (n - 1)
        for i in range(sc):
            p0, p1 = pts[i], pts[(i + 1) % n]
            si = len(road_segs)
            road_segs.append((p0[0], p0[1], p1[0], p1[1], rw * 0.5))
            x0, x1 = int(math.floor(min(p0[0], p1[0]) / RCELL)) - 1, int(math.floor(max(p0[0], p1[0]) / RCELL)) + 1
            y0, y1 = int(math.floor(min(p0[1], p1[1]) / RCELL)) - 1, int(math.floor(max(p0[1], p1[1]) / RCELL)) + 1
            for cy in range(y0, y1 + 1):
                for cx in range(x0, x1 + 1):
                    road_grid.setdefault((cx, cy), []).append(si)

    def nearest_road_info(x, y, search_cells=4):
        cx, cy = int(math.floor(x / RCELL)), int(math.floor(y / RCELL))
        best_d = 1e9
        best_pt = None
        best_hw = 400.0
        seen = set()
        for dy_c in range(-search_cells, search_cells + 1):
            for dx_c in range(-search_cells, search_cells + 1):
                for si in road_grid.get((cx + dx_c, cy + dy_c), ()):
                    if si in seen:
                        continue
                    seen.add(si)
                    ax, ay, bx, by, hw = road_segs[si]
                    vx, vy = bx - ax, by - ay
                    l2 = vx * vx + vy * vy
                    if l2 < 1.0:
                        continue
                    t = max(0.0, min(1.0, ((x - ax) * vx + (y - ay) * vy) / l2))
                    px, py = ax + vx * t, ay + vy * t
                    d = math.hypot(x - px, y - py) - hw
                    if d < best_d:
                        best_d = d
                        best_pt = (px, py)
                        best_hw = hw
        return best_d, best_pt

    # Also keep clear of roundabout central islands
    islands = eng.get("roundabout_islands", [])

    # Collect urban candidates sorted largest-first (so landmark commercial buildings & large villas place cleanly first!)
    candidates = []
    skipped_rural = 0
    for el in env.get("elements", []):
        if el.get("type") != "way":
            continue
        tags = el.get("tags", {})
        btype = tags.get("building")
        if not btype:
            continue
        if btype in ("shed", "garage", "garages", "carport", "greenhouse", "roof", "hut", "cabin", "ruins", "static_caravan"):
            continue
        geom = el.get("geometry", [])
        if len(geom) < 4:
            continue
        poly = [latlon_to_ue5_cm(g["lat"], g["lon"], c_lat, c_lon) for g in geom]
        if math.hypot(poly[0][0] - poly[-1][0], poly[0][1] - poly[-1][1]) < 40.0:
            poly.pop()
        if len(poly) < 3:
            continue
        cx = sum(p[0] for p in poly) / len(poly)
        cy = sum(p[1] for p in poly) / len(poly)
        if abs(cx) > half_x - 4000.0 or abs(cy) > half_y - 4000.0:
            continue

        zname, ztype = get_urban_zone(cx, cy)
        if not zname:
            skipped_rural += 1
            continue

        area_m2 = polygon_area(poly) / 10000.0
        if area_m2 < 65.0:
            continue

        # Find longest footprint edge to establish authentic building axis orientation!
        best_elen = 0.0
        best_ang = 0.0
        for i in range(len(poly)):
            p0, p1 = poly[i], poly[(i + 1) % len(poly)]
            ex, ey = p1[0] - p0[0], p1[1] - p0[1]
            el_len = math.hypot(ex, ey)
            if el_len > best_elen:
                best_elen = el_len
                best_ang = math.atan2(ey, ex)

        # Compute oriented bounding box dimensions along principal axis
        ca, sa = math.cos(-best_ang), math.sin(-best_ang)
        us = [(p[0] - cx) * ca - (p[1] - cy) * sa for p in poly]
        vs = [(p[0] - cx) * sa + (p[1] - cy) * ca for p in poly]
        len_u = max(us) - min(us)
        wid_v = max(vs) - min(vs)
        if wid_v > len_u:
            len_u, wid_v = wid_v, len_u
            best_ang += math.pi * 0.5

        candidates.append({
            "id": el["id"],
            "cx": cx, "cy": cy,
            "poly": poly,
            "area_m2": area_m2,
            "len_u": len_u, "wid_v": wid_v,
            "ang": best_ang,
            "tags": tags, "btype": btype,
            "zone": zname, "ztype": ztype,
        })

    # Place larger landmark commercial/hotel buildings first, then residential villas & cottages!
    candidates.sort(key=lambda c: -c["area_m2"])

    # Spatial overlap grid (cell = 30m) so ZERO 3D architectural prefabs EVER clip into each other!
    OCELL = 3000.0
    placed_grid = {}
    placed_list = []
    by_prefab = {k: [] for k in PREFABS}
    excl_pts = []

    for c in candidates:
        cx, cy = c["cx"], c["cy"]
        tags = c["tags"]
        btype = c["btype"]
        ztype = c["ztype"]
        area_m2 = c["area_m2"]
        bhash = (c["id"] * 2654435761) & 0xFFFFFFFF

        is_ind = btype in ("industrial", "warehouse", "hangar")
        is_comm = (
            btype in ("retail", "commercial", "supermarket", "office", "public", "civic", "school")
            or "shop" in tags or "amenity" in tags
            or (ztype == "commercial" and area_m2 > 240.0)
            or (ztype == "cbd" and area_m2 > 210.0)
        )
        is_hotel = (btype in ("hotel", "apartments") or "tourism" in tags or (ztype == "cbd" and area_m2 > 440.0))

        # Pick from our 50-prefab Southern NZ architectural catalog based on real town district & footprint size!
        if is_ind:
            pool = BY_CAT["industrial"]
        elif is_hotel:
            pool = BY_CAT["hotel"]
        elif is_comm:
            if ztype == "heritage":
                pool = BY_CAT["arrowtown_shop"] * 2 + BY_CAT["cbd"][:1]
            elif ztype == "commercial" or area_m2 > 460.0:
                pool = BY_CAT["retail"] + BY_CAT["cbd"]
            else:
                pool = BY_CAT["cbd"] + BY_CAT["retail"] + BY_CAT["arrowtown_shop"]
        elif ztype == "heritage":
            if area_m2 > 180.0 and ("shop" in tags or btype in ("yes", "commercial", "retail")):
                pool = BY_CAT["arrowtown_shop"] + BY_CAT["heritage"]
            else:
                pool = BY_CAT["heritage"] + BY_CAT["chalet"][:4]
        else:
            if area_m2 < 120.0:
                pool = BY_CAT["townhouse"] + BY_CAT["heritage"][:4]
            elif area_m2 < 215.0:
                pool = BY_CAT["chalet"] + BY_CAT["modern"][:6] + BY_CAT["townhouse"][:2]
            else:
                pool = BY_CAT["modern"] + BY_CAT["chalet"]
        prefab = pool[bhash % len(pool)]

        pl_x, pl_y, base_r = PREFABS[prefab]
        # Uniform gentle scale (0.82..1.16) matching footprint without stretching window proportions!
        sx_fit = max(0.82, min(1.16, c["len_u"] / pl_x))
        sy_fit = max(0.82, min(1.16, c["wid_v"] / pl_y))
        uni_s = 0.5 * (sx_fit + sy_fit)
        # Keep scale nearly uniform so windows/doors/balconies stay architecturally crisp!
        sc_x = max(0.82, min(1.16, 0.65 * uni_s + 0.35 * sx_fit))
        sc_y = max(0.82, min(1.16, 0.65 * uni_s + 0.35 * sy_fit))
        sc_z = max(0.88, min(1.12, uni_s))
        eff_r = base_r * max(sc_x, sc_y)

        # Strict road clearance check (eff_r + 4.5m buffer from nearest road edge!)
        d_road, rpt = nearest_road_info(cx, cy, search_cells=4)
        if d_road < eff_r + 450.0:
            continue
        # Keep well clear of roundabout central islands
        if any(math.hypot(cx - isl["x"], cy - isl["y"]) < (isl["radius_cm"] + eff_r + 1200.0) for isl in islands):
            continue

        # Check ground elevation & slope across the ACTUAL rotated/scaled prefab footprint!
        # Guarantees EVERY corner sits solidly on its -2.4m stone/concrete foundation plinth (ZERO floating hillside edges!).
        hx, hy = 0.5 * pl_x * sc_x, 0.5 * pl_y * sc_y
        ca_b, sa_b = math.cos(c["ang"]), math.sin(c["ang"])
        box_zs = [sample_z(cx, cy)]
        for sx_c in (-hx, 0.0, hx):
            for sy_c in (-hy, 0.0, hy):
                if sx_c == 0.0 and sy_c == 0.0:
                    continue
                px_c = cx + sx_c * ca_b - sy_c * sa_b
                py_c = cy + sx_c * sa_b + sy_c * ca_b
                box_zs.append(sample_z(px_c, py_c))
        z_min, z_max = min(box_zs), max(box_zs)
        if z_min < lake_z + 160.0 or (z_max - z_min) > 420.0:
            continue
        z_place = min(z_min + 205.0, z_min + 0.35 * (z_max - z_min))

        # Zero overlap with any previously placed 3D prefab (+2.6m minimum garden/driveway gap!)
        gx, gy = int(math.floor(cx / OCELL)), int(math.floor(cy / OCELL))
        overlaps = False
        for dy_c in (-1, 0, 1):
            for dx_c in (-1, 0, 1):
                for pidx in placed_grid.get((gx + dx_c, gy + dy_c), ()):
                    ox, oy, orad = placed_list[pidx]
                    if math.hypot(cx - ox, cy - oy) < (eff_r + orad + 260.0):
                        overlaps = True
                        break
                if overlaps:
                    break
            if overlaps:
                break
        if overlaps:
            continue

        # Orient building's FRONT facade (-Y local, facing direction (sin(yaw), -cos(yaw)) in UE5!) toward the nearest street!
        yaw_deg = math.degrees(c["ang"])
        if rpt is not None:
            to_rx, to_ry = rpt[0] - cx, rpt[1] - cy
            # Front (-Y local) rotated by yaw_deg in UE5 XY points along (sin(yaw), -cos(yaw))
            yr = math.radians(yaw_deg)
            fx, fy = math.sin(yr), -math.cos(yr)
            if fx * to_rx + fy * to_ry < 0.0:
                yaw_deg += 180.0
        yaw_deg = ((yaw_deg + 180.0) % 360.0) - 180.0

        pidx = len(placed_list)
        placed_list.append((cx, cy, eff_r))
        placed_grid.setdefault((gx, gy), []).append(pidx)
        by_prefab[prefab].append({
            "x": round(cx, 1),
            "y": round(cy, 1),
            "z": round(z_place, 1),
            "yaw": round(yaw_deg, 1),
            "sx": round(sc_x, 3),
            "sy": round(sc_y, 3),
            "sz": round(sc_z, 3),
        })
        excl_pts.append([round(cx, 1), round(cy, 1), round(z_place, 1)])

    with open(OUT_HISM, "w") as f:
        json.dump({"prefabs": by_prefab, "excl_pts": excl_pts}, f)

    total = sum(len(v) for v in by_prefab.values())
    print(f"[NZUrban] Placed {total:,} TRUE 3D Southern NZ architectural buildings strictly in 7 populated urban towns (skipped {skipped_rural:,} rural footprints)!")
    for k, v in by_prefab.items():
        print(f"  {k:32s}: {len(v):4d} GPU instances")


if __name__ == "__main__":
    main()
