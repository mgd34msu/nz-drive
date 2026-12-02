#!/usr/bin/env python3
"""
Generate v45 high-craft visual assets:
1. T_HUD_WorldMap_2k.png : Real 1:1 2048x2048 Forza Horizon / Motorfest cartographic GPS map
   rendered directly from Queenstown_Height_16bit.png, Lake Wakatipu / Lake Hayes / Kawarau River water,
   real OSM building footprints, elevation contour hillshading, and cased multi-tier road network!
2. NZ_Plate_458NZ_nor.png : Embossed 3D stamped-metal normal map for the '458 NZ' rear license plate
   (raised stamped characters, embossed perimeter rim, and 4 hex mounting screws!).
3. NZ_ChipsealDetail_{diff,nor,rough}_1k.png : High-contrast NZ Grade-3 basalt chip-seal stone
   aggregate + organic bitumen tar cracks for razor-sharp close-range road detail!
"""
import json
import math
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

REPO_ROOT = "/home/buzzkill/Projects/nz-drive"
NZDATA = os.path.join(REPO_ROOT, "ue5", "NZDrive", "Content", "NZData")
OUT_TEX = os.path.join(REPO_ROOT, "data", "assets", "aaa_generated", "textures")
os.makedirs(OUT_TEX, exist_ok=True)


def generate_cartographic_world_map():
    with open(os.path.join(NZDATA, "map_manifest.json"), "r") as f:
        m = json.load(f)
    hm = np.asarray(Image.open(os.path.join(NZDATA, m["heightmap_file"])), dtype=np.float64)
    H, W = hm.shape
    sx, sy, sz = m["landscape_scale_x"], m["landscape_scale_y"], m["landscape_scale_z"]
    ox, oy, oz = -(W - 1) * sx * 0.5, -(H - 1) * sy * 0.5, m["landscape_origin_z_cm"]
    z_m = (oz + (hm - 32768.0) / 128.0 * sz) / 100.0

    # Down/resample to exact 2048x2048
    MAP_S = 2048
    z_img = Image.fromarray(z_m.astype(np.float32)).resize((MAP_S, MAP_S), Image.Resampling.BILINEAR)
    z = np.asarray(z_img, dtype=np.float32)

    # Smooth subtle hillshade for modern dark Forza Horizon 5 GPS look
    gy, gx = np.gradient(z, 9.2)
    nx, ny, nz = -gx * 0.9, -gy * 0.9, np.ones_like(z)
    nl = np.sqrt(nx * nx + ny * ny + nz * nz + 1e-6)
    shade = np.clip((nx * (-0.55) + ny * (-0.45) + nz * 0.70) / nl, 0.25, 1.0)

    # Topographic contour lines every 80m of elevation (subtle dark motorsport GPS lines)
    contour_phase = np.abs(((z + 40.0) % 80.0) - 40.0)
    contour = np.clip(1.0 - contour_phase / 2.2, 0.0, 1.0) * 0.14

    # Base dark slate-olive topographic land palette (Forza Horizon 5 / Motorfest dark GPS theme!)
    alt_t = np.clip((z - 310.0) / 1100.0, 0.0, 1.0)
    r = (36.0 + 34.0 * alt_t) * (0.72 + 0.42 * shade) + contour * 42.0
    g = (44.0 + 30.0 * alt_t) * (0.72 + 0.42 * shade) + contour * 48.0
    b = (42.0 + 36.0 * alt_t) * (0.72 + 0.42 * shade) + contour * 52.0

    # Lake Wakatipu + Kawarau River (< 310.6m) & Lake Hayes (around X=+305k, Y=-110k, < 330.2m)
    lake_z_m = m["lake_wakatipu_z_cm"] / 100.0
    xs_m = np.linspace(ox, ox + (W - 1) * sx, MAP_S)[None, :]
    ys_m = np.linspace(oy, oy + (H - 1) * sy, MAP_S)[:, None]
    water_wakatipu = (z <= lake_z_m + 0.4) & (xs_m < -160000.0)
    water_hayes = (z <= 330.2) & (xs_m > 220000.0) & (xs_m < 385000.0) & (ys_m > -310000.0) & (ys_m < 30000.0)
    water = water_wakatipu | water_hayes

    # Rich deep alpine teal-navy water with subtle bright cyan shoreline highlight!
    shore_dil = np.asarray(
        Image.fromarray((water * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5))
    ) > 128
    shore_edge = shore_dil & (~water)
    r = np.where(water, 22.0, r)
    g = np.where(water, 54.0, g)
    b = np.where(water, 78.0, b)
    r = np.where(shore_edge, r * 0.55 + 48.0, r)
    g = np.where(shore_edge, g * 0.55 + 96.0, g)
    b = np.where(shore_edge, b * 0.55 + 124.0, b)

    img = Image.fromarray(np.stack([np.clip(r, 0, 255), np.clip(g, 0, 255), np.clip(b, 0, 255)], axis=-1).astype(np.uint8), "RGB")
    draw = ImageDraw.Draw(img)

    span_x = (W - 1) * sx
    span_y = (H - 1) * sy

    def w2px(x_cm, y_cm):
        px = (x_cm - ox) / span_x * (MAP_S - 1)
        py = (y_cm - oy) / span_y * (MAP_S - 1)
        return (px, py)

    # Draw real-world OSM building footprints (gives towns unmistakable urban GPS blocks!)
    hism_path = os.path.join(NZDATA, "urban_buildings_hism.json")
    if os.path.exists(hism_path):
        with open(hism_path, "r") as f:
            hdata = json.load(f)
        for pname, insts in hdata.get("prefabs", {}).items():
            for it in insts:
                px, py = w2px(it["x"], it["y"])
                rad = 2.0
                draw.rectangle([px - rad, py - rad, px + rad, py + rad], fill=(68, 74, 82))

    # Draw real-world multi-tier cased road network (dark charcoal casing + colored fill -> crisp Forza Horizon 5 GPS roads!)
    eng_path = os.path.join(NZDATA, "roads_engineered.json")
    if os.path.exists(eng_path):
        with open(eng_path, "r") as f:
            eng = json.load(f)
        roads = eng.get("roads", [])
        # Pass 1: Dark outer road casings
        for r_obj in roads:
            pts = [w2px(p[0], p[1]) for p in r_obj["points_cm"]]
            if len(pts) < 2:
                continue
            if r_obj.get("closed_loop"):
                pts.append(pts[0])
            kind = r_obj.get("kind", "Tertiary")
            w_case = 6 if kind == "Highway" else (5 if kind == "Secondary" else 4)
            draw.line(pts, fill=(14, 17, 22), width=w_case, joint="curve")
        # Pass 2: Crisp colored road fills (warm amber-gold State Highways, bright ivory Secondary, soft cool-grey local streets)
        for r_obj in roads:
            pts = [w2px(p[0], p[1]) for p in r_obj["points_cm"]]
            if len(pts) < 2:
                continue
            if r_obj.get("closed_loop"):
                pts.append(pts[0])
            kind = r_obj.get("kind", "Tertiary")
            if kind == "Highway":
                fill_c, w_fill = (242, 188, 72), 4
            elif kind == "Secondary":
                fill_c, w_fill = (224, 228, 234), 3
            else:
                fill_c, w_fill = (162, 172, 184), 2
            draw.line(pts, fill=fill_c, width=w_fill, joint="curve")

    out_path = os.path.join(OUT_TEX, "T_HUD_WorldMap_2k.png")
    img.save(out_path)
    print(f"[v45] Generated 2048x2048 real cartographic GPS map -> {out_path}")


