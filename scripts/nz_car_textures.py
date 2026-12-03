#!/usr/bin/env python3
"""
Shared procedural detail textures for every garage car (generated once, reused by all cars).

Written to data/assets/vehicles_build/_shared/textures/ :
  T_NZCar_TyreSidewall_{D,N,R}.png   polar sidewall: bead seat, raised ribs, size/load lettering (brand-free)
  T_NZCar_TyreTread_{D,N,R}.png      tileable tread band (4 circumferential grooves + shoulder blocks)
  T_NZCar_Leather_N.png              tileable leather grain normal
  T_NZCar_Carbon_{D,N}.png           2x2 twill carbon weave
  T_NZCar_LensPrism_N.png            lamp lens prism / reflector optic normal
  T_NZCar_Liner_N.png                textured arch-liner plastic / felt normal
  T_NZCar_Disc_{D,N,R}.png           brake disc face (radial machining + vent pattern), polar
  T_NZCar_Stitch_N.png               tileable stitched-seam normal (dash / door cards)
Per-car instrument clusters are drawn by draw_cluster() with a style dict from the car JSON.
"""
import math
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHARED_DIR = os.path.join(ROOT, "data/assets/vehicles_build/_shared/textures")

FONT_CANDIDATES = [
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/TTF/LiberationSans-Bold.ttf",
]
FONT_CANDIDATES_COND = [
    "/usr/share/fonts/TTF/DejaVuSansCondensed-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSansCondensed-Bold.ttf",
] + FONT_CANDIDATES


def _font(size, condensed=False):
    for p in (FONT_CANDIDATES_COND if condensed else FONT_CANDIDATES):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def normal_from_height(h, strength):
    gx = np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)
    gy = np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)
    nx = -gx * strength
    ny = gy * strength
    nz = np.ones_like(h)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    rgb = np.stack([(nx * inv * 0.5 + 0.5), (ny * inv * 0.5 + 0.5), (nz * inv * 0.5 + 0.5)], axis=-1)
    return Image.fromarray(np.clip(rgb * 255.0, 0, 255).astype(np.uint8), "RGB")


def blur(a, r):
    im = Image.fromarray(np.clip(a * 255.0, 0, 255).astype(np.uint8), "L").filter(ImageFilter.GaussianBlur(r))
    return np.asarray(im, dtype=np.float32) / 255.0


def gray(a):
    # stored as RGB so Unreal imports it as a normal linear-colour texture (no G8 sampler-type mismatch)
    g = np.clip(a * 255.0, 0, 255).astype(np.uint8)
    return Image.fromarray(np.stack([g, g, g], axis=-1), "RGB")


def rgb(a):
    return Image.fromarray(np.clip(a * 255.0, 0, 255).astype(np.uint8), "RGB")


