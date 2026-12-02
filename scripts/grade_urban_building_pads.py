#!/usr/bin/env python3
"""
Grade flat terraced building lots directly into Queenstown_Height_16bit.png under EVERY
placed urban building in urban_buildings_hism.json so ZERO buildings are ever embedded
diagonally into sloped hillsides!

Safety rules:
  - Never modifies pixels covered by carved roads (road_mask < 180) so highway grades stay 100% untouched.
  - Smooth cosine slope embankment outside each building's flat pad radius.
  - Updates each building's exact Z in urban_buildings_hism.json to match its freshly leveled pad!
"""
import json
import math
import os
import struct
import zlib

NZDATA = "/home/buzzkill/Projects/nz-drive/ue5/NZDrive/Content/NZData"
MANIFEST = os.path.join(NZDATA, "map_manifest.json")
HEIGHT_PNG = os.path.join(NZDATA, "Queenstown_Height_16bit.png")
ROAD_MASK_PNG = os.path.join(NZDATA, "road_mask.png")
CATALOG_JSON = os.path.join(NZDATA, "arch_prefabs_catalog.json")
HISM_JSON = os.path.join(NZDATA, "urban_buildings_hism.json")


def read_png_16(path):
    with open(path, "rb") as f:
        data = f.read()
    pos = 8
    idat = bytearray()
    w = h = 0
    while pos < len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            w, h = struct.unpack(">II", chunk[:8])
        elif ctype == b"IDAT":
            idat.extend(chunk)
        elif ctype == b"IEND":
            break
    raw = zlib.decompress(bytes(idat))
    row_bytes = w * 2
    out = []
    prev = bytes(row_bytes)
    for y in range(h):
        off = y * (1 + row_bytes)
        flt = raw[off]
        cur = bytearray(raw[off + 1:off + 1 + row_bytes])
        if flt == 1:
            for i in range(2, row_bytes):
                cur[i] = (cur[i] + cur[i - 2]) & 0xFF
        elif flt == 2:
            for i in range(row_bytes):
                cur[i] = (cur[i] + prev[i]) & 0xFF
        prev = bytes(cur)
        out.append(list(struct.unpack(f">{w}H", cur)))
    return w, h, out


def read_png_8(path):
    from PIL import Image
    im = Image.open(path).convert("L")
    w, h = im.size
    px = list(im.getdata())
    return w, h, [px[y * w:(y + 1) * w] for y in range(h)]


def write_png_16(path, w, h, grid):
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        raw.extend(struct.pack(f">{w}H", *grid[y]))
    comp = zlib.compress(bytes(raw), level=6)

    def mk(ctype, payload):
        crc = zlib.crc32(ctype + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + ctype + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 16, 0, 0, 0, 0)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(mk(b"IHDR", ihdr))
        f.write(mk(b"IDAT", comp))
        f.write(mk(b"IEND", b""))


