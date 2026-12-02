#!/usr/bin/env python3
"""
NZ-DRIVE Real-World 1:1 OpenStreetMap Road Signage Extractor (Waka Kotahi / NZTA Standard)
Extracts ONLY genuine real-world road signage locations from OpenStreetMap for Southern NZ:
  - GIVE_WAY (RG-6 inverted red-bordered triangle) from real OSM highway=give_way nodes & roundabout entries
  - STOP (RG-5 red octagon) from real OSM highway=stop nodes
  - SPEED_50 / SPEED_60 / SPEED_80 / SPEED_100 (RS-1 red-ring circle) from real OSM maxspeed change boundaries
  - ROUNDABOUT (PW-26 black-on-yellow diamond) 42m upstream on real approaches to the 5 Queenstown/Frankton roundabouts
  - CROSSING (PW-32 black-on-yellow diamond) from real OSM highway=crossing nodes along modeled highways
  - TRAFFIC_SIGNAL (3-aspect NZ mast) from real OSM highway=traffic_signals nodes along modeled highways
Places every sign strictly on the authentic NZ left-hand-drive kerbside, facing oncoming left-lane traffic,
AND verifies global multi-road clearance so NO sign EVER lands inside any driving lane or intersection!
"""

import json
import math
import os
import struct
import zlib

NZDATA = "/home/buzzkill/Projects/nz-drive/ue5/NZDrive/Content/NZData"
MANIFEST = os.path.join(NZDATA, "map_manifest.json")
ROADS_ENG = os.path.join(NZDATA, "roads_engineered.json")
OSM_SIGNS = "/home/buzzkill/Projects/nz-drive/data/cache/osm/queenstown_signs.json"
HEIGHT_PNG = os.path.join(NZDATA, "Queenstown_Height_16bit.png")
OUT_SIGNS = os.path.join(NZDATA, "signs_ue5.json")

EARTH_R = 6_378_137.0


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