# ---------------------------------------------------------------- tyre sidewall (polar UV: centre = axle)
def tyre_sidewall(S=2048, r_rim=0.62, r_out=0.985, size_text="245/35 ZR20 95Y", seed=7):
    """UV (0.5,0.5) is the axle; radius 1.0 == outer tread edge. r_rim = rim flange radius fraction."""
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    u = (xx + 0.5) / S * 2.0 - 1.0
    v = (yy + 0.5) / S * 2.0 - 1.0
    r = np.sqrt(u * u + v * v)
    h = np.full((S, S), 0.5, np.float32)
    # sidewall bulge profile between rim flange and shoulder
    t = np.clip((r - r_rim) / (r_out - r_rim), 0.0, 1.0)
    h += 0.25 * np.sin(t * math.pi)
    # rim protector ridge and bead seat
    h += 0.35 * np.exp(-((r - (r_rim + 0.035)) / 0.008) ** 2)
    h -= 0.25 * np.exp(-((r - (r_rim + 0.012)) / 0.005) ** 2)
    # fine concentric ribs on the lower sidewall (moulded "velvet" band)
    band = (r > r_rim + 0.06) & (r < r_rim + 0.12)
    h += np.where(band, 0.04 * np.sin(r * S * 0.9), 0.0)
    # shoulder grooves close to the tread
    ang = np.arctan2(v, u)
    sh = (r > r_out - 0.045) & (r < r_out)
    h -= np.where(sh & (np.mod(ang * 60.0 / math.pi, 1.0) < 0.22), 0.18, 0.0)
    # lettering (raised), drawn on a separate layer around the arc
    letters = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(letters)

    def arc_text(text, radius_frac, start_deg, size, spacing=1.0):
        f = _font(size, condensed=True)
        a = math.radians(start_deg)
        rad_px = radius_frac * S * 0.5
        for ch in text:
            w = d.textlength(ch, font=f)
            if ch == " ":
                a += (w * spacing) / rad_px
                continue
            tile = Image.new("L", (size * 2, size * 2), 0)
            ImageDraw.Draw(tile).text((size * 0.5, size * 0.3), ch, font=f, fill=255)
            # glyph baseline faces outward: rotate so "up" points away from centre
            rot = tile.rotate(-math.degrees(a) - 90.0, resample=Image.BICUBIC)
            cx = S * 0.5 + math.cos(a + (w * 0.5) / rad_px) * rad_px
            cy = S * 0.5 + math.sin(a + (w * 0.5) / rad_px) * rad_px
            letters.paste(255, (int(cx - size), int(cy - size)), rot)
            a += (w * spacing) / rad_px

    mid = r_rim + (r_out - r_rim) * 0.55
    arc_text(size_text, mid, -150.0, int(S * 0.030))
    arc_text(size_text, mid, 30.0, int(S * 0.030))
    arc_text("TUBELESS  RADIAL", r_rim + (r_out - r_rim) * 0.30, -40.0, int(S * 0.016))
    arc_text("TUBELESS  RADIAL", r_rim + (r_out - r_rim) * 0.30, 140.0, int(S * 0.016))
    arc_text("DOT  XN4R  2219", r_rim + (r_out - r_rim) * 0.30, 60.0, int(S * 0.014))
    arc_text("MAX LOAD 690 KG   MAX PRESS 350 KPA", r_rim + (r_out - r_rim) * 0.18, -100.0, int(S * 0.011))
    L = np.asarray(letters, dtype=np.float32) / 255.0
    L = blur(L, 1.2)
    h += L * 0.22
    rng = np.random.default_rng(seed)
    h += rng.normal(0.0, 0.012, (S, S)).astype(np.float32)
    h = blur(h, 0.8)
    # albedo: near-black rubber, lettering marginally lighter (moulded, not painted), slight brown bloom
    base = 0.030 + 0.006 * (h - 0.5) + L * 0.018
    alb = np.stack([base * 1.02, base * 1.0, base * 0.97], axis=-1)
    rough = np.clip(0.80 - L * 0.12 + (h - 0.5) * 0.05, 0.55, 0.95)
    rough = np.where(band, rough - 0.10, rough)
    return rgb(alb), normal_from_height(h, 9.0), gray(rough)


# ---------------------------------------------------------------- tyre tread (U = around circumference, V = across)
def tyre_tread(W=2048, H=512, blocks=1):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    u = xx / W
    v = yy / H
    h = np.full((H, W), 0.85, np.float32)
    for gv in (0.27, 0.42, 0.58, 0.73):
        h = np.where(np.abs(v - gv) < 0.028, 0.10, h)
    n_blocks = 40 * blocks
    ph_l = np.mod(u * n_blocks + v * 2.2, 1.0)
    ph_r = np.mod(u * n_blocks - v * 2.2, 1.0)
    h = np.where((v < 0.22) & (v > 0.03) & (ph_l < 0.12), 0.25, h)
    h = np.where((v > 0.78) & (v < 0.97) & (ph_r < 0.12), 0.25, h)
    h = np.where((v > 0.46) & (v < 0.54) & (np.mod(u * n_blocks * 0.5 + v, 1.0) < 0.08), 0.35, h)
    # shoulder rounding
    h -= 0.25 * (np.clip(0.06 - v, 0, 1) / 0.06) ** 2 + 0.25 * (np.clip(v - 0.94, 0, 1) / 0.06) ** 2
    rng = np.random.default_rng(3)
    h += rng.normal(0.0, 0.015, (H, W)).astype(np.float32)
    h = blur(h, 0.9)
    base = 0.028 + 0.012 * h
    alb = np.stack([base * 1.03, base, base * 0.96], axis=-1)
    # contact surface slightly polished, grooves rougher/dustier
    rough = np.clip(0.72 + (0.85 - h) * 0.25, 0.5, 0.95)
    return rgb(alb), normal_from_height(h, 6.0), gray(rough)