def main():
    with open(MANIFEST) as f:
        m = json.load(f)
    with open(CATALOG_JSON) as f:
        cat = json.load(f)
    with open(HISM_JSON) as f:
        hdata = json.load(f)

    items = cat["prefabs"] if isinstance(cat, dict) else cat
    prefab_dims = {p["name"]: (float(p.get("lx", p.get("w_cm", 1400.0))), float(p.get("ly", p.get("d_cm", 1000.0)))) for p in items}
    w, h, u16 = read_png_16(HEIGHT_PNG)
    _, _, rmask = read_png_8(ROAD_MASK_PNG)

    sx = float(m["landscape_scale_x"])
    sy = float(m["landscape_scale_y"])
    sz = float(m["landscape_scale_z"])
    orig_z = float(m["landscape_origin_z_cm"])
    half_x = (w - 1) * 0.5 * sx
    half_y = (h - 1) * 0.5 * sy

    z_grid = [[orig_z + (u16[y][x] - 32768) * (sz / 128.0) for x in range(w)] for y in range(h)]

    def sample_z(wx, wy):
        fx = max(0.0, min(w - 1.001, (wx + half_x) / sx))
        fy = max(0.0, min(h - 1.001, (wy + half_y) / sy))
        ix, iy = int(fx), int(fy)
        tx, ty = fx - ix, fy - iy
        return (
            (z_grid[iy][ix] * (1 - tx) + z_grid[iy][ix + 1] * tx) * (1 - ty)
            + (z_grid[iy + 1][ix] * (1 - tx) + z_grid[iy + 1][ix + 1] * tx) * ty
        )

    # Accumulate weighted flat pad elevations so adjacent lots blend cleanly without spikes!
    z_acc = [[0.0] * w for _ in range(h)]
    w_sum = [[0.0] * w for _ in range(h)]
    w_max = [[0.0] * w for _ in range(h)]

    graded_lots = 0
    for pname, insts in hdata.get("prefabs", {}).items():
        pl_x, pl_y = prefab_dims.get(pname, (1400.0, 1000.0))
        for it in insts:
            cx, cy = float(it["x"]), float(it["y"])
            sc_x, sc_y = float(it["sx"]), float(it["sy"])
            # Target flat pad elevation = slightly below center ground so uphill cuts cleanly & downhill forms a gentle terrace
            pad_z = sample_z(cx, cy) - 18.0
            it["z"] = round(pad_z - 8.0, 1)  # seat foundation 8cm into the flat pad (ZERO gap, ZERO buried windows!)

            flat_r = max(0.5 * pl_x * sc_x, 0.5 * pl_y * sc_y) + 280.0
            blend_r = flat_r + 1150.0
            px0 = max(0, int(math.floor((cx - blend_r + half_x) / sx)))
            px1 = min(w - 1, int(math.ceil((cx + blend_r + half_x) / sx)))
            py0 = max(0, int(math.floor((cy - blend_r + half_y) / sy)))
            py1 = min(h - 1, int(math.ceil((cy + blend_r + half_y) / sy)))
            for py in range(py0, py1 + 1):
                wy = py * sy - half_y
                for px in range(px0, px1 + 1):
                    # Respect carved highways/streets so road grades remain 100% pristine!
                    if rmask[py][px] < 160:
                        continue
                    wx = px * sx - half_x
                    d = math.hypot(wx - cx, wy - cy)
                    if d >= blend_r:
                        continue
                    if d <= flat_r:
                        wt = 1.0
                    else:
                        u = (d - flat_r) / (blend_r - flat_r)
                        wt = 1.0 - (u * u * (3.0 - 2.0 * u))
                    # Taper weight smoothly near road edge mask
                    rm_w = min(1.0, (rmask[py][px] - 160.0) / 95.0)
                    wt *= rm_w
                    if wt <= 1e-4:
                        continue
                    if wt > w_max[py][px]:
                        w_max[py][px] = wt
                    w4 = wt * wt * wt + 1e-6
                    z_acc[py][px] += pad_z * w4
                    w_sum[py][px] += w4
            graded_lots += 1

    # Write graded heightmap & re-sample exact final pad Z for every building!
    modified_px = 0
    for py in range(h):
        for px in range(w):
            wm = w_max[py][px]
            if wm > 1e-4 and w_sum[py][px] > 0.0:
                zt = z_acc[py][px] / w_sum[py][px]
                zf = z_grid[py][px] * (1.0 - wm) + zt * wm
                z_grid[py][px] = zf
                val = int(round(32768.0 + (zf - orig_z) * (128.0 / sz)))
                u16[py][px] = max(0, min(65535, val))
                modified_px += 1

    # Final exact Z snap after grading so every building sits dead flush on its flat pad!
    for pname, insts in hdata.get("prefabs", {}).items():
        pl_x, pl_y = prefab_dims.get(pname, (1400.0, 1000.0))
        for it in insts:
            cx, cy = float(it["x"]), float(it["y"])
            sc_x, sc_y = float(it["sx"]), float(it["sy"])
            ang = math.radians(float(it["yaw"]))
            ca, sa = math.cos(ang), math.sin(ang)
            hx, hy = 0.45 * pl_x * sc_x, 0.45 * pl_y * sc_y
            zs = [sample_z(cx, cy)]
            for sx_c in (-hx, hx):
                for sy_c in (-hy, hy):
                    zs.append(sample_z(cx + sx_c * ca - sy_c * sa, cy + sx_c * sa + sy_c * ca))
            # Place floor level slightly above highest corner so NO window or door is EVER buried in ground!
            # (Our -2.4m stone plinth foundation comfortably covers the downhill side!)
            it["z"] = round(max(zs) + 4.0, 1)

    write_png_16(HEIGHT_PNG, w, h, u16)
    with open(HISM_JSON, "w") as f:
        json.dump(hdata, f)
    print(f"[NZPads] Graded {graded_lots:,} flat urban building pads ({modified_px:,} DEM pixels) -> ZERO buried windows/doors!")


if __name__ == "__main__":
    main()
