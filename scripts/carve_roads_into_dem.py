#!/usr/bin/env python3
"""
Carve smooth, level 1:1 highway roadbeds + cut-and-fill embankments directly into
Queenstown_Height_16bit.png and emit a matching 2017x2017 road_mask.png for UE5's
GPU LandscapeGrassType procedural meadow carpet.

Zero terrain poking through asphalt, zero side-slope clipping, zero grass on tarmac.
"""
import json
import math
import os
import shutil
import struct
import zlib

NZDATA = "/home/buzzkill/Projects/nz-drive/ue5/NZDrive/Content/NZData"
MANIFEST = os.path.join(NZDATA, "map_manifest.json")
ROADS_JSON = os.path.join(NZDATA, "roads_ue5.json")
RAW_HEIGHT = os.path.join(NZDATA, "Queenstown_Height_16bit_raw.png")
OUT_HEIGHT = os.path.join(NZDATA, "Queenstown_Height_16bit.png")
OUT_ROAD_MASK = os.path.join(NZDATA, "road_mask.png")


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


def png_chunk(ctype, data):
    return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF)


def write_png_16(path, w, h, grid):
    raw_rows = bytearray()
    for y in range(h):
        raw_rows.append(0)  # Filter None
        raw_rows.extend(struct.pack(f">{w}H", *grid[y]))
    ihdr = struct.pack(">IIBBBBB", w, h, 16, 0, 0, 0, 0)
    comp = zlib.compress(bytes(raw_rows), level=6)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(png_chunk(b"IHDR", ihdr))
        f.write(png_chunk(b"IDAT", comp))
        f.write(png_chunk(b"IEND", b""))


def write_png_8(path, w, h, grid):
    raw_rows = bytearray()
    for y in range(h):
        raw_rows.append(0)
        raw_rows.extend(bytes(grid[y]))
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)
    comp = zlib.compress(bytes(raw_rows), level=6)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(png_chunk(b"IHDR", ihdr))
        f.write(png_chunk(b"IDAT", comp))
        f.write(png_chunk(b"IEND", b""))


