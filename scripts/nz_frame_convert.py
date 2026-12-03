#!/usr/bin/env python3
# UNUSED REFERENCE: the frame v2 migration was cancelled; the game stays in frame 1 (see data/real/FRAME_MIGRATION.md).
"""Convert NZ-Drive files from frame v1 (legacy equirectangular) to frame v2 (true-scale TM), or back.

    python3 scripts/nz_frame_convert.py json     IN.json    OUT.json   [--keys k1,k2] [--no-yaw] [--inverse] [--dry-run]
    python3 scripts/nz_frame_convert.py geojson  IN.geojson OUT.geojson [--inverse]
    python3 scripts/nz_frame_convert.py csv      IN.csv     OUT.csv    [--x x_cm --y y_cm] [--yaw yaw_col] [--inverse]
    python3 scripts/nz_frame_convert.py raster   IN.png|tif OUT.png|tif [--vertex] [--resample nearest|bilinear] [--inverse]
    python3 scripts/nz_frame_convert.py displacement            (prints the v1 -> v2 displacement field)

Only POSITIONS move. Physical sizes (widths, radii, lengths, scales) are left alone: they were real metres already;
only positions were distorted by v1. Heights / Z are unchanged.

JSON rules (print what was converted with --dry-run):
  * a list of 2 or 3 numbers under a key ending in "_cm" (points_cm, location_cm, start_cm, ...) is an (x, y[, z])
    position, except size-like keys (size/width/radius/length/chainage/offset/origin/... see is_position_key);
    lists of such lists (polylines) are converted point by point;
  * a dict with numeric "x" and "y" (and optional "z") is a position; so is a dict with "x_cm"/"y_cm";
  * a numeric "yaw"/"yaw_deg" next to a converted position is rotated by the local frame rotation (< 0.3 deg).
  --keys restricts conversion to the listed position keys.
Every output is stamped with frame_version (JSON/GeoJSON top level; CSV and rasters get a OUT.frame.json sidecar).
Pure Python + numpy (+ Pillow for PNG, rasterio optional for GeoTIFF).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nz_frame as F  # noqa: E402

SIZE_KEYS = {"size_cm", "extent_cm", "dims_cm", "dimensions_cm", "half_size_cm", "half_extent_cm", "scale_cm",
             "offset_cm", "box_cm", "bounds_size_cm"}
SIZE_WORDS = ("size", "extent", "dims", "dimension", "offset", "scale", "width", "radius", "length", "chainage",
              "range", "height", "span", "spacing", "distance", "depth", "thickness", "origin", "cell")
YAW_KEYS = ("yaw", "yaw_deg", "heading_deg", "face_yaw_deg")


def is_position_key(k):
    """'_cm' keys that hold positions; anything size-like (or a grid origin, which is frame metadata) is excluded."""
    kl = k.lower()
    return kl.endswith("_cm") and k not in SIZE_KEYS and not any(w in kl for w in SIZE_WORDS)


def conv_xy(x, y, inverse):
    return F.new_cm_to_old_cm(x, y) if inverse else F.old_cm_to_new_cm(x, y)


def conv_yaw(x, y, yaw, inverse):
    if not inverse:
        return F.old_yaw_to_new_yaw(x, y, yaw)
    # inverse: numerically, step in v2 and map back
    yr = math.radians(yaw)
    x0, y0 = F.new_cm_to_old_cm(x, y)
    x1, y1 = F.new_cm_to_old_cm(x + 100 * math.cos(yr), y + 100 * math.sin(yr))
    return math.degrees(math.atan2(y1 - y0, x1 - x0))


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _is_pos(v):
    return isinstance(v, list) and len(v) in (2, 3) and all(_is_num(c) for c in v)


class JsonConverter:
    def __init__(self, keys=None, yaw=True, inverse=False):
        self.keys = set(keys) if keys else None
        self.yaw = yaw
        self.inverse = inverse
        self.count = {}

    def _note(self, k, n=1):
        self.count[k] = self.count.get(k, 0) + n

    def _pt(self, v):
        x, y = conv_xy(float(v[0]), float(v[1]), self.inverse)
        return [round(float(x), 3), round(float(y), 3)] + list(v[2:])

    def walk(self, o, key=None):
        if isinstance(o, dict):
            pos_xy = None
            if _is_num(o.get("x")) and _is_num(o.get("y")) and (self.keys is None or "x" in self.keys):
                old = (float(o["x"]), float(o["y"]))
                o["x"], o["y"] = [round(float(c), 3) for c in conv_xy(*old, self.inverse)]
                pos_xy = old; self._note("{x,y}")
            elif _is_num(o.get("x_cm")) and _is_num(o.get("y_cm")) and (self.keys is None or "x_cm" in self.keys):
                old = (float(o["x_cm"]), float(o["y_cm"]))
                o["x_cm"], o["y_cm"] = [round(float(c), 3) for c in conv_xy(*old, self.inverse)]
                pos_xy = old; self._note("{x_cm,y_cm}")
            for k, v in list(o.items()):
                if k in ("x", "y", "x_cm", "y_cm"):
                    continue
                if (k in self.keys if self.keys is not None else is_position_key(k)):
                    if _is_pos(v):
                        if pos_xy is None:
                            pos_xy = (float(v[0]), float(v[1]))
                        o[k] = self._pt(v); self._note(k); continue
                    if isinstance(v, list) and v and all(_is_pos(p) for p in v):
                        o[k] = [self._pt(p) for p in v]; self._note(k, len(v)); continue
                o[k] = self.walk(v, k)
            if self.yaw and pos_xy is not None:
                for yk in YAW_KEYS:
                    if _is_num(o.get(yk)):
                        o[yk] = round(conv_yaw(pos_xy[0], pos_xy[1], float(o[yk]), self.inverse), 4)
                        self._note(yk)
            return o
        if isinstance(o, list):
            return [self.walk(v, key) for v in o]
        return o


def stamp(obj, inverse):
    meta = F.frame_stamp() if not inverse else {"frame_version": 1, "frame": "NZ-Drive v1 equirectangular (legacy)",
                                                 "proj4": F.PROJ_V1}
    if isinstance(obj, dict):
        obj["frame_version"] = meta["frame_version"]
        obj["frame"] = meta
        return obj
    return {"frame_version": meta["frame_version"], "frame": meta, "data": obj}


def do_json(a):
    obj = json.load(open(a.inp))
    c = JsonConverter(a.keys.split(",") if a.keys else None, not a.no_yaw, a.inverse)
    obj = c.walk(obj)
    print("converted:", json.dumps(c.count))
    if not a.dry_run:
        json.dump(stamp(obj, a.inverse), open(a.out, "w"))


def _conv_coords(c, inverse):
    if c and _is_num(c[0]):
        x, y = conv_xy(float(c[0]), float(c[1]), inverse)
        return [round(float(x), 3), round(float(y), 3)] + list(c[2:])
    return [_conv_coords(cc, inverse) for cc in c]


def do_geojson(a):
    fc = json.load(open(a.inp))
    n = 0
    for f in fc.get("features", []):
        g = f.get("geometry")
        if not g:
            continue
        if g["type"] == "GeometryCollection":
            for gg in g["geometries"]:
                gg["coordinates"] = _conv_coords(gg["coordinates"], a.inverse)
        else:
            g["coordinates"] = _conv_coords(g["coordinates"], a.inverse)
        n += 1
    print("features converted:", n)
    json.dump(stamp(fc, a.inverse), open(a.out, "w"))


def do_csv(a):
    rows = list(csv.DictReader(open(a.inp)))
    for r in rows:
        x, y = float(r[a.x]), float(r[a.y])
        nx, ny = conv_xy(x, y, a.inverse)
        if a.yaw and r.get(a.yaw) not in (None, ""):
            r[a.yaw] = f"{conv_yaw(x, y, float(r[a.yaw]), a.inverse):.4f}"
        r[a.x], r[a.y] = f"{nx:.1f}", f"{ny:.1f}"
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    json.dump(stamp({}, a.inverse), open(a.out + ".frame.json", "w"), indent=1)
    print("rows converted:", len(rows))


def regrid(src, out_shape, vertex=False, resample="bilinear", inverse=False, strip=256):
    """src: (H, W) or (B, H, W) array covering the game extent in the SOURCE frame. Returns the array on the same
    pixel grid in the TARGET frame. vertex=True: pixels are grid vertices at the extent edges (landscape style)."""
    import numpy as np
    from scipy.ndimage import map_coordinates
    if src.ndim == 2:
        src = src[None]
    B, Hs, Ws = src.shape
    H, W = out_shape
    def centres(n, half, vert):
        return (-half + np.arange(n) * (2 * half / (n - 1))) if vert else (-half + (np.arange(n) + 0.5) * (2 * half / n))
    X = centres(W, F.HX_CM, vertex)
    Y = centres(H, F.HY_CM, vertex)
    # coarse mapping target -> source, interpolated (the field is smooth; error < 1 mm)
    step = 32
    cx, cy = X[::step], Y[::step]
    if cx[-1] != X[-1]:
        cx = np.r_[cx, X[-1]]
    if cy[-1] != Y[-1]:
        cy = np.r_[cy, Y[-1]]
    GX, GY = np.meshgrid(cx, cy)
    SX, SY = (F.old_cm_to_new_cm(GX, GY) if inverse else F.new_cm_to_old_cm(GX, GY))
    def to_pix(v, n, half):
        return (v + half) / (2 * half) * (n - 1) if vertex else (v + half) / (2 * half) * n - 0.5
    out = np.empty((B, H, W), src.dtype)
    ix = np.interp(X, cx, np.arange(len(cx)))
    for r0 in range(0, H, strip):
        r1 = min(H, r0 + strip)
        iy = np.interp(Y[r0:r1], cy, np.arange(len(cy)))
        IY, IX = np.meshgrid(iy, ix, indexing="ij")
        sx = map_coordinates(SX, [IY, IX], order=1)
        sy = map_coordinates(SY, [IY, IX], order=1)
        pc, pr = to_pix(sx, Ws, F.HX_CM), to_pix(sy, Hs, F.HY_CM)
        for b in range(B):
            v = map_coordinates(src[b].astype(np.float64), [pr, pc], order=0 if resample == "nearest" else 1,
                                mode="nearest")
            if np.issubdtype(src.dtype, np.integer):
                info = np.iinfo(src.dtype)
                v = np.clip(np.round(v), info.min, info.max)
            out[b, r0:r1] = v.astype(src.dtype)
    return out


def do_raster(a):
    import numpy as np
    ext = os.path.splitext(a.inp)[1].lower()
    if ext in (".tif", ".tiff"):
        import rasterio
        with rasterio.open(a.inp) as d:
            arr = d.read(); prof = d.profile
        out = regrid(arr, arr.shape[1:], a.vertex, a.resample, a.inverse)
        with rasterio.open(a.out, "w", **prof) as d:
            d.write(out)
    else:
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = None
        im = Image.open(a.inp)
        arr = np.array(im)
        if arr.ndim == 3:
            arr = np.moveaxis(arr, -1, 0)
        out = regrid(arr, arr.shape[-2:], a.vertex, a.resample, a.inverse)
        o = out[0] if out.shape[0] == 1 else np.moveaxis(out, 0, -1)
        Image.fromarray(o).save(a.out)
    json.dump(stamp({"regridded_from": os.path.basename(a.inp), "vertex_grid": a.vertex,
                     "resample": a.resample}, a.inverse), open(a.out + ".frame.json", "w"), indent=1)
    print("regridded", a.inp, "->", a.out)


def displacement_table():
    hx, hy = F.HX_CM, F.HY_CM
    pts = {"centre": (0, 0), "north edge mid": (0, -hy), "south edge mid": (0, hy), "west edge mid": (-hx, 0),
           "east edge mid": (hx, 0), "NW corner": (-hx, -hy), "NE corner": (hx, -hy), "SW corner": (-hx, hy),
           "SE corner": (hx, hy), "Queenstown CBD": F.v1_latlon_to_game(-45.0312, 168.6614),
           "Frankton (airport roundabout)": F.v1_latlon_to_game(-45.0200, 168.7330),
           "Arrowtown": F.v1_latlon_to_game(-44.9417, 168.8333)}
    rows = []
    for name, (x, y) in pts.items():
        x2, y2 = F.old_cm_to_new_cm(x, y)
        rows.append((name, x, y, x2 - x, y2 - y, math.hypot(x2 - x, y2 - y)))
    return rows


def do_displacement(a):
    print(f"{'point':30s} {'v1 X_cm':>12s} {'v1 Y_cm':>12s} {'dX_cm':>9s} {'dY_cm':>9s} {'moves_m':>8s}")
    for name, x, y, dx, dy, d in displacement_table():
        print(f"{name:30s} {x:12.0f} {y:12.0f} {dx:9.1f} {dy:9.1f} {d / 100:8.2f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("json", "geojson", "csv", "raster"):
        p = sub.add_parser(name)
        p.add_argument("inp"); p.add_argument("out")
        p.add_argument("--inverse", action="store_true", help="v2 -> v1 instead of v1 -> v2")
        if name == "json":
            p.add_argument("--keys"); p.add_argument("--no-yaw", action="store_true"); p.add_argument("--dry-run", action="store_true")
        if name == "csv":
            p.add_argument("--x", default="x_cm"); p.add_argument("--y", default="y_cm"); p.add_argument("--yaw")
        if name == "raster":
            p.add_argument("--vertex", action="store_true"); p.add_argument("--resample", default="bilinear")
    sub.add_parser("displacement")
    a = ap.parse_args()
    {"json": do_json, "geojson": do_geojson, "csv": do_csv, "raster": do_raster, "displacement": do_displacement}[a.cmd](a)


if __name__ == "__main__":
    main()
