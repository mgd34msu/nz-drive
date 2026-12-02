#!/usr/bin/env python3
"""
Generate high-resolution v43 detail textures & bespoke 2x-supersampled HUD art:
1. NZ_ChipsealDetail_{diff,nor,rough}_1k.png : Authentic NZ Grade-3 coarse basalt chip-seal stone aggregate + bitumen micro-cracks!
2. NZ_Plate_458NZ_V3.png                     : Embossed metallic NZ plate with beveled lettering, 4 corner hex screws & subtle frame dust!
3. T_HUD_TachDial_512.png                    : Bespoke 2x-supersampled Forza/GT7-inspired translucent smoked-glass tachometer backing!
4. T_HUD_RadarMask_512.png                   : Bespoke 2x-supersampled circular frosted-glass navigation radar backdrop & subtle bezel!
"""
import math
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO = "/home/buzzkill/Projects/nz-drive"
OUT_TEX = os.path.join(REPO, "data", "assets", "aaa_generated", "textures")
OUT_VEH = os.path.join(REPO, "data", "assets", "aaa_generated", "vehicles")
os.makedirs(OUT_TEX, exist_ok=True)
os.makedirs(OUT_VEH, exist_ok=True)


def get_font(size, italic=False):
    candidates = [
        "/usr/share/fonts/TTF/DejaVuSans-BoldOblique.ttf" if italic else "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf" if italic else "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/liberation/LiberationSans-BoldItalic.ttf" if italic else "/usr/share/fonts/liberation/LiberationSans-Bold.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def generate_nz_chipseal_detail():
    """Tileable 1024x1024 authentic NZ Grade-3 basalt chipseal aggregate + tar micro-cracks!"""
    S = 1024
    rng = np.random.default_rng(45843)
    # Multi-scale stone pebble cellular field (tileable via periodic grid!)
    h = np.zeros((S, S), dtype=np.float32)
    albedo = np.full((S, S, 3), 52.0, dtype=np.float32)

    # Layer 1: Coarse 12-18mm Otago greywacke/basalt chips (48x48 periodic jittered cells)
    for grid_n, amp, col_var in ((52, 0.55, 28.0), (112, 0.32, 18.0), (220, 0.18, 12.0)):
        cell = S / float(grid_n)
        # Random stone center & stone height/color per cell
        ox = rng.uniform(0.15, 0.85, (grid_n, grid_n)).astype(np.float32)
        oy = rng.uniform(0.15, 0.85, (grid_n, grid_n)).astype(np.float32)
        sh = rng.uniform(0.45, 1.0, (grid_n, grid_n)).astype(np.float32)
        sc = rng.normal(0.0, col_var, (grid_n, grid_n)).astype(np.float32)
        # Evaluate nearest-cell rounded pebble distance fast via numpy meshgrid
        yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
        gx = xx / cell
        gy = yy / cell
        ix0 = np.floor(gx).astype(np.int32)
        iy0 = np.floor(gy).astype(np.int32)
        min_d2 = np.full((S, S), 99.0, dtype=np.float32)
        best_h = np.zeros((S, S), dtype=np.float32)
        best_c = np.zeros((S, S), dtype=np.float32)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                nx = (ix0 + dx) % grid_n
                ny = (iy0 + dy) % grid_n
                px = (ix0 + dx) + ox[ny, nx]
                py = (iy0 + dy) + oy[ny, nx]
                d2 = (gx - px) ** 2 + (gy - py) ** 2
                better = d2 < min_d2
                min_d2 = np.where(better, d2, min_d2)
                best_h = np.where(better, sh[ny, nx], best_h)
                best_c = np.where(better, sc[ny, nx], best_c)
        # Dome profile for crisp stone chips with dark bitumen binder valleys between stones!
        dome = np.clip(1.0 - np.sqrt(min_d2) * 1.48, 0.0, 1.0) ** 0.65
        h += dome * best_h * amp
        tone = best_c * (0.35 + 0.65 * dome)
        albedo[:, :, 0] += tone
        albedo[:, :, 1] += tone * 1.01
        albedo[:, :, 2] += tone * 1.04

    # Darken bitumen tar pockets between chips for unmistakable macro/micro chip-seal texture!
    h_norm = (h - h.min()) / max(float(h.max() - h.min()), 1e-5)
    binder = np.clip(0.45 + 0.85 * h_norm, 0.38, 1.25)
    albedo = np.clip(albedo * binder[:, :, None], 14, 175)

    # Add 2 realistic subtle wandering bitumen-sealed road cracks (periodic)
    crack_img = Image.new("L", (S, S), 0)
    cd = ImageDraw.Draw(crack_img)
    for start_x in (240, 720):
        pts = []
        cx = float(start_x)
        for y in range(0, S + 16, 16):
            cx += rng.uniform(-10.0, 10.0)
            pts.append((cx % S, y))
        for i in range(len(pts) - 1):
            if abs(pts[i+1][0] - pts[i][0]) < 100:
                cd.line([pts[i], pts[i+1]], fill=210, width=rng.integers(2, 5))
    crack = np.asarray(crack_img.filter(ImageFilter.GaussianBlur(1.2)), dtype=np.float32) / 255.0
    albedo = np.clip(albedo * (1.0 - crack[:, :, None] * 0.62), 8, 255)
    h_norm = np.clip(h_norm - crack * 0.45, 0.0, 1.0)

    # DirectX tangent normal map with strong tactile stone-chip relief
    gx_n = np.roll(h_norm, -1, axis=1) - np.roll(h_norm, 1, axis=1)
    gy_n = np.roll(h_norm, -1, axis=0) - np.roll(h_norm, 1, axis=0)
    nx_n = -gx_n * 5.2
    ny_n = gy_n * 5.2
    nz_n = np.ones_like(h_norm)
    inv = 1.0 / np.sqrt(nx_n**2 + ny_n**2 + nz_n**2 + 1e-6)
    nor = np.stack([
        np.clip((nx_n * inv * 0.5 + 0.5) * 255.0, 0, 255),
        np.clip((ny_n * inv * 0.5 + 0.5) * 255.0, 0, 255),
        np.clip((nz_n * inv * 0.5 + 0.5) * 255.0, 0, 255),
    ], axis=-1).astype(np.uint8)

    # Roughness: shiny worn stone chip tops (0.56), matte dusty binder crevices (0.94), glossy tar crack (0.36)
    rough = np.clip((0.94 - h_norm * 0.34 - crack * 0.38) * 255.0, 50, 248).astype(np.uint8)

    Image.fromarray(albedo.astype(np.uint8), "RGB").save(os.path.join(OUT_TEX, "NZ_ChipsealDetail_diff_1k.png"))
    Image.fromarray(nor, "RGB").save(os.path.join(OUT_TEX, "NZ_ChipsealDetail_nor_1k.png"))
    Image.fromarray(rough, "L").save(os.path.join(OUT_TEX, "NZ_ChipsealDetail_rough_1k.png"))
    print("[v43] Generated 1K NZ Grade-3 basalt chip-seal aggregate PBR detail maps!")


def generate_embossed_nz_plate():
    """Stamped metallic NZ license plate (458 NZ) with embossed bevel shading, 4 corner hex screws & subtle frame shadow!"""
    W, H = 1024, 384
    img = Image.new("RGB", (W, H), (222, 224, 220))
    d = ImageDraw.Draw(img)
    # Subtle brushed aluminum gradient & recessed frame shadow
    arr = np.asarray(img, dtype=np.float32)
    yy = np.linspace(0.0, 1.0, H)[:, None, None]
    arr *= (1.03 - 0.10 * yy)
    rng = np.random.default_rng(458)
    arr += rng.normal(0.0, 2.2, arr.shape)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    d = ImageDraw.Draw(img)

    # Outer black stamped plate border + recessed shadow bevel
    d.rounded_rectangle([12, 12, W - 12, H - 12], radius=24, outline=(26, 28, 30), width=18)
    d.rounded_rectangle([28, 28, W - 28, H - 28], radius=16, outline=(185, 188, 184), width=5)

    # Embossed main text "458 NZ" (subtle white top highlight + dark drop shadow + crisp satin black face)
    f_main = get_font(206)
    txt = "458 NZ"
    bb = d.textbbox((0, 0), txt, font=f_main)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    tx = (W - tw) * 0.5 - bb[0]
    ty = (H - th) * 0.44 - bb[1]
    d.text((tx + 4, ty + 5), txt, font=f_main, fill=(135, 138, 134))
    d.text((tx - 2, ty - 2), txt, font=f_main, fill=(246, 248, 244))
    d.text((tx, ty), txt, font=f_main, fill=(18, 20, 22))

    # Crisp legible footer "NEW ZEALAND"
    f_sub = get_font(44)
    sub = "NEW ZEALAND"
    bb2 = d.textbbox((0, 0), sub, font=f_sub)
    sw, sh = bb2[2] - bb2[0], bb2[3] - bb2[1]
    d.text(((W - sw) * 0.5 - bb2[0], H - 82), sub, font=f_sub, fill=(42, 46, 52))

    # 4 realistic recessed brushed-steel hex mounting screws in corners
    for sx, sy in ((64, 58), (W - 64, 58), (64, H - 58), (W - 64, H - 58)):
        d.ellipse([sx - 13, sy - 13, sx + 13, sy + 13], fill=(95, 98, 102), outline=(42, 44, 48), width=3)
        d.ellipse([sx - 8, sy - 8, sx + 8, sy + 8], fill=(165, 168, 172))
        d.line([(sx - 5, sy), (sx + 5, sy)], fill=(58, 60, 64), width=3)

    img.save(os.path.join(OUT_VEH, "NZ_Plate_458NZ_V3.png"))
    print("[v43] Generated embossed metallic NZ_Plate_458NZ_V3.png!")


def generate_hud_art():
    """Generate sleek 2x-supersampled Forza Horizon 5 / GT7-inspired RGBA HUD backing plates!"""
    # 1. Tachometer Dial Backing (1024 -> 512 RGBA): soft smoked radial glass + glowing segmented ticks + NO harsh 1px outline!
    S = 1024
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    cx = cy = S * 0.5
    rr = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / (S * 0.5)

    # Soft radial dark vignette backing (smooth feathered outer drop shadow, subtle inner glass sheen)
    alpha = np.clip((0.94 - rr) / 0.14, 0.0, 1.0) ** 1.35 * 195.0
    # Slightly darker core ring
    core = np.clip((0.78 - rr) / 0.10, 0.0, 1.0)
    r_ch = np.full((S, S), 10.0) + core * 4.0 + np.clip(1.0 - (yy / S) * 1.4, 0.0, 1.0) * 14.0
    g_ch = np.full((S, S), 13.0) + core * 5.0 + np.clip(1.0 - (yy / S) * 1.4, 0.0, 1.0) * 16.0
    b_ch = np.full((S, S), 18.0) + core * 7.0 + np.clip(1.0 - (yy / S) * 1.4, 0.0, 1.0) * 20.0
    # Subtle glass specular edge glint along top arc (rr ~ 0.85..0.87)
    rim = np.exp(-((rr - 0.855) / 0.011) ** 2) * np.clip(1.15 - (yy / S) * 1.3, 0.18, 1.0)
    r_ch += rim * 165.0
    g_ch += rim * 175.0
    b_ch += rim * 190.0
    alpha = np.maximum(alpha, rim * 175.0)
    bg = np.stack([np.clip(r_ch, 0, 255), np.clip(g_ch, 0, 255), np.clip(b_ch, 0, 255), np.clip(alpha, 0, 255)], axis=-1).astype(np.uint8)
    img = Image.fromarray(bg, "RGBA")
    d = ImageDraw.Draw(img)

    # Segmented slanted LED RPM bar track (36 discrete angled segments from 135 deg to 385 deg, Forza Horizon 5 style!)
    start_deg, sweep_deg = 135.0, 250.0
    n_segs = 36
    r_in, r_out = 368.0, 412.0
    for i in range(n_segs):
        a0 = math.radians(start_deg + sweep_deg * (i + 0.14) / n_segs)
        a1 = math.radians(start_deg + sweep_deg * (i + 0.86) / n_segs)
        is_red = (i >= int(n_segs * 0.81))
        col = (225, 28, 36, 175) if is_red else (92, 102, 118, 105)
        pts = [
            (cx + math.cos(a0) * r_in,  cy + math.sin(a0) * r_in),
            (cx + math.cos(a0) * r_out, cy + math.sin(a0) * r_out),
            (cx + math.cos(a1) * r_out, cy + math.sin(a1) * r_out),
            (cx + math.cos(a1) * r_in,  cy + math.sin(a1) * r_in),
        ]
        d.polygon(pts, fill=col)

    # Crisp bold italic motorsport RPM numbers (1..9) tucked inside the segmented ring
    f_rpm = get_font(36, italic=True)
    for k in range(0, 10):
        frac = k / 9.0
        ang = math.radians(start_deg + sweep_deg * frac)
        rn = 324.0
        nx = cx + math.cos(ang) * rn
        ny = cy + math.sin(ang) * rn
        col = (245, 58, 56, 240) if k >= 8 else (218, 224, 234, 215)
        s_txt = str(k)
        bb = d.textbbox((0, 0), s_txt, font=f_rpm)
        d.text((nx - (bb[2]-bb[0])*0.5 - bb[0], ny - (bb[3]-bb[1])*0.5 - bb[1]), s_txt, font=f_rpm, fill=col)

    # Clean KM/H label in sleek wide-tracked italic
    f_u = get_font(26, italic=True)
    u_txt = "KM/H"
    bbu = d.textbbox((0, 0), u_txt, font=f_u)
    d.text((cx - (bbu[2]-bbu[0])*0.5 - bbu[0], cy + 92), u_txt, font=f_u, fill=(168, 182, 202, 210))

    # Downsample 2x -> 512x512 silky anti-aliased RGBA!
    img.resize((512, 512), Image.Resampling.LANCZOS).save(os.path.join(OUT_TEX, "T_HUD_TachDial_512.png"))

    # 2. Circular Soft-Frosted Navigation Radar Backdrop (1024 -> 512 RGBA, Forza Horizon 5 style — ZERO boxy rectangle!)
    rm = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    # Deep muted alpine-slate map disc with feathered outer shadow and brushed titanium outer ring
    disc_a = np.clip((0.91 - rr) / 0.08, 0.0, 1.0) * 195.0
    shadow_a = np.clip((0.98 - rr) / 0.11, 0.0, 1.0) ** 1.6 * 120.0
    a_tot = np.maximum(disc_a, shadow_a)
    ring_hi = np.exp(-((rr - 0.892) / 0.010) ** 2) * np.clip(1.1 - (yy / S) * 1.1, 0.25, 1.0)
    rr_c = np.full((S, S), 18.0) + ring_hi * 170.0
    gg_c = np.full((S, S), 25.0) + ring_hi * 182.0
    bb_c = np.full((S, S), 34.0) + ring_hi * 196.0
    # Subtle concentric range ring inside radar (rr ~ 0.48)
    inner_r = np.exp(-((rr - 0.48) / 0.004) ** 2) * 0.22
    rr_c += inner_r * 140.0
    gg_c += inner_r * 165.0
    bb_c += inner_r * 190.0
    a_tot = np.maximum(a_tot, ring_hi * 210.0)
    r_arr = np.stack([np.clip(rr_c, 0, 255), np.clip(gg_c, 0, 255), np.clip(bb_c, 0, 255), np.clip(a_tot, 0, 255)], axis=-1).astype(np.uint8)
    rm = Image.fromarray(r_arr, "RGBA")
    rm.resize((512, 512), Image.Resampling.LANCZOS).save(os.path.join(OUT_TEX, "T_HUD_RadarDisc_512.png"))
    print("[v43] Generated 2x-supersampled T_HUD_TachDial_512.png & T_HUD_RadarDisc_512.png!")


if __name__ == "__main__":
    generate_nz_chipseal_detail()
    generate_embossed_nz_plate()
    generate_hud_art()
