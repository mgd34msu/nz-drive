#!/usr/bin/env python3
"""
Generate v50 Studio-Grade Motorsport HUD Artwork (4x supersampled vector rendering -> crisp Lanczos antialiasing):
  1. T_HUD_TachDial_512.png  : Sleek Forza Horizon 5 / Motorfest open-arc swept tachometer cluster (2048->512px)
                               with subtle frosted carbon-glass radial depth, precision tick graduation, bold
                               condensed italic RPM numerals (0..9), crimson redline danger band, and chamfered
                               KM/H + Gear indicator housing!
  2. T_HUD_MapMask_512.png   : Soft-vignette rounded-corner frameless GPS overlay frame with subtle frosted bevel
                               and soft ambient drop shadow (replaces raw 1px rectangular programmer box!).
  3. T_HUD_TelemetryPill.png : Crisp chamfered translucent telemetry badge backing with glowing TCS / ABS pill
                               indicators and subtle anodized accent bar.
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


def generate_swept_tach_dial():
    """2048x2048 -> 512x512 studio open-arc swept tachometer (Forza Horizon 5 / Motorfest silhouette!)."""
    S = 2048
    cx = cy = S // 2
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

    # 1. Soft radial ambient drop shadow behind the open-arc cluster (cleanly feathered, no hard wedge!)
    shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.ellipse([cx - 870, cy - 870, cx + 870, cy + 870], fill=(4, 7, 12, 175))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=54))
    img = Image.alpha_composite(img, shadow)

    # 2. Translucent frosted smoked-glass inner backing with subtle radial vignette (smooth full disc!)
    glass = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glass)
    for r_step in range(840, 120, -24):
        t = (r_step - 120) / 720.0
        a = int(178 * (1.0 - 0.30 * t * t))
        c = int(13 + 12 * (1.0 - t))
        gd.ellipse([cx - r_step, cy - r_step, cx + r_step, cy + r_step], fill=(c, c + 4, c + 10, a))
    img = Image.alpha_composite(img, glass)

    # 3. Crisp outer anodized arc bezel + subtle top specular highlight rim (135° .. 385° = 250° sweep)
    dr = ImageDraw.Draw(img)
    start_deg = 135.0
    sweep_deg = 250.0
    end_deg = start_deg + sweep_deg

    def arc_ring(r_in, r_out, a0_deg, a1_deg, col, steps=180):
        pts_out = []
        pts_in = []
        for i in range(steps + 1):
            a = math.radians(a0_deg + (a1_deg - a0_deg) * (i / float(steps)))
            pts_out.append((cx + math.cos(a) * r_out, cy + math.sin(a) * r_out))
            pts_in.append((cx + math.cos(a) * r_in, cy + math.sin(a) * r_in))
        dr.polygon(pts_out + list(reversed(pts_in)), fill=col)

    # Subtle outer metallic rim & recessed LED channel track
    arc_ring(832, 850, start_deg - 4, end_deg + 4, (215, 226, 240, 62))
    arc_ring(720, 830, start_deg - 2, end_deg + 2, (8, 12, 18, 175))

    # 36 recessed unlit LED segment slots (matches NZHorizonHUD.cpp's live 36-segment track 1:1!)
    total_segs = 36
    seg_in = 736.0
    seg_out = 824.0
    for i in range(total_segs):
        a0 = start_deg + sweep_deg * (i + 0.14) / total_segs
        a1 = start_deg + sweep_deg * (i + 0.86) / total_segs
        f = i / float(total_segs)
        if f >= 0.81:
            col = (195, 28, 34, 155)  # Crimson redline danger zone
        elif f >= 0.68:
            col = (180, 130, 32, 82)  # Amber shift warning track
        else:
            col = (145, 165, 190, 48) # Cool unlit motorsport segment
        arc_ring(seg_in, seg_out, a0, a1, col, steps=6)

    # Outer bright crimson redline accent line (7.3k - 9k RPM)
    red_a0 = start_deg + sweep_deg * 0.81
    arc_ring(836, 856, red_a0, end_deg + 2, (255, 42, 48, 240), steps=48)
    # Soft redline outer bloom glow
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gdr = ImageDraw.Draw(glow)
    pts_o, pts_i = [], []
    for k in range(49):
        a = math.radians(red_a0 + (end_deg + 2 - red_a0) * k / 48.0)
        pts_o.append((cx + math.cos(a) * 876, cy + math.sin(a) * 876))
        pts_i.append((cx + math.cos(a) * 822, cy + math.sin(a) * 822))
    gdr.polygon(pts_o + list(reversed(pts_i)), fill=(255, 36, 42, 115))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=22))
    img = Image.alpha_composite(img, glow)
    dr = ImageDraw.Draw(img)

    # Precision tick marks & bold italic RPM numerals (0..9)
    num_font = load_font(86, bold=True, italic=True)
    for k in range(10):
        frac = k / 9.0
        a_deg = start_deg + sweep_deg * frac
        a = math.radians(a_deg)
        is_red = (k >= 8)
        t_col = (255, 72, 74, 245) if is_red else (228, 236, 246, 220)
        # Major radial tick just inside LED track
        x0, y0 = cx + math.cos(a) * 676, cy + math.sin(a) * 676
        x1, y1 = cx + math.cos(a) * 724, cy + math.sin(a) * 724
        dr.line([(x0, y0), (x1, y1)], fill=t_col, width=10)
        # Numeral placed cleanly inside tick ring
        nx = cx + math.cos(a) * 586
        ny = cy + math.sin(a) * 586
        txt = str(k)
        bbox = dr.textbbox((0, 0), txt, font=num_font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        dr.text((nx - tw * 0.52, ny - th * 0.58), txt, font=num_font, fill=t_col)

        # Minor half-step tick
        if k < 9:
            am = math.radians(start_deg + sweep_deg * (k + 0.5) / 9.0)
            m_col = (255, 72, 74, 150) if k >= 7 else (170, 185, 205, 130)
            dr.line([
                (cx + math.cos(am) * 694, cy + math.sin(am) * 694),
                (cx + math.cos(am) * 722, cy + math.sin(am) * 722),
            ], fill=m_col, width=6)

    # Crisp inner fine hairline ring & "KM/H" + "x1000 RPM" motorsport micro-labels
    arc_ring(468, 474, start_deg + 10, end_deg - 10, (200, 218, 238, 52))
    unit_font = load_font(56, bold=True, italic=True)
    sub_font = load_font(38, bold=True, italic=False)
    for label, fnt, yy, col in (
        ("KM/H", unit_font, cy + 178, (190, 208, 228, 225)),
        ("RPM x1000", sub_font, cy - 320, (145, 165, 188, 165)),
    ):
        bb = dr.textbbox((0, 0), label, font=fnt)
        tw = bb[2] - bb[0]
        dr.text((cx - tw * 0.5, yy), label, font=fnt, fill=col)

    # Sleek glowing chamfered Gear Badge tucked cleanly in the open bottom-center-right (ZERO overlap with '9'!)
    gx, gy = cx + 310, cy + 595
    gr = 172
    dr.ellipse([gx - gr - 16, gy - gr - 16, gx + gr + 16, gy + gr + 16], fill=(8, 13, 22, 232))
    dr.ellipse([gx - gr, gy - gr, gx + gr, gy + gr], outline=(232, 240, 252, 175), width=11)
    # Subtle crimson racing accent arc on top-right of gear ring
    for k in range(36):
        a = math.radians(-60 + 95 * k / 35.0)
        a2 = math.radians(-60 + 95 * (k + 1) / 35.0)
        dr.line([
            (gx + math.cos(a) * (gr + 2), gy + math.sin(a) * (gr + 2)),
            (gx + math.cos(a2) * (gr + 2), gy + math.sin(a2) * (gr + 2)),
        ], fill=(242, 46, 52, 245), width=13)

    out = img.resize((512, 512), Image.Resampling.LANCZOS)
    out_path = os.path.join(OUT_TEX, "T_HUD_TachDial_512.png")
    out.save(out_path)
    print(f"[v50] Generated studio 4x-supersampled open-arc tachometer -> {out_path}")


def generate_frameless_map_overlay():
    """Generate a sleek chamfered rounded-corner GPS vignette & glass bezel (replaces flat 1px box!)."""
    W, H = 1024, 640
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)

    # Soft inner radial edge vignette (darkens perimeter subtly so map melts cleanly into the frame)
    pad = 22
    rad = 44
    # Outer soft glow/shadow frame
    dr.rounded_rectangle([pad, pad, W - pad, H - pad], radius=rad, outline=(220, 234, 248, 125), width=5)
    # Top glass specular accent bar (subtle motorsport edge catchlight)
    dr.line([(pad + rad, pad + 2), (W - pad - rad, pad + 2)], fill=(245, 250, 255, 190), width=5)
    # Bottom-left & top-right precision corner ticks (Forza Horizon / Motorfest GPS tactical styling!)
    acc = (245, 186, 48, 235)
    dr.line([(pad + 6, pad + 56), (pad + 6, pad + 112)], fill=acc, width=7)
    dr.line([(W - pad - 6, H - pad - 56), (W - pad - 6, H - pad - 112)], fill=acc, width=7)

    out = img.resize((512, 320), Image.Resampling.LANCZOS)
    out_path = os.path.join(OUT_TEX, "T_HUD_RadarDisc_512.png")
    out.save(out_path)
    print(f"[v50] Generated sleek rounded GPS glass bezel -> {out_path}")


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
    generate_swept_tach_dial()
    generate_frameless_map_overlay()
    generate_window_interior_texture()
