#!/usr/bin/env python3
"""
Bake the HUD minimap base texture from the project's own data.

Output: data/assets/hud/T_HUDMap_Base.png (8192 x 8192, sRGB, north up).
The texture covers the whole landscape: U = (X + halfX) / spanX, V = (Y + halfY) / spanY,
the same mapping NZHorizonHUD.cpp uses, so texel (0,0) is the north-west corner.

Layers, bottom to top:
  1. Terrain tint: a designed hypsometric ramp (valley floor -> alpine) with a soft
     north-west hillshade and faint 100 m contours, all from the game's heightmap.
  2. Water: everything the game floods (terrain below Lake Wakatipu's surface in the
     Wakatipu basin, Lake Hayes below its own level), edges anti-aliased with a signed
     distance computed from the heightfield gradient, plus a light shoreline.
  3. Building footprints: OSM footprints that the world actually places (matched to
     buildings_excl.json), drawn as faint blocks so towns read as towns.
  4. Roads: only the roads the game spawns (roads_engineered.json), with dark casing and
     a three-level width/colour hierarchy, drawn anti-aliased with Skia in world metres.

Re-run whenever the heightmap, buildings or road network change, then re-import with
scripts/import_hud_assets.py (NZ_HUD_REIMPORT=1, through scripts/ue_lock.sh).
Peak memory is several GB (8192^2 float arrays), so run it through the heavy-job lock:
  NZ_MIN_AVAIL_GB=6 scripts/ue_lock.sh .venv/bin/python scripts/generate_hud_map.py
"""
import json
import math
import os
import sys

import cv2
import numpy as np
import skia
from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NZDATA = os.path.join(ROOT, "ue5", "NZDrive", "Content", "NZData")
OSM_ENV = os.path.join(ROOT, "data", "cache", "osm", "queenstown_env.json")
OUT_DIR = os.path.join(ROOT, "data", "assets", "hud")
OUT_PNG = os.path.join(OUT_DIR, "T_HUDMap_Base.png")
EARTH_R = 6_378_137.0

N = 8192  # texture size (square; world is anisotropically mapped, as the HUD expects)


def srgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float32)


