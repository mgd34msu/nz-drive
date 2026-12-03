#!/usr/bin/env python3
"""
NZ-DRIVE Waka Kotahi Civil Engineering, Road Signage & Southern NZ Architecture Asset Generator
1. Authentic 512px Waka Kotahi (NZTA) Road Sign Textures:
   - NZ_Sign_GiveWay     : Inverted white triangle with thick red border & bold 'GIVE WAY' (RG-6)
   - NZ_Sign_Stop        : Red octagon with crisp white border & bold 'STOP' (RG-5)
   - NZ_Sign_Speed50/60/80/100 : White circle with thick red ring & crisp black numerals (RS-1)
   - NZ_Sign_Roundabout  : Yellow diamond with clockwise NZ left-hand-drive roundabout arrows (PW-26)
   - NZ_Sign_Crossing    : Yellow diamond with pedestrian crossing symbol (PW-32)
   - NZ_TrafficSignal    : 3-aspect vertical NZ signal lens housing (Red / Amber / Green)
2. Authentic 3D Galvanized-Post Shaped NZ Sign Meshes (.OBJ, facing +X, pole buried -45cm..+220cm):
   - SM_NZSign_Triangle.obj  (Give Way inverted triangle!)
   - SM_NZSign_Octagon.obj   (Stop octagon!)
   - SM_NZSign_Circle.obj    (Speed limit circle!)
   - SM_NZSign_Diamond.obj   (Roundabout / Crossing warning diamond!)
   - SM_NZTrafficSignal.obj  (NZ 3-aspect traffic light mast!)
3. Waka Kotahi Roadway & Bridge Civil-Engineering Meshes (.OBJ):
   - SM_RoadJunctionApron.obj : 32-sided crowned dark-asphalt junction apron welding Y-splits & T-junctions
   - SM_RoundaboutIsland.obj  : Raised NZTA mountable concrete kerb ring + planted emerald central island
   - SM_NZBridgeDeck.obj      : 2-lane NZ concrete highway bridge deck + raised kerbs + solid precast concrete parapets
   - SM_NZBridgePier.obj      : Twin reinforced concrete circular piers + hammerhead crosshead beam
4. Photorealistic 1K Southern NZ Architectural PBR Textures (Diffuse + Normal + ARM):
   - NZ_AlpineWall_*          : Warm stained NZ cedar/plaster alpine chalet facade with recessed double-glazed windows
   - NZ_CommercialFacade_*    : Modern Queenstown/Frankton stone, timber & glass commercial/hotel facade
   - NZ_ColorsteelRoof_*      : Authentic dark charcoal-slate NZ corrugated Colorsteel roofing
   - NZ_StoneFoundation_*     : Rugged Queenstown Central Otago schist stonework
   - NZ_BridgeConcrete_*      : Weathered NZTA precast structural concrete
"""

import math
import os
import random
import numpy as np
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = "/home/buzzkill/Projects/nz-drive"
OUT_TEX = os.path.join(REPO_ROOT, "data", "assets", "aaa_generated", "textures")
OUT_MESH = os.path.join(REPO_ROOT, "data", "assets", "aaa_generated", "meshes")
os.makedirs(OUT_TEX, exist_ok=True)
os.makedirs(OUT_MESH, exist_ok=True)


def get_font(size):
    for p in (
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/noto/NotoSans-Bold.ttf",
    ):
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def draw_centered_text(draw, xy, text, font, fill):
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text((xy[0] - tw * 0.5 - bbox[0], xy[1] - th * 0.5 - bbox[1]), text, font=font, fill=fill)