def main():
    if not os.path.exists(RAW_HEIGHT):
        shutil.copy2(OUT_HEIGHT, RAW_HEIGHT)
        print(f"Backed up untouched raw DEM -> {RAW_HEIGHT}")

    with open(MANIFEST) as f:
        m = json.load(f)
    with open(ROADS_JSON) as f:
        roads = json.load(f)

    w, h, u16_grid = read_png_16(RAW_HEIGHT)
    sx = m["landscape_scale_x"]  # cm per pixel X (~937.2 cm)
    sy = m["landscape_scale_y"]  # cm per pixel Y (~607.4 cm)
    sz = m["landscape_scale_z"]
    orig_z = m["landscape_origin_z_cm"]
    half_x = (w - 1) * sx * 0.5
    half_y = (h - 1) * sy * 0.5
    lake_z = m["lake_wakatipu_z_cm"]

    # Convert to float Z in cm for exact metric carving
    z_raw = [[orig_z + (u16_grid[y][x] - 32768) * (sz / 128.0) for x in range(w)] for y in range(h)]

    def sample_z(wx, wy):
        fx = (wx + half_x) / sx
        fy = (wy + half_y) / sy
        ix = max(0, min(w - 2, int(math.floor(fx))))
        iy = max(0, min(h - 2, int(math.floor(fy))))
        tx = max(0.0, min(1.0, fx - ix))
        ty = max(0.0, min(1.0, fy - iy))
        z00 = z_raw[iy][ix]
        z10 = z_raw[iy][ix + 1]
        z01 = z_raw[iy + 1][ix]
        z11 = z_raw[iy + 1][ix + 1]
        return (z00 * (1 - tx) + z10 * tx) * (1 - ty) + (z01 * (1 - tx) + z11 * tx) * ty

    # Accumulators: max influence weight & weighted target height per pixel + road exclusion mask [0..1]
    w_max = [[0.0] * w for _ in range(h)]
    z_acc = [[0.0] * w for _ in range(h)]
    w_sum = [[0.0] * w for _ in range(h)]
    road_dist_sq = [[1e12] * w for _ in range(h)]

    major = [r for r in roads if r["kind"] in ("Highway", "Secondary", "Tertiary") and len(r["points_cm"]) >= 2]
    print(f"Carving {len(major)} major highways/roads into {w}x{h} 16-bit DEM...")

    for r in major:
        pts = r["points_cm"]
        rw = float(r.get("width_cm", 720.0))
        flat_half = rw * 0.5 + 420.0   # ~8.0m flat level bench on each side (zero hillside poking through asphalt!)
        blend_half = flat_half + 1800.0  # +18m smooth cut-and-fill embankment into surrounding hillside
        pad_x = int(math.ceil(blend_half / sx)) + 1
        pad_y = int(math.ceil(blend_half / sy)) + 1

        # Sample raw DEM height along polyline, keep strictly above lake surface (+120cm), gently smooth along road
        raw_zs = [max(lake_z + 120.0, sample_z(p[0], p[1])) for p in pts]
        n = len(raw_zs)
        sm_zs = list(raw_zs)
        # Keep exact endpoints pinned so connected OSM road ways share 100% identical Z at junctions!
        for _ in range(3):
            nxt = list(sm_zs)
            for i in range(1, n - 1):
                nxt[i] = 0.25 * sm_zs[i - 1] + 0.50 * sm_zs[i] + 0.25 * sm_zs[i + 1]
            sm_zs = nxt

        for i in range(n - 1):
            x0, y0 = pts[i][0], pts[i][1]
            x1, y1 = pts[i + 1][0], pts[i + 1][1]
            z0, z1 = sm_zs[i], sm_zs[i + 1]
            dx, dy = x1 - x0, y1 - y0
            seg_len_sq = dx * dx + dy * dy
            if seg_len_sq < 1.0:
                continue

            min_px = max(0, int(math.floor((min(x0, x1) + half_x) / sx)) - pad_x)
            max_px = min(w - 1, int(math.ceil((max(x0, x1) + half_x) / sx)) + pad_x)
            min_py = max(0, int(math.floor((min(y0, y1) + half_y) / sy)) - pad_y)
            max_py = min(h - 1, int(math.ceil((max(y0, y1) + half_y) / sy)) + pad_y)

            for py in range(min_py, max_py + 1):
                wy = py * sy - half_y
                for px in range(min_px, max_px + 1):
                    wx = px * sx - half_x
                    t = ((wx - x0) * dx + (wy - y0) * dy) / seg_len_sq
                    if t < 0.0:
                        t = 0.0
                    elif t > 1.0:
                        t = 1.0
                    cx = x0 + dx * t
                    cy = y0 + dy * t
                    d2 = (wx - cx) * (wx - cx) + (wy - cy) * (wy - cy)
                    if d2 < road_dist_sq[py][px]:
                        road_dist_sq[py][px] = d2
                    if d2 >= blend_half * blend_half:
                        continue
                    d = math.sqrt(d2)
                    if d <= flat_half:
                        wt = 1.0
                    else:
                        u = (d - flat_half) / (blend_half - flat_half)
                        wt = 0.5 * (1.0 + math.cos(math.pi * u))
                    tz = z0 + (z1 - z0) * t
                    if wt > w_max[py][px]:
                        w_max[py][px] = wt
                    # Stronger weighting toward closer centerline pixels so junctions blend cleanly
                    ww = wt * wt + 1e-4
                    z_acc[py][px] += tz * ww
                    w_sum[py][px] += ww

    # Carve smooth submerged coastal basins for Lake Wakatipu (down to 307.85m = 2.65m deep!) & Lake Hayes (5.0m deep!)
    # so cars genuinely wade at the shore and plunge/float freely off the lakebed with Archimedes buoyancy!
    lake_hayes_z = m.get("lake_hayes_z_cm", 33000.0)
    is_water = [[0] * w for _ in range(h)]
    for y in range(h):
        wy = y * sy - half_y
        for x in range(w):
            wx = x * sx - half_x
            if w_max[y][x] > 0.05:
                continue  # Never carve under roadbeds/embankments!
            zr = z_raw[y][x]
            if zr <= lake_z + 10.0:
                is_water[y][x] = 1
            elif abs(wx - 305000.0) < 110000.0 and abs(wy - (-110000.0)) < 175000.0 and zr <= lake_hayes_z + 15.0:
                is_water[y][x] = 2

    # Compute fast 2-pass Chamfer distance from shore (in pixels, max 6 px = ~45m coastal shelf)
    shore_dist = [[0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            if is_water[y][x] > 0:
                d = 6
                if x > 0: d = min(d, shore_dist[y][x - 1] + 1)
                if y > 0: d = min(d, shore_dist[y - 1][x] + 1)
                shore_dist[y][x] = d
    for y in range(h - 1, -1, -1):
        for x in range(w - 1, -1, -1):
            if is_water[y][x] > 0:
                d = shore_dist[y][x]
                if x + 1 < w: d = min(d, shore_dist[y][x + 1] + 1)
                if y + 1 < h: d = min(d, shore_dist[y + 1][x] + 1)
                shore_dist[y][x] = d

    # Apply carved roadbeds + deep submerged lake basins to 16-bit heightmap
    out_u16 = [[0] * w for _ in range(h)]
    final_z_grid = [[0.0] * w for _ in range(h)]
    carved_px = 0
    lake_carved_px = 0
    for y in range(h):
        for x in range(w):
            wm = w_max[y][x]
            if wm > 0.0:
                target_z = z_acc[y][x] / w_sum[y][x]
                final_z = z_raw[y][x] * (1.0 - wm) + target_z * wm
                carved_px += 1
            elif is_water[y][x] == 1:
                # Lake Wakatipu: smooth slope from 310.2m at beach to 307.85m (2.65m deep -> floats car freely!)
                t = min(1.0, shore_dist[y][x] / 4.0)
                final_z = (lake_z - 30.0) * (1.0 - t) + 30785.0 * t
                lake_carved_px += 1
            elif is_water[y][x] == 2:
                # Lake Hayes: smooth slope down to 5.0m deep
                t = min(1.0, shore_dist[y][x] / 4.0)
                final_z = (lake_hayes_z - 30.0) * (1.0 - t) + (lake_hayes_z - 500.0) * t
                lake_carved_px += 1
            else:
                final_z = z_raw[y][x]
            final_z_grid[y][x] = final_z
            u16_val = int(round((final_z - orig_z) * (128.0 / sz) + 32768.0))
            out_u16[y][x] = max(0, min(65535, u16_val))

    print(f"Carved {lake_carved_px:,} submerged lake-basin pixels (Lake Wakatipu 2.65m deep, Lake Hayes 5.0m deep)")

    # Build complete 2017x2017 Grass Eligibility Mask (0 = NO GRASS on roads, lakes, steep cliffs, snow; 255 = lush meadow!)
    out_mask = [[255] * w for _ in range(h)]
    for y in range(h):
        wy = y * sy - half_y
        y0 = max(0, y - 1)
        y1 = min(h - 1, y + 1)
        for x in range(w):
            wx = x * sx - half_x
            fz = final_z_grid[y][x]
            # 1. Exclude Lake Wakatipu (+2.2m shoreline buffer) & Lake Hayes basin
            if fz < lake_z + 220.0:
                out_mask[y][x] = 0
                continue
            if abs(wx - 305000.0) < 120000.0 and abs(wy - (-110000.0)) < 190000.0 and fz < lake_hayes_z + 180.0:
                out_mask[y][x] = 0
                continue
            # 2. Exclude high alpine rock/snow (> 960m)
            if fz > 96000.0:
                out_mask[y][x] = 0
                continue
            # 3. Exclude steep rocky cliffs (> 29 deg slope)
            x0 = max(0, x - 1)
            x1 = min(w - 1, x + 1)
            dzdx = (final_z_grid[y][x1] - final_z_grid[y][x0]) / ((x1 - x0) * sx)
            dzdy = (final_z_grid[y1][x] - final_z_grid[y0][x]) / ((y1 - y0) * sy)
            if dzdx * dzdx + dzdy * dzdy > 0.31:
                out_mask[y][x] = 0
                continue
            # 4. Tight 7.2m road & gravel-shoulder exclusion band (paired with AllowedDensityRange >= 0.75 ->
            # ZERO blades on tarmac/shoulder, lush Forza meadow starting immediately at ~8-10m outside the road edge!)
            d = math.sqrt(road_dist_sq[y][x])
            if d <= 720.0:
                out_mask[y][x] = 0
            elif d < 950.0:
                out_mask[y][x] = int(round(255.0 * (d - 720.0) / 230.0))

    write_png_16(OUT_HEIGHT, w, h, out_u16)
    write_png_8(OUT_ROAD_MASK, w, h, out_mask)
    print(f"DONE! Carved {carved_px:,} DEM roadbed pixels -> {OUT_HEIGHT}")
    print(f"DONE! Generated 2017x2017 road exclusion mask -> {OUT_ROAD_MASK}")


if __name__ == "__main__":
    main()