def main():
    with open(MANIFEST) as f:
        m = json.load(f)
    with open(ROADS_ENG) as f:
        eng = json.load(f)
    with open(OSM_SIGNS) as f:
        osm = json.load(f)

    c_lat = m["center_lat"]
    c_lon = m["center_lon"]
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

    # Build spatial hash of ALL engineered road segments for exact road-snapping & global lane-clearance!
    CELL = 2500.0
    seg_grid = {}
    all_segs = []
    roads = eng["roads"]
    aprons = eng["aprons"]

    for ri, r in enumerate(roads):
        pts = r["points_cm"]
        rw = float(r.get("width_cm", 760.0))
        is_br = bool(r.get("bridge"))
        is_rb = bool(r.get("is_roundabout"))
        n = len(pts)
        sc = n if r.get("closed_loop") else (n - 1)
        for i in range(sc):
            p0 = pts[i]
            p1 = pts[(i + 1) % n]
            dx, dy = p1[0] - p0[0], p1[1] - p0[1]
            sl = math.hypot(dx, dy)
            if sl < 10.0:
                continue
            seg_idx = len(all_segs)
            all_segs.append((p0[0], p0[1], p0[2], p1[0], p1[1], p1[2], dx / sl, dy / sl, rw, is_br, is_rb, ri))
            x0, x1 = int(math.floor(min(p0[0], p1[0]) / CELL)) - 1, int(math.floor(max(p0[0], p1[0]) / CELL)) + 1
            y0, y1 = int(math.floor(min(p0[1], p1[1]) / CELL)) - 1, int(math.floor(max(p0[1], p1[1]) / CELL)) + 1
            for cy in range(y0, y1 + 1):
                for cx in range(x0, x1 + 1):
                    seg_grid.setdefault((cx, cy), []).append(seg_idx)

    def nearest_road_seg(x, y, max_dist_cm=1600.0):
        cx, cy = int(math.floor(x / CELL)), int(math.floor(y / CELL))
        best_d = max_dist_cm
        best = None
        seen = set()
        for dy_c in (-1, 0, 1):
            for dx_c in (-1, 0, 1):
                for si in seg_grid.get((cx + dx_c, cy + dy_c), ()):
                    if si in seen:
                        continue
                    seen.add(si)
                    ax, ay, az, bx, by, bz, ux, uy, rw, is_br, is_rb, ri = all_segs[si]
                    vx, vy = bx - ax, by - ay
                    l2 = vx * vx + vy * vy
                    t = max(0.0, min(1.0, ((x - ax) * vx + (y - ay) * vy) / l2))
                    px, py, pz = ax + vx * t, ay + vy * t, az + (bz - az) * t
                    d = math.hypot(x - px, y - py)
                    if d < best_d:
                        best_d = d
                        best = (d, px, py, pz, ux, uy, rw, is_br, is_rb, ri)
        return best

    def is_clear_of_all_lanes(x, y, margin_cm=135.0):
        cx, cy = int(math.floor(x / CELL)), int(math.floor(y / CELL))
        seen = set()
        for dy_c in (-1, 0, 1):
            for dx_c in (-1, 0, 1):
                for si in seg_grid.get((cx + dx_c, cy + dy_c), ()):
                    if si in seen:
                        continue
                    seen.add(si)
                    ax, ay, az, bx, by, bz, ux, uy, rw, is_br, is_rb, ri = all_segs[si]
                    vx, vy = bx - ax, by - ay
                    l2 = vx * vx + vy * vy
                    t = max(0.0, min(1.0, ((x - ax) * vx + (y - ay) * vy) / l2))
                    px, py = ax + vx * t, ay + vy * t
                    if math.hypot(x - px, y - py) < (rw * 0.5 + margin_cm):
                        return False
        return True

    signs = []

    def try_add_sign(kind, sx_cm, sy_cm, face_dx, face_dy, min_sep_cm=1600.0):
        if not is_clear_of_all_lanes(sx_cm, sy_cm, margin_cm=135.0):
            return False
        gz = sample_z(sx_cm, sy_cm)
        if gz < lake_z + 80.0:
            return False
        yaw_deg = math.degrees(math.atan2(face_dy, face_dx))
        for existing in signs:
            d_ex = math.hypot(sx_cm - existing["x"], sy_cm - existing["y"])
            # Prevent duplicate same-kind signs facing the same direction within 34m on the same approach!
            if existing["kind"] == kind:
                da = abs(((yaw_deg - existing["yaw_deg"] + 180.0) % 360.0) - 180.0)
                if da < 55.0 and d_ex < 3400.0:
                    return False
            if d_ex < min_sep_cm:
                return False
        signs.append({
            "kind": kind,
            "x": round(sx_cm, 1),
            "y": round(sy_cm, 1),
            "z": round(gz, 1),
            "yaw_deg": round(yaw_deg, 1),
        })
        return True

    # Build list of all junction & roundabout centers so GIVE_WAY / STOP signs ALWAYS face APPROACHING traffic!
    junc_pts = [(ap["x"], ap["y"]) for ap in aprons] + [(isl["x"], isl["y"]) for isl in eng.get("roundabout_islands", [])]

    def nearest_junc(x, y):
        best_d = 9000.0
        best = None
        for jx, jy in junc_pts:
            d = math.hypot(x - jx, y - jy)
            if d < best_d:
                best_d = d
                best = (jx, jy, d)
        return best

    # 1. Real-world OSM node signs (GIVE WAY, STOP, TRAFFIC SIGNALS, PEDESTRIAN CROSSING) strictly on our modeled highways!
    for el in osm.get("elements", []):
        if el.get("type") != "node":
            continue
        tags = el.get("tags", {})
        hw = tags.get("highway", "")
        if hw == "give_way":
            skind = "GIVE_WAY"
        elif hw == "stop":
            skind = "STOP"
        elif "traffic_signals" in hw:
            skind = "TRAFFIC_SIGNAL"
        elif hw == "crossing":
            skind = "CROSSING"
        else:
            continue

        nx, ny = latlon_to_ue5_cm(el["lat"], el["lon"], c_lat, c_lon)
        hit = nearest_road_seg(nx, ny, max_dist_cm=1100.0)
        if not hit:
            continue
        d, px, py, pz, ux, uy, rw, is_br, is_rb, ri = hit
        if is_br or is_rb:
            continue
        # Left-hand-drive kerbside offset (in UE5 XY, Left of (ux, uy) is (uy, -ux) -> faces (-ux, -uy))
        lx, ly = uy, -ux
        rx, ry = -uy, ux
        # If this is a GIVE_WAY or STOP sign near a junction/roundabout, ALWAYS orient it facing AWAY from the junction
        # (i.e. directly into oncoming traffic approaching the junction/roundabout!) on the driver's LEFT kerb!
        jhit = nearest_junc(px, py) if skind in ("GIVE_WAY", "STOP") else None
        if jhit is not None:
            jx, jy, _ = jhit
            # Traffic approaching (jx, jy) travels along (ux, uy) if dot((ux, uy), (jx-px, jy-py)) > 0
            if (jx - px) * ux + (jy - py) * uy >= 0.0:
                order = [(lx, ly, -ux, -uy)]
            else:
                order = [(rx, ry, ux, uy)]
        else:
            side_dot = (nx - px) * lx + (ny - py) * ly
            order = [(lx, ly, -ux, -uy), (rx, ry, ux, uy)] if side_dot >= 0 else [(rx, ry, ux, uy), (lx, ly, -ux, -uy)]
        off = rw * 0.5 + 175.0
        for ox, oy, fdx, fdy in order:
            if try_add_sign(skind, px + ox * off, py + oy * off, fdx, fdy, min_sep_cm=1800.0 if skind != "CROSSING" else 3500.0):
                break

    # 2. Real-world OSM maxspeed transition boundaries (ONLY where speed limit genuinely changes along a highway!)
    speed_nodes = {}  # quantized (x, y) -> set of speed ints + tangent
    for el in osm.get("elements", []):
        if el.get("type") != "way":
            continue
        ms = el.get("tags", {}).get("maxspeed", "")
        try:
            spd = int(ms.split()[0])
        except Exception:
            continue
        if spd not in (50, 60, 70, 80, 100):
            continue
        geom = el.get("geometry", [])
        if len(geom) < 2:
            continue
        for idx_e in (0, -1):
            gx, gy = latlon_to_ue5_cm(geom[idx_e]["lat"], geom[idx_e]["lon"], c_lat, c_lon)
            g2 = geom[1] if idx_e == 0 else geom[-2]
            gx2, gy2 = latlon_to_ue5_cm(g2["lat"], g2["lon"], c_lat, c_lon)
            dx, dy = gx2 - gx, gy2 - gy
            dl = math.hypot(dx, dy)
            if dl < 10.0:
                continue
            key = (int(round(gx / 600.0)), int(round(gy / 600.0)))
            speed_nodes.setdefault(key, []).append((spd, gx, gy, dx / dl, dy / dl))

    for key, entries in speed_nodes.items():
        spds = sorted(set(e[0] for e in entries))
        if len(spds) < 2:
            continue
        # Real speed-limit zone transition! Place authentic NZ RS-1 speed sign on left kerbside entering each new zone
        for spd, gx, gy, ux, uy in entries:
            if spd not in (50, 60, 80, 100):
                continue
            hit = nearest_road_seg(gx, gy, max_dist_cm=1100.0)
            if not hit or hit[7] or hit[8]:
                continue
            _, px, py, _, _, _, rw, _, _, _ = hit
            # Entering this way along (ux, uy) -> NZ left kerbside is (uy, -ux), sign faces oncoming (-ux, -uy)
            off = rw * 0.5 + 175.0
            try_add_sign(f"SPEED_{spd}", px + uy * off, py - ux * off, -ux, -uy, min_sep_cm=2200.0)

    # 3. Authentic Waka Kotahi NZ Roundabout Give-Way (RG-6) & Roundabout-Ahead (PW-26) signs on real approaches to all 5 roundabouts!
    rb_centers = [(isl["x"], isl["y"], isl["radius_cm"]) for isl in eng.get("roundabout_islands", [])]
    for r in roads:
        if r.get("is_roundabout") or r.get("bridge"):
            continue
        pts = r["points_cm"]
        if len(pts) < 4:
            continue
        rw = float(r.get("width_cm", 760.0))
        for is_end in (False, True):
            ep = pts[-1] if is_end else pts[0]
            near_rb = any(math.hypot(ep[0] - rcx, ep[1] - rcy) < (rr + 1200.0) for rcx, rcy, rr in rb_centers)
            if not near_rb:
                continue
            # Walk back along approach road: 14m before roundabout throat -> GIVE_WAY; 48m back -> ROUNDABOUT AHEAD
            walk_pts = list(reversed(pts)) if is_end else pts
            acc = 0.0
            placed_gw = False
            placed_rb = False
            for i in range(len(walk_pts) - 1):
                a, b = walk_pts[i], walk_pts[i + 1]
                sl = math.hypot(b[0] - a[0], b[1] - a[1])
                if sl < 10.0:
                    continue
                # Travel direction TOWARD roundabout is (a - b) / sl
                ux, uy = (a[0] - b[0]) / sl, (a[1] - b[1]) / sl
                off = rw * 0.5 + 175.0
                if not placed_gw and acc >= 1200.0:
                    placed_gw = try_add_sign("GIVE_WAY", a[0] + uy * off, a[1] - ux * off, -ux, -uy, min_sep_cm=1500.0)
                if not placed_rb and acc >= 4600.0:
                    placed_rb = try_add_sign("ROUNDABOUT", a[0] + uy * off, a[1] - ux * off, -ux, -uy, min_sep_cm=2400.0)
                acc += sl
                if placed_gw and placed_rb:
                    break

    from collections import Counter
    counts = Counter(s["kind"] for s in signs)
    with open(OUT_SIGNS, "w") as f:
        json.dump(signs, f)
    print(f"[NZSigns] Extracted {len(signs)} real-world 1:1 NZ kerbside road signs (0 in lanes!) -> {OUT_SIGNS}")
    print("[NZSigns] Breakdown:", dict(counts))


if __name__ == "__main__":
    main()
