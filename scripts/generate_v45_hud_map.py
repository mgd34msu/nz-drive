#!/usr/bin/env python3
"""
Generate v45 high-craft visual assets:
1. (removed) The HUD minimap is now baked by scripts/generate_hud_map.py.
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
    generate_embossed_plate_normal()
    generate_high_contrast_chipseal()