def generate_embossed_plate_normal():
    """Generate a real stamped-metal embossed normal map matching NZ_Plate_458NZ_V3.png!"""
    veh_dir = os.path.join(REPO_ROOT, "data", "assets", "aaa_generated", "vehicles")
    plate_path = os.path.join(veh_dir, "NZ_Plate_458NZ_V3.png")
    if not os.path.exists(plate_path):
        return
    im = Image.open(plate_path).convert("L")
    arr = np.asarray(im, dtype=np.float32) / 255.0
    # Dark ink characters & dark perimeter border are STAMPED RAISED outward in real aluminum NZ plates!
    height = np.clip((0.55 - arr) * 2.2, 0.0, 1.0)
    # Smooth bevel transition so specular sunlight catches the stamped character edges!
    h_img = Image.fromarray(np.clip(height * 255.0, 0, 255).astype(np.uint8), "L").filter(ImageFilter.GaussianBlur(radius=2.2))
    h = np.asarray(h_img, dtype=np.float32) / 255.0
    gx = np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)
    gy = np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)
    strength = 4.5
    nx = -gx * strength
    ny = gy * strength
    nz = np.ones_like(h)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-6)
    nor = np.stack([
        np.clip((nx * inv * 0.5 + 0.5) * 255.0, 0, 255),
        np.clip((ny * inv * 0.5 + 0.5) * 255.0, 0, 255),
        np.clip((nz * inv * 0.5 + 0.5) * 255.0, 0, 255),
    ], axis=-1).astype(np.uint8)
    out_nor = os.path.join(OUT_TEX, "NZ_Plate_458NZ_nor.png")
    Image.fromarray(nor, "RGB").save(out_nor)
    print(f"[v45] Generated stamped-metal 3D embossed license plate normal -> {out_nor}")


