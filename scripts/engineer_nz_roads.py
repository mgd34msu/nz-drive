#!/usr/bin/env python3
"""
NZ-DRIVE Waka Kotahi / NZTA Highway Civil Engineering Pipeline
Transforms raw fragmented OSM road polylines into real-world NZ civil-engineered highways:
  1. Backs up raw roads_ue5.json -> roads_ue5_raw.json & raw DEM -> Queenstown_Height_16bit_raw.png.
  2. Stitches ALL fragmented Roundabout arcs (Frankton, Hawthorne, Stalker Rd, etc.) into single
     closed smooth circular/oval loops + emits raised NZTA Roundabout Central Islands!
  3. Merges ALL 220+ artificial degree-2 OSM way splits (same kind/name/bridge continuity) into
     long uninterrupted continuous highways (eliminating mid-road grass gaps & bumps!).
  4. Applies NZTA horizontal alignment smoothing (uniform resampling + curvature-preserving Chaikin
     filleting & Gaussian curve smoothing) so ZERO sharp polygonal kinks exist anywhere!
  5. Grades coplanar shared junction elevations across every 3+-way intersection & roundabout,
     applies smooth 35m vertical crest/sag curves, and keeps all 7 real NZ bridges spanning level
     over rivers/gorges without dipping into riverbeds!
  6. Emits:
     - roads_engineered.json  (merged smooth roads + bridges + closed roundabouts + junction aprons + islands)
     - Queenstown_Height_16bit.png (re-carved cleanly for engineered roads, skipping bridge riverbeds!)
     - road_mask.png          (crisp 2017x2017 grass-exclusion mask covering all roads, roundabouts & aprons)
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
ROADS_RAW = os.path.join(NZDATA, "roads_ue5_raw.json")
ROADS_ENG = os.path.join(NZDATA, "roads_engineered.json")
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
        raw_rows.append(0)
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


def dist2d(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def node_key(pt, snap_cm=75.0):
    return (int(round(pt[0] / snap_cm)), int(round(pt[1] / snap_cm)))


def dedupe_pts(pts, min_dist_cm=45.0):
    out = [list(pts[0])]
    for p in pts[1:]:
        if dist2d(out[-1], p) >= min_dist_cm:
            out.append(list(p))
    if len(out) >= 2 and dist2d(out[-1], pts[-1]) > 5.0:
        out[-1] = list(pts[-1])
    elif len(out) == 1 and len(pts) >= 2:
        out.append(list(pts[-1]))
    return out


def resample_polyline(pts, step_cm=450.0, closed=False):
    """Uniformly resample polyline so curve smoothing & spline tangents are mathematically regular."""
    src = list(pts)
    if closed and dist2d(src[0], src[-1]) > 15.0:
        src.append(list(src[0]))
    dists = [0.0]
    for i in range(1, len(src)):
        dists.append(dists[-1] + dist2d(src[i - 1], src[i]))
    total = dists[-1]
    if total < 20.0:
        return src
    n_segs = max(8 if closed else 2, int(round(total / step_cm)))
    out = []
    j = 0
    for k in range(n_segs if closed else (n_segs + 1)):
        target = (total * k) / float(n_segs)
        while j + 1 < len(dists) - 1 and dists[j + 1] < target:
            j += 1
        seg_l = max(1e-5, dists[j + 1] - dists[j])
        t = max(0.0, min(1.0, (target - dists[j]) / seg_l))
        x = src[j][0] + (src[j + 1][0] - src[j][0]) * t
        y = src[j][1] + (src[j + 1][1] - src[j][1]) * t
        z = src[j][2] + (src[j + 1][2] - src[j][2]) * t
        out.append([x, y, z])
    return out


def smooth_horizontal(pts, closed=False, passes=4, pin_ends=True):
    """NZTA horizontal curve alignment smoothing: removes sharp polygonal kinks while pinning true junctions."""
    n = len(pts)
    if n < 3:
        return [list(p) for p in pts]
    cur = [list(p) for p in pts]
    for _ in range(passes):
        nxt = [list(p) for p in cur]
        if closed:
            for i in range(n):
                pm = cur[(i - 1) % n]
                p0 = cur[i]
                pp = cur[(i + 1) % n]
                nxt[i][0] = 0.25 * pm[0] + 0.50 * p0[0] + 0.25 * pp[0]
                nxt[i][1] = 0.25 * pm[1] + 0.50 * p0[1] + 0.25 * pp[1]
        else:
            for i in range(1, n - 1):
                # Keep endpoints and immediate junction tangent smooth (0.15 weight right beside pinned ends!)
                w = 0.16 if (pin_ends and (i == 1 or i == n - 2)) else 0.25
                pm, p0, pp = cur[i - 1], cur[i], cur[i + 1]
                nxt[i][0] = w * pm[0] + (1.0 - 2.0 * w) * p0[0] + w * pp[0]
                nxt[i][1] = w * pm[1] + (1.0 - 2.0 * w) * p0[1] + w * pp[1]
        cur = nxt
    return cur


def stitch_roundabouts(rb_ways):
    """Group fragmented OSM roundabout arcs by name & stitch each into a single closed periodic loop!"""
    by_name = {}
    for r in rb_ways:
        by_name.setdefault(r["name"], []).append(r)

    stitched = []
    for name, ways in by_name.items():
        # If already a single closed loop, clean it directly
        if len(ways) == 1 and dist2d(ways[0]["points_cm"][0], ways[0]["points_cm"][-1]) < 350.0:
            pts = dedupe_pts(ways[0]["points_cm"], 30.0)
            if dist2d(pts[0], pts[-1]) < 350.0:
                pts = pts[:-1]
            pts = resample_polyline(pts, step_cm=320.0, closed=True)
            pts = smooth_horizontal(pts, closed=True, passes=6)
            rec = dict(ways[0])
            rec["points_cm"] = pts
            rec["closed_loop"] = True
            rec["is_roundabout"] = True
            stitched.append(rec)
            continue

        # Multi-fragment roundabout: chain arcs head-to-tail into closed loop(s)
        pool = [dedupe_pts(w["points_cm"], 25.0) for w in ways if len(w["points_cm"]) >= 2]
        # Remove degenerate tiny 2-point micro-stubs if they connect the same nodes, or include them in chain
        chains = []
        used = [False] * len(pool)
        for i in range(len(pool)):
            if used[i]:
                continue
            used[i] = True
            chain = list(pool[i])
            changed = True
            while changed:
                changed = False
                best_j = -1
                best_mode = None
                best_d = 450.0
                for j in range(len(pool)):
                    if used[j]:
                        continue
                    pj = pool[j]
                    cands = [
                        (dist2d(chain[-1], pj[0]), "tail_fwd"),
                        (dist2d(chain[-1], pj[-1]), "tail_rev"),
                        (dist2d(chain[0], pj[-1]), "head_fwd"),
                        (dist2d(chain[0], pj[0]), "head_rev"),
                    ]
                    for d, m in cands:
                        if d < best_d:
                            best_d = d
                            best_j = j
                            best_mode = m
                if best_j >= 0:
                    used[best_j] = True
                    pj = pool[best_j]
                    if best_mode == "tail_fwd":
                        chain.extend(pj[1:])
                    elif best_mode == "tail_rev":
                        chain.extend(list(reversed(pj))[1:])
                    elif best_mode == "head_fwd":
                        chain = pj[:-1] + chain
                    elif best_mode == "head_rev":
                        chain = list(reversed(pj))[:-1] + chain
                    changed = True
            chains.append(chain)

        for ci, ch in enumerate(chains):
            if len(ch) < 4:
                continue
            is_closed = dist2d(ch[0], ch[-1]) < 900.0
            if is_closed and dist2d(ch[0], ch[-1]) < 150.0:
                ch = ch[:-1]
            ch = resample_polyline(ch, step_cm=320.0, closed=is_closed)
            ch = smooth_horizontal(ch, closed=is_closed, passes=6 if is_closed else 4)
            rec = dict(ways[0])
            rec["id"] = ways[0]["id"] + ci
            rec["points_cm"] = ch
            rec["closed_loop"] = is_closed
            rec["is_roundabout"] = True
            stitched.append(rec)

    return stitched


def merge_continuous_ways(open_ways):
    """Merge degree-2 split OSM ways (and smooth collinear continuations) into continuous highways!"""
    # Build endpoint adjacency table (never merge across bridge<->non-bridge boundaries so bridges stay clean!)
    items = []
    for r in open_ways:
        pts = dedupe_pts(r["points_cm"], 35.0)
        if len(pts) >= 2:
            rec = dict(r)
            rec["points_cm"] = pts
            rec["closed_loop"] = False
            rec["is_roundabout"] = False
            items.append(rec)

    def end_dir(pts, at_end):
        """Unit vector pointing OUTWARD from the polyline at start (at_end=False) or end (at_end=True)."""
        if at_end:
            dx, dy = pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]
        else:
            dx, dy = pts[0][0] - pts[1][0], pts[0][1] - pts[1][1]
        l = math.hypot(dx, dy)
        return (dx / l, dy / l) if l > 1e-4 else (1.0, 0.0)

    merged_any = True
    while merged_any:
        merged_any = False
        adj = {}
        for idx, r in enumerate(items):
            if r is None:
                continue
            for side in (0, 1):
                pt = r["points_cm"][0 if side == 0 else -1]
                adj.setdefault(node_key(pt, 75.0), []).append((idx, side))

        for k, inc in adj.items():
            # Filter alive items
            alive = [(idx, side) for idx, side in inc if items[idx] is not None]
            if len(alive) != 2:
                continue
            (i1, s1), (i2, s2) = alive
            if i1 == i2:
                continue
            r1, r2 = items[i1], items[i2]
            if r1["kind"] != r2["kind"]:
                continue
            if bool(r1.get("bridge")) != bool(r2.get("bridge")):
                continue
            if bool(r1.get("oneway")) != bool(r2.get("oneway")):
                continue
            if int(r1.get("lanes", 2)) != int(r2.get("lanes", 2)):
                continue
            # Require smooth collinearity (outward vectors point in opposite directions -> dot < -0.78 => bend < 38 deg)
            d1 = end_dir(r1["points_cm"], s1 == 1)
            d2 = end_dir(r2["points_cm"], s2 == 1)
            dot = d1[0] * d2[0] + d1[1] * d2[1]
            if dot > -0.72:
                continue

            # For oneway roads, preserve exact travel direction (only merge tail-to-head!)
            if r1.get("oneway"):
                if s1 == 1 and s2 == 0:
                    p1, p2 = list(r1["points_cm"]), list(r2["points_cm"])
                elif s1 == 0 and s2 == 1:
                    p1, p2 = list(r2["points_cm"]), list(r1["points_cm"])
                else:
                    continue
            else:
                # Orient both so r1 ends at shared node and r2 starts at shared node
                p1 = list(r1["points_cm"]) if s1 == 1 else list(reversed(r1["points_cm"]))
                p2 = list(r2["points_cm"]) if s2 == 0 else list(reversed(r2["points_cm"]))
            combined = p1[:-1] + p2
            r1["points_cm"] = dedupe_pts(combined, 35.0)
            r1["width_cm"] = max(float(r1.get("width_cm", 720.0)), float(r2.get("width_cm", 720.0)))
            items[i2] = None
            merged_any = True
            break

    return [r for r in items if r is not None]


def main():
    if not os.path.exists(ROADS_RAW):
        shutil.copy2(ROADS_JSON, ROADS_RAW)
        print(f"[NZEng] Backed up raw OSM roads -> {ROADS_RAW}")
    if not os.path.exists(RAW_HEIGHT):
        shutil.copy2(OUT_HEIGHT, RAW_HEIGHT)
        print(f"[NZEng] Backed up raw DEM -> {RAW_HEIGHT}")

    with open(MANIFEST) as f:
        m = json.load(f)
    with open(ROADS_RAW) as f:
        raw_roads = json.load(f)

    # Enrich raw roads with authentic OSM oneway, lanes & urban speed tags from cached OSM roads JSON!
    osm_roads_cache = "/home/buzzkill/Projects/nz-drive/data/cache/osm/queenstown_roads.json"
    osm_tags_by_id = {}
    if os.path.exists(osm_roads_cache):
        with open(osm_roads_cache) as f:
            for el in json.load(f).get("elements", []):
                if el.get("type") == "way":
                    osm_tags_by_id[el["id"]] = el.get("tags", {})

    major_raw = []
    for r in raw_roads:
        if r["kind"] not in ("Highway", "Secondary", "Tertiary") or len(r["points_cm"]) < 2:
            continue
        rec = dict(r)
        tags = osm_tags_by_id.get(rec.get("id"), {})
        ow_val = str(tags.get("oneway", "")).lower()
        is_rb_tag = (tags.get("junction") == "roundabout") or ("roundabout" in rec["name"].lower())
        is_oneway = (ow_val in ("yes", "1", "true", "-1")) or is_rb_tag
        if ow_val == "-1":
            rec["points_cm"] = list(reversed(rec["points_cm"]))
        try:
            lanes = int(str(tags.get("lanes", "")).split(";")[0].strip())
        except Exception:
            lanes = 1 if (is_oneway and not is_rb_tag) else 2
        lanes = max(1, min(3, lanes))
        rec["oneway"] = is_oneway
        rec["lanes"] = lanes
        rec["is_urban"] = (int(rec.get("speed_limit_kph", 100)) <= 60) or is_rb_tag
        # Set true Waka Kotahi NZTA carriageway widths (3.5m/lane + sealed edge)
        if is_rb_tag:
            rec["width_cm"] = 840.0
        elif is_oneway and lanes == 1:
            rec["width_cm"] = 520.0
        elif is_oneway and lanes >= 2:
            rec["width_cm"] = 760.0
        else:
            rec["width_cm"] = max(720.0, float(rec.get("width_cm", 760.0)))
        major_raw.append(rec)

    rb_raw = [r for r in major_raw if "roundabout" in r["name"].lower()]
    open_raw = [r for r in major_raw if "roundabout" not in r["name"].lower()]

    rb_stitched = stitch_roundabouts(rb_raw)
    open_merged = merge_continuous_ways(open_raw)
    all_roads = rb_stitched + open_merged
    print(f"[NZEng] Topology merged: {len(major_raw)} raw OSM ways -> {len(all_roads)} continuous highways ({len(rb_stitched)} roundabouts, {sum(1 for r in all_roads if r.get('bridge'))} bridges)!")

    # Load raw untouched 16-bit DEM
    w, h, u16_grid = read_png_16(RAW_HEIGHT)
    sx = m["landscape_scale_x"]
    sy = m["landscape_scale_y"]
    sz = m["landscape_scale_z"]
    orig_z = m["landscape_origin_z_cm"]
    half_x = (w - 1) * sx * 0.5
    half_y = (h - 1) * sy * 0.5
    lake_z = m["lake_wakatipu_z_cm"]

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

    # 1. Resample & horizontally smooth all open highways (preserving exact endpoints!)
    for r in all_roads:
        if r["closed_loop"]:
            continue
        is_br = bool(r.get("bridge"))
        pts = resample_polyline(r["points_cm"], step_cm=450.0 if not is_br else 500.0, closed=False)
        pts = smooth_horizontal(pts, closed=False, passes=3 if not is_br else 1, pin_ends=True)
        r["points_cm"] = pts

    # 2. Detect all Junction Nodes (where >= 2 road endpoints meet OR an endpoint meets a roundabout!)
    # Snap every open road endpoint near a roundabout cleanly onto the exact nearest roundabout point!
    rb_pts_all = []
    for r in all_roads:
        if r["is_roundabout"]:
            cx = sum(p[0] for p in r["points_cm"]) / len(r["points_cm"])
            cy = sum(p[1] for p in r["points_cm"]) / len(r["points_cm"])
            # Uniform coplanar elevation across the entire roundabout!
            avg_z = max(lake_z + 150.0, sum(sample_z(p[0], p[1]) for p in r["points_cm"]) / len(r["points_cm"]))
            r["roundabout_center"] = [cx, cy, avg_z]
            for p in r["points_cm"]:
                p[2] = avg_z
                rb_pts_all.append((p[0], p[1], avg_z, r))

    junction_clusters = []  # list of {"x":, "y":, "z":, "radius":, "count":, "kind":}

    def snap_to_roundabout(pt):
        best_d = 950.0
        best_p = None
        for rx, ry, rz, _ in rb_pts_all:
            d = math.hypot(pt[0] - rx, pt[1] - ry)
            if d < best_d:
                best_d = d
                best_p = (rx, ry, rz)
        return best_p

    # Snap open-road endpoints near roundabouts directly onto the roundabout ring
    for r in all_roads:
        if r["is_roundabout"]:
            continue
        for end_i in (0, -1):
            sp = snap_to_roundabout(r["points_cm"][end_i])
            if sp is not None:
                r["points_cm"][end_i][0] = sp[0]
                r["points_cm"][end_i][1] = sp[1]
                r["points_cm"][end_i][2] = sp[2]
                junction_clusters.append({
                    "x": sp[0], "y": sp[1], "z": sp[2],
                    "radius_cm": min(float(r.get("width_cm", 760.0)) * 0.34, 285.0),
                    "kind": "roundabout_throat"
                })

    # Find all multi-road intersection nodes (endpoints within 250cm of each other or touching mid-road)
    end_buckets = {}
    for ri, r in enumerate(all_roads):
        if r["closed_loop"]:
            continue
        for side in (0, -1):
            p = r["points_cm"][side]
            end_buckets.setdefault(node_key(p, 150.0), []).append((ri, side))

    pinned_z_map = {}  # (ri, side) -> exact shared Z
    for k, members in end_buckets.items():
        if len(members) >= 2:
            # Compute shared exact position & average ground elevation
            xs = [all_roads[ri]["points_cm"][side][0] for ri, side in members]
            ys = [all_roads[ri]["points_cm"][side][1] for ri, side in members]
            cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
            # If any member was already snapped to a roundabout, inherit the roundabout's exact Z!
            sp = snap_to_roundabout([cx, cy, 0.0])
            shared_z = sp[2] if sp is not None else max(lake_z + 135.0, sample_z(cx, cy))
            max_w = max(float(all_roads[ri].get("width_cm", 720.0)) for ri, _ in members)
            for ri, side in members:
                all_roads[ri]["points_cm"][side][0] = cx
                all_roads[ri]["points_cm"][side][1] = cy
                all_roads[ri]["points_cm"][side][2] = shared_z
                pinned_z_map[(ri, side)] = shared_z
            junction_clusters.append({
                "x": cx, "y": cy, "z": shared_z,
                "radius_cm": min(max_w * 0.42 + 20.0, 405.0),
                "kind": "intersection"
            })

    # Also detect T-junctions where an open road endpoint terminates near the INTERIOR of another road!
    for ri, r in enumerate(all_roads):
        if r["closed_loop"]:
            continue
        for side in (0, -1):
            if (ri, side) in pinned_z_map:
                continue
            ep = r["points_cm"][side]
            best_d = 650.0
            best_proj = None
            for rj, r2 in enumerate(all_roads):
                if rj == ri or r2["is_roundabout"]:
                    continue
                pts2 = r2["points_cm"]
                for k in range(len(pts2) - 1):
                    ax, ay = pts2[k][0], pts2[k][1]
                    bx, by = pts2[k + 1][0], pts2[k + 1][1]
                    dx, dy = bx - ax, by - ay
                    l2 = dx * dx + dy * dy
                    if l2 < 1.0:
                        continue
                    t = max(0.0, min(1.0, ((ep[0] - ax) * dx + (ep[1] - ay) * dy) / l2))
                    px, py = ax + dx * t, ay + dy * t
                    d = math.hypot(ep[0] - px, ep[1] - py)
                    if d < best_d:
                        best_d = d
                        best_proj = (px, py, max(lake_z + 135.0, sample_z(px, py)), max(float(r["width_cm"]), float(r2["width_cm"])))
            if best_proj is not None:
                px, py, pz, mw = best_proj
                r["points_cm"][side][0] = px
                r["points_cm"][side][1] = py
                r["points_cm"][side][2] = pz
                pinned_z_map[(ri, side)] = pz
                junction_clusters.append({
                    "x": px, "y": py, "z": pz,
                    "radius_cm": min(mw * 0.42 + 15.0, 395.0),
                    "kind": "t_junction"
                })

    # Deduplicate nearby junction aprons (keep largest radius within 6m)
    aprons = []
    for jc in sorted(junction_clusters, key=lambda c: -c["radius_cm"]):
        if all(math.hypot(jc["x"] - a["x"], jc["y"] - a["y"]) > 520.0 for a in aprons):
            aprons.append(jc)
    print(f"[NZEng] Engineered {len(aprons)} coplanar intersection & roundabout throat aprons!")

    # 3. Compute smooth NZTA Vertical Alignment Z(s) for EVERY road (with level bridge spans & smooth crest/sag curves!)
    for ri, r in enumerate(all_roads):
        pts = r["points_cm"]
        if r["is_roundabout"]:
            continue
        n = len(pts)
        is_br = bool(r.get("bridge"))
        z0 = pinned_z_map.get((ri, 0), max(lake_z + 135.0, sample_z(pts[0][0], pts[0][1])))
        z1 = pinned_z_map.get((ri, -1), max(lake_z + 135.0, sample_z(pts[-1][0], pts[-1][1])))

        if is_br:
            # Real NZ concrete bridge: smooth straight/gently-cambered span between abutments (NEVER dips into riverbed!)
            # Compute cumulative arc length
            dists = [0.0]
            for i in range(1, n):
                dists.append(dists[-1] + dist2d(pts[i - 1], pts[i]))
            tot = max(1.0, dists[-1])
            # Gentle positive parabolic bridge camber (+35cm at midspan on long bridges, +12cm on short spans)
            camber = min(45.0, tot * 0.0018)
            for i in range(n):
                u = dists[i] / tot
                z_lin = z0 * (1.0 - u) + z1 * u
                z_arch = camber * 4.0 * u * (1.0 - u)
                # Ensure bridge deck clears any high ground + water safely by >= 2.2m over rivers
                pts[i][2] = max(z_lin + z_arch, lake_z + 240.0)
            pts[0][2] = z0
            pts[-1][2] = z1
        else:
            zs = [max(lake_z + 135.0, sample_z(p[0], p[1])) for p in pts]
            zs[0] = z0
            zs[-1] = z1
            # Smooth vertical parabolic crest/sag profile (10 passes over ~4.5m spacing = ~28m smooth vertical curves!)
            for _ in range(10):
                nxt = list(zs)
                for i in range(1, n - 1):
                    nxt[i] = 0.25 * zs[i - 1] + 0.50 * zs[i] + 0.25 * zs[i + 1]
                zs = nxt
            for i in range(n):
                pts[i][2] = zs[i]

    # 4. Build Roundabout Central Islands metadata
    islands = []
    for r in all_roads:
        if r["is_roundabout"] and r["closed_loop"] and len(r["points_cm"]) >= 8:
            cx, cy, cz = r["roundabout_center"]
            radii = [math.hypot(p[0] - cx, p[1] - cy) for p in r["points_cm"]]
            mean_r = sum(radii) / len(radii)
            inner_r = mean_r - float(r.get("width_cm", 760.0)) * 0.52
            if inner_r >= 220.0:
                islands.append({
                    "name": r["name"],
                    "x": cx, "y": cy, "z": cz,
                    "radius_cm": inner_r,
                })
    print(f"[NZEng] Engineered {len(islands)} raised NZTA roundabout central islands!")

    # Smoothly coplanar-level every road approach vertex within 42m of ANY roundabout center -> ZERO vertical slip-lane steps!
    for isl in islands:
        icx, icy, icz, irad = isl["x"], isl["y"], isl["z"], isl["radius_cm"]
        flat_d = irad + 2400.0
        blend_d = irad + 4600.0
        for r in all_roads:
            if r["is_roundabout"]:
                continue
            for p in r["points_cm"]:
                d = math.hypot(p[0] - icx, p[1] - icy)
                if d <= flat_d:
                    p[2] = icz
                elif d < blend_d:
                    u = (d - flat_d) / (blend_d - flat_d)
                    w_bl = 1.0 - (u * u * (3.0 - 2.0 * u))
                    p[2] = p[2] * (1.0 - w_bl) + icz * w_bl

    # 5. Re-carve smooth engineered roadbeds + aprons cleanly into 16-bit DEM (skipping bridge riverbeds!)
    w_max = [[0.0] * w for _ in range(h)]
    z_acc = [[0.0] * w for _ in range(h)]
    w_sum = [[0.0] * w for _ in range(h)]
    road_dist_sq = [[1e12] * w for _ in range(h)]

    def carve_segment(x0, y0, z0, x1, y1, z1, rw, skip_dem_carve=False):
        flat_half = rw * 0.5 + 390.0
        blend_half = flat_half + 1700.0
        pad_x = int(math.ceil(blend_half / sx)) + 1
        pad_y = int(math.ceil(blend_half / sy)) + 1
        dx, dy = x1 - x0, y1 - y0
        seg_len_sq = dx * dx + dy * dy
        if seg_len_sq < 1.0:
            return
        min_px = max(0, int(math.floor((min(x0, x1) + half_x) / sx)) - pad_x)
        max_px = min(w - 1, int(math.ceil((max(x0, x1) + half_x) / sx)) + pad_x)
        min_py = max(0, int(math.floor((min(y0, y1) + half_y) / sy)) - pad_y)
        max_py = min(h - 1, int(math.ceil((max(y0, y1) + half_y) / sy)) + pad_y)
        for py in range(min_py, max_py + 1):
            wy = py * sy - half_y
            for px in range(min_px, max_px + 1):
                wx = px * sx - half_x
                t = ((wx - x0) * dx + (wy - y0) * dy) / seg_len_sq
                t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
                cx = x0 + dx * t
                cy = y0 + dy * t
                d2 = (wx - cx) * (wx - cx) + (wy - cy) * (wy - cy)
                if d2 < road_dist_sq[py][px]:
                    road_dist_sq[py][px] = d2
                if skip_dem_carve or d2 >= blend_half * blend_half:
                    continue
                d = math.sqrt(d2)
                if d <= flat_half:
                    wt = 1.0
                else:
                    u = (d - flat_half) / (blend_half - flat_half)
                    wt = 1.0 - (u * u * (3.0 - 2.0 * u))
                tz = z0 + (z1 - z0) * t
                if wt > w_max[py][px]:
                    w_max[py][px] = wt
                w4 = wt * wt * wt * wt + 1e-6
                z_acc[py][px] += tz * w4
                w_sum[py][px] += w4

    for r in all_roads:
        pts = r["points_cm"]
        rw = float(r.get("width_cm", 760.0))
        is_br = bool(r.get("bridge"))
        n = len(pts)
        seg_count = n if r["closed_loop"] else (n - 1)
        for i in range(seg_count):
            p0 = pts[i]
            p1 = pts[(i + 1) % n]
            # On bridges, only carve abutment ends (first & last 12m), keep riverbed open beneath bridge span!
            skip_carve = is_br and (i > 1 and i < seg_count - 2)
            carve_segment(p0[0], p0[1], p0[2], p1[0], p1[1], p1[2], rw, skip_dem_carve=skip_carve)

    # Also grade flat coplanar circular pads under every junction apron so zero ground bumps appear at splits!
    for ap in aprons:
        cx, cy, cz, rad = ap["x"], ap["y"], ap["z"], ap["radius_cm"]
        flat_r = rad + 350.0
        blend_r = flat_r + 1600.0
        pad_x = int(math.ceil(blend_r / sx)) + 1
        pad_y = int(math.ceil(blend_r / sy)) + 1
        cpx = int(round((cx + half_x) / sx))
        cpy = int(round((cy + half_y) / sy))
        for py in range(max(0, cpy - pad_y), min(h, cpy + pad_y + 1)):
            wy = py * sy - half_y
            for px in range(max(0, cpx - pad_x), min(w, cpx + pad_x + 1)):
                wx = px * sx - half_x
                d = math.hypot(wx - cx, wy - cy)
                d2 = d * d
                if d2 < road_dist_sq[py][px]:
                    road_dist_sq[py][px] = d2
                if d >= blend_r:
                    continue
                if d <= flat_r:
                    wt = 1.0
                else:
                    u = (d - flat_r) / (blend_r - flat_r)
                    wt = 1.0 - (u * u * (3.0 - 2.0 * u))
                if wt > w_max[py][px]:
                    w_max[py][px] = wt
                w4 = (wt * wt * wt * wt + 1e-6) * 2.5  # Priority weight at junction centers!
                z_acc[py][px] += cz * w4
                w_sum[py][px] += w4

    # Grade a wide perfectly coplanar plateau under EVERY roundabout + all approach throats (ZERO vertical edge lips!)
    for isl in islands:
        cx, cy, cz, irad = isl["x"], isl["y"], isl["z"], isl["radius_cm"]
        flat_r = irad + 2600.0
        blend_r = flat_r + 2400.0
        pad_x = int(math.ceil(blend_r / sx)) + 1
        pad_y = int(math.ceil(blend_r / sy)) + 1
        cpx = int(round((cx + half_x) / sx))
        cpy = int(round((cy + half_y) / sy))
        for py in range(max(0, cpy - pad_y), min(h, cpy + pad_y + 1)):
            wy = py * sy - half_y
            for px in range(max(0, cpx - pad_x), min(w, cpx + pad_x + 1)):
                wx = px * sx - half_x
                d = math.hypot(wx - cx, wy - cy)
                if d >= blend_r:
                    continue
                if d <= flat_r:
                    wt = 1.0
                else:
                    u = (d - flat_r) / (blend_r - flat_r)
                    wt = 1.0 - (u * u * (3.0 - 2.0 * u))
                if wt > w_max[py][px]:
                    w_max[py][px] = wt
                w4 = (wt * wt * wt * wt + 1e-6) * 8.0
                z_acc[py][px] += cz * w4
                w_sum[py][px] += w4

    # Preserve carved Lake Wakatipu & Lake Hayes submerged basins from prior DEM logic!
    out_u16 = [[0] * w for _ in range(h)]
    road_mask = [[0] * w for _ in range(h)]
    lake_hayes_z = float(m.get("lake_hayes_z_cm", 33000.0))
    carved_px = 0
    for py in range(h):
        wy = py * sy - half_y
        for px in range(w):
            wx = px * sx - half_x
            zr = z_raw[py][px]
            wm = w_max[py][px]
            if wm > 1e-4 and w_sum[py][px] > 0.0:
                zt = z_acc[py][px] / w_sum[py][px]
                zf = zr * (1.0 - wm) + zt * wm
                carved_px += 1
            else:
                zf = zr
                # Maintain submerged Lake Wakatipu & Lake Hayes basins so car plunges cleanly beneath water!
                if zf <= lake_z + 35.0 and wx < 220000.0 and wy > -120000.0:
                    zf = lake_z - 265.0
                elif zf <= lake_hayes_z + 30.0 and 230000.0 <= wx <= 390000.0 and -260000.0 <= wy <= 40000.0:
                    zf = lake_hayes_z - 420.0

            val = int(round(32768.0 + (zf - orig_z) * (128.0 / sz)))
            out_u16[py][px] = max(0, min(65535, val))

            # Grass mask: 255 on open dry meadow, 0 ONLY tightly on asphalt carriageway (< 6.2m from centerline -> grass & verges kiss road shoulder cleanly!), ramping 6.2m..9.5m!
            d_road = math.sqrt(road_dist_sq[py][px])
            if d_road < 620.0 or zf < lake_z + 90.0 or zf > 118000.0:
                road_mask[py][px] = 0
            elif d_road < 950.0:
                road_mask[py][px] = int(round(255.0 * (d_road - 620.0) / 330.0))
            else:
                road_mask[py][px] = 255

    write_png_16(OUT_HEIGHT, w, h, out_u16)
    write_png_8(OUT_ROAD_MASK, w, h, road_mask)

    # 6. Generate REAL Waka Kotahi (NZTA MOTSAM) Thermoplastic Pavement Markings:
    #    - GIVE_WAY_BAR + ARROW_AHEAD on every inbound roundabout approach
    #    - GORE_CHEVRON flush painted hatched median in diverging Y-splits (e.g., Frankton Rd & Five Mile!)
    #    - STOP_BAR at every real-world OSM highway=stop junction
    #    - ZEBRA at real-world OSM highway=crossing nodes
    pavement_markings = []

    def sample_final_z(wx, wy):
        fx = (wx + half_x) / sx
        fy = (wy + half_y) / sy
        ix = max(0, min(w - 2, int(math.floor(fx))))
        iy = max(0, min(h - 2, int(math.floor(fy))))
        tx = max(0.0, min(1.0, fx - ix))
        ty = max(0.0, min(1.0, fy - iy))
        z00 = orig_z + (out_u16[iy][ix] - 32768) * (sz / 128.0)
        z10 = orig_z + (out_u16[iy][ix + 1] - 32768) * (sz / 128.0)
        z01 = orig_z + (out_u16[iy + 1][ix] - 32768) * (sz / 128.0)
        z11 = orig_z + (out_u16[iy + 1][ix + 1] - 32768) * (sz / 128.0)
        return (z00 * (1 - tx) + z10 * tx) * (1 - ty) + (z01 * (1 - tx) + z11 * tx) * ty

    def point_along_from_end(pts, from_tail, dist_cm):
        """Return (x, y, z, travel_dx, travel_dy) dist_cm back from start or end, with travel dir pointing INTO the end."""
        ordered = list(reversed(pts)) if from_tail else list(pts)
        acc = 0.0
        for i in range(len(ordered) - 1):
            a, b = ordered[i], ordered[i + 1]
            dx, dy = b[0] - a[0], b[1] - a[1]
            sl = math.hypot(dx, dy)
            if sl < 1.0:
                continue
            if acc + sl >= dist_cm:
                t = (dist_cm - acc) / sl
                px = a[0] + dx * t
                py = a[1] + dy * t
                pz = a[2] + (b[2] - a[2]) * t
                # Travel direction INTO the end is opposite (b - a), i.e., (a - b)!
                return px, py, pz, -dx / sl, -dy / sl
            acc += sl
        return None

    # 6a. Roundabout Inbound Approaches: Give Way holding bar + triangle + approach lane arrow!
    for r in all_roads:
        if r["is_roundabout"] or r.get("bridge") or len(r["points_cm"]) < 2:
            continue
        rw = float(r.get("width_cm", 760.0))
        is_ow = bool(r.get("oneway"))
        for side in (0, -1):
            # If one-way road, ONLY the tail end (side == -1) enters the roundabout; start end (side == 0) is an EXIT!
            if is_ow and side == 0:
                continue
            ep = r["points_cm"][side]
            # Check if this endpoint meets a roundabout ring!
            near_rb = None
            for isl in islands:
                d_c = math.hypot(ep[0] - isl["x"], ep[1] - isl["y"])
                if abs(d_c - (isl["radius_cm"] + 420.0)) < 1100.0:
                    near_rb = isl
                    break
            if near_rb is None:
                continue
            from_tail = (side == -1)
            # Place Give Way holding line + triangle 6.8m back from ring centerline (~2.6m back from outer ring edge!)
            gw = point_along_from_end(r["points_cm"], from_tail, 680.0)
            if gw:
                gx, gy, gz, tdx, tdy = gw
                # Left-hand-drive lane offset: center for 1-way carriageway, left half-lane for 2-way highway!
                lx, ly = tdy, -tdx
                lat_off = 0.0 if is_ow else (rw * 0.24)
                mx, my = gx + lx * lat_off, gy + ly * lat_off
                lane_scale_y = min(1.25, max(0.78, (rw * (0.86 if is_ow else 0.44)) / 380.0))
                pavement_markings.append({
                    "kind": "GIVE_WAY_BAR",
                    "x": round(mx, 1), "y": round(my, 1), "z": round(near_rb["z"], 1),
                    "yaw_deg": round(math.degrees(math.atan2(tdy, tdx)), 1),
                    "scale_x": 1.0, "scale_y": round(lane_scale_y, 2),
                })
            # Place directional ahead arrow 15.5m back from ring centerline!
            ar = point_along_from_end(r["points_cm"], from_tail, 1550.0)
            if ar:
                ax, ay, az, tdx, tdy = ar
                lx, ly = tdy, -tdx
                lat_off = 0.0 if is_ow else (rw * 0.24)
                pavement_markings.append({
                    "kind": "ARROW_AHEAD",
                    "x": round(ax + lx * lat_off, 1), "y": round(ay + ly * lat_off, 1),
                    "z": round(sample_final_z(ax + lx * lat_off, ay + ly * lat_off), 1),
                    "yaw_deg": round(math.degrees(math.atan2(tdy, tdx)), 1),
                    "scale_x": 1.0, "scale_y": 1.0,
                })

    # 6b. Y-Split Diverging Gore Chevron Flush Medians (e.g. User Image 1's Frankton Y-split & Five Mile splits!)
    for k, members in end_buckets.items():
        if len(members) == 3:
            # Find the 2 diverging branches whose outward directions point roughly the same way (dot > 0.45 -> acute V-split!)
            dirs = []
            for ri, side in members:
                pts_m = all_roads[ri]["points_cm"]
                if len(pts_m) < 2:
                    continue
                if side == 0:
                    dx, dy = pts_m[1][0] - pts_m[0][0], pts_m[1][1] - pts_m[0][1]
                else:
                    dx, dy = pts_m[-2][0] - pts_m[-1][0], pts_m[-2][1] - pts_m[-1][1]
                l = math.hypot(dx, dy)
                if l > 1.0:
                    dirs.append((ri, side, dx / l, dy / l, pts_m[side]))
            if len(dirs) == 3:
                best_pair = None
                best_dot = 0.45
                for a in range(3):
                    for b in range(a + 1, 3):
                        dot = dirs[a][2] * dirs[b][2] + dirs[a][3] * dirs[b][3]
                        if dot > best_dot:
                            best_dot = dot
                            best_pair = (dirs[a], dirs[b])
                if best_pair is not None:
                    da, db = best_pair
                    bx, by = da[2] + db[2], da[3] + db[3]
                    bl = math.hypot(bx, by)
                    if bl > 0.1:
                        bx, by = bx / bl, by / bl
                        ep = da[4]
                        # Center chevron 9.6m forward cleanly inside the V-split between the two diverging branches!
                        cx_g = ep[0] + bx * 960.0
                        cy_g = ep[1] + by * 960.0
                        cz_g = sample_final_z(cx_g, cy_g)
                        pavement_markings.append({
                            "kind": "GORE_CHEVRON",
                            "x": round(cx_g, 1), "y": round(cy_g, 1), "z": round(cz_g, 1),
                            "yaw_deg": round(math.degrees(math.atan2(by, bx)), 1),
                            "scale_x": 0.58, "scale_y": 0.52,
                        })

    # 6c. Real-World OSM STOP Limit Bars & Pedestrian Zebra Crossings!
    osm_signs_cache = "/home/buzzkill/Projects/nz-drive/data/cache/osm/queenstown_signs.json"
    if os.path.exists(osm_signs_cache):
        c_lat, c_lon = m["center_lat"], m["center_lon"]
        EARTH_R = 6_378_137.0
        with open(osm_signs_cache) as f:
            osm_s = json.load(f)
        for el in osm_s.get("elements", []):
            if el.get("type") != "node":
                continue
            hw = el.get("tags", {}).get("highway", "")
            if hw not in ("stop", "crossing"):
                continue
            nx = math.radians(el["lon"] - c_lon) * EARTH_R * math.cos(math.radians(c_lat)) * 100.0
            ny = -math.radians(el["lat"] - c_lat) * EARTH_R * 100.0
            # Match nearest non-bridge, non-roundabout road segment
            best_d = 750.0
            best_hit = None
            for r in all_roads:
                if r["is_roundabout"] or r.get("bridge"):
                    continue
                pts = r["points_cm"]
                rw = float(r.get("width_cm", 760.0))
                for i in range(len(pts) - 1):
                    ax, ay, az = pts[i]
                    bx, by, bz = pts[i + 1]
                    vx, vy = bx - ax, by - ay
                    l2 = vx * vx + vy * vy
                    if l2 < 10.0:
                        continue
                    t = max(0.0, min(1.0, ((nx - ax) * vx + (ny - ay) * vy) / l2))
                    px, py = ax + vx * t, ay + vy * t
                    d = math.hypot(nx - px, ny - py)
                    if d < best_d:
                        sl = math.sqrt(l2)
                        best_d = d
                        best_hit = (px, py, vx / sl, vy / sl, rw, bool(r.get("oneway")))
            if best_hit is None:
                continue
            px, py, ux, uy, rw, is_ow = best_hit
            if hw == "crossing":
                if all(math.hypot(px - mk["x"], py - mk["y"]) > 2800.0 for mk in pavement_markings if mk["kind"] == "ZEBRA"):
                    pavement_markings.append({
                        "kind": "ZEBRA",
                        "x": round(px, 1), "y": round(py, 1), "z": round(sample_final_z(px, py), 1),
                        "yaw_deg": round(math.degrees(math.atan2(uy, ux)), 1),
                        "scale_x": 1.0, "scale_y": round(min(0.92, (rw * 0.76) / 720.0), 2),
                    })
            elif hw == "stop":
                # Orient STOP bar toward nearest junction apron
                best_j = min(aprons, key=lambda ap: math.hypot(px - ap["x"], py - ap["y"])) if aprons else None
                if best_j and math.hypot(px - best_j["x"], py - best_j["y"]) < 4500.0:
                    if (best_j["x"] - px) * ux + (best_j["y"] - py) * uy < 0.0:
                        ux, uy = -ux, -uy
                lx, ly = uy, -ux
                lat_off = 0.0 if is_ow else (rw * 0.24)
                mx, my = px + lx * lat_off, py + ly * lat_off
                if all(math.hypot(mx - mk["x"], my - mk["y"]) > 2200.0 for mk in pavement_markings if mk["kind"] == "STOP_BAR"):
                    pavement_markings.append({
                        "kind": "STOP_BAR",
                        "x": round(mx, 1), "y": round(my, 1), "z": round(sample_final_z(mx, my), 1),
                        "yaw_deg": round(math.degrees(math.atan2(uy, ux)), 1),
                        "scale_x": 1.0, "scale_y": round(min(1.1, (rw * 0.45) / 380.0), 2),
                    })

    # Compute exact road-hugging longitudinal pitch_deg for every pavement marking so markings NEVER clip on sloped roads!
    for mk in pavement_markings:
        yr = math.radians(mk["yaw_deg"])
        fx, fy = math.cos(yr), math.sin(yr)
        zf = sample_final_z(mk["x"] + fx * 260.0, mk["y"] + fy * 260.0)
        zb = sample_final_z(mk["x"] - fx * 260.0, mk["y"] - fy * 260.0)
        mk["z"] = round(0.5 * (zf + zb), 1)
        mk["pitch_deg"] = round(math.degrees(math.atan2(zf - zb, 520.0)), 2)

    print(f"[NZEng] Generated {len(pavement_markings)} real Waka Kotahi NZTA MOTSAM pavement markings!")

    out_payload = {
        "roads": all_roads,
        "aprons": aprons,
        "roundabout_islands": islands,
        "pavement_markings": pavement_markings,
    }
    with open(ROADS_ENG, "w") as f:
        json.dump(out_payload, f)

    # Also update roads_ue5.json so the HUD GPS minimap shows the exact same engineered continuous roads!
    minor_raw = [r for r in raw_roads if r["kind"] not in ("Highway", "Secondary", "Tertiary")]
    with open(ROADS_JSON, "w") as f:
        json.dump(all_roads + minor_raw, f)

    print(f"[NZEng] Carved {carved_px:,} DEM roadbed pixels -> {OUT_HEIGHT}")
    print(f"[NZEng] Saved {ROADS_ENG} ({len(all_roads)} roads, {len(aprons)} junction aprons, {len(islands)} roundabout islands)!")


if __name__ == "__main__":
    main()