def leather_grain_normal(S=1024, seed=11):
    rng = np.random.default_rng(seed)
    h = np.zeros((S, S), np.float32)
    for sc, amp in ((96, 0.5), (48, 0.35), (24, 0.2), (12, 0.12)):
        n = rng.random((S // sc + 2, S // sc + 2)).astype(np.float32)
        im = Image.fromarray((n * 255).astype(np.uint8), "L").resize((S + 2 * sc, S + 2 * sc), Image.BICUBIC)
        h += amp * (np.asarray(im, dtype=np.float32)[sc:sc + S, sc:sc + S] / 255.0)
    # cellular creases: threshold ridges
    h = np.abs(np.sin(h * 9.0))
    h = blur(h, 1.0)
    return normal_from_height(h, 2.2)


def stitch_normal(S=1024):
    """Horizontal stitched seam every 256 px (tileable)."""
    h = np.zeros((S, S), np.float32)
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    seam_v = np.mod(yy, 256.0)
    groove = np.exp(-((seam_v - 128.0) / 5.0) ** 2)
    h -= 0.6 * groove
    for off in (-14.0, 14.0):
        on_line = np.abs(seam_v - 128.0 - off) < 3.0
        dash = np.mod(xx, 22.0) < 13.0
        h += np.where(on_line & dash, 0.5, 0.0)
    h = blur(h, 1.0)
    return normal_from_height(h, 3.0)


def carbon_weave(S=1024, tows=16):
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    cell = S / tows
    ci = np.floor(xx / cell)
    cj = np.floor(yy / cell)
    fx = np.mod(xx, cell) / cell
    fy = np.mod(yy, cell) / cell
    warp = np.mod(ci + cj, 4) < 2  # 2x2 twill
    across = np.where(warp, fy, fx)
    along = np.where(warp, fx, fy)
    h = np.sin(across * math.pi) ** 0.6
    fib = 0.06 * np.sin(along * math.pi * 40.0)
    h = h + fib
    sheen = np.where(warp, 0.055, 0.035)
    alb = np.stack([sheen + 0.01 * h, sheen + 0.011 * h, sheen + 0.014 * h], axis=-1)
    return rgb(alb), normal_from_height(blur(h, 0.6), 1.8)


def lens_prism_normal(S=512, cells=8):
    """Hexagonal pillow optic (like LED/halogen lamp inner lens)."""
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    cw = S / cells
    q = xx / cw
    rr = yy / (cw * 0.866)
    row = np.floor(rr)
    q = q + np.where(np.mod(row, 2) == 1, 0.5, 0.0)
    fx = np.mod(q, 1.0) - 0.5
    fy = np.mod(rr, 1.0) - 0.5
    d = np.sqrt(fx * fx + fy * fy)
    h = np.clip(1.0 - d * 1.9, 0, 1) ** 0.5
    return normal_from_height(blur(h, 0.7), 5.0)


def liner_normal(S=1024, seed=5):
    rng = np.random.default_rng(seed)
    n = rng.random((S, S)).astype(np.float32)
    h = blur(n, 1.5) * 0.6 + blur(n, 6.0) * 0.4
    return normal_from_height(h, 6.0)


def brake_disc(S=1024, holes=True):
    """Polar disc face: UV centre = axle; r 0.55..1.0 is the friction ring."""
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    u = (xx + 0.5) / S * 2 - 1
    v = (yy + 0.5) / S * 2 - 1
    r = np.sqrt(u * u + v * v)
    a = np.arctan2(v, u)
    ring = (r > 0.55) & (r < 0.98)
    h = np.where(ring, 0.6 + 0.03 * np.sin(r * 900.0), 0.3)
    if holes:
        for k in range(3):
            rad_k = 0.66 + k * 0.1
            ph = np.mod(a * 24.0 / (2 * math.pi) + k * 0.33, 1.0)
            hole = (np.abs(r - rad_k) < 0.022) & (np.abs(ph - 0.5) < 0.06)
            h = np.where(hole, 0.0, h)
    hat = r < 0.55
    h = np.where(hat, 0.45, h)
    h = blur(h, 0.8)
    metal = np.where(ring, 0.38, 0.12)
    alb = np.stack([metal, metal * 1.0, metal * 1.02], axis=-1)
    rough = np.where(ring, 0.38 + 0.08 * np.sin(r * 300.0), 0.55)
    return rgb(alb), normal_from_height(h, 4.0), gray(np.clip(rough, 0, 1))


# ---------------------------------------------------------------- instrument cluster
def draw_cluster(style, out_path, W=2048, H=768, dynamic=True):
    """style keys: layout ('central_tach' | 'twin_dial' | 'tft' | 'five_dial'), dial_face (rgb), needle (rgb),
    redline_rpm, max_rpm, max_speed, units ('km/h'), accent (rgb), brand_text (str, optional)."""
    face = tuple(style.get("dial_face", (232, 186, 22)))
    needle = tuple(style.get("needle", (222, 28, 20)))
    accent = tuple(style.get("accent", (210, 30, 24)))
    max_rpm = int(style.get("max_rpm", 10000))
    red_rpm = int(style.get("redline_rpm", 9000))
    max_spd = int(style.get("max_speed", 340))
    layout = style.get("layout", "central_tach")
    img = Image.new("RGB", (W, H), (6, 7, 9))
    d = ImageDraw.Draw(img)
    f_num = _font(int(H * 0.095))
    f_small = _font(int(H * 0.034))
    f_big = _font(int(H * 0.20))
    geo = {"aspect": W / H, "needles": [], "arcs": [], "speed_text": None, "gear_text": None}

    def dial(cx, cy, R, maxv, redv, step_major, label_div, face_col, label, sweep=(135.0, 405.0)):
        # machined bezel: graded metal ring lit from above, dark inner lip casting a shadow on the face
        B = int(R * 0.10)
        for k in range(B, 0, -1):
            t = k / B
            g = int(70 + 150 * (1 - t) ** 0.7)
            d.ellipse([cx - R - k - 6, cy - R - k - 6, cx + R + k + 6, cy + R + k + 6], fill=(g, g + 2, g + 6))
        d.ellipse([cx - R - 6, cy - R - 6, cx + R + 6, cy + R + 6], fill=(10, 10, 12))
        d.ellipse([cx - R, cy - R, cx + R, cy + R], fill=face_col)
        for k in range(14):  # inner shadow under the bezel lip (top) fading down
            a = 0.55 * (1 - k / 14)
            col = tuple(int(c * (1 - a)) for c in face_col)
            d.arc([cx - R + k, cy - R + k, cx + R - k, cy + R - k], 200, 340, fill=col, width=2)
        a0, a1 = sweep
        n_minor = int(maxv / (step_major / 5))
        for i in range(n_minor + 1):
            val = i * step_major / 5
            fr = val / maxv
            ang = math.radians(a0 + fr * (a1 - a0))
            major = (i % 5 == 0)
            r0 = R * (0.80 if major else 0.88)
            col = (200, 20, 16) if val >= redv else ((10, 10, 12) if sum(face_col) > 300 else (235, 236, 238))
            d.line([cx + math.cos(ang) * r0, cy + math.sin(ang) * r0, cx + math.cos(ang) * R * 0.97, cy + math.sin(ang) * R * 0.97],
                   fill=col, width=(9 if major else 4))
            if major:
                txt = str(int(val / label_div))
                tw = d.textlength(txt, font=f_num)
                rr = R * 0.64
                d.text((cx + math.cos(ang) * rr - tw / 2, cy + math.sin(ang) * rr - H * 0.042), txt, font=f_num, fill=col)
        # red arc band
        fr0 = redv / maxv
        d.arc([cx - R * 0.985, cy - R * 0.985, cx + R * 0.985, cy + R * 0.985],
              a0 + fr0 * (a1 - a0), a1, fill=(200, 18, 14), width=int(R * 0.06))
        lw = d.textlength(label, font=f_small)
        d.text((cx - lw / 2, cy + R * 0.32), label, font=f_small, fill=(20, 20, 22) if sum(face_col) > 300 else (210, 212, 216))
        kind = "rpm" if label_div == 1000 else ("speed" if label.startswith(("km", "mph")) else "static")
        if dynamic and kind != "static":
            # live needle drawn in game (ANZChaosVehiclePawn::DrawCluster); hub cap drawn there too
            geo["needles"].append({"kind": kind, "c": [cx / W, cy / H], "r": R / H, "a0": a0, "a1": a1, "max": maxv,
                                   "color": list(needle)})
        else:
            ang = math.radians(a0 + 0.10 * (a1 - a0))
            d.line([cx - math.cos(ang) * R * 0.15, cy - math.sin(ang) * R * 0.15, cx + math.cos(ang) * R * 0.86, cy + math.sin(ang) * R * 0.86],
                   fill=needle, width=int(R * 0.045))
            d.ellipse([cx - R * 0.11, cy - R * 0.11, cx + R * 0.11, cy + R * 0.11], fill=(22, 23, 26), outline=(120, 122, 128), width=4)

    def tft(x0, y0, x1, y1, mode):
        d.rounded_rectangle([x0, y0, x1, y1], radius=26, fill=(4, 6, 10), outline=(60, 62, 68), width=5)
        if mode == "speed":
            if dynamic:
                geo["speed_text"] = {"x": (x0 + (x1 - x0) * 0.45) / W, "y": (y0 + (y1 - y0) * 0.30) / H, "h": 0.26}
            else:
                d.text((x0 + (x1 - x0) * 0.22, y0 + (y1 - y0) * 0.18), "0", font=f_big, fill=(236, 238, 242))
            d.text((x0 + (x1 - x0) * 0.56, y0 + (y1 - y0) * 0.42), style.get("units", "km/h"), font=f_small, fill=(160, 166, 176))
            for k in range(12):
                xx = x0 + 40 + k * (x1 - x0 - 80) / 12
                d.rectangle([xx, y1 - 70, xx + (x1 - x0 - 80) / 12 - 8, y1 - 52], fill=(36, 40, 48))
            d.text((x0 + 40, y1 - 120), "ODO  12 418 km", font=f_small, fill=(150, 156, 166))
        else:
            d.text((x0 + 40, y0 + 40), "OIL  98°C", font=f_small, fill=(190, 196, 206))
            d.text((x0 + 40, y0 + 95), "H2O  86°C", font=f_small, fill=(190, 196, 206))
            d.text((x0 + 40, y0 + 150), "FUEL", font=f_small, fill=(190, 196, 206))
            d.rectangle([x0 + 150, y0 + 158, x1 - 40, y0 + 176], fill=(36, 40, 48))
            d.rectangle([x0 + 150, y0 + 158, x0 + 150 + (x1 - x0 - 190) * 0.72, y0 + 176], fill=(210, 214, 222))
            d.text((x0 + 40, y1 - 110), "TYRES", font=f_small, fill=(150, 156, 166))
            for k, (tx, ty) in enumerate(((0, 0), (1, 0), (0, 1), (1, 1))):
                bx = x0 + 200 + tx * 90
                by = y1 - 130 + ty * 50
                d.rounded_rectangle([bx, by, bx + 70, by + 38], radius=8, outline=(120, 190, 120), width=3)

    if layout == "central_tach":
        R = int(H * 0.44)
        tft(int(W * 0.04), int(H * 0.16), int(W * 0.30), int(H * 0.86), "info")
        tft(int(W * 0.70), int(H * 0.16), int(W * 0.96), int(H * 0.86), "speed")
        dial(W // 2, H // 2, R, max_rpm, red_rpm, 1000, 1000, face, "RPM x1000")
        gl = "N"
        gw = d.textlength(gl, font=f_num)
        d.rounded_rectangle([W // 2 - 48, H // 2 + R * 0.50, W // 2 + 48, H // 2 + R * 0.50 + 84], radius=10, fill=(14, 14, 16))
        if dynamic:
            geo["gear_text"] = {"x": (W * 0.83) / W, "y": 0.70, "h": 0.16, "color": [255, 196, 40]}
        else:
            d.text((W // 2 - gw / 2, H // 2 + R * 0.50 + 10), gl, font=f_num, fill=(240, 240, 240))
    elif layout == "twin_dial":
        R = int(H * 0.42)
        dial(int(W * 0.30), H // 2, R, max_spd, max_spd + 1, 20 if max_spd <= 260 else 40, 1, face, style.get("units", "km/h"))
        dial(int(W * 0.70), H // 2, R, max_rpm, red_rpm, 1000, 1000, face, "1/min x1000")
    elif layout == "five_dial":
        R = int(H * 0.40)
        dial(W // 2, H // 2, R, max_rpm, red_rpm, 1000, 1000, face, "1/min x1000")
        dial(int(W * 0.28), int(H * 0.55), int(R * 0.85), max_spd, max_spd + 1, 20, 1, face, style.get("units", "km/h"))
        dial(int(W * 0.72), int(H * 0.55), int(R * 0.85), 120, 110, 20, 1, face, "OIL °C")
        dial(int(W * 0.09), int(H * 0.60), int(R * 0.6), 100, 101, 25, 1, face, "FUEL")
        dial(int(W * 0.91), int(H * 0.60), int(R * 0.6), 10, 11, 2, 1, face, "OIL bar")
    else:  # full TFT
        d.rounded_rectangle([int(W * 0.03), int(H * 0.08), int(W * 0.97), int(H * 0.92)], radius=40, fill=(3, 4, 7), outline=(50, 52, 58), width=6)
        cx, cy, R = W // 2, int(H * 0.56), int(H * 0.40)
        for i in range(0, 61):
            fr = i / 60.0
            ang = math.radians(150 + fr * 240)
            col = (70, 24, 14) if fr > red_rpm / max_rpm else (34, 37, 44)
            if not dynamic:
                col = (230, 70, 30) if fr > red_rpm / max_rpm else (90, 200, 255) if fr < 0.12 else (60, 64, 72)
            d.line([cx + math.cos(ang) * R * 0.86, cy + math.sin(ang) * R * 0.86, cx + math.cos(ang) * R, cy + math.sin(ang) * R], fill=col, width=10)
        if dynamic:
            geo["arcs"].append({"kind": "rpm", "c": [cx / W, cy / H], "r0": R * 0.86 / H, "r1": R / H, "a0": 150.0, "a1": 390.0,
                                "max": max_rpm, "red": red_rpm, "segments": 61, "color": [90, 200, 255], "red_color": [235, 70, 30]})
            geo["speed_text"] = {"x": 0.5, "y": (cy - H * 0.04) / H, "h": 0.20}
        else:
            d.text((cx - d.textlength("0", font=f_big) / 2, cy - H * 0.14), "0", font=f_big, fill=(240, 242, 246))
        d.text((cx - d.textlength(style.get("units", "km/h"), font=f_small) / 2, cy + H * 0.08), style.get("units", "km/h"), font=f_small, fill=(150, 156, 166))
        tft(int(W * 0.06), int(H * 0.22), int(W * 0.28), int(H * 0.82), "info")
        if dynamic:
            geo["gear_text"] = {"x": 0.80, "y": 0.52, "h": 0.20, "color": list(accent)}
        else:
            d.text((int(W * 0.78), int(H * 0.40)), "N", font=f_big, fill=accent)
    if dynamic and geo["speed_text"] is None:
        # dial-only layouts: small digital speed readout under the rev counter
        geo["speed_text"] = {"x": 0.5, "y": 0.80, "h": 0.07}
    img.save(out_path)
    return geo


def lowbeam_pattern(cone_deg, pitch_deg, S=512, kick_deg=12.0, hot=True):
    """Light-function pattern for a spot light: image column = cone U (vertical, increasing upward), image row = cone V
    (horizontal, increasing to the right). Sharp cut-off at the horizon with a kick-up on the LEFT (kerb side for
    left-hand traffic), concentrated hot spot just below the cut-off, dimmer wide fill."""
    t = math.tan(math.radians(cone_deg))
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    u = (xx + 0.5) / S * 2.0 - 1.0  # -1..1 across the cone
    v = (yy + 0.5) / S * 2.0 - 1.0
    elev = np.degrees(np.arctan(u * t)) - pitch_deg      # degrees above the horizon
    azim = np.degrees(np.arctan(v * t))                  # degrees right of straight ahead
    cut = np.where(azim < -2.0, np.clip((-azim - 2.0) * math.tan(math.radians(15.0)), 0.0, kick_deg * 0.25), 0.0)
    cut = cut - 0.25
    edge = np.clip((cut - elev) / 0.35 + 0.5, 0.0, 1.0)
    if hot:
        spot = np.exp(-((elev + 1.6) / 1.6) ** 2 - ((azim + 1.5) / 7.0) ** 2)
        fill = 0.35 * np.exp(-((elev + 3.0) / 4.0) ** 2 - (azim / 16.0) ** 2)
        I = (spot + fill) * edge
    else:
        I = (0.55 + 0.45 * np.exp(-(azim / 25.0) ** 2)) * edge
    I = I / max(float(I.max()), 1e-6)
    g = np.clip(I * 255.0, 0, 255).astype(np.uint8)
    return Image.fromarray(np.stack([g, g, g], axis=-1), "RGB")


def lowbeam_intensity(elev, azim):
    """Relative low-beam intensity (0..1) for a direction elev degrees above the horizon, azim degrees right of
    straight ahead: hot spot just under a soft horizon cut-off, 15 deg kick-up on the LEFT (left-hand traffic kerb
    side), wide dim fill for the near road and verges."""
    cut = np.where(azim < -2.0, np.clip((-azim - 2.0) * math.tan(math.radians(15.0)), 0.0, 2.5), 0.0) - 0.4
    soft = np.clip((cut - elev) / 1.2 + 0.5, 0.0, 1.0)
    soft = soft * soft * (3 - 2 * soft)
    hot = np.exp(-((elev + 1.5) / 1.4) ** 2 - ((azim + 1.0) / 6.5) ** 2)
    mid = 0.45 * np.exp(-((elev + 2.5) / 3.0) ** 2 - (azim / 14.0) ** 2)
    fill = 0.16 * np.exp(-((elev + 6.0) / 7.0) ** 2 - (azim / 32.0) ** 2)
    return np.clip((hot + mid + fill) / 1.0, 0, 1) * soft + 0.004


def write_lowbeam_ies(path, h_up_deg, axis_pitch_deg):
    """IES LM-63 profile for a spot light aimed along the beam axis (axis pitched axis_pitch_deg, negative = down).
    Unreal maps vertical angle 0 to the light direction and the horizontal angle around it; h_up_deg is the
    horizontal angle that points 'up' (tested variants 0/90/180/270)."""
    V = np.arange(0.0, 90.5, 1.0)
    H = np.arange(0.0, 360.0, 5.0)
    gg, hh = np.meshgrid(V, H)              # rows = horizontal angles
    ang = np.radians(hh - h_up_deg)
    e = gg * np.cos(ang)                    # degrees above the axis
    a = gg * np.sin(ang)                    # degrees to the right of the axis
    I = lowbeam_intensity(e + axis_pitch_deg, a)
    I = np.where(gg > 70.0, 0.0, I)
    cd = I * 1000.0
    lines = ["IESNA:LM-63-2002", "[TEST] NZ-Drive generated", "[MANUFAC] NZ-Drive", "[LUMINAIRE] low beam headlamp",
             "TILT=NONE", f"1 -1 1 {len(V)} {len(H)} 1 2 0 0 0", "1.0 1.0 0",
             " ".join(f"{v:g}" for v in V), " ".join(f"{h:g}" for h in H)]
    for row in cd:
        lines.append(" ".join(f"{x:.2f}" for x in row))
    open(path, "w").write("\n".join(lines) + "\n")


def nz_plate(text, out_path, W=1440, H=500):
    """Current-style New Zealand plate: white, black characters, thin black border, 'NEW ZEALAND' strip."""
    img = Image.new("RGB", (W, H), (236, 238, 236))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([10, 10, W - 10, H - 10], radius=34, outline=(20, 20, 22), width=12)
    f = _font(int(H * 0.56), condensed=True)
    tw = d.textlength(text, font=f)
    d.text(((W - tw) / 2, H * 0.08), text, font=f, fill=(16, 16, 18))
    fs = _font(int(H * 0.085))
    sw = d.textlength("NEW ZEALAND", font=fs)
    d.text(((W - sw) / 2, H * 0.80), "NEW ZEALAND", font=fs, fill=(30, 30, 34))
    img.save(out_path)
    return out_path


def generate_shared(force=False):
    os.makedirs(SHARED_DIR, exist_ok=True)
    marker = os.path.join(SHARED_DIR, ".v5")
    if os.path.exists(marker) and not force:
        return SHARED_DIR
    p = lambda n: os.path.join(SHARED_DIR, n)
    d_, n_, r_ = tyre_sidewall()
    d_.save(p("T_NZCar_TyreSidewall_D.png")); n_.save(p("T_NZCar_TyreSidewall_N.png")); r_.save(p("T_NZCar_TyreSidewall_R.png"))
    d_, n_, r_ = tyre_tread()
    d_.save(p("T_NZCar_TyreTread_D.png")); n_.save(p("T_NZCar_TyreTread_N.png")); r_.save(p("T_NZCar_TyreTread_R.png"))
    leather_grain_normal().save(p("T_NZCar_Leather_N.png"))
    stitch_normal().save(p("T_NZCar_Stitch_N.png"))
    d_, n_ = carbon_weave()
    d_.save(p("T_NZCar_Carbon_D.png")); n_.save(p("T_NZCar_Carbon_N.png"))
    lens_prism_normal().save(p("T_NZCar_LensPrism_N.png"))
    liner_normal().save(p("T_NZCar_Liner_N.png"))
    d_, n_, r_ = brake_disc()
    d_.save(p("T_NZCar_Disc_D.png")); n_.save(p("T_NZCar_Disc_N.png")); r_.save(p("T_NZCar_Disc_R.png"))
    # Honeycomb grille set from the v54 generator, normalised to RGB
    old = os.path.join(ROOT, "data/assets/aaa_generated/textures")
    for src, dst in (("NZ_FerrariGrille_diff_1k.png", "T_NZCar_Grille_D.png"), ("NZ_FerrariGrille_nor_1k.png", "T_NZCar_Grille_N.png"),
                     ("NZ_FerrariGrille_rough_1k.png", "T_NZCar_Grille_R.png")):
        if os.path.exists(os.path.join(old, src)):
            Image.open(os.path.join(old, src)).convert("RGB").save(p(dst))
    Image.new("RGB", (8, 8), (255, 255, 255)).save(p("T_NZCar_White_D.png"))
    Image.new("RGB", (8, 8), (255, 255, 255)).save(p("T_NZCar_White_R.png"))
    # headlamp beam patterns (must match the spot cone/pitch in ANZChaosVehiclePawn)
    lowbeam_pattern(18.0, -1.1, hot=True).save(p("T_NZCar_LowBeamHot_R.png"))
    lowbeam_pattern(44.0, -6.0, hot=False).save(p("T_NZCar_LowBeamSpread_R.png"))
    for hu in (0, 90, 180, 270):
        write_lowbeam_ies(p(f"IES_NZCar_LowBeam_{hu}.ies"), hu, -1.0)
    open(marker, "w").write("v5\n")
    print(f"[nz_car_textures] shared detail textures -> {SHARED_DIR}")
    return SHARED_DIR


if __name__ == "__main__":
    generate_shared(force=True)