# ---------------------------------------------------------------- palette (sRGB)
RAMP = [  # elevation m -> colour. Low-saturation slate greens rising to cool stone.
    (300.0, srgb("#25322D")),
    (450.0, srgb("#2A3832")),
    (700.0, srgb("#303D38")),
    (1100.0, srgb("#38433F")),
    (1500.0, srgb("#434C4B")),
    (1900.0, srgb("#56605F")),
    (2100.0, srgb("#626B6B")),
]
WATER = srgb("#163A55")
WATER_DEEP = srgb("#123049")
SHORE = srgb("#3B7396")
BUILDING = "#4A5551"
ROAD_STYLE = {
    # kind: (casing width m, fill width m, fill colour)
    "Highway": (30.0, 19.0, "#F4EEE2"),
    "Secondary": (24.0, 14.5, "#DCE1E1"),
    "Tertiary": (20.0, 11.5, "#B8C2C3"),
    "Residential": (15.0, 8.0, "#97A3A4"),
    "Gravel": (13.0, 6.5, "#8C8A80"),
}
CASING = "#0D1315"
BRIDGE_CASING = "#05090A"


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(NZDATA, "map_manifest.json")) as f:
        m = json.load(f)
    hm = np.asarray(Image.open(os.path.join(NZDATA, m["heightmap_file"])), dtype=np.float32)
    H, W = hm.shape
    sx, sy, sz = m["landscape_scale_x"], m["landscape_scale_y"], m["landscape_scale_z"]
    half_x = (W - 1) * sx * 0.5
    half_y = (H - 1) * sy * 0.5
    oz = m["landscape_origin_z_cm"]
    z_m_src = (oz + (hm - 32768.0) / 128.0 * sz) / 100.0
    span_x_m = (W - 1) * sx / 100.0
    span_y_m = (H - 1) * sy / 100.0
    px_x = span_x_m / N  # metres per texel
    px_y = span_y_m / N
    print(f"[hudmap] world {span_x_m:.0f} x {span_y_m:.0f} m -> {N}^2, texel {px_x:.2f} x {px_y:.2f} m")

    # ---------------------------------------------------------------- terrain
    z = cv2.resize(z_m_src, (N, N), interpolation=cv2.INTER_CUBIC).astype(np.float32)
    # lightly smoothed copy for shading (kills heightmap terracing at map scale)
    z_s = cv2.GaussianBlur(z, (0, 0), 3.0)
    gy, gx = np.gradient(z_s, px_y, px_x)
    # hillshade, light from the north-west, 40 deg altitude
    az, alt = math.radians(315.0), math.radians(40.0)
    lx, ly, lz = math.sin(az) * math.cos(alt), -math.cos(az) * math.cos(alt), math.sin(alt)
    nrm = np.sqrt(gx * gx + gy * gy + 1.0)
    shade = (-gx * lx - gy * ly + lz) / nrm  # ~[0,1]
    flat = lz
    shade = np.clip((shade - flat) * 0.85, -0.30, 0.30)  # relative to flat ground
    del nrm

    elev = [r[0] for r in RAMP]
    rgb = np.zeros((N, N, 3), dtype=np.float32)
    for c in range(3):
        rgb[..., c] = np.interp(z, elev, [r[1][c] for r in RAMP])
    rgb *= (1.0 + shade)[..., None]
    del shade

    # contours every 100 m, anti-aliased: distance (px) to the nearest iso-line
    gmag_px = np.sqrt((gx * px_x) ** 2 + (gy * px_y) ** 2) + 1e-4  # metres of rise per texel
    del gx, gy
    for interval, strength, width in ((100.0, 0.07, 0.55), (500.0, 0.10, 0.75)):
        frac = z_s / interval
        d_m = np.abs(frac - np.round(frac)) * interval
        d_px = d_m / gmag_px
        a = np.clip(width + 0.5 - d_px, 0.0, 1.0) * strength
        a *= np.clip((gmag_px - 0.15) / 0.6, 0.0, 1.0)  # skip near-flat ground (noisy loops)
        rgb += (255.0 - rgb) * a[..., None] * 0.6
    del frac, d_m, d_px, a

    # ---------------------------------------------------------------- water
    lake_z = m["lake_wakatipu_z_cm"] / 100.0
    hayes_z = m.get("lake_hayes_z_cm", 33000.0) / 100.0
    # Water extents are the game's two water planes (setup_nz_world.py): Lake Wakatipu plane
    # centre (-520000, 380000) scale (8400, 4400); Lake Hayes centre (305000, -110000) scale (2200, 3600).
    xs_src = np.arange(W, dtype=np.float32) * sx - half_x
    ys_src = np.arange(H, dtype=np.float32) * sy - half_y
    wak_src = (np.abs(xs_src[None, :] + 520000.0) < 420000.0) & (np.abs(ys_src[:, None] - 380000.0) < 220000.0)
    hay_src = (np.abs(xs_src[None, :] - 305000.0) < 110000.0) & (np.abs(ys_src[:, None] + 110000.0) < 180000.0)
    # depth field in metres at source resolution, smoothed so the shoreline is a clean curve
    f_src = np.full((H, W), -30.0, dtype=np.float32)
    f_src = np.where(wak_src, lake_z - z_m_src, f_src)
    f_src = np.where(hay_src, np.maximum(f_src, hayes_z - z_m_src), f_src)
    f_src = np.clip(f_src, -30.0, 30.0)
    f_src = cv2.GaussianBlur(f_src, (0, 0), 1.3)
    f = cv2.resize(f_src, (N, N), interpolation=cv2.INTER_CUBIC)
    fy_, fx_ = np.gradient(f)
    gmag_f = np.sqrt(fx_ * fx_ + fy_ * fy_) + 1e-3
    del fx_, fy_
    d = f / gmag_f  # signed distance to the shoreline in texels (+ = water)
    d = np.where(np.abs(f) > 2.0, np.sign(f) * 50.0, d)  # far from shore: saturate
    gmag_raw = gmag_f
    d = np.clip(d, -8.0, 400.0)
    water_a = np.clip(d + 0.5, 0.0, 1.0)
    depth_t = np.clip(f / 25.0, 0.0, 1.0)[..., None]
    water_col = WATER * (1.0 - depth_t) + WATER_DEEP * depth_t
    shore_a = np.clip(1.2 - np.abs(d - 1.4), 0.0, 1.0) * 0.85
    rgb = rgb * (1.0 - water_a[..., None]) + water_col * water_a[..., None]
    rgb = rgb * (1.0 - shore_a[..., None]) + SHORE * shore_a[..., None]
    del d, f, water_a, depth_t, water_col, shore_a, gmag_raw, z, z_s, gmag_px

    base = np.clip(rgb + 0.5, 0, 255).astype(np.uint8)
    del rgb
    # off-map: the texture is clamped, so a neutral border keeps the outside of the world plain
    base[:3, :] = base[-3:, :] = base[:, :3] = base[:, -3:] = (24, 31, 33)
    rgba = np.concatenate([base, np.full((N, N, 1), 255, np.uint8)], axis=2)
    del base

    # ---------------------------------------------------------------- vector layers (Skia)
    surface = skia.Surface(N, N)
    canvas = surface.getCanvas()
    img = skia.Image.fromarray(rgba, colorType=skia.ColorType.kRGBA_8888_ColorType)
    canvas.drawImage(img, 0, 0)
    del rgba
    # world cm -> texel
    kx = N / (span_x_m * 100.0)
    ky = N / (span_y_m * 100.0)
    canvas.save()
    canvas.scale(kx, ky)
    canvas.translate(half_x, half_y)

    # buildings that the world actually places
    c_lat, c_lon = m["center_lat"], m["center_lon"]
    placed = []
    excl_path = os.path.join(NZDATA, "buildings_excl.json")
    if os.path.exists(excl_path):
        with open(excl_path) as f:
            placed = json.load(f)
    grid = {}
    CELL = 2000.0
    for p in placed:
        grid.setdefault((int(p[0] // CELL), int(p[1] // CELL)), []).append(p)

    def is_placed(cx, cy):
        if not placed:
            return True
        gx_, gy_ = int(cx // CELL), int(cy // CELL)
        for ix in (gx_ - 1, gx_, gx_ + 1):
            for iy in (gy_ - 1, gy_, gy_ + 1):
                for p in grid.get((ix, iy), ()):
                    if (p[0] - cx) ** 2 + (p[1] - cy) ** 2 < 1500.0 ** 2:
                        return True
        return False

    n_bld = 0
    if os.path.exists(OSM_ENV):
        with open(OSM_ENV) as f:
            env = json.load(f)
        bpaint = skia.Paint(AntiAlias=True, Color=skia.Color(*[int(BUILDING[i:i + 2], 16) for i in (1, 3, 5)]))
        for el in env.get("elements", []):
            if el.get("type") != "way" or "building" not in el.get("tags", {}):
                continue
            geom = el.get("geometry") or []
            if len(geom) < 3:
                continue
            pts = []
            for g in geom:
                x = math.radians(g["lon"] - c_lon) * EARTH_R * math.cos(math.radians(c_lat)) * 100.0
                y = -math.radians(g["lat"] - c_lat) * EARTH_R * 100.0
                pts.append((x, y))
            cx = sum(p[0] for p in pts) / len(pts)
            cy = sum(p[1] for p in pts) / len(pts)
            if not is_placed(cx, cy):
                continue
            path = skia.Path()
            path.moveTo(*pts[0])
            for p in pts[1:]:
                path.lineTo(*p)
            path.close()
            canvas.drawPath(path, bpaint)
            n_bld += 1
        del env
    print(f"[hudmap] buildings drawn: {n_bld}")

    # roads
    with open(os.path.join(NZDATA, "roads_engineered.json")) as f:
        eng = json.load(f)
    roads = eng["roads"]
    order = ["Gravel", "Residential", "Tertiary", "Secondary", "Highway"]

    def road_path(r):
        pts = r["points_cm"]
        path = skia.Path()
        path.moveTo(pts[0][0], pts[0][1])
        for p in pts[1:]:
            path.lineTo(p[0], p[1])
        if r.get("closed_loop"):
            path.close()
        return path

    def stroke(width_m, colour):
        c = colour.lstrip("#")
        return skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=width_m * 100.0,
                          StrokeCap=skia.Paint.kRound_Cap, StrokeJoin=skia.Paint.kRound_Join,
                          Color=skia.Color(int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)))

    paths = [(r, road_path(r)) for r in roads if len(r.get("points_cm", [])) >= 2]
    # casings for every class first, so junctions merge cleanly
    for kind in order:
        cw, fw, col = ROAD_STYLE.get(kind, ROAD_STYLE["Tertiary"])
        for r, p in paths:
            if r["kind"] == kind:
                canvas.drawPath(p, stroke(cw + (4.0 if r.get("bridge") else 0.0), BRIDGE_CASING if r.get("bridge") else CASING))
    for kind in order:
        cw, fw, col = ROAD_STYLE.get(kind, ROAD_STYLE["Tertiary"])
        for r, p in paths:
            if r["kind"] == kind:
                canvas.drawPath(p, stroke(fw * (0.6 if r.get("is_roundabout") else 1.0), col))
    canvas.restore()
    print(f"[hudmap] roads drawn: {len(paths)}")

    out = surface.makeImageSnapshot().toarray()  # RGBA (BGRA on some builds)
    if surface.imageInfo().colorType() == skia.ColorType.kBGRA_8888_ColorType:
        out = out[..., [2, 1, 0, 3]]
    Image.fromarray(np.ascontiguousarray(out[..., :3]), "RGB").save(OUT_PNG, optimize=False, compress_level=3)
    Image.fromarray(np.ascontiguousarray(out[..., :3]), "RGB").resize((2048, 2048), Image.Resampling.LANCZOS).save(
        os.path.join(OUT_DIR, "T_HUDMap_Base_preview.png"))
    meta_dir = os.path.join(ROOT, "ue5", "NZDrive", "Content", "HUD")
    os.makedirs(meta_dir, exist_ok=True)
    with open(os.path.join(meta_dir, "hud_map.json"), "w") as f:
        json.dump({"texture": "/Game/HUD/T_HUDMap_Base", "size": N, "half_x_cm": half_x, "half_y_cm": half_y}, f, indent=2)
    print(f"[hudmap] wrote {OUT_PNG}")


if __name__ == "__main__":
    sys.exit(main())