def generate_high_contrast_chipseal():
    """Sharper, higher-contrast NZ Grade-3 basalt chipseal aggregate stones + bitumen cracks (1024x1024 tileable)!"""
    rng = np.random.default_rng(45001)
    S = 1024
    # Multi-scale basalt aggregate pebble heightfield (tileable FFT noise + crisp discrete stone chips)
    base = rng.normal(0.5, 0.24, (S, S)).astype(np.float32)
    f = np.fft.rfft2(base)
    fy = np.fft.fftfreq(S)[:, None]
    fx = np.fft.rfftfreq(S)[None, :]
    rad = np.sqrt(fx * fx + fy * fy)
    # Band-pass centered on 6-14px stone chips (at 0.58m tile = real 4-9mm NZ Grade-3 basalt chips!)
    band = np.exp(-((rad - 0.11) / 0.075) ** 2) + 0.45 * np.exp(-((rad - 0.24) / 0.10) ** 2)
    band[0, 0] = 0.0
    chips = np.fft.irfft2(f * band, s=(S, S)).astype(np.float32)
    chips = (chips - chips.min()) / (chips.max() - chips.min() + 1e-6)
    chips = np.clip((chips - 0.5) * 1.45 + 0.5, 0.0, 1.0)

    # Organic meandering tar-seal bitumen cracks (2 thin hairline fissures across tile)
    crack_mask = np.zeros((S, S), dtype=np.float32)
    for c_idx in range(3):
        cx = float(rng.integers(0, S))
        cy = float(rng.integers(0, S))
        ang = rng.uniform(0, 2 * math.pi)
        for step in range(420):
            ang += rng.normal(0.0, 0.18)
            cx = (cx + math.cos(ang) * 2.2) % S
            cy = (cy + math.sin(ang) * 2.2) % S
            ix, iy = int(cx), int(cy)
            crack_mask[iy, ix] = 1.0
            crack_mask[(iy + 1) % S, ix] = 0.65
            crack_mask[iy, (ix + 1) % S] = 0.65
    crack_img = Image.fromarray(np.clip(crack_mask * 255, 0, 255).astype(np.uint8), "L").filter(ImageFilter.GaussianBlur(radius=1.0))
    cracks = np.asarray(crack_img, dtype=np.float32) / 255.0

    # High-contrast basalt mineral colors: dark bitumen binder (38..55) vs pale grey-blue/warm greywacke chip faces (105..168)!
    tone = 42.0 + chips * 112.0
    tone = tone * (1.0 - cracks * 0.72)
    r = np.clip(tone * 0.99 + rng.normal(0, 5.0, (S, S)), 16, 215)
    g = np.clip(tone * 1.00 + rng.normal(0, 5.0, (S, S)), 16, 215)
    b = np.clip(tone * 1.03 + rng.normal(0, 5.0, (S, S)), 18, 222)
    diff = np.stack([r, g, b], axis=-1).astype(np.uint8)

    h_tot = np.clip(chips - cracks * 0.55, 0.0, 1.0)
    gx = np.roll(h_tot, -1, axis=1) - np.roll(h_tot, 1, axis=1)
    gy = np.roll(h_tot, -1, axis=0) - np.roll(h_tot, 1, axis=0)
    st = 6.2
    nx, ny, nz = -gx * st, gy * st, np.ones_like(h_tot)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-6)
    nor = np.stack([
        np.clip((nx * inv * 0.5 + 0.5) * 255, 0, 255),
        np.clip((ny * inv * 0.5 + 0.5) * 255, 0, 255),
        np.clip((nz * inv * 0.5 + 0.5) * 255, 0, 255),
    ], axis=-1).astype(np.uint8)

    # Roughness: glossy dark tar seal in cracks (0.34), medium-rough stone chip faces (0.62..0.90)
    rough = np.clip(0.88 - chips * 0.24 - cracks * 0.42, 0.28, 0.95)
    rough_u8 = np.clip(rough * 255, 0, 255).astype(np.uint8)

    Image.fromarray(diff, "RGB").save(os.path.join(OUT_TEX, "NZ_ChipsealDetail_diff_1k.png"))
    Image.fromarray(nor, "RGB").save(os.path.join(OUT_TEX, "NZ_ChipsealDetail_nor_1k.png"))
    Image.fromarray(rough_u8, "L").save(os.path.join(OUT_TEX, "NZ_ChipsealDetail_rough_1k.png"))
    print("[v45] Regenerated high-contrast 1K Grade-3 basalt chipseal + tar cracks!")


if __name__ == "__main__":
    generate_cartographic_world_map()
    generate_embossed_plate_normal()
    generate_high_contrast_chipseal()