def generate_nzta_sign_textures():
    S = 512

    # 1. NZ GIVE WAY (RG-6: inverted white triangle with thick crimson-red border & black text)
    img = Image.new("RGB", (S, S), (205, 22, 26))
    d = ImageDraw.Draw(img)
    d.polygon([(46, 36), (S - 46, 36), (S // 2, S - 46)], fill=(205, 22, 26))
    d.polygon([(94, 72), (S - 94, 72), (S // 2, S - 102)], fill=(238, 240, 236))
    draw_centered_text(d, (S // 2, 146), "GIVE", get_font(62), (22, 22, 24))
    draw_centered_text(d, (S // 2, 212), "WAY", get_font(62), (22, 22, 24))
    img.save(os.path.join(OUT_TEX, "NZ_Sign_GiveWay_512.png"))

    # 2. NZ STOP (RG-5: crimson red octagon with white inset border & crisp white 'STOP')
    img = Image.new("RGB", (S, S), (205, 20, 24))
    d = ImageDraw.Draw(img)
    oct_pts = []
    for k in range(8):
        ang = math.radians(22.5 + k * 45.0)
        oct_pts.append((S * 0.5 + math.cos(ang) * 232, S * 0.5 + math.sin(ang) * 232))
    d.polygon(oct_pts, outline=(240, 242, 238), fill=(202, 20, 24))
    oct_in = [(S * 0.5 + math.cos(math.radians(22.5 + k * 45.0)) * 212, S * 0.5 + math.sin(math.radians(22.5 + k * 45.0)) * 212) for k in range(8)]
    d.polygon(oct_in, outline=(242, 244, 240), width=14)
    draw_centered_text(d, (S // 2, S // 2), "STOP", get_font(128), (244, 246, 242))
    img.save(os.path.join(OUT_TEX, "NZ_Sign_Stop_512.png"))

    # 3. NZ Speed Limit Signs (RS-1: 50, 60, 80, 100 km/h — crisp white disc, thick red ring, black bold digits)
    for spd in (50, 60, 80, 100):
        img = Image.new("RGB", (S, S), (238, 240, 236))
        d = ImageDraw.Draw(img)
        d.ellipse([16, 16, S - 16, S - 16], fill=(210, 22, 26))
        d.ellipse([76, 76, S - 76, S - 76], fill=(242, 244, 240))
        fsize = 165 if spd >= 100 else 210
        draw_centered_text(d, (S // 2, S // 2 - 4), str(spd), get_font(fsize), (18, 18, 20))
        img.save(os.path.join(OUT_TEX, f"NZ_Sign_Speed{spd}_512.png"))

    # 4. NZ Roundabout Ahead (PW-26: golden yellow diamond with bold clockwise 3-arrow ring!)
    img = Image.new("RGB", (S, S), (238, 180, 14))
    d = ImageDraw.Draw(img)
    d.rectangle([18, 18, S - 18, S - 18], outline=(20, 20, 22), width=16)
    cx, cy, R = S // 2, S // 2, 128
    d.arc([cx - R, cy - R, cx + R, cy + R], 0, 360, fill=(20, 20, 22), width=28)
    for deg in (25, 145, 265):
        a = math.radians(deg)
        gx, gy = cx + math.cos(a) * R, cy + math.sin(a) * R
        d.ellipse([gx - 22, gy - 22, gx + 22, gy + 22], fill=(238, 180, 14))
        # Arrowhead pointing clockwise
        a2 = math.radians(deg + 24)
        ax, ay = cx + math.cos(a2) * R, cy + math.sin(a2) * R
        tx, ty = -math.sin(a2), math.cos(a2)
        rx, ry = math.cos(a2), math.sin(a2)
        tip = (ax + tx * 28, ay + ty * 28)
        b1 = (ax - tx * 22 + rx * 28, ay - ty * 22 + ry * 28)
        b2 = (ax - tx * 22 - rx * 28, ay - ty * 22 - ry * 28)
        d.polygon([tip, b1, b2], fill=(20, 20, 22))
    img.save(os.path.join(OUT_TEX, "NZ_Sign_Roundabout_512.png"))

    # 5. NZ Pedestrian Crossing Ahead (PW-32: golden yellow diamond with walking figure & zebra bars)
    img = Image.new("RGB", (S, S), (238, 180, 14))
    d = ImageDraw.Draw(img)
    d.rectangle([18, 18, S - 18, S - 18], outline=(20, 20, 22), width=16)
    # Stylized pedestrian silhouette
    d.ellipse([232, 118, 280, 166], fill=(20, 20, 22))
    d.line([(256, 170), (248, 275)], fill=(20, 20, 22), width=26)
    d.line([(254, 192), (206, 250)], fill=(20, 20, 22), width=18)
    d.line([(254, 192), (312, 238)], fill=(20, 20, 22), width=18)
    d.line([(248, 270), (208, 360)], fill=(20, 20, 22), width=22)
    d.line([(252, 270), (304, 358)], fill=(20, 20, 22), width=22)
    for xb in (136, 210, 284, 358):
        d.rectangle([xb, 378, xb + 36, 404], fill=(20, 20, 22))
    img.save(os.path.join(OUT_TEX, "NZ_Sign_Crossing_512.png"))

    # 6. NZ 3-Aspect Traffic Signal Housing (Dark matte housing + Red / Amber / Glowing Green LED lens!)
    img = Image.new("RGB", (256, 512), (26, 28, 32))
    d = ImageDraw.Draw(img)
    d.rectangle([10, 10, 246, 502], outline=(48, 52, 56), width=8)
    # Top Red (dim), Mid Amber (dim), Bottom Green (active bright!)
    d.ellipse([54, 42, 202, 190], fill=(72, 18, 18), outline=(14, 14, 16), width=8)
    d.ellipse([54, 182, 202, 330], fill=(78, 56, 12), outline=(14, 14, 16), width=8)
    d.ellipse([54, 322, 202, 470], fill=(38, 228, 105), outline=(14, 14, 16), width=8)
    img.save(os.path.join(OUT_TEX, "NZ_TrafficSignal_512.png"))
    print("[NZCivil] Generated 9 authentic Waka Kotahi NZTA road sign textures!")


def generate_nz_architecture_textures():
    """Generate crisp 1K PBR Southern NZ Architectural Textures (Alpine Chalet, Commercial Facade, Colorsteel Roof, Schist Stone, Bridge Concrete)."""
    rng = np.random.default_rng(44993)

    def save_pbr_from_height(prefix, diff_rgb, height_f, rough_f, ao_f):
        # Compute clean DirectX tangent normal map from height field
        gx = np.roll(height_f, -1, axis=1) - np.roll(height_f, 1, axis=1)
        gy = np.roll(height_f, -1, axis=0) - np.roll(height_f, 1, axis=0)
        nz = np.ones_like(height_f)
        nx = -gx * 2.4
        ny = gy * 2.4
        inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-6)
        nor = np.stack([
            np.clip((nx * inv * 0.5 + 0.5) * 255.0, 0, 255),
            np.clip((ny * inv * 0.5 + 0.5) * 255.0, 0, 255),
            np.clip((nz * inv * 0.5 + 0.5) * 255.0, 0, 255),
        ], axis=-1).astype(np.uint8)
        arm = np.stack([
            np.clip(ao_f * 255.0, 0, 255),
            np.clip(rough_f * 255.0, 0, 255),
            np.zeros_like(rough_f),
        ], axis=-1).astype(np.uint8)
        Image.fromarray(np.clip(diff_rgb, 0, 255).astype(np.uint8), "RGB").save(os.path.join(OUT_TEX, f"{prefix}_diff_1k.png"))
        Image.fromarray(nor, "RGB").save(os.path.join(OUT_TEX, f"{prefix}_nor_dx_1k.png"))
        Image.fromarray(arm, "RGB").save(os.path.join(OUT_TEX, f"{prefix}_arm_1k.png"))

    S = 1024

    # 1. NZ_AlpineWall: Warm Queenstown stained cedar weatherboard + crisp bronze-framed windows & subtle warm depth!
    y = np.arange(S)[:, None]
    x = np.arange(S)[None, :]
    board = (y % 40) / 40.0
    grain = rng.normal(0.0, 4.2, (S, S))
    wall_r = 128.0 - 22.0 * (board < 0.14) + grain * 0.8 + 7.0 * np.sin(x * 0.015 + y * 0.004)
    wall_g = 96.0 - 17.0 * (board < 0.14) + grain * 0.7 + 5.0 * np.sin(x * 0.015)
    wall_b = 68.0 - 13.0 * (board < 0.14) + grain * 0.5
    diff = np.stack([wall_r, wall_g, wall_b], axis=-1)
    hmap = np.broadcast_to(0.65 + 0.25 * board, (S, S)).astype(np.float32).copy()
    rough = np.full((S, S), 0.76, dtype=np.float32)
    ao = np.broadcast_to(0.94 - 0.20 * (board < 0.12), (S, S)).astype(np.float32).copy()

    # Recessed dark-framed alpine windows (spaced naturally with wide wall piers!)
    for wx0, wx1 in ((130, 390), (630, 890)):
        wy0, wy1 = 230, 670
        diff[wy0 - 20:wy1 + 20, wx0 - 20:wx1 + 20] = [34, 37, 41]
        hmap[wy0 - 20:wy1 + 20, wx0 - 20:wx1 + 20] = 0.35
        rough[wy0 - 20:wy1 + 20, wx0 - 20:wx1 + 20] = 0.42
        gy_w = np.linspace(0.0, 1.0, wy1 - wy0)[:, None]
        diff[wy0:wy1, wx0:wx1, 0] = 28.0 + 24.0 * (1.0 - gy_w)
        diff[wy0:wy1, wx0:wx1, 1] = 38.0 + 32.0 * (1.0 - gy_w)
        diff[wy0:wy1, wx0:wx1, 2] = 52.0 + 44.0 * (1.0 - gy_w)
        hmap[wy0:wy1, wx0:wx1] = 0.12
        rough[wy0:wy1, wx0:wx1] = 0.08
        ao[wy0:wy1, wx0:wx1] = 0.85
        mid_x = (wx0 + wx1) // 2
        diff[wy0:wy1, mid_x - 7:mid_x + 7] = [38, 41, 45]
        rough[wy0:wy1, mid_x - 7:mid_x + 7] = 0.45
    save_pbr_from_height("NZ_AlpineWall", diff, hmap, rough, ao)

    # 1b. NZ_OtagoPlaster: Classic Queenstown & Arrowtown warm cream-white alpine plaster + crisp charcoal windows!
    np_st = rng.normal(0.0, 3.6, (S, S))
    diff_p = np.stack([
        198.0 + np_st,
        192.0 + np_st,
        180.0 + np_st,
    ], axis=-1)
    hmap_p = np.full((S, S), 0.72, dtype=np.float32) + np_st * 0.008
    rough_p = np.full((S, S), 0.82, dtype=np.float32)
    ao_p = np.full((S, S), 0.96, dtype=np.float32)
    diff_p[:54, :] = [72, 75, 80]  # Dark fascia trim band
    for wx0, wx1 in ((150, 410), (620, 880)):
        wy0, wy1 = 240, 680
        diff_p[wy0 - 18:wy1 + 18, wx0 - 18:wx1 + 18] = [42, 46, 52]
        hmap_p[wy0 - 18:wy1 + 18, wx0 - 18:wx1 + 18] = 0.38
        rough_p[wy0 - 18:wy1 + 18, wx0 - 18:wx1 + 18] = 0.40
        gy_w = np.linspace(0.0, 1.0, wy1 - wy0)[:, None]
        diff_p[wy0:wy1, wx0:wx1, 0] = 30.0 + 26.0 * (1.0 - gy_w)
        diff_p[wy0:wy1, wx0:wx1, 1] = 42.0 + 34.0 * (1.0 - gy_w)
        diff_p[wy0:wy1, wx0:wx1, 2] = 56.0 + 46.0 * (1.0 - gy_w)
        hmap_p[wy0:wy1, wx0:wx1] = 0.12
        rough_p[wy0:wy1, wx0:wx1] = 0.08
        mid_x = (wx0 + wx1) // 2
        diff_p[wy0:wy1, mid_x - 6:mid_x + 6] = [48, 52, 58]
    save_pbr_from_height("NZ_OtagoPlaster", diff_p, hmap_p, rough_p, ao_p)

    # 1c. NZ_CharredLarch: Contemporary Queenstown / Remarkables Park matte dark vertical timber + warm cedar reveals!
    vboard = np.broadcast_to((x % 34) / 34.0, (S, S)).astype(np.float32)
    ng_l = rng.normal(0.0, 3.2, (S, S))
    diff_l = np.stack([
        52.0 - 12.0 * (vboard < 0.14) + ng_l,
        54.0 - 12.0 * (vboard < 0.14) + ng_l,
        58.0 - 12.0 * (vboard < 0.14) + ng_l,
    ], axis=-1)
    hmap_l = 0.62 + 0.28 * vboard
    rough_l = np.full((S, S), 0.78, dtype=np.float32)
    ao_l = 0.94 - 0.24 * (vboard < 0.14)
    for wx0, wx1 in ((125, 420), (605, 900)):
        wy0, wy1 = 200, 720
        # Warm stained cedar window reveal surround (iconic modern Queenstown look!)
        diff_l[wy0 - 26:wy1 + 26, wx0 - 26:wx1 + 26] = [142, 102, 66]
        hmap_l[wy0 - 26:wy1 + 26, wx0 - 26:wx1 + 26] = 0.44
        rough_l[wy0 - 26:wy1 + 26, wx0 - 26:wx1 + 26] = 0.68
        diff_l[wy0 - 10:wy1 + 10, wx0 - 10:wx1 + 10] = [30, 33, 38]
        gy_w = np.linspace(0.0, 1.0, wy1 - wy0)[:, None]
        diff_l[wy0:wy1, wx0:wx1, 0] = 36.0 + 30.0 * (1.0 - gy_w)
        diff_l[wy0:wy1, wx0:wx1, 1] = 48.0 + 36.0 * (1.0 - gy_w)
        diff_l[wy0:wy1, wx0:wx1, 2] = 62.0 + 46.0 * (1.0 - gy_w)
        hmap_l[wy0:wy1, wx0:wx1] = 0.10
        rough_l[wy0:wy1, wx0:wx1] = 0.07
    save_pbr_from_height("NZ_CharredLarch", diff_l, hmap_l, rough_l, ao_l)

    # 2. NZ_CommercialFacade: Authentic Queenstown CBD / Five Mile concrete piers, warm cedar spandrels & wide glass!
    noise_c = rng.normal(0.0, 3.6, (S, S))
    diff_c = np.stack([
        162.0 + noise_c,
        158.0 + noise_c,
        150.0 + noise_c,
    ], axis=-1)
    hmap_c = np.full((S, S), 0.74, dtype=np.float32) + noise_c * 0.008
    rough_c = np.full((S, S), 0.76, dtype=np.float32)
    ao_c = np.full((S, S), 0.95, dtype=np.float32)
    # Architectural concrete spandrel & cedar accent band
    diff_c[:155, :] = [116, 114, 108]
    diff_c[155:210, :] = [132, 98, 68]
    diff_c[875:, :] = [88, 90, 92]
    ao_c[205:225, :] = 0.65
    # Varied structural piers + recessed reflective storefront glass
    for wx0, wx1 in ((72, 430), (540, 948)):
        wy0, wy1 = 235, 840
        diff_c[wy0 - 16:wy1 + 16, wx0 - 16:wx1 + 16] = [38, 42, 47]
        hmap_c[wy0 - 16:wy1 + 16, wx0 - 16:wx1 + 16] = 0.38
        rough_c[wy0 - 16:wy1 + 16, wx0 - 16:wx1 + 16] = 0.38
        gy_w = np.linspace(0.0, 1.0, wy1 - wy0)[:, None]
        diff_c[wy0:wy1, wx0:wx1, 0] = 36.0 + 30.0 * (1.0 - gy_w)
        diff_c[wy0:wy1, wx0:wx1, 1] = 48.0 + 40.0 * (1.0 - gy_w)
        diff_c[wy0:wy1, wx0:wx1, 2] = 62.0 + 50.0 * (1.0 - gy_w)
        hmap_c[wy0:wy1, wx0:wx1] = 0.10
        rough_c[wy0:wy1, wx0:wx1] = 0.07
        mid_x = (wx0 + wx1) // 2
        diff_c[wy0:wy1, mid_x - 6:mid_x + 6] = [44, 48, 52]
        rough_c[wy0:wy1, mid_x - 6:mid_x + 6] = 0.42
    save_pbr_from_height("NZ_CommercialFacade", diff_c, hmap_c, rough_c, ao_c)

    # 3. NZ_ColorsteelRoof: Iconic dark Ironsand charcoal NZ corrugated Colorsteel roofing
    rib = np.broadcast_to(0.5 + 0.5 * np.sin(x * (2.0 * math.pi / 24.0)), (S, S)).astype(np.float32)
    n_r = rng.normal(0.0, 3.0, (S, S))
    diff_r = np.stack([
        52.0 + 14.0 * rib + n_r,
        56.0 + 14.0 * rib + n_r,
        62.0 + 15.0 * rib + n_r,
    ], axis=-1)
    hmap_r = 0.35 + 0.55 * rib
    rough_r = np.full((S, S), 0.38, dtype=np.float32) + 0.08 * (1.0 - rib)
    ao_r = 0.72 + 0.28 * rib
    save_pbr_from_height("NZ_ColorsteelRoof", diff_r, hmap_r, rough_r, ao_r)

    # 3b. NZ_RoofZinc: Iconic Otago weathered alpine silver-slate corrugated iron roofing!
    diff_z = np.stack([
        118.0 + 18.0 * rib + n_r,
        124.0 + 18.0 * rib + n_r,
        130.0 + 19.0 * rib + n_r,
    ], axis=-1)
    rough_z = np.full((S, S), 0.44, dtype=np.float32) + 0.10 * (1.0 - rib)
    save_pbr_from_height("NZ_RoofZinc", diff_z, hmap_r, rough_z, ao_r)

    # 4. NZ_StoneFoundation: Rugged Central Otago grey-brown schist masonry blocks
    row_i = y // 48
    x_shift = (x + (row_i % 2) * 85) % 170
    mortar = ((y % 48) < 5) | (x_shift < 5)
    block_hash = ((row_i * 73 + ((x + (row_i % 2) * 85) // 170) * 137) % 19) / 19.0
    n_s = rng.normal(0.0, 6.0, (S, S))
    diff_s = np.stack([
        np.where(mortar, 64.0, 92.0 + 34.0 * block_hash + n_s),
        np.where(mortar, 63.0, 88.0 + 30.0 * block_hash + n_s),
        np.where(mortar, 60.0, 82.0 + 26.0 * block_hash + n_s),
    ], axis=-1)
    hmap_s = np.where(mortar, 0.20, 0.75 + 0.15 * block_hash + n_s * 0.01)
    rough_s = np.full((S, S), 0.86, dtype=np.float32)
    ao_s = np.where(mortar, 0.45, 0.92).astype(np.float32)
    save_pbr_from_height("NZ_StoneFoundation", diff_s, hmap_s, rough_s, ao_s)

    # 5. NZ_BridgeConcrete: Weathered NZTA precast reinforced concrete (bridge barriers, kerbs, piers)
    n_b = rng.normal(0.0, 5.5, (S, S))
    streak = 8.0 * np.sin(x * 0.045) * np.exp(-y / 520.0)
    seam = ((x % 256) < 4) | ((y % 256) < 4)
    diff_b = np.stack([
        np.where(seam, 118.0, 168.0 - streak + n_b),
        np.where(seam, 116.0, 165.0 - streak + n_b),
        np.where(seam, 112.0, 158.0 - streak + n_b),
    ], axis=-1)
    hmap_b = np.where(seam, 0.30, 0.72 + n_b * 0.012)
    rough_b = np.full((S, S), 0.82, dtype=np.float32)
    ao_b = np.where(seam, 0.55, 0.94).astype(np.float32)
    save_pbr_from_height("NZ_BridgeConcrete", diff_b, hmap_b, rough_b, ao_b)
    print("[NZCivil] Generated 5x 1K PBR Southern NZ architectural & bridge concrete textures!")


def write_obj(path, verts, uvs, norms, groups):
    with open(path, "w") as f:
        f.write("# NZ-DRIVE Civil Engineering Mesh\n")
        for x, y, z in verts:
            f.write(f"v {x:.3f} {y:.3f} {z:.3f}\n")
        for u, v in uvs:
            f.write(f"vt {u:.5f} {v:.5f}\n")
        for nx, ny, nz in norms:
            f.write(f"vn {nx:.5f} {ny:.5f} {nz:.5f}\n")
        total = 0
        for gname, gfaces in groups:
            if not gfaces:
                continue
            f.write(f"usemtl {gname}\n")
            for a, b, c in gfaces:
                f.write(f"f {a}/{a}/{a} {b}/{b}/{b} {c}/{c}/{c}\n")
            total += len(gfaces)
    print(f"[NZCivil] Wrote {os.path.basename(path)}: {len(verts)} verts, {total} tris")


def add_cylinder(verts, uvs, norms, faces, cx, cy, z0, z1, r, n_sides=10):
    base = len(verts) + 1
    for iz, z in enumerate((z0, z1)):
        for i in range(n_sides + 1):
            a = (i / float(n_sides)) * 2.0 * math.pi
            ca, sa = math.cos(a), math.sin(a)
            verts.append((cx + ca * r, cy + sa * r, z))
            uvs.append((i / float(n_sides), float(iz)))
            norms.append((ca, sa, 0.0))
    stride = n_sides + 1
    for i in range(n_sides):
        i00 = base + i
        i10 = i00 + 1
        i01 = i00 + stride
        i11 = i01 + 1
        faces.append((i00, i10, i11))
        faces.append((i00, i11, i01))


def add_box(verts, uvs, norms, faces, cx, cy, cz, sx, sy, sz):
    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    box_faces = [
        ((0, 0, 1),  [(-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)]),
        ((0, 0, -1), [(-hx, hy, -hz), (hx, hy, -hz), (hx, -hy, -hz), (-hx, -hy, -hz)]),
        ((0, 1, 0),  [(-hx, hy, -hz), (-hx, hy, hz), (hx, hy, hz), (hx, hy, -hz)]),
        ((0, -1, 0), [(hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz), (-hx, -hy, -hz)]),
        ((1, 0, 0),  [(hx, hy, -hz), (hx, hy, hz), (hx, -hy, hz), (hx, -hy, -hz)]),
        ((-1, 0, 0), [(-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz), (-hx, hy, -hz)]),
    ]
    for (nx, ny, nz), pts in box_faces:
        b = len(verts) + 1
        for (px, py, pz), (u, v) in zip(pts, [(0, 0), (1, 0), (1, 1), (0, 1)]):
            verts.append((cx + px, cy + py, cz + pz))
            uvs.append((u, v))
            norms.append((nx, ny, nz))
        faces.append((b, b + 1, b + 2))
        faces.append((b, b + 2, b + 3))


def generate_shaped_sign_mesh(filename, shape="circle", radius_cm=42.0, center_z=215.0):
    """Build authentic Waka Kotahi galvanized steel post (-45cm..center_z) + real shaped sign plate facing +X!"""
    verts, uvs, norms = [], [], []
    post_faces, plate_faces = [], []

    # Galvanized steel post buried -45cm underground up to center_z - 6cm
    add_cylinder(verts, uvs, norms, post_faces, -4.5, 0.0, -45.0, center_z - 4.0, 4.2, n_sides=8)

    # Shaped sign plate (front face at x=+2.0 facing +X, back grey aluminum face at x=-1.5 facing -X)
    # ALL shapes use COUNTER-CLOCKWISE (py, pz) ordering so front face normals point +X cleanly after UE5 OBJ import!
    if shape == "triangle":
        # Inverted GIVE WAY equilateral triangle (CCW in (py, pz) -> +X front face!)
        pts2d = [
            (-radius_cm * 1.10,  radius_cm * 0.92),
            ( 0.0,              -radius_cm * 1.04),
            ( radius_cm * 1.10,  radius_cm * 0.92),
        ]
    elif shape == "octagon":
        pts2d = [(math.cos(math.radians(22.5 + k * 45.0)) * radius_cm, math.sin(math.radians(22.5 + k * 45.0)) * radius_cm) for k in range(8)]
    elif shape == "diamond":
        # Warning diamond (CCW in (py, pz) -> +X front face!)
        pts2d = [(0.0, radius_cm * 1.18), (-radius_cm * 1.18, 0.0), (0.0, -radius_cm * 1.18), (radius_cm * 1.18, 0.0)]
    else:  # circle
        pts2d = [(math.cos(k * 2.0 * math.pi / 20.0) * radius_cm, math.sin(k * 2.0 * math.pi / 20.0) * radius_cm) for k in range(20)]

    # Map local (py, pz) onto UV [0..1] accounting for UE5 OBJ Y-mirror (py_ue = -py_obj):
    # Facing the +X front of the sign from +X looking toward -X: LEFT is +Y_ue (-py_obj), RIGHT is -Y_ue (+py_obj)!
    # So u=0 at py_obj < 0 and u=1 at py_obj > 0 -> u = 0.5 + py / scale (reads "80", "STOP", "GIVE WAY" left-to-right!).
    def uv_of(py, pz):
        if shape == "diamond":
            u = 0.5 + (py - pz) / (radius_cm * 2.36)
            v = 0.5 + (pz + py) / (radius_cm * 2.36)
            return (max(0.0, min(1.0, u)), max(0.0, min(1.0, v)))
        scale = radius_cm * 2.15
        u = 0.5 + py / scale
        v = 0.5 + pz / scale
        return (max(0.0, min(1.0, u)), max(0.0, min(1.0, v)))

    # Front face (+X) — triangle fan around center
    c_idx = len(verts) + 1
    verts.append((2.0, 0.0, center_z))
    uvs.append((0.5, 0.5))
    norms.append((1.0, 0.0, 0.0))
    ring_start = len(verts) + 1
    for py, pz in pts2d:
        verts.append((2.0, py, center_z + pz))
        uvs.append(uv_of(py, pz))
        norms.append((1.0, 0.0, 0.0))
    n = len(pts2d)
    for i in range(n):
        plate_faces.append((c_idx, ring_start + i, ring_start + ((i + 1) % n)))

    # Back aluminum backing face (-X)
    bc_idx = len(verts) + 1
    verts.append((-1.5, 0.0, center_z))
    uvs.append((0.5, 0.5))
    norms.append((-1.0, 0.0, 0.0))
    bring_start = len(verts) + 1
    for py, pz in pts2d:
        verts.append((-1.5, py, center_z + pz))
        uvs.append((0.5, 0.5))
        norms.append((-1.0, 0.0, 0.0))
    for i in range(n):
        post_faces.append((bc_idx, bring_start + ((i + 1) % n), bring_start + i))

    write_obj(os.path.join(OUT_MESH, filename), verts, uvs, norms, [("Mat_Post", post_faces), ("Mat_SignFace", plate_faces)])


def generate_traffic_signal_mesh():
    """Build authentic NZ 3-aspect vertical traffic signal mast (galvanized pole + visor housing facing +X)."""
    verts, uvs, norms = [], [], []
    post_faces, lens_faces = [], []
    # Main vertical pole (-50cm..+340cm)
    add_cylinder(verts, uvs, norms, post_faces, -10.0, 0.0, -50.0, 345.0, 7.5, n_sides=10)
    # Signal housing box behind lens face
    add_box(verts, uvs, norms, post_faces, 2.0, 0.0, 290.0, 24.0, 34.0, 96.0)
    # Front 3-aspect lens plate facing +X (CCW in (py, pz) -> +X outward normal!)
    b = len(verts) + 1
    verts.extend([
        (14.6, -16.0, 243.0),
        (14.6,  16.0, 243.0),
        (14.6,  16.0, 337.0),
        (14.6, -16.0, 337.0),
    ])
    uvs.extend([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])
    norms.extend([(1.0, 0.0, 0.0)] * 4)
    lens_faces.append((b, b + 1, b + 2))
    lens_faces.append((b, b + 2, b + 3))
    write_obj(os.path.join(OUT_MESH, "SM_NZTrafficSignal.obj"), verts, uvs, norms, [("Mat_Post", post_faces), ("Mat_SignalLens", lens_faces)])


def generate_junction_apron_mesh():
    """Smooth 32-sided crowned dark-asphalt circular junction apron (radius=100cm, center +5.2cm, buried rim -45cm)
    welding Y-splits, T-junctions & roundabout throats seamlessly with ZERO grass wedges or bumps!"""
    verts, uvs, norms, faces = [], [], [], []
    rings = [
        (0.0,    5.2, 0.0, 1.0),
        (45.0,   4.4, 0.02, 0.999),
        (82.0,   2.2, 0.06, 0.998),
        (100.0, -2.0, 0.25, 0.968),
        (114.0, -55.0, 0.72, 0.69),
    ]
    n_seg = 32
    # Center vertex
    verts.append((0.0, 0.0, 5.2))
    uvs.append((0.5, 0.5))
    norms.append((0.0, 0.0, 1.0))

    for ri in range(1, len(rings)):
        rad, z, nr, nz = rings[ri]
        for s in range(n_seg):
            a = (s / float(n_seg)) * 2.0 * math.pi
            ca, sa = math.cos(a), math.sin(a)
            verts.append((ca * rad, sa * rad, z))
            uvs.append((0.5 + ca * (rad / 200.0), 0.5 + sa * (rad / 200.0)))
            norms.append((ca * nr, sa * nr, nz))

    # Inner fan
    for s in range(n_seg):
        i0 = 2 + s
        i1 = 2 + ((s + 1) % n_seg)
        faces.append((1, i0, i1))
    # Outer rings
    for ri in range(1, len(rings) - 1):
        b0 = 2 + (ri - 1) * n_seg
        b1 = 2 + ri * n_seg
        for s in range(n_seg):
            sn = (s + 1) % n_seg
            faces.append((b0 + s, b1 + s, b1 + sn))
            faces.append((b0 + s, b1 + sn, b0 + sn))

    write_obj(os.path.join(OUT_MESH, "SM_RoadJunctionApron.obj"), verts, uvs, norms, [("Mat_AsphaltApron", faces)])


def generate_roundabout_island_mesh():
    """Authentic NZTA raised mountable concrete kerb apron + planted emerald central island dome (radius=100cm)."""
    verts, uvs, norms = [], [], []
    kerb_faces, grass_faces = [], []
    n_seg = 36
    # Concrete mountable kerb skirt & apron (rad 104cm -> 76cm)
    kerb_rings = [
        (106.0, -45.0, 0.85, 0.52),
        (100.0,   4.0, 0.72, 0.69),
        ( 93.0,  20.0, 0.25, 0.968),
        ( 76.0,  26.0, 0.08, 0.996),
    ]
    base_k = len(verts) + 1
    for ri, (rad, z, nr, nz) in enumerate(kerb_rings):
        for s in range(n_seg):
            a = (s / float(n_seg)) * 2.0 * math.pi
            ca, sa = math.cos(a), math.sin(a)
            verts.append((ca * rad, sa * rad, z))
            uvs.append((s / float(n_seg) * 8.0, ri * 0.35))
            norms.append((ca * nr, sa * nr, nz))
    for ri in range(len(kerb_rings) - 1):
        r0 = base_k + ri * n_seg
        r1 = r0 + n_seg
        for s in range(n_seg):
            sn = (s + 1) % n_seg
            kerb_faces.append((r0 + s, r0 + sn, r1 + sn))
            kerb_faces.append((r0 + s, r1 + sn, r1 + s))

    # Planted central emerald mound (rad 77cm -> 0cm, crowned +58cm)
    c_idx = len(verts) + 1
    verts.append((0.0, 0.0, 58.0))
    uvs.append((0.5, 0.5))
    norms.append((0.0, 0.0, 1.0))
    g_rings = [
        (38.0, 48.0, 0.14, 0.99),
        (77.0, 26.0, 0.28, 0.96),
    ]
    base_g = len(verts) + 1
    for ri, (rad, z, nr, nz) in enumerate(g_rings):
        for s in range(n_seg):
            a = (s / float(n_seg)) * 2.0 * math.pi
            ca, sa = math.cos(a), math.sin(a)
            verts.append((ca * rad, sa * rad, z))
            uvs.append((0.5 + ca * (rad / 160.0), 0.5 + sa * (rad / 160.0)))
            norms.append((ca * nr, sa * nr, nz))
    for s in range(n_seg):
        sn = (s + 1) % n_seg
        grass_faces.append((c_idx, base_g + s, base_g + sn))
    r0, r1 = base_g, base_g + n_seg
    for s in range(n_seg):
        sn = (s + 1) % n_seg
        grass_faces.append((r0 + s, r1 + s, r1 + sn))
        grass_faces.append((r0 + s, r1 + sn, r0 + sn))

    write_obj(os.path.join(OUT_MESH, "SM_RoundaboutIsland.obj"), verts, uvs, norms, [("Mat_Concrete", kerb_faces), ("Mat_IslandGrass", grass_faces)])


def generate_nz_bridge_deck_mesh():
    """Authentic Waka Kotahi NZ 2-lane concrete highway bridge deck (X=-50..+50, Y normalized to WidthScale):
    - Mat_Asphalt: Smooth 2-lane crowned carriageway (-41..+41)
    - Mat_Concrete: Raised pedestrian/safety kerbs, solid precast NZ bridge barrier parapets (+92cm), and concrete box girder underside (-115cm)!"""
    verts, uvs, norms = [], [], []
    asph_faces, conc_faces = [], []

    def extrude_profile(profile, face_list, x_steps=4):
        n_p = len(profile)
        base = len(verts) + 1
        for ix in range(x_steps + 1):
            u = ix / float(x_steps)
            x = -50.0 + 100.0 * u
            for y, z, v, ny, nz in profile:
                verts.append((x, y, z))
                uvs.append((u, 1.0 - v))
                norms.append((0.0, ny, nz))
        for ix in range(x_steps):
            for ip in range(n_p - 1):
                i00 = base + ix * n_p + ip
                i10 = base + (ix + 1) * n_p + ip
                i01 = base + ix * n_p + (ip + 1)
                i11 = base + (ix + 1) * n_p + (ip + 1)
                face_list.append((i00, i10, i11))
                face_list.append((i00, i11, i01))

    # 1. Asphalt carriageway surface (-41..+41) with uniform upward normals
    asph_prof = [
        (-41.5, 1.5, 0.08, 0.0, 1.0),
        (-28.0, 2.2, 0.22, 0.0, 1.0),
        (  0.0, 2.8, 0.50, 0.0, 1.0),
        ( 28.0, 2.2, 0.78, 0.0, 1.0),
        ( 41.5, 1.5, 0.92, 0.0, 1.0),
    ]
    extrude_profile(asph_prof, asph_faces, x_steps=4)

    # 2. Authentic Waka Kotahi NZ highway bridge concrete kerb + low barrier wall (SPLIT HARD NORMALS -> crisp flat concrete faces!)
    steel_faces = []
    for side in (-1.0, 1.0):
        # Split each flat face into its own hard-edge segment so UE5 NEVER smooth-shades across 90-deg concrete corners!
        hard_segs = [
            ((41.5 * side,   1.5, 0.00, -side, 0.0), (41.5 * side,  22.0, 0.16, -side, 0.0)),  # inner kerb riser
            ((41.5 * side,  22.0, 0.16,  0.0,  1.0), (48.0 * side,  24.0, 0.28,  0.0,  1.0)),  # kerb walkway ledge
            ((48.0 * side,  24.0, 0.28, -side, 0.0), (48.0 * side,  58.0, 0.50, -side, 0.0)),  # inner parapet face
            ((48.0 * side,  58.0, 0.50,  0.0,  1.0), (53.5 * side,  58.0, 0.62,  0.0,  1.0)),  # flat parapet top cap
            ((53.5 * side,  58.0, 0.62,  side, 0.0), (54.5 * side, -36.0, 0.88,  side, 0.0)),  # outer concrete wall
            ((54.5 * side, -36.0, 0.88, side * 0.5, -0.86), (46.0 * side, -115.0, 1.00, side * 0.5, -0.86)),  # girder bevel
        ]
        for a, b in hard_segs:
            seg = [a, b] if side > 0 else [b, a]
            extrude_profile(seg, conc_faces, x_steps=2)

        # Twin galvanized steel bridge barrier rails (Z=84cm & Z=114cm) with crisp hard-edge rectangular tubing!
        for rz in (84.0, 114.0):
            rail_segs = [
                ((49.5 * side, rz - 3.8, 0.00, -side,  0.0), (49.5 * side, rz + 3.8, 0.25, -side,  0.0)),
                ((49.5 * side, rz + 3.8, 0.25,  0.0,   1.0), (52.4 * side, rz + 3.8, 0.50,  0.0,   1.0)),
                ((52.4 * side, rz + 3.8, 0.50,  side,  0.0), (52.4 * side, rz - 3.8, 0.75,  side,  0.0)),
                ((52.4 * side, rz - 3.8, 0.75,  0.0,  -1.0), (49.5 * side, rz - 3.8, 1.00,  0.0,  -1.0)),
            ]
            for a, b in rail_segs:
                seg = [a, b] if side > 0 else [b, a]
                extrude_profile(seg, steel_faces, x_steps=2)
        # Galvanized steel vertical stanchion posts + bolted baseplates every 50cm in normalized spline segment
        for px in (-25.0, 25.0):
            add_box(verts, uvs, norms, steel_faces, px, 51.0 * side, 88.0, 4.5, 3.8, 64.0)
            add_box(verts, uvs, norms, steel_faces, px, 51.0 * side, 59.5, 9.5, 5.2, 3.0)

    # 3. Structural precast concrete box-girder underside + twin longitudinal bridge I-beams & transverse diaphragm ribs!
    soffit = [
        ( 46.0, -96.0, 0.0, 0.0, -1.0),
        (-46.0, -96.0, 1.0, 0.0, -1.0),
    ]
    extrude_profile(soffit, conc_faces, x_steps=1)
    for gy in (-26.0, 26.0):
        add_box(verts, uvs, norms, conc_faces, 0.0, gy, -126.0, 100.0, 12.0, 62.0)
        add_box(verts, uvs, norms, conc_faces, 0.0, gy, -158.0, 100.0, 19.0, 14.0)
    # Transverse precast cross-beam rib at each bridge spline segment boundary
    add_box(verts, uvs, norms, conc_faces, 0.0, 0.0, -118.0, 14.0, 88.0, 46.0)

    write_obj(os.path.join(OUT_MESH, "SM_NZBridgeDeck.obj"), verts, uvs, norms, [
        ("Mat_Asphalt", asph_faces),
        ("Mat_Concrete", conc_faces),
        ("Mat_Steel", steel_faces),
    ])


def generate_nz_bridge_pier_mesh():
    """Twin heavy reinforced concrete bridge piers + chamfered hammerhead crosshead beam + stepped river cutwater plinths!"""
    verts, uvs, norms, faces = [], [], [], []
    # Upper bearing plinths + heavy chamfered reinforced concrete hammerhead crosshead beam (Z = -135..-245cm)
    add_box(verts, uvs, norms, faces, 0.0, 0.0, -190.0, 175.0, 820.0, 115.0)
    add_box(verts, uvs, norms, faces, 0.0, -250.0, -128.0, 120.0, 130.0, 26.0)
    add_box(verts, uvs, norms, faces, 0.0,  250.0, -128.0, 120.0, 130.0, 26.0)
    # Twin sturdy reinforced concrete columns plunging 18m deep into the Kawarau / Shotover riverbeds!
    add_cylinder(verts, uvs, norms, faces, 0.0, -245.0, -1850.0, -235.0, 74.0, n_sides=14)
    add_cylinder(verts, uvs, norms, faces, 0.0,  245.0, -1850.0, -235.0, 74.0, n_sides=14)
    # Intermediate horizontal pier tie-beam strut (classic NZTA seismic bridge pier frame!)
    add_box(verts, uvs, norms, faces, 0.0, 0.0, -680.0, 115.0, 510.0, 85.0)
    write_obj(os.path.join(OUT_MESH, "SM_NZBridgePier.obj"), verts, uvs, norms, [("Mat_Concrete", faces)])


def generate_nz_pavement_markings():
    """Generate authentic Waka Kotahi (NZTA MOTSAM) retroreflective white thermoplastic pavement markings:
      1. NZ_Mark_GiveWay     - 600mmx300mm thick dashed Give Way holding line + elongated white inverted Give Way triangle
      2. NZ_Mark_Stop        - Solid 300mm white Stop limit bar + elongated painted white 'STOP' legend
      3. NZ_Mark_ArrowAhead  - Elongated NZTA straight-ahead approach lane arrow
      4. NZ_Mark_GoreChevron - White-bordered diagonal hatched flush median chevron island for Y-splits / slip lanes
      5. NZ_Mark_Zebra       - Official NZ pedestrian zebra crossing bars
    Each exports a crisp 512x512 RGB color PNG + 512x512 linear alpha mask PNG (with subtle pebble-wear stipple!)
    and a flat +Z-up UV-mapped .OBJ quad mesh oriented along +X = traffic direction!"""
    S = 512
    rng = np.random.default_rng(7701)
    # Realistic basalt chipseal wear mask (breaks up paint edges slightly so markings look truly painted on tarmac!)
    wear = rng.uniform(0.76, 1.0, (S, S)).astype(np.float32)

    def save_marking(stem, mask_img):
        arr = np.asarray(mask_img.convert("L"), dtype=np.float32) / 255.0
        # Crisp retroreflective thermoplastic white/warm-ivory road paint with subtle tire-track wear
        alpha = np.clip(arr * wear * 255.0, 0, 255).astype(np.uint8)
        rgb = np.zeros((S, S, 3), dtype=np.uint8)
        rgb[:, :, 0] = 226
        rgb[:, :, 1] = 228
        rgb[:, :, 2] = 224
        Image.fromarray(rgb, "RGB").save(os.path.join(OUT_TEX, f"{stem}_diff_512.png"))
        Image.fromarray(alpha, "L").save(os.path.join(OUT_TEX, f"{stem}_alpha_512.png"))

    # 1. NZ_Mark_GiveWay: Top = thick 600mmx300mm white Give Way holding dashes, Bottom = elongated inverted Give Way triangle!
    m = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(m)
    # 5 thick MOTSAM Give Way limit dashes across full lane width (y = 24..72)
    for x0 in (18, 120, 222, 324, 426):
        d.rectangle([x0, 24, x0 + 68, 74], fill=255)
    # Elongated Waka Kotahi white inverted Give Way triangle (y = 175..468, outer + inner cutout)
    d.polygon([(148, 175), (364, 175), (256, 468)], fill=255)
    d.polygon([(192, 210), (320, 210), (256, 392)], fill=0)
    save_marking("NZ_Mark_GiveWay", m)

    # 2. NZ_Mark_Stop: Top = solid 300mm white Stop bar, Bottom = bold elongated 'STOP' pavement legend!
    m = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(m)
    d.rectangle([16, 24, 496, 78], fill=255)
    # Tall elongated road-perspective lettering (stretched 2.2x vertically like real NZ road paint!)
    txt = Image.new("L", (256, 128), 0)
    dt = ImageDraw.Draw(txt)
    f_stop = get_font(86)
    bb = dt.textbbox((0, 0), "STOP", font=f_stop)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    dt.text((128 - tw / 2 - bb[0], 64 - th / 2 - bb[1]), "STOP", fill=255, font=f_stop)
    txt_stretched = txt.resize((390, 260), Image.Resampling.LANCZOS)
    m.paste(txt_stretched, (61, 180))
    save_marking("NZ_Mark_Stop", m)

    # 3. NZ_Mark_ArrowAhead: Official Waka Kotahi elongated white straight-ahead directional lane arrow!
    m = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(m)
    # Pointed arrowhead (y = 32..205) + slender shaft (y = 190..480)
    d.polygon([(256, 32), (382, 205), (302, 205), (302, 480), (210, 480), (210, 205), (130, 205)], fill=255)
    save_marking("NZ_Mark_ArrowAhead", m)

    # 4. NZ_Mark_GoreChevron: Official Waka Kotahi white-bordered diagonal-hatched V-chevron flush median!
    m = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(m)
    # V-shaped gore polygon (narrow tip at bottom y=492 pointing into oncoming traffic, wide base at top y=20 between split lanes!)
    outer_v = [(256, 492), (34, 20), (478, 20)]
    inner_v = [(256, 434), (72, 44), (440, 44)]
    # Draw crisp white border lines
    d.polygon(outer_v, fill=255)
    d.polygon(inner_v, fill=0)
    # Draw diagonal chevron stripes clipped strictly inside inner_v
    chev = Image.new("L", (S, S), 0)
    dc = ImageDraw.Draw(chev)
    for cy in range(-40, 480, 68):
        # Chevron bars slanting cleanly forward/outward from centerline like NZTA flush medians!
        dc.polygon([(256, cy + 56), (40, cy - 30), (40, cy - 2), (256, cy + 84)], fill=255)
        dc.polygon([(256, cy + 56), (472, cy - 30), (472, cy - 2), (256, cy + 84)], fill=255)
    clip_mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(clip_mask).polygon(inner_v, fill=255)
    chev_clipped = Image.fromarray(np.minimum(np.asarray(chev), np.asarray(clip_mask)), "L")
    m = Image.fromarray(np.maximum(np.asarray(m), np.asarray(chev_clipped)), "L")
    save_marking("NZ_Mark_GoreChevron", m)

    # 5. NZ_Mark_Zebra: Crisp Waka Kotahi white pedestrian zebra crossing bars!
    m = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(m)
    for x0 in range(24, 488, 66):
        d.rectangle([x0, 28, x0 + 36, 484], fill=255)
    save_marking("NZ_Mark_Zebra", m)

    # Build 5 flat +Z-up UV-mapped .OBJ quad meshes oriented along +X = traffic travel direction!
    # Verified for UE5 OBJ Y-mirror (py_ue = -py_obj): back-left = (-hx, +hy_obj), front-left = (+hx, +hy_obj)!
    def write_marking_quad(filename, len_x_cm, wid_y_cm):
        hx, hy = len_x_cm * 0.5, wid_y_cm * 0.5
        verts = [
            (-hx,  hy, 0.0),  # back-left  (driver's left = -Y_ue = +Y_obj, u=0, v_obj=0 -> PNG bottom-left)
            (-hx, -hy, 0.0),  # back-right (driver's right = +Y_ue = -Y_obj, u=1, v_obj=0 -> PNG bottom-right)
            ( hx, -hy, 0.0),  # front-right (u=1, v_obj=1 -> PNG top-right)
            ( hx,  hy, 0.0),  # front-left  (u=0, v_obj=1 -> PNG top-left)
        ]
        uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
        norms = [(0.0, 0.0, 1.0)] * 4
        faces = [(1, 2, 3), (1, 3, 4)]
        write_obj(os.path.join(OUT_MESH, filename), verts, uvs, norms, [("Mat_RoadMarking", faces)])

    write_marking_quad("SM_NZMarking_GiveWay.obj",     520.0, 380.0)
    write_marking_quad("SM_NZMarking_Stop.obj",        520.0, 380.0)
    write_marking_quad("SM_NZMarking_ArrowAhead.obj",  480.0, 195.0)
    write_marking_quad("SM_NZMarking_GoreChevron.obj", 1150.0, 440.0)
    write_marking_quad("SM_NZMarking_Zebra.obj",       320.0, 720.0)
    print("[NZCivil] Generated 5 authentic Waka Kotahi NZTA MOTSAM pavement markings & quad meshes!")


# ---------------------------------------------------------------------------------------------
# v55 road cross-section meshes (real centimetre dimensions, V coordinate = lateral position).
# Material zones are driven by the road surface shader from V and per-segment custom primitive
# data, so every mesh here keeps a strictly linear V across its width.
# ---------------------------------------------------------------------------------------------
ROAD55_SEAL_HALF_CM = (260, 300, 340, 380, 420, 460, 500, 560)
ROAD55_SHOULDER_CM = 180.0    # max unsealed shoulder modelled beyond the seal edge
ROAD55_SKIRT_CM = 80.0        # buried skirt beyond the shoulder
KERB55_BERMS_CM = (0, 90, 180)
KERB55_PATHS_CM = (0, 150, 180, 240)


def _profile_normals(prof):
    """prof = [(y, z), ...] ordered by y. Returns smooth (ny, nz) per point from neighbour slopes."""
    out = []
    n = len(prof)
    for i in range(n):
        a = prof[max(0, i - 1)]
        b = prof[min(n - 1, i + 1)]
        dy, dz = b[0] - a[0], b[1] - a[1]
        l = math.hypot(dy, dz) or 1.0
        # normal of the (y, z) tangent rotated +90 deg -> (-dz, dy); matches the face winding used in _extrude
        out.append((-dz / l, dy / l))
    return out


def _extrude(verts, uvs, norms, faces, prof, vfun, x_steps=4, hard=False):
    """Extrude a lateral (y, z) profile along X (-50..50 cm, U 0..1).
    vfun(y) -> V coordinate (UE V after import; OBJ stores 1-V). hard=True splits every edge."""
    segs = [prof] if not hard else [[prof[i], prof[i + 1]] for i in range(len(prof) - 1)]
    for sp in segs:
        nrm = _profile_normals(sp)
        base = len(verts) + 1
        n_p = len(sp)
        for ix in range(x_steps + 1):
            u = ix / float(x_steps)
            x = -50.0 + 100.0 * u
            for (y, z), (ny, nz) in zip(sp, nrm):
                verts.append((x, y, z))
                uvs.append((u, 1.0 - vfun(y)))
                norms.append((0.0, ny, nz))
        for ix in range(x_steps):
            for ip in range(n_p - 1):
                i00 = base + ix * n_p + ip
                i10 = base + (ix + 1) * n_p + ip
                i01 = base + ix * n_p + (ip + 1)
                i11 = base + (ix + 1) * n_p + (ip + 1)
                # winding: profile ordered by increasing OBJ y; keep the same convention as the v54 decks
                faces.append((i00, i10, i11))
                faces.append((i00, i11, i01))


def generate_bridge55():
    """Kawarau Falls Bridge (SH6, 2018): ~250 m, four steel plate girders on single-column piers at 45 m centres,
    slim concrete deck, sealed shoulders, footpath on the downstream side, galvanised post-and-rail balustrade.
    Deck mesh: carriageway half-width 440 cm (scaled laterally by the road actor), real cm elsewhere.
    Slots: Mat_RoadSurface, Mat_Concrete, Mat_GirderSteel, Mat_Galvanised."""
    H = 440.0
    verts, uvs, norms = [], [], []
    road, conc, girder, galv = [], [], [], []
    ymax = H + 260.0
    vf = lambda y: 0.5 + y / (2.0 * ymax)
    seal = [(y, 2.0 - 0.025 * abs(y)) for y in (-H, -330.0, -220.0, -110.0, 0.0, 110.0, 220.0, 330.0, H)]
    _extrude(verts, uvs, norms, road, seal, vf, x_steps=4)
    ze = 2.0 - 0.025 * H
    # +y_obj side: raised 1.8 m footpath + edge beam; -y_obj side: 0.6 m edge beam (traffic side)
    for s, path_w in ((1.0, 180.0), (-1.0, 0.0)):
        def P(points):
            pts = [(s * y, z) for (y, z) in points]
            return pts if s > 0 else list(reversed(pts))
        top = ze + 20.0
        if path_w > 0:
            prof = [(H, ze), (H, top), (H + 4.0, top + 1.0), (H + path_w, top + 4.0), (H + path_w, top + 18.0),
                    (H + path_w + 45.0, top + 18.0), (H + path_w + 48.0, top + 10.0), (H + path_w + 48.0, -27.0),
                    (H + path_w + 40.0, -30.0)]
        else:
            prof = [(H, ze), (H, top + 12.0), (H + 3.0, top + 15.0), (H + 60.0, top + 15.0), (H + 63.0, top + 8.0),
                    (H + 63.0, -27.0), (H + 55.0, -30.0)]
        _extrude(verts, uvs, norms, conc, P(prof), vf, x_steps=2, hard=True)
        edge_out = prof[-2][0]
        # balustrade rails (posts are separate instanced meshes at 2.0 m centres)
        base_z = prof[5][1] if path_w > 0 else prof[3][1]
        rail_y = edge_out - 22.0
        for rz, rh, rw in ((base_z + 105.0, 6.0, 9.0), (base_z + 62.0, 5.0, 5.0), (base_z + 25.0, 5.0, 5.0)):
            add_box(verts, uvs, norms, galv, 0.0, s * rail_y, rz, 100.0, rw, rh)
    # slab soffit
    _extrude(verts, uvs, norms, conc, [(-H - 55.0, -30.0), (H + 220.0, -30.0)][::-1], vf, x_steps=1)
    # four steel plate girders (1.8 m deep) + mid-segment cross-frame
    for gy in (-330.0, -110.0, 110.0, 330.0):
        add_box(verts, uvs, norms, girder, 0.0, gy, -32.0, 100.0, 50.0, 4.0)      # top flange
        add_box(verts, uvs, norms, girder, 0.0, gy, -119.0, 100.0, 2.4, 170.0)    # web
        add_box(verts, uvs, norms, girder, 0.0, gy, -206.0, 100.0, 60.0, 5.0)     # bottom flange
        for sx in (-25.0, 25.0):                                                  # web stiffeners
            add_box(verts, uvs, norms, girder, sx, gy, -119.0, 2.0, 22.0, 168.0)
    for gy0, gy1 in ((-330.0, -110.0), (-110.0, 110.0), (110.0, 330.0)):
        add_box(verts, uvs, norms, girder, 0.0, 0.5 * (gy0 + gy1), -60.0, 3.0, gy1 - gy0, 12.0)
        add_box(verts, uvs, norms, girder, 0.0, 0.5 * (gy0 + gy1), -180.0, 3.0, gy1 - gy0, 12.0)
    write_obj(os.path.join(OUT_MESH, "SM_NZBridge55_Deck.obj"), verts, uvs, norms,
              [("Mat_RoadSurface", road), ("Mat_Concrete", conc), ("Mat_GirderSteel", girder), ("Mat_Galvanised", galv)])

    # Single oval column pier + hammerhead crosshead + bearing plinths (origin = deck surface centreline)
    verts, uvs, norms, faces = [], [], [], []
    n = 20
    for z0, z1 in ((-2400.0, -330.0),):
        base = len(verts) + 1
        for iz, z in enumerate((z0, z1)):
            for i in range(n + 1):
                a = 2.0 * math.pi * i / n
                ca, sa = math.cos(a), math.sin(a)
                verts.append((ca * 85.0, sa * 150.0, z))
                uvs.append((i / float(n) * 3.0, z / 300.0))
                nl = math.hypot(ca / 85.0, sa / 150.0)
                norms.append((ca / 85.0 / nl, sa / 150.0 / nl, 0.0))
        for i in range(n):
            a0 = base + i
            faces.append((a0, a0 + 1, a0 + 1 + n + 1))
            faces.append((a0, a0 + 1 + n + 1, a0 + n + 1))
    # tapered hammerhead (built from boxes)
    add_box(verts, uvs, norms, faces, 0.0, 0.0, -285.0, 190.0, 880.0, 90.0)
    add_box(verts, uvs, norms, faces, 0.0, 0.0, -355.0, 170.0, 520.0, 60.0)
    for gy in (-330.0, -110.0, 110.0, 330.0):
        add_box(verts, uvs, norms, faces, 0.0, gy, -224.0, 70.0, 70.0, 22.0)
    write_obj(os.path.join(OUT_MESH, "SM_NZBridge55_Pier.obj"), verts, uvs, norms, [("Mat_Concrete", faces)])

    # Galvanised balustrade post with bolted base plate (origin = base plate underside)
    verts, uvs, norms = [], [], []
    post, bolts = [], []
    add_box(verts, uvs, norms, post, 0.0, 0.0, 1.0, 26.0, 22.0, 2.0)          # base plate
    add_box(verts, uvs, norms, post, 0.0, 0.0, 56.0, 10.0, 10.0, 108.0)        # RHS post
    add_box(verts, uvs, norms, post, 0.0, 0.0, 111.0, 12.0, 12.0, 1.2)         # cap
    for bx in (-9.5, 9.5):
        for by in (-7.5, 7.5):
            add_cylinder(verts, uvs, norms, bolts, bx, by, 1.5, 4.5, 1.6, n_sides=6)
    write_obj(os.path.join(OUT_MESH, "SM_NZBridge55_Post.obj"), verts, uvs, norms, [("Mat_Galvanised", post + bolts)])


def generate_roadside55():
    """W-section guardrail beam (extruded, 1 m nominal) + C-post with blockout, and NZ edge marker post."""
    # W-beam: 312 mm deep W profile, 83 mm projection, centred at z=0, facing -y_obj (traffic) is handled by actor
    verts, uvs, norms, faces = [], [], [], []
    w = [(0.0, -15.6), (4.2, -12.0), (8.3, -7.0), (4.0, -3.5), (1.5, 0.0), (4.0, 3.5), (8.3, 7.0), (4.2, 12.0), (0.0, 15.6)]
    front = [(y, z) for (y, z) in w]
    back = [(y + 0.35, z) for (y, z) in reversed(w)]
    # build as (y,z) closed strip: profile coordinates are (y, z) -> use z as profile axis
    prof = front + back + [front[0]]
    vf = lambda y: 0.5
    for i in range(len(prof) - 1):
        a, b = prof[i], prof[i + 1]
        base = len(verts) + 1
        dy, dz = b[0] - a[0], b[1] - a[1]
        l = math.hypot(dy, dz) or 1.0
        ny, nz = -dz / l, dy / l
        for ix in range(5):
            x = -50.0 + 25.0 * ix
            for (py, pz) in (a, b):
                verts.append((x, py, pz))
                uvs.append((ix / 4.0, 0.5 + pz / 40.0))
                norms.append((0.0, ny, nz))
        for ix in range(4):
            i00 = base + ix * 2
            faces.append((i00, i00 + 2, i00 + 3))
            faces.append((i00, i00 + 3, i00 + 1))
    write_obj(os.path.join(OUT_MESH, "SM_NZGuardrail55_Beam.obj"), verts, uvs, norms, [("Mat_Galvanised", faces)])

    verts, uvs, norms, faces = [], [], [], []
    add_box(verts, uvs, norms, faces, 0.0, 18.0, 30.0, 15.0, 2.5, 120.0)   # C-post web
    add_box(verts, uvs, norms, faces, -6.5, 22.0, 30.0, 2.0, 8.0, 120.0)
    add_box(verts, uvs, norms, faces, 6.5, 22.0, 30.0, 2.0, 8.0, 120.0)
    add_box(verts, uvs, norms, faces, 0.0, 10.0, 55.0, 15.0, 15.0, 36.0)   # blockout
    write_obj(os.path.join(OUT_MESH, "SM_NZGuardrail55_Post.obj"), verts, uvs, norms, [("Mat_Galvanised", faces)])

    # NZ edge marker post: white 100 mm D-section post, 1.0 m above ground, sloped top, red reflector facing traffic
    # on the left (+x face), white reflector on the back face for opposing traffic.
    verts, uvs, norms = [], [], []
    body, red, white = [], [], []
    add_box(verts, uvs, norms, body, 0.0, 0.0, 40.0, 4.5, 10.0, 120.0)
    add_box(verts, uvs, norms, body, 0.0, 0.0, 101.5, 4.5, 10.0, 3.0)
    add_box(verts, uvs, norms, red, 2.35, 0.0, 88.0, 0.4, 6.0, 16.0)
    add_box(verts, uvs, norms, white, -2.35, 0.0, 88.0, 0.4, 6.0, 16.0)
    write_obj(os.path.join(OUT_MESH, "SM_NZEdgeMarker55.obj"), verts, uvs, norms,
              [("Mat_Body", body), ("Mat_RedReflector", red), ("Mat_WhiteReflector", white)])


def generate_v55_road_assets():
    generate_bridge55()
    generate_roadside55()
    print("[NZCivil] v55 road decks, kerb/footpath strips, Kawarau bridge set and roadside hardware written.")


if __name__ == "__main__":
    import sys as _sys
    if "--v55-only" in _sys.argv:
        generate_v55_road_assets()
        raise SystemExit(0)
    generate_v55_road_assets()
    generate_nzta_sign_textures()
    generate_nz_architecture_textures()
    generate_nz_pavement_markings()
    generate_shaped_sign_mesh("SM_NZSign_Triangle.obj", shape="triangle", radius_cm=46.0, center_z=212.0)
    generate_shaped_sign_mesh("SM_NZSign_Octagon.obj", shape="octagon", radius_cm=42.0, center_z=212.0)
    generate_shaped_sign_mesh("SM_NZSign_Circle.obj", shape="circle", radius_cm=40.0, center_z=212.0)
    generate_shaped_sign_mesh("SM_NZSign_Diamond.obj", shape="diamond", radius_cm=42.0, center_z=212.0)
    generate_traffic_signal_mesh()
    generate_junction_apron_mesh()
    generate_roundabout_island_mesh()
    generate_nz_bridge_deck_mesh()
    generate_nz_bridge_pier_mesh()
    print("[NZCivil] ALL Waka Kotahi NZTA signs, bridges, roundabouts, aprons, markings & architectural assets complete!")
