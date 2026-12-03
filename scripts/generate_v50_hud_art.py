#!/usr/bin/env python3
"""
Generates T_NZ_WindowInterior_512.png (architectural interior-depth window texture).
The v50 HUD art (tach dial, map bezel) was removed: the HUD is now drawn in
NZHorizonHUD.cpp with the map baked by scripts/generate_hud_map.py.
"""
import math
import os
from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO_ROOT = "/home/buzzkill/Projects/nz-drive"
OUT_TEX = os.path.join(REPO_ROOT, "data", "assets", "aaa_generated", "textures")
os.makedirs(OUT_TEX, exist_ok=True)


def load_font(size, bold=True, italic=False):
    candidates = [
        "/usr/share/fonts/TTF/DejaVuSans-BoldOblique.ttf" if (bold and italic) else None,
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf" if (bold and italic) else None,
        "/usr/share/fonts/TTF/DejaVuSansCondensed-BoldOblique.ttf" if (bold and italic) else None,
        "/usr/share/fonts/noto/NotoSans-BoldItalic.ttf" if (bold and italic) else None,
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf" if bold else None,
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else None,
        "/usr/share/fonts/noto/NotoSans-Bold.ttf" if bold else None,
        "/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for p in candidates:
        if p and os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def generate_window_interior_texture():
    """Generate a realistic architectural interior-room glass texture (soft curtains, venetian blinds, room depth, window mullions)."""
    S = 512
    img = Image.new("RGB", (S, S), (18, 26, 36))
    dr = ImageDraw.Draw(img)
    # Soft vertical room depth gradient (darker deep ceiling top -> warm lit interior wall & floor reflection)
    for y in range(S):
        t = y / float(S - 1)
        r = int(20 + 52 * (t ** 1.1) + (18 if 0.25 < t < 0.72 else 0))
        g = int(28 + 48 * (t ** 1.1) + (14 if 0.25 < t < 0.72 else 0))
        b = int(38 + 38 * (t ** 1.1) + (6 if 0.25 < t < 0.72 else 0))
        dr.line([(0, y), (S, y)], fill=(min(255, r), min(255, g), min(255, b)))
    # Subtle soft-shaded architectural venetian blind slats across upper half
    for y in range(12, S // 2, 16):
        dr.rectangle([0, y, S, y + 6], fill=(56, 62, 70))
        dr.rectangle([0, y + 6, S, y + 9], fill=(22, 26, 32))
    # Soft translucent cream curtains framing left & right edges of each window pane
    for x in range(0, 92):
        fold = int(16 * math.sin(x * 0.22))
        a = 1.0 - (x / 92.0) ** 1.6
        c_l = (int(95 + fold), int(92 + fold), int(84 + fold))
        for side_x in (x, S - 1 - x):
            for y in range(0, S, 2):
                p = img.getpixel((side_x, y))
                bl = tuple(int(p[k] * (1.0 - a * 0.65) + c_l[k] * (a * 0.65)) for k in range(3))
                dr.point((side_x, y), fill=bl)
                dr.point((side_x, min(S - 1, y + 1)), fill=bl)
    # Crisp dark anodized aluminum window mullions & glass reflection diagonal sheen
    img = img.filter(ImageFilter.GaussianBlur(radius=1.5))
    dr = ImageDraw.Draw(img)
    dr.rectangle([0, 0, S - 1, 14], fill=(24, 28, 34))
    dr.rectangle([0, S - 15, S - 1, S - 1], fill=(24, 28, 34))
    dr.rectangle([0, 0, 14, S - 1], fill=(24, 28, 34))
    dr.rectangle([S - 15, 0, S - 1, S - 1], fill=(24, 28, 34))
    dr.rectangle([S // 2 - 5, 0, S // 2 + 5, S - 1], fill=(28, 32, 38))
    dr.rectangle([0, int(S * 0.54), S - 1, int(S * 0.54) + 8], fill=(28, 32, 38))
    out_path = os.path.join(OUT_TEX, "T_NZ_WindowInterior_512.png")
    img.save(out_path)
    print(f"[v51] Generated architectural interior-depth window texture -> {out_path}")


if __name__ == "__main__":
    generate_window_interior_texture()
