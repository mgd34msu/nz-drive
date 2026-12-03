#!/usr/bin/env python3
"""New Zealand traffic-sign face artwork, drawn as vector shapes (Pillow, 4x supersampled) from the published
designs in the Land Transport Rule: Traffic Control Devices 2004 schedules and the Waka Kotahi TCD Manual / MOTSAM.

A face is described by a small dict ("spec") and rendered to an RGBA image whose alpha is the plate outline (the
in-game plate is one masked quad, so the outline here IS the plate shape). Sizes are real millimetres; the image
resolution is chosen from the plate size (PX_PER_MM, capped) so every face has the same texel density.

Typeface: AS 1744 / FHWA-derived "Series" alphabets are what NZ signs use (Series E(M) mixed case on guide signs,
Series D/E capitals on regulatory/warning legends). Overpass (Red Hat, SIL OFL 1.1) is derived from Highway Gothic
and is used here, narrowed horizontally where a Series C/D width is needed.
"""
import math
import os

from PIL import Image, ImageDraw, ImageFont

Image.MAX_IMAGE_PIXELS = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT_PATH = os.path.join(ROOT, "data/assets/civil/fonts/Overpass-VF.ttf")
SS = 4                 # supersampling factor
PX_PER_MM = 0.52       # final texels per mm (390 px across a 750 mm sign)
MAX_PX = 1024

# Retroreflective sheeting colours (sRGB, as seen in daylight; slightly desaturated from the CIE chromaticity corners)
C = {
    "red": (196, 22, 40), "white": (242, 242, 236), "black": (22, 22, 22), "yellow": (250, 196, 0),
    "fluoro": (196, 226, 0), "green": (0, 106, 62), "blue": (0, 66, 140), "brown": (104, 58, 32),
    "orange": (236, 112, 0), "grey": (150, 152, 150), "purple": (90, 40, 120),
}
RAMM_COLOUR = {"red": "red", "white": "white", "black": "black", "yellow": "yellow", "fluro": "fluoro",
               "fluoro": "fluoro", "green": "green", "blue": "blue", "brown": "brown", "orange": "orange",
               "grey": "grey", "gray": "grey", "purple": "purple"}

_font_cache = {}


def font(px, weight=700):
    key = (int(px), weight)
    f = _font_cache.get(key)
    if f is None:
        f = ImageFont.truetype(FONT_PATH, max(4, int(px)))
        try:
            f.set_variation_by_axes([weight])
        except Exception:
            pass
        _font_cache[key] = f
    return f


class Face:
    """Drawing surface in millimetres (origin top-left)."""

    def __init__(self, w_mm, h_mm):
        self.w, self.h = float(w_mm), float(h_mm)
        ppm = PX_PER_MM
        if max(w_mm, h_mm) * ppm > MAX_PX:
            ppm = MAX_PX / max(w_mm, h_mm)
        self.ppm = ppm
        self.out_px = (max(8, int(round(w_mm * ppm))), max(8, int(round(h_mm * ppm))))
        self.s = ppm * SS
        self.img = Image.new("RGBA", (self.out_px[0] * SS, self.out_px[1] * SS), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img)

    def P(self, x, y):
        return (x * self.s, y * self.s)

    def poly(self, pts, fill):
        self.d.polygon([self.P(x, y) for x, y in pts], fill=col(fill))

    def rect(self, x0, y0, x1, y1, fill, r=0.0):
        if r > 0:
            self.d.rounded_rectangle([self.P(x0, y0), self.P(x1, y1)], radius=r * self.s, fill=col(fill))
        else:
            self.d.rectangle([self.P(x0, y0), self.P(x1, y1)], fill=col(fill))

    def circle(self, cx, cy, r, fill):
        self.d.ellipse([self.P(cx - r, cy - r), self.P(cx + r, cy + r)], fill=col(fill))

    def ring(self, cx, cy, r_out, r_in, fill, inner_fill):
        self.circle(cx, cy, r_out, fill)
        self.circle(cx, cy, r_in, inner_fill)

    def line(self, pts, fill, width_mm, round_caps=True):
        self.d.line([self.P(x, y) for x, y in pts], fill=col(fill), width=max(1, int(width_mm * self.s)), joint="curve")
        if round_caps:
            for x, y in (pts[0], pts[-1]):
                self.circle(x, y, width_mm / 2.0, fill)

    def arc(self, cx, cy, r, a0, a1, fill, width_mm):
        """Arc centred (cx, cy) radius r (mm, to the stroke centre), angles in degrees (0 = +x, clockwise on screen)."""
        bb = [self.P(cx - r - width_mm / 2, cy - r - width_mm / 2), self.P(cx + r + width_mm / 2, cy + r + width_mm / 2)]
        self.d.arc(bb, a0, a1, fill=col(fill), width=max(1, int(width_mm * self.s)))

    def text(self, cx, cy, txt, cap_mm, fill, weight=700, max_w_mm=None, narrow=1.0, anchor="mm"):
        """Draw text centred on (cx, cy) with capital height cap_mm; squeeze horizontally to fit max_w_mm."""
        if not txt:
            return 0.0
        px = cap_mm * self.s / 0.70          # Overpass cap height ~0.70 em
        f = font(px, weight)
        l, t, r, b = self.d.textbbox((0, 0), txt, font=f, anchor="ls")
        tw, th = r - l, b - t
        sx = narrow
        if max_w_mm is not None and tw * sx > max_w_mm * self.s:
            sx = max_w_mm * self.s / max(1, tw)
        tmp = Image.new("L", (int(tw + 8), int(th + 8)), 0)
        ImageDraw.Draw(tmp).text((4 - l, 4 - t), txt, font=f, fill=255, anchor="ls")
        if abs(sx - 1.0) > 1e-3:
            tmp = tmp.resize((max(1, int(tmp.width * sx)), tmp.height), Image.LANCZOS)
        # vertical centring on the cap height (baseline at cy + cap/2)
        cap_px = cap_mm * self.s
        base_y = cy * self.s + cap_px / 2.0
        top_y = base_y - (0 - t) - 4          # tmp's baseline sits at 4 - t
        if anchor == "lm":
            x0 = cx * self.s
        elif anchor == "rm":
            x0 = cx * self.s - tmp.width
        else:
            x0 = cx * self.s - tmp.width / 2.0
        solid = Image.new("RGBA", tmp.size, col(fill))
        self.img.paste(solid, (int(round(x0)), int(round(top_y))), tmp)
        return tmp.width / self.s

    def text_width(self, txt, cap_mm, weight=700, narrow=1.0):
        f = font(cap_mm * self.s / 0.70, weight)
        l, t, r, b = self.d.textbbox((0, 0), txt, font=f, anchor="ls")
        return (r - l) * narrow / self.s

    def finish(self):
        return self.img.resize(self.out_px, Image.LANCZOS)


def col(c):
    if isinstance(c, str):
        c = C.get(c, (255, 0, 255))
    return tuple(c) + ((255,) if len(c) == 3 else ())


# ------------------------------------------------------------------------------------------ plate outlines
def plate_rect(f, bg, border=None, border_mm=0.0, r_mm=None):
    r = r_mm if r_mm is not None else min(f.w, f.h) * 0.06
    if border:
        f.rect(0, 0, f.w, f.h, border, r)
        b = border_mm
        f.rect(b, b, f.w - b, f.h - b, bg, max(0.0, r - b))
    else:
        f.rect(0, 0, f.w, f.h, bg, r)


def diamond_pts(f, inset=0.0):
    cx, cy = f.w / 2, f.h / 2
    hx, hy = f.w / 2 - inset * math.sqrt(2), f.h / 2 - inset * math.sqrt(2)
    return [(cx, cy - hy), (cx + hx, cy), (cx, cy + hy), (cx - hx, cy)]


def rounded_poly(f, pts, fill, r_mm):
    """Polygon with rounded corners: fill polygon, then circles at vertices offset inward (approximation)."""
    f.poly(pts, fill)


def plate_diamond(f, bg="yellow", border="black"):
    """Warning diamond: the face texture covers the diamond's bounding square (w = h = side * sqrt 2)."""
    s = f.w / math.sqrt(2)
    f.poly(diamond_pts(f), border)
    bw = s * 0.022
    f.poly(diamond_pts(f, s * 0.035 + bw), bg)
    # NZ warning signs: black border inset from a narrow yellow edge
    f.poly(diamond_pts(f, s * 0.035), border)
    f.poly(diamond_pts(f, s * 0.035 + bw), bg)
    edge = diamond_pts(f, 0.0)
    return edge


def warning_diamond_base(f, bg="yellow"):
    cx, cy = f.w / 2, f.h / 2
    s = f.w / math.sqrt(2)
    f.poly(diamond_pts(f), bg)                      # yellow edge
    f.poly(diamond_pts(f, s * 0.030), "black")      # black border band
    f.poly(diamond_pts(f, s * 0.030 + s * 0.028), bg)
    return cx, cy, s


# ------------------------------------------------------------------------------------------ pictograms
def arrow_path(f, pts, w, fill, head_len, head_w):
    """Stroke a polyline of width w ending in a triangular arrow head."""
    (x0, y0), (x1, y1) = pts[-2], pts[-1]
    dx, dy = x1 - x0, y1 - y0
    l = math.hypot(dx, dy) or 1.0
    ux, uy = dx / l, dy / l
    bx, by = x1 - ux * head_len, y1 - uy * head_len
    f.line(pts[:-1] + [(bx + ux * w * 0.3, by + uy * w * 0.3)], fill, w, round_caps=False)
    f.poly([(x1, y1), (bx - uy * head_w / 2, by + ux * head_w / 2), (bx + uy * head_w / 2, by - ux * head_w / 2)], fill)


def arc_points(cx, cy, r, a0, a1, n=24):
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)), cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def picto_curve(f, cx, cy, s, direction="right", severity=1):
    """PW-? curve: vertical stem bending left/right with arrow head. severity 1 = 15-90 deg, 2 = sharp (~90)."""
    sg = 1 if direction == "right" else -1
    w = s * 0.085
    x = cx - sg * s * 0.10
    if severity >= 2:
        pts = [(x, cy + s * 0.30), (x, cy - s * 0.02)] + [(x + sg * (s * 0.16 - s * 0.16 * math.cos(math.radians(a))), cy - s * 0.02 - s * 0.16 * math.sin(math.radians(a))) for a in range(10, 91, 10)]
        pts.append((x + sg * s * 0.36, pts[-1][1]))
    else:
        pts = [(x, cy + s * 0.30), (x, cy + s * 0.04)] + [(x + sg * (s * 0.42 - s * 0.42 * math.cos(math.radians(a))), cy + s * 0.04 - s * 0.42 * math.sin(math.radians(a))) for a in range(6, 50, 6)]
    arrow_path(f, pts, w, "black", s * 0.17, s * 0.24)


def picto_reverse(f, cx, cy, s, direction="right"):
    sg = 1 if direction == "right" else -1
    w = s * 0.08
    pts = [(cx - sg * s * 0.08, cy + s * 0.32), (cx - sg * s * 0.08, cy + s * 0.18)]
    for a in range(0, 181, 15):
        t = a / 180.0
        pts.append((cx - sg * s * 0.08 + sg * s * 0.18 * math.sin(math.radians(a)) * 1.0, cy + s * 0.18 - t * s * 0.34))
    pts.append((cx - sg * s * 0.08, cy - s * 0.30))
    arrow_path(f, pts, w, "black", s * 0.15, s * 0.22)


def picto_tjunction(f, cx, cy, s, kind="cross"):
    w = s * 0.11
    if kind == "cross":
        f.rect(cx - w / 2, cy - s * 0.32, cx + w / 2, cy + s * 0.32, "black")
        f.rect(cx - s * 0.28, cy - w / 2, cx + s * 0.28, cy + w / 2, "black")
    elif kind == "tee":
        f.rect(cx - w / 2, cy - s * 0.05, cx + w / 2, cy + s * 0.32, "black")
        f.rect(cx - s * 0.30, cy - s * 0.15 - w / 2, cx + s * 0.30, cy - s * 0.15 + w / 2, "black")
    elif kind in ("side_left", "side_right"):
        sg = -1 if kind == "side_left" else 1
        f.rect(cx - w / 2, cy - s * 0.32, cx + w / 2, cy + s * 0.32, "black")
        f.rect(min(cx, cx + sg * s * 0.28), cy - s * 0.08 - w * 0.4, max(cx, cx + sg * s * 0.28), cy - s * 0.08 + w * 0.4, "black")


def picto_priority_cross(f, cx, cy, s):
    """Crossroads with priority: thick through-road, thin side road."""
    f.rect(cx - s * 0.06, cy - s * 0.32, cx + s * 0.06, cy + s * 0.32, "black")
    f.rect(cx - s * 0.28, cy - s * 0.035, cx + s * 0.28, cy + s * 0.035, "black")


def picto_roundabout(f, cx, cy, s, color="black", clockwise=True):
    """Three arrows circulating clockwise (left-hand traffic)."""
    r = s * 0.22
    w = s * 0.07
    for k in range(3):
        a0 = -90 + k * 120 + 18
        a1 = a0 + 78
        pts = arc_points(cx, cy, r, a0, a1, 12)
        if not clockwise:
            pts = list(reversed(pts))
        arrow_path(f, pts, w, color, s * 0.11, s * 0.16)


def person(f, x, y, h, fill="black", walking=True, child=False):
    """Simple walking figure, feet at (x, y), height h (mm)."""
    head_r = h * (0.10 if not child else 0.12)
    f.circle(x + h * 0.04, y - h + head_r, head_r, fill)
    w = h * 0.13
    hip = (x, y - h * 0.45)
    neck = (x + h * 0.03, y - h + head_r * 2.4)
    f.line([neck, hip], fill, w)
    f.line([hip, (x + h * 0.16, y - h * 0.22), (x + h * 0.20, y)], fill, w * 0.85)
    f.line([hip, (x - h * 0.10, y - h * 0.22), (x - h * 0.22, y - h * 0.02)], fill, w * 0.85)
    f.line([(neck[0], neck[1] + h * 0.06), (x + h * 0.20, y - h * 0.50)], fill, w * 0.7)
    f.line([(neck[0], neck[1] + h * 0.06), (x - h * 0.16, y - h * 0.48)], fill, w * 0.7)


def picto_pedestrian(f, cx, cy, s):
    person(f, cx, cy + s * 0.30, s * 0.60)


def picto_children(f, cx, cy, s):
    person(f, cx - s * 0.12, cy + s * 0.30, s * 0.55)
    person(f, cx + s * 0.15, cy + s * 0.30, s * 0.42, child=True)


def picto_cyclist(f, cx, cy, s):
    r = s * 0.12
    w = s * 0.03
    f.arc(cx - s * 0.18, cy + s * 0.16, r, 0, 360, "black", w)
    f.arc(cx + s * 0.18, cy + s * 0.16, r, 0, 360, "black", w)
    f.line([(cx - s * 0.18, cy + s * 0.16), (cx - s * 0.02, cy + s * 0.16), (cx + s * 0.10, cy - s * 0.02), (cx - s * 0.10, cy - s * 0.02), (cx - s * 0.18, cy + s * 0.16)], "black", w)
    f.line([(cx + s * 0.10, cy - s * 0.02), (cx + s * 0.18, cy + s * 0.16)], "black", w)
    f.circle(cx + s * 0.02, cy - s * 0.30, s * 0.055, "black")
    f.line([(cx + s * 0.0, cy - s * 0.22), (cx - s * 0.06, cy - s * 0.05), (cx + s * 0.06, cy + s * 0.05)], "black", s * 0.06)
    f.line([(cx + s * 0.0, cy - s * 0.18), (cx + s * 0.10, cy - s * 0.06)], "black", s * 0.04)


def picto_hump(f, cx, cy, s):
    f.rect(cx - s * 0.32, cy + s * 0.10, cx + s * 0.32, cy + s * 0.16, "black")
    pts = [(cx - s * 0.22, cy + s * 0.11)] + [(cx + s * 0.20 * math.cos(math.radians(a)) * -1.1, cy + s * 0.11 - s * 0.16 * math.sin(math.radians(a))) for a in range(0, 181, 10)] + [(cx + s * 0.22, cy + s * 0.11)]
    f.poly(pts, "black")


def picto_animal(f, cx, cy, s, kind="cattle"):
    """Side-on quadruped silhouette (cattle/sheep/horse)."""
    bw, bh = s * 0.46, s * 0.20
    by = cy - s * 0.02
    if kind == "sheep":
        bw, bh = s * 0.40, s * 0.22
    f.rect(cx - bw / 2, by - bh / 2, cx + bw / 2, by + bh / 2, "black", r=bh * 0.35)
    leg_w = s * 0.045
    for lx in (cx - bw / 2 + leg_w, cx - bw / 2 + leg_w * 2.4, cx + bw / 2 - leg_w * 2.4, cx + bw / 2 - leg_w):
        f.rect(lx - leg_w / 2, by, lx + leg_w / 2, by + s * 0.26, "black")
    hx = cx + bw / 2
    if kind == "horse":
        f.poly([(hx - s * 0.04, by - bh / 2), (hx + s * 0.08, by - s * 0.26), (hx + s * 0.18, by - s * 0.16), (hx + s * 0.14, by - s * 0.12), (hx + s * 0.06, by - s * 0.15), (hx + s * 0.02, by + s * 0.02)], "black")
    else:
        f.rect(hx - s * 0.02, by - bh / 2 - s * 0.06, hx + s * 0.12, by - bh / 2 + s * 0.08, "black", r=s * 0.03)
        if kind == "cattle":
            f.line([(hx + s * 0.01, by - bh / 2 - s * 0.05), (hx - s * 0.03, by - bh / 2 - s * 0.12)], "black", s * 0.025)
    f.line([(cx - bw / 2, by - bh * 0.3), (cx - bw / 2 - s * 0.06, by + s * 0.10)], "black", s * 0.03)


def picto_slippery(f, cx, cy, s):
    # car with skid marks
    f.rect(cx - s * 0.16, cy - s * 0.20, cx + s * 0.16, cy - s * 0.04, "black", r=s * 0.04)
    f.rect(cx - s * 0.10, cy - s * 0.28, cx + s * 0.08, cy - s * 0.18, "black", r=s * 0.03)
    for sg in (-1, 1):
        pts = [(cx + sg * s * 0.10 + s * 0.07 * math.sin(t * 2.2), cy - s * 0.02 + t * s * 0.11) for t in [i * 0.25 for i in range(13)]]
        f.line(pts, "black", s * 0.035)


def picto_rocks(f, cx, cy, s):
    f.poly([(cx - s * 0.32, cy + s * 0.30), (cx - s * 0.32, cy - s * 0.30), (cx - s * 0.10, cy + s * 0.30)], "black")
    for (dx, dy, r) in ((0.05, -0.12, 0.06), (0.14, 0.05, 0.05), (0.06, 0.20, 0.07), (0.22, 0.24, 0.045)):
        f.circle(cx + dx * s, cy + dy * s, r * s, "black")


def picto_narrows(f, cx, cy, s, both=True, side="right"):
    w = s * 0.075
    for sg in (-1, 1):
        if not both and ((sg == 1) != (side == "right")):
            f.line([(cx + sg * s * 0.17, cy + s * 0.32), (cx + sg * s * 0.17, cy - s * 0.32)], "black", w, False)
            continue
        f.line([(cx + sg * s * 0.20, cy + s * 0.32), (cx + sg * s * 0.20, cy + s * 0.05), (cx + sg * s * 0.09, cy - s * 0.10), (cx + sg * s * 0.09, cy - s * 0.32)], "black", w, False)


def picto_narrow_bridge(f, cx, cy, s):
    w = s * 0.07
    for sg in (-1, 1):
        f.line([(cx + sg * s * 0.28, cy + s * 0.30), (cx + sg * s * 0.12, cy + s * 0.14), (cx + sg * s * 0.12, cy - s * 0.14), (cx + sg * s * 0.28, cy - s * 0.30)], "black", w)


def picto_one_lane_bridge(f, cx, cy, s):
    """PW 'one lane bridge' style: narrow bridge outline with up and down arrows."""
    picto_narrow_bridge(f, cx, cy, s)
    arrow_path(f, [(cx - s * 0.045, cy + s * 0.17), (cx - s * 0.045, cy - s * 0.17)], s * 0.035, "black", s * 0.07, s * 0.08)
    arrow_path(f, [(cx + s * 0.045, cy - s * 0.17), (cx + s * 0.045, cy + s * 0.17)], s * 0.035, "black", s * 0.07, s * 0.08)


def picto_steep(f, cx, cy, s):
    f.poly([(cx - s * 0.30, cy - s * 0.18), (cx + s * 0.30, cy + s * 0.18), (cx - s * 0.30, cy + s * 0.18)], "black")
    f.text(cx - s * 0.11, cy + s * 0.06, "1:8", s * 0.10, "yellow", narrow=0.85)


def picto_two_way(f, cx, cy, s):
    arrow_path(f, [(cx - s * 0.10, cy + s * 0.30), (cx - s * 0.10, cy - s * 0.30)], s * 0.07, "black", s * 0.13, s * 0.19)
    arrow_path(f, [(cx + s * 0.10, cy - s * 0.30), (cx + s * 0.10, cy + s * 0.30)], s * 0.07, "black", s * 0.13, s * 0.19)


def picto_merge(f, cx, cy, s, diverge=False):
    w = s * 0.08
    if diverge:
        f.line([(cx, cy + s * 0.32), (cx, cy - s * 0.30)], "black", w, False)
        f.line([(cx, cy + s * 0.05), (cx + s * 0.22, cy - s * 0.25)], "black", w * 0.8)
    else:
        f.line([(cx, cy + s * 0.32), (cx, cy - s * 0.30)], "black", w, False)
        f.line([(cx + s * 0.24, cy + s * 0.30), (cx, cy - s * 0.02)], "black", w * 0.8)


def picto_aircraft(f, cx, cy, s):
    f.rect(cx - s * 0.04, cy - s * 0.32, cx + s * 0.04, cy + s * 0.30, "black", r=s * 0.04)
    f.poly([(cx, cy - s * 0.08), (cx + s * 0.32, cy + s * 0.06), (cx + s * 0.32, cy + s * 0.11), (cx, cy + s * 0.04), (cx - s * 0.32, cy + s * 0.11), (cx - s * 0.32, cy + s * 0.06)], "black")
    f.poly([(cx, cy + s * 0.20), (cx + s * 0.12, cy + s * 0.29), (cx - s * 0.12, cy + s * 0.29)], "black")


def picto_truck(f, cx, cy, s):
    f.rect(cx - s * 0.30, cy - s * 0.16, cx + s * 0.10, cy + s * 0.10, "black")
    f.rect(cx + s * 0.12, cy - s * 0.06, cx + s * 0.30, cy + s * 0.10, "black", r=s * 0.03)
    for wx in (-0.20, 0.0, 0.22):
        f.circle(cx + wx * s, cy + s * 0.14, s * 0.06, "black")


def picto_give_way_symbol(f, cx, cy, s, small=False):
    """Inverted red-bordered triangle as a symbol on another sign."""
    hw = s * (0.20 if small else 0.27)
    h = hw * math.sqrt(3)
    pts = [(cx - hw, cy - h / 3), (cx + hw, cy - h / 3), (cx, cy + 2 * h / 3)]
    f.poly(pts, "red")
    k = 0.58
    f.poly([(cx + (x - cx) * k, cy + (y - cy) * k) for x, y in pts], "white")


def picto_traffic_lights(f, cx, cy, s):
    f.rect(cx - s * 0.11, cy - s * 0.33, cx + s * 0.11, cy + s * 0.33, "black", r=s * 0.04)
    for k, c in enumerate(("red", "yellow", "green")):
        f.circle(cx, cy - s * 0.21 + k * s * 0.21, s * 0.075, c if c != "yellow" else (250, 170, 0))


def picto_cattle_stop(f, cx, cy, s):
    for k in range(5):
        f.rect(cx - s * 0.30, cy - s * 0.20 + k * s * 0.10, cx + s * 0.30, cy - s * 0.16 + k * s * 0.10, "black")


def picto_winding(f, cx, cy, s):
    pts = [(cx + s * 0.13 * math.sin(t * math.pi * 1.5), cy + s * 0.30 - t * s * 0.56) for t in [i / 24.0 for i in range(25)]]
    arrow_path(f, pts, s * 0.07, "black", s * 0.13, s * 0.19)


def picto_queue(f, cx, cy, s):
    for k in range(3):
        y = cy + s * 0.22 - k * s * 0.20
        f.rect(cx - s * 0.13, y - s * 0.07, cx + s * 0.13, y + s * 0.05, "black", r=s * 0.03)


# ------------------------------------------------------------------------------------------ face builders
def face_speed(w, h, num, ring="red"):
    f = Face(w, h)
    d = min(w, h)
    cx, cy = w / 2, h / 2
    f.circle(cx, cy, d / 2, "white")
    f.ring(cx, cy, d / 2 - d * 0.012, d / 2 - d * 0.012 - d * 0.10, ring, "white")
    txt = str(num)
    cap = d * (0.40 if len(txt) <= 2 else 0.33)
    f.text(cx, cy, txt, cap, "black", weight=760, max_w_mm=d * 0.66, narrow=0.86)
    return f.finish()


def face_threshold(w, h, num, words):
    """Gateway speed-threshold board: speed roundel on a coloured backing board with the place name."""
    f = Face(w, h)
    plate_rect(f, "green", "white", w * 0.012)
    d = min(w * 0.80, h * 0.62)
    cx, cy = w / 2, h * 0.06 + d / 2
    f.circle(cx, cy, d / 2, "white")
    f.ring(cx, cy, d / 2 - d * 0.03, d / 2 - d * 0.03 - d * 0.10, "red", "white")
    f.text(cx, cy, str(num), d * 0.40, "black", weight=760, max_w_mm=d * 0.66, narrow=0.86)
    lines = [x for x in words if x][:2]
    ty = cy + d / 2 + (h - cy - d / 2) / (len(lines) + 1)
    for i, ln in enumerate(lines):
        f.text(w / 2, ty + i * (h - cy - d / 2) / (len(lines) + 1), ln, min(w * 0.10, (h - d) * 0.16), "white", weight=650, max_w_mm=w * 0.86)
    return f.finish()


def face_stop(w, h):
    f = Face(w, h)
    d = min(w, h)
    cx, cy = w / 2, h / 2

    def oct_pts(r):
        return [(cx + r * math.cos(math.radians(22.5 + 45 * k)), cy + r * math.sin(math.radians(22.5 + 45 * k))) for k in range(8)]
    R = d / 2 / math.cos(math.radians(22.5))
    f.poly(oct_pts(R), "white")
    f.poly(oct_pts(R - d * 0.025 / math.cos(math.radians(22.5))), "red")
    f.text(cx, cy, "STOP", d * 0.27, "white", weight=760, max_w_mm=d * 0.78)
    return f.finish()


def tri_down_pts(w, h, inset=0.0):
    # inverted equilateral triangle filling width w; h = w * sqrt3 / 2
    cx = w / 2
    top = 0.0
    side = w
    hh = side * math.sqrt(3) / 2
    pts = [(0, top), (w, top), (cx, top + hh)]
    if inset:
        g = (cx, top + hh / 3)
        k = 1 - inset / (hh / 3)
        pts = [(g[0] + (x - g[0]) * k, g[1] + (y - g[1]) * k) for x, y in pts]
    return pts


def face_give_way(w, h=None, text=True):
    hh = w * math.sqrt(3) / 2
    f = Face(w, hh)
    f.poly(tri_down_pts(w, hh), "red")
    f.poly(tri_down_pts(w, hh, inset=w * 0.075), "white")
    if text:
        f.text(w / 2, hh * 0.25, "GIVE", w * 0.145, "red", weight=760, max_w_mm=w * 0.44)
        f.text(w / 2, hh * 0.43, "WAY", w * 0.116, "red", weight=760, max_w_mm=w * 0.30)
    return f.finish()


def face_give_way_roundabout(w):
    """R2-3: give-way triangle carrying the black clockwise three-arrow roundabout symbol."""
    hh = w * math.sqrt(3) / 2
    f = Face(w, hh)
    f.poly(tri_down_pts(w, hh), "red")
    f.poly(tri_down_pts(w, hh, inset=w * 0.075), "white")
    picto_roundabout(f, w / 2, hh * 0.36, w * 0.66)
    return f.finish()


def face_warning(w, h, picto, extra=None, bg="yellow"):
    f = Face(w * math.sqrt(2), h * math.sqrt(2))
    cx, cy, s = warning_diamond_base(f, bg)
    s_box = s * 0.95
    picto(f, cx, cy, s_box) if extra is None else picto(f, cx, cy, s_box, **extra)
    return f.finish()


def face_warning_text(w, h, lines, bg="yellow"):
    f = Face(w * math.sqrt(2), h * math.sqrt(2))
    cx, cy, s = warning_diamond_base(f, bg)
    lines = [l for l in lines if l][:3]
    n = len(lines)
    cap = s * (0.15 if n <= 1 else (0.12 if n == 2 else 0.095))
    for i, ln in enumerate(lines):
        y = cy + (i - (n - 1) / 2) * cap * 1.55
        f.text(cx, y, ln, cap, "black", weight=760, max_w_mm=s * (0.88 - abs(i - (n - 1) / 2) * 0.25))
    return f.finish()


def face_text_plate(w, h, lines, bg, fg, border=True, weight=700, r_mm=None, arrow=None, cap_max=None):
    f = Face(w, h)
    bw = min(w, h) * 0.035 if border else 0.0
    plate_rect(f, bg, fg if border else None, bw, r_mm=r_mm)
    if border:
        # inner border line like NZ guide/regulatory plates: fg line inset from the edge
        inner = bw * 1.6
        f.rect(inner, inner, w - inner, h - inner, fg, r=max(0.0, min(w, h) * 0.05))
        f.rect(inner + bw, inner + bw, w - inner - bw, h - inner - bw, bg, r=max(0.0, min(w, h) * 0.05 - bw))
    lines = [l for l in lines if l and l.strip()][:5]
    if not lines:
        return f.finish()
    margin = bw * 3.2 + min(w, h) * 0.05
    # avoid squeezing letters below ~78 % width: re-wrap into more, shorter lines when the plate allows
    words = " ".join(lines).split()
    for n_try in range(len(lines), min(5, len(words)) + 1):
        if n_try > len(lines):
            per = math.ceil(len(words) / n_try)
            cand = [" ".join(words[i:i + per]) for i in range(0, len(words), per)]
        else:
            cand = lines
        cap_t = (h - 2 * margin) / (len(cand) * 1.45 - 0.45)
        if cap_max:
            cap_t = min(cap_t, cap_max)
        need = max(f.text_width(c, cap_t, weight) for c in cand)
        if need * 0.78 <= (w - 2 * margin) or n_try == min(5, len(words)):
            lines = cand
            break
    n = len(lines)
    avail_w = w - 2 * margin
    arrow_w = 0.0
    if arrow:
        arrow_w = min(h * 0.6, w * 0.22)
        avail_w -= arrow_w * 1.1
    cap = (h - 2 * margin) / (n * 1.45 - 0.45)
    if cap_max:
        cap = min(cap, cap_max)
    for i, ln in enumerate(lines):
        y = h / 2 + (i - (n - 1) / 2) * cap * 1.45
        x = w / 2 - (arrow_w * 0.55 if arrow == "right" else (-arrow_w * 0.55 if arrow == "left" else 0.0))
        f.text(x, y, ln, cap, fg, weight=weight, max_w_mm=avail_w)
    if arrow in ("left", "right"):
        sg = 1 if arrow == "right" else -1
        ax = w - margin - arrow_w / 2 if arrow == "right" else margin + arrow_w / 2
        arrow_path(f, [(ax - sg * arrow_w * 0.45, h / 2), (ax + sg * arrow_w * 0.45, h / 2)], arrow_w * 0.16, fg, arrow_w * 0.42, arrow_w * 0.55)
    return f.finish()


def face_blade(w, h, name, bg="blue", fg="white"):
    """Street-name blade (QLDC: white mixed-case on blue, white border)."""
    f = Face(w, h)
    plate_rect(f, bg, r_mm=h * 0.10)
    b = h * 0.05
    f.rect(b, b, w - b, h - b, fg, r=h * 0.08)
    f.rect(b * 1.9, b * 1.9, w - b * 1.9, h - b * 1.9, bg, r=h * 0.06)
    f.text(w / 2, h / 2, name, h * 0.42, fg, weight=640, max_w_mm=w - h * 0.5)
    return f.finish()


def face_chevron(w, h, n, direction="right", bg="yellow", fg="black"):
    """Chevron alignment marker / board: n black chevrons on yellow pointing in the direction of the curve."""
    f = Face(w, h)
    plate_rect(f, bg, r_mm=min(w, h) * 0.03)
    cw = w / max(1, n)
    for k in range(n):
        x0 = k * cw
        t = cw * 0.34
        if direction == "right":
            pts = [(x0 + cw * 0.18, h * 0.10), (x0 + cw * 0.18 + t, h * 0.10), (x0 + cw * 0.82, h / 2), (x0 + cw * 0.18 + t, h * 0.90), (x0 + cw * 0.18, h * 0.90), (x0 + cw * 0.82 - t, h / 2)]
        else:
            pts = [(x0 + cw * 0.82, h * 0.10), (x0 + cw * 0.82 - t, h * 0.10), (x0 + cw * 0.18, h / 2), (x0 + cw * 0.82 - t, h * 0.90), (x0 + cw * 0.82, h * 0.90), (x0 + cw * 0.18 + t, h / 2)]
        f.poly(pts, fg)
    return f.finish()


def face_chevron_split(w, h, n, bg="yellow", fg="black"):
    """<<>> board at a T junction head: left half points left, right half points right."""
    left = face_chevron(w / 2, h, max(1, n // 2), "left", bg, fg)
    right = face_chevron(w / 2, h, max(1, n // 2), "right", bg, fg)
    img = Image.new("RGBA", (left.width + right.width, max(left.height, right.height)))
    img.paste(left, (0, 0))
    img.paste(right, (left.width, 0))
    return img


def face_advisory(w, h, speed, bg="yellow"):
    f = Face(w, h)
    plate_rect(f, bg, "black", min(w, h) * 0.03)
    f.rect(min(w, h) * 0.06, min(w, h) * 0.06, w - min(w, h) * 0.06, h - min(w, h) * 0.06, bg, r=min(w, h) * 0.04)
    f.text(w / 2, h * 0.40, str(speed), h * 0.42, "black", weight=760, max_w_mm=w * 0.8, narrow=0.88)
    f.text(w / 2, h * 0.80, "km/h", h * 0.14, "black", weight=650, max_w_mm=w * 0.6)
    return f.finish()


def face_keep_left(w, h, twin=False):
    """Keep left: white disc with blue/black? NZ R3-? : white arrow pointing down-left on a blue disc."""
    f = Face(w, h)
    discs = [(w / 2, h * 0.25, min(w, h / 2) / 2), (w / 2, h * 0.75, min(w, h / 2) / 2)] if twin else [(w / 2, h / 2, min(w, h) / 2)]
    for cx, cy, r in discs:
        f.circle(cx, cy, r, "white")
        f.circle(cx, cy, r * 0.93, "blue")
        a = r * 0.55
        arrow_path(f, [(cx + a * 0.55, cy - a * 0.55), (cx - a * 0.55, cy + a * 0.55)], r * 0.20, "white", r * 0.42, r * 0.62)
    return f.finish()


def face_no_entry(w, h):
    f = Face(w, h)
    d = min(w, h)
    f.circle(w / 2, h / 2, d / 2, "white")
    f.circle(w / 2, h / 2, d / 2 * 0.96, "red")
    f.rect(w / 2 - d * 0.34, h / 2 - d * 0.085, w / 2 + d * 0.34, h / 2 + d * 0.085, "white")
    return f.finish()


def face_one_way(w, h, direction="right"):
    """NZ ONE WAY: black rectangle, white arrow with 'ONE WAY' in black inside the arrow shaft."""
    f = Face(w, h)
    plate_rect(f, "black", "white", min(w, h) * 0.02)
    sg = 1 if direction == "right" else -1
    shaft_h = h * 0.46
    x0, x1 = w * 0.07, w * 0.72
    if sg < 0:
        x0, x1 = w - x1, w - x0
    f.rect(x0, h / 2 - shaft_h / 2, x1, h / 2 + shaft_h / 2, "white")
    tip = w * 0.95 if sg > 0 else w * 0.05
    base = x1 if sg > 0 else x0
    f.poly([(base, h * 0.10), (tip, h / 2), (base, h * 0.90)], "white")
    f.text((x0 + x1) / 2, h / 2, "ONE WAY", shaft_h * 0.62, "black", weight=760, max_w_mm=(x1 - x0) * 0.92)
    return f.finish()


def face_turn_ban(w, h, kind):
    """No left / right / U turn: white disc, red ring and bar over a black arrow."""
    f = Face(w, h)
    d = min(w, h)
    cx, cy = w / 2, h / 2
    f.circle(cx, cy, d / 2, "white")
    f.ring(cx, cy, d / 2 * 0.98, d / 2 * 0.98 - d * 0.10, "red", "white")
    a = d * 0.24
    if kind == "left":
        arrow_path(f, [(cx + a * 0.3, cy + a), (cx + a * 0.3, cy - a * 0.1), (cx - a * 0.9, cy - a * 0.1)], d * 0.07, "black", d * 0.12, d * 0.17)
    elif kind == "right":
        arrow_path(f, [(cx - a * 0.3, cy + a), (cx - a * 0.3, cy - a * 0.1), (cx + a * 0.9, cy - a * 0.1)], d * 0.07, "black", d * 0.12, d * 0.17)
    else:
        pts = [(cx + a * 0.45, cy + a)] + arc_points(cx, cy - a * 0.15, a * 0.45, 0, -180, 12) + [(cx - a * 0.45, cy + a * 0.6)]
        arrow_path(f, pts, d * 0.07, "black", d * 0.12, d * 0.17)
    f.line([(cx - d * 0.31, cy - d * 0.31), (cx + d * 0.31, cy + d * 0.31)], "red", d * 0.09, round_caps=False)
    return f.finish()


def face_turn_mandatory(w, h, kind):
    """Turn left / right (mandatory): white arrow on a blue disc? NZ uses black arrow on white disc with red ring
    for prohibitions; mandatory turns are white arrows on blue discs."""
    f = Face(w, h)
    d = min(w, h)
    cx, cy = w / 2, h / 2
    f.circle(cx, cy, d / 2, "white")
    f.circle(cx, cy, d / 2 * 0.95, "blue")
    a = d * 0.24
    sg = -1 if kind == "left" else 1
    arrow_path(f, [(cx - sg * a * 0.3, cy + a), (cx - sg * a * 0.3, cy - a * 0.1), (cx + sg * a * 0.9, cy - a * 0.1)], d * 0.08, "white", d * 0.14, d * 0.19)
    return f.finish()


def face_roundabout_plate(w, h):
    """Supplementary plate under GIVE WAY at a roundabout: white plate, black clockwise roundabout symbol."""
    f = Face(w, h)
    plate_rect(f, "white", "black", min(w, h) * 0.025)
    f.rect(min(w, h) * 0.05, min(w, h) * 0.05, w - min(w, h) * 0.05, h - min(w, h) * 0.05, "white", r=min(w, h) * 0.04)
    picto_roundabout(f, w / 2, h / 2, min(w, h) * 1.05)
    return f.finish()


def face_one_lane_priority(w, h):
    """One-lane bridge, you have priority: blue rectangle, large white arrow up, small red arrow down."""
    f = Face(w, h)
    plate_rect(f, "blue", "white", min(w, h) * 0.025)
    f.rect(min(w, h) * 0.05, min(w, h) * 0.05, w - min(w, h) * 0.05, h - min(w, h) * 0.05, "blue", r=min(w, h) * 0.04)
    arrow_path(f, [(w * 0.36, h * 0.86), (w * 0.36, h * 0.12)], w * 0.12, "white", h * 0.22, w * 0.34)
    arrow_path(f, [(w * 0.68, h * 0.16), (w * 0.68, h * 0.80)], w * 0.07, "red", h * 0.14, w * 0.20)
    return f.finish()


def face_one_lane_giveway(w, h):
    """One-lane bridge, give way to oncoming: white plate, red border, large red arrow down (oncoming),
    small black arrow up (you), with the give-way triangle symbol."""
    f = Face(w, h)
    plate_rect(f, "white", "red", min(w, h) * 0.06)
    picto_give_way_symbol(f, w * 0.5, h * 0.20, w * 0.36)
    arrow_path(f, [(w * 0.34, h * 0.90), (w * 0.34, h * 0.42)], w * 0.07, "black", h * 0.12, w * 0.20)
    arrow_path(f, [(w * 0.64, h * 0.38), (w * 0.64, h * 0.92)], w * 0.12, "red", h * 0.17, w * 0.32)
    return f.finish()


def face_route_shield(w, h, num):
    """State highway route marker: red shield with white border and white numerals."""
    f = Face(w, h)

    def shield(inset):
        pts = [(inset, inset), (w - inset, inset), (w - inset, h * 0.55)]
        for a in range(0, 91, 10):
            t = math.radians(a)
            pts.append((w / 2 + (w / 2 - inset) * math.cos(t), h * 0.55 + (h * 0.45 - inset) * math.sin(t)))
        for a in range(90, 181, 10):
            t = math.radians(a)
            pts.append((w / 2 + (w / 2 - inset) * math.cos(t), h * 0.55 + (h * 0.45 - inset) * math.sin(t)))
        pts.append((inset, h * 0.55))
        return pts
    f.poly(shield(0), "white")
    f.poly(shield(w * 0.05), "red")
    f.text(w / 2, h * 0.47, str(num), h * 0.42, "white", weight=760, max_w_mm=w * 0.78)
    return f.finish()


def face_direction(w, h, lines, bg="green", fg="white", arrows=None, shield=None):
    """Direction / destination sign: mixed-case Series E(M)-style legend with distances right-aligned."""
    f = Face(w, h)
    bw = min(w, h) * 0.02
    plate_rect(f, bg, fg, bw, r_mm=min(w, h) * 0.05)
    f.rect(bw * 2.5, bw * 2.5, w - bw * 2.5, h - bw * 2.5, fg, r=min(w, h) * 0.04)
    f.rect(bw * 3.5, bw * 3.5, w - bw * 3.5, h - bw * 3.5, bg, r=min(w, h) * 0.035)
    lines = [l for l in lines if l][:5]
    n = max(1, len(lines))
    margin = bw * 3.5 + min(w, h) * 0.06
    cap = min((h - 2 * margin) / (n * 1.6 - 0.6), w * 0.12)
    for i, ln in enumerate(lines):
        y = h / 2 + (i - (n - 1) / 2) * cap * 1.6
        name, dist, arrow = ln.get("name", ""), ln.get("dist", ""), ln.get("arrow")
        x0 = margin
        if arrow in ("left", "up_left", "right", "up_right", "up"):
            aw = cap * 1.4
            if arrow in ("left", "up_left"):
                arrow_path(f, [(x0 + aw, y), (x0, y)], cap * 0.28, fg, cap * 0.55, cap * 0.8)
                x0 += aw * 1.35
        right_edge = w - margin
        if arrow in ("right", "up_right"):
            aw = cap * 1.4
            arrow_path(f, [(right_edge - aw, y), (right_edge, y)], cap * 0.28, fg, cap * 0.55, cap * 0.8)
            right_edge -= aw * 1.35
        if dist:
            dw = f.text(right_edge, y, dist, cap, fg, weight=680, anchor="rm")
            right_edge -= dw + cap * 0.8
        f.text(x0, y, name, cap, fg, weight=680, max_w_mm=max(10.0, right_edge - x0), anchor="lm")
    return f.finish()


def face_hazard_board(w, h, kind):
    """Hazard markers: obstruction marker (black plate, two white reflective discs), bridge end marker
    (black plate with white diagonal stripes), delineator."""
    f = Face(w, h)
    if kind == "obstruction":
        plate_rect(f, "black", r_mm=w * 0.12)
        for k in (0.28, 0.72):
            f.circle(w / 2, h * k, w * 0.30, "white")
    elif kind == "bridge_end":
        plate_rect(f, "black", r_mm=w * 0.08)
        step = w * 1.1
        y = -w
        while y < h + w:
            f.poly([(0, y), (w, y - w * 0.8), (w, y - w * 0.8 + w * 0.45), (0, y + w * 0.45)], "white")
            y += step
    elif kind == "belisha":
        f.circle(w / 2, h / 2, min(w, h) / 2, "orange")
    elif kind == "culvert":
        plate_rect(f, "green", r_mm=w * 0.10)
        f.rect(w * 0.12, h * 0.04, w * 0.88, h * 0.20, "white", r=w * 0.08)
    else:
        plate_rect(f, "white", r_mm=w * 0.1)
        f.rect(0, h * 0.06, w, h * 0.20, "red")
    return f.finish()


def face_bus_stop(w, h):
    f = Face(w, h)
    plate_rect(f, "white", "black", min(w, h) * 0.015)
    f.rect(min(w, h) * 0.03, min(w, h) * 0.03, w - min(w, h) * 0.03, h - min(w, h) * 0.03, "white", r=min(w, h) * 0.04)
    d = w * 0.62
    cx, cy = w / 2, h * 0.08 + d / 2
    f.ring(cx, cy, d / 2, d / 2 * 0.80, "red", "white")
    f.line([(cx - d * 0.33, cy - d * 0.33), (cx + d * 0.33, cy + d * 0.33)], "red", d * 0.10, round_caps=False)
    # bus symbol
    by = h * 0.66
    f.rect(w * 0.22, by - h * 0.07, w * 0.78, by + h * 0.05, "black", r=w * 0.03)
    for k in range(4):
        f.rect(w * (0.26 + k * 0.12), by - h * 0.055, w * (0.33 + k * 0.12), by - h * 0.02, "white")
    f.circle(w * 0.33, by + h * 0.055, w * 0.04, "black")
    f.circle(w * 0.67, by + h * 0.055, w * 0.04, "black")
    f.text(w / 2, h * 0.86, "BUS STOP", h * 0.06, "black", weight=760, max_w_mm=w * 0.86)
    return f.finish()


def face_no_stopping(w, h, arrow=None):
    """No stopping: white plate, red-ringed blue? NZ: red ring and red cross on blue disc is 'no stopping';
    here a red ring with a red X on a blue disc above an optional arrow."""
    f = Face(w, h)
    plate_rect(f, "white", "black", min(w, h) * 0.015)
    f.rect(min(w, h) * 0.03, min(w, h) * 0.03, w - min(w, h) * 0.03, h - min(w, h) * 0.03, "white", r=min(w, h) * 0.04)
    d = w * 0.72
    cx, cy = w / 2, h * 0.08 + d / 2
    f.circle(cx, cy, d / 2, "red")
    f.circle(cx, cy, d / 2 * 0.80, "blue")
    f.line([(cx - d * 0.28, cy - d * 0.28), (cx + d * 0.28, cy + d * 0.28)], "red", d * 0.11, round_caps=False)
    f.line([(cx - d * 0.28, cy + d * 0.28), (cx + d * 0.28, cy - d * 0.28)], "red", d * 0.11, round_caps=False)
    ay = h * 0.84
    if arrow == "left":
        arrow_path(f, [(w * 0.82, ay), (w * 0.18, ay)], h * 0.03, "black", w * 0.14, h * 0.09)
    elif arrow == "right":
        arrow_path(f, [(w * 0.18, ay), (w * 0.82, ay)], h * 0.03, "black", w * 0.14, h * 0.09)
    elif arrow == "both":
        arrow_path(f, [(w / 2, ay), (w * 0.14, ay)], h * 0.03, "black", w * 0.13, h * 0.09)
        arrow_path(f, [(w / 2, ay), (w * 0.86, ay)], h * 0.03, "black", w * 0.13, h * 0.09)
    return f.finish()


def face_parking(w, h, bg, fg, lines, arrow=None):
    """Restricted parking (QLDC records white legend on blue): big P with time period, optional arrow."""
    f = Face(w, h)
    plate_rect(f, bg, fg, min(w, h) * 0.02)
    f.rect(min(w, h) * 0.045, min(w, h) * 0.045, w - min(w, h) * 0.045, h - min(w, h) * 0.045, bg, r=min(w, h) * 0.04)
    top = lines[0] if lines else "P"
    rest = lines[1:4]
    f.text(w / 2, h * (0.24 if rest else 0.45), top, min(w * 0.38, h * 0.26), fg, weight=780, max_w_mm=w * 0.86)
    for i, ln in enumerate(rest):
        f.text(w / 2, h * (0.52 + i * 0.14), ln, min(w * 0.10, h * 0.075), fg, weight=700, max_w_mm=w * 0.86)
    if arrow in ("left", "right", "both"):
        ay = h * 0.88
        if arrow in ("left", "both"):
            arrow_path(f, [(w / 2 if arrow == "both" else w * 0.82, ay), (w * 0.16, ay)], h * 0.03, fg, w * 0.13, h * 0.08)
        if arrow in ("right", "both"):
            arrow_path(f, [(w / 2 if arrow == "both" else w * 0.18, ay), (w * 0.84, ay)], h * 0.03, fg, w * 0.13, h * 0.08)
    return f.finish()


def face_school_patrol(w, h):
    return face_warning_text(w, h, ["SCHOOL"])


# ------------------------------------------------------------------------------------------ dispatcher
PICTOS = {
    "curve_r": (picto_curve, {"direction": "right"}), "curve_l": (picto_curve, {"direction": "left"}),
    "sharp_r": (picto_curve, {"direction": "right", "severity": 2}), "sharp_l": (picto_curve, {"direction": "left", "severity": 2}),
    "reverse_r": (picto_reverse, {"direction": "right"}), "reverse_l": (picto_reverse, {"direction": "left"}),
    "winding": (picto_winding, None), "crossroads": (picto_tjunction, {"kind": "cross"}),
    "priority_cross": (picto_priority_cross, None), "tee": (picto_tjunction, {"kind": "tee"}),
    "side_l": (picto_tjunction, {"kind": "side_left"}), "side_r": (picto_tjunction, {"kind": "side_right"}),
    "roundabout": (picto_roundabout, None), "pedestrian": (picto_pedestrian, None), "children": (picto_children, None),
    "cyclist": (picto_cyclist, None), "hump": (picto_hump, None), "cattle": (picto_animal, {"kind": "cattle"}),
    "sheep": (picto_animal, {"kind": "sheep"}), "horse": (picto_animal, {"kind": "horse"}),
    "slippery": (picto_slippery, None), "rocks": (picto_rocks, None), "narrows": (picto_narrows, None),
    "narrows_r": (picto_narrows, {"both": False, "side": "right"}), "narrow_bridge": (picto_narrow_bridge, None),
    "one_lane_bridge": (picto_one_lane_bridge, None), "steep": (picto_steep, None), "two_way": (picto_two_way, None),
    "merge": (picto_merge, None), "diverge": (picto_merge, {"diverge": True}), "aircraft": (picto_aircraft, None),
    "truck": (picto_truck, None), "signals": (picto_traffic_lights, None), "cattle_stop": (picto_cattle_stop, None),
    "queue": (picto_queue, None), "give_way_ahead": (picto_give_way_symbol, None),
}


def render(spec):
    """spec: dict with 'kind' and size 'w','h' in mm. Returns RGBA image."""
    k = spec["kind"]
    w, h = float(spec["w"]), float(spec["h"])
    if k == "speed":
        return face_speed(w, h, spec["num"])
    if k == "threshold":
        return face_threshold(w, h, spec["num"], spec.get("lines", []))
    if k == "stop":
        return face_stop(w, h)
    if k == "give_way":
        return face_give_way(w)
    if k == "warning":
        fn, extra = PICTOS[spec["picto"]]
        return face_warning(w, h, fn, extra, spec.get("bg", "yellow"))
    if k == "warning_text":
        return face_warning_text(w, h, spec["lines"], spec.get("bg", "yellow"))
    if k == "text":
        return face_text_plate(w, h, spec["lines"], spec["bg"], spec["fg"], spec.get("border", True), spec.get("weight", 700), arrow=spec.get("arrow"))
    if k == "blade":
        return face_blade(w, h, spec["name"], spec.get("bg", "blue"), spec.get("fg", "white"))
    if k == "chevron":
        return face_chevron(w, h, spec["n"], spec.get("dir", "right"), spec.get("bg", "yellow"), spec.get("fg", "black"))
    if k == "chevron_split":
        return face_chevron_split(w, h, spec["n"])
    if k == "advisory":
        return face_advisory(w, h, spec["speed"])
    if k == "keep_left":
        return face_keep_left(w, h, spec.get("twin", False))
    if k == "no_entry":
        return face_no_entry(w, h)
    if k == "one_way":
        return face_one_way(w, h, spec.get("dir", "right"))
    if k == "turn_ban":
        return face_turn_ban(w, h, spec["turn"])
    if k == "turn_only":
        return face_turn_mandatory(w, h, spec["turn"])
    if k == "roundabout_plate":
        return face_roundabout_plate(w, h)
    if k == "olb_priority":
        return face_one_lane_priority(w, h)
    if k == "olb_giveway":
        return face_one_lane_giveway(w, h)
    if k == "shield":
        return face_route_shield(w, h, spec["num"])
    if k == "direction":
        return face_direction(w, h, spec["lines"], spec.get("bg", "green"), spec.get("fg", "white"))
    if k == "hazard":
        return face_hazard_board(w, h, spec["hazard"])
    if k == "bus_stop":
        return face_bus_stop(w, h)
    if k == "no_stopping":
        return face_no_stopping(w, h, spec.get("arrow"))
    if k == "parking":
        return face_parking(w, h, spec.get("bg", "blue"), spec.get("fg", "white"), spec.get("lines", ["P"]), spec.get("arrow"))
    raise KeyError(k)


def face_extent_mm(spec):
    """Physical plate extent (w, h) in mm that the rendered image covers (diamonds cover side * sqrt2)."""
    w, h = float(spec["w"]), float(spec["h"])
    if spec["kind"] in ("warning", "warning_text"):
        return w * math.sqrt(2), h * math.sqrt(2)
    if spec["kind"] == "give_way":
        return w, w * math.sqrt(3) / 2
    return w, h


# ------------------------------------------------------------------------------------------ v55 corrections to the
# published designs (TCD Rule 2004 Schedule 1, consolidated 2021); these definitions supersede the drafts above.
def face_one_way(w, h, direction="right"):
    """R3-12: blue 600x250, white 10 mm border, white arrow with ONE WAY in blue inside the shaft."""
    f = Face(w, h)
    k = h / 250.0
    plate_rect(f, "blue", "white", 10 * k, r_mm=12 * k)
    sg = 1 if direction == "right" else -1
    shaft_h = 110 * k
    x0, x1 = 40 * k, w - 150 * k
    if sg < 0:
        x0, x1 = 150 * k, w - 40 * k
    f.rect(x0, h / 2 - shaft_h / 2, x1, h / 2 + shaft_h / 2, "white")
    base = x1 if sg > 0 else x0
    tip = w - 25 * k if sg > 0 else 25 * k
    f.poly([(base, h / 2 - 95 * k), (tip, h / 2), (base, h / 2 + 95 * k)], "white")
    f.text((x0 + x1) / 2, h / 2, "ONE WAY", 62 * k, "blue", weight=760, max_w_mm=(x1 - x0) * 0.92)
    return f.finish()


def face_no_entry(w, h):
    """R3-4: red disc, white bar with NO ENTRY in red."""
    f = Face(w, h)
    d = min(w, h)
    f.circle(w / 2, h / 2, d / 2, "white")
    f.circle(w / 2, h / 2, d / 2 * 0.975, "red")
    bw, bh = d * 0.80, d * 0.20
    f.rect(w / 2 - bw / 2, h / 2 - bh / 2, w / 2 + bw / 2, h / 2 + bh / 2, "white")
    f.text(w / 2, h / 2, "NO ENTRY", d * 0.11, "red", weight=760, max_w_mm=bw * 0.9)
    return f.finish()


def face_one_lane_giveway(w, h):
    """R2-7: white disc, red border; small red up arrow (your direction) left, large black down arrow right."""
    f = Face(w, h)
    d = min(w, h)
    cx, cy = w / 2, h / 2
    f.circle(cx, cy, d / 2, "red")
    f.circle(cx, cy, d / 2 - d * 0.125, "white")
    arrow_path(f, [(cx - d * 0.12, cy + d * 0.24), (cx - d * 0.12, cy - d * 0.20)], d * 0.067, "red", d * 0.13, d * 0.17)
    arrow_path(f, [(cx + d * 0.11, cy - d * 0.27), (cx + d * 0.11, cy + d * 0.24)], d * 0.10, "black", d * 0.17, d * 0.25)
    return f.finish()


def face_one_lane_priority(w, h):
    """R2-8: blue 450x500, white border; large white up arrow left, small red down arrow (white outline) right."""
    f = Face(w, h)
    k = w / 450.0
    plate_rect(f, "blue", "white", 15 * k, r_mm=20 * k)
    arrow_path(f, [(w * 0.36, h * 0.86), (w * 0.36, h * 0.13)], 60 * k, "white", 110 * k, 150 * k)
    arrow_path(f, [(w * 0.70, h * 0.18), (w * 0.70, h * 0.80)], 46 * k, "white", 92 * k, 122 * k)
    arrow_path(f, [(w * 0.70, h * 0.19), (w * 0.70, h * 0.78)], 40 * k, "red", 80 * k, 110 * k)
    return f.finish()


def face_route_shield(w, h, num):
    """A16-1: red shield, white border and numerals; flat top, circular sides meeting in a cusp at the bottom."""
    f = Face(w, h)

    def shield(inset):
        r = w - 2 * inset
        top = inset
        cxr, cyr = inset, h - inset - 0.866 * r
        pts = [(inset, top), (w - inset, top), (w - inset, cyr)]
        # right side: arc centred on the left edge line, from (w-inset, top+0.25h) down to the cusp
        cxr, cyr = inset, h - inset - 0.866 * r
        for a in range(0, 61, 4):
            t = math.radians(a)
            pts.append((cxr + r * math.cos(t), cyr + r * math.sin(t)))
        cxl = w - inset
        for a in range(60, -1, -4):
            t = math.radians(a)
            pts.append((cxl - r * math.cos(t), cyr + r * math.sin(t)))
        pts.append((inset, cyr))
        return pts
    f.poly(shield(0), "white")
    f.poly(shield(w * 0.045), "red")
    f.text(w / 2, h * 0.42, str(num), h * 0.34, "white", weight=760, max_w_mm=w * 0.70)
    return f.finish()


_draft_hazard = face_hazard_board


def face_hazard_board(w, h, kind):
    if kind in ("bridge_end_l", "bridge_end_r"):
        f = Face(w, h)
        plate_rect(f, "black", r_mm=w * 0.06)
        stripe = "white" if kind == "bridge_end_l" else "yellow"
        # stripes slope down towards the road: road on the right of a left-side marker as seen by the driver
        sgn = 1 if kind == "bridge_end_l" else -1
        for k in range(3):
            y = h * (0.12 + k * 0.30)
            a = (0, y + sgn * w * 0.5) if sgn > 0 else (0, y - w * 0.5)
            pts = [(0, y), (w, y + sgn * w), (w, y + sgn * w + w * 0.55), (0, y + w * 0.55)]
            f.poly(pts, stripe)
        return f.finish()
    if kind == "bridge_end":
        return face_hazard_board(w, h, "bridge_end_l")
    return _draft_hazard(w, h, kind)


SCALABLE = {"speed", "stop", "give_way", "give_way_rb", "warning", "warning_text", "keep_left", "no_entry", "turn_ban",
            "turn_only", "olb_priority", "olb_giveway", "shield", "hazard", "roundabout_plate", "advisory", "bus_stop",
            "no_stopping", "one_way"}


def canonical(spec):
    """Designs that scale uniformly share one artwork: normalise to a 750 mm reference size (aspect kept)."""
    if spec["kind"] not in SCALABLE and not (spec["kind"] == "chevron" and int(spec.get("n", 1)) == 1):
        return spec
    s = dict(spec)
    w, h = float(s["w"]), float(s["h"]) if float(s["h"]) > 0 else float(s["w"])
    k = 750.0 / max(w, h)
    s["w"], s["h"] = round(w * k / 10.0) * 10, (round(h * k / 10.0) * 10 if float(spec["h"]) > 0 else 0)
    return s


_draft_render = render


def render(spec):
    if spec["kind"] == "give_way_rb":
        return face_give_way_roundabout(float(spec["w"]))
    return _draft_render(spec)


_draft_extent = face_extent_mm


def face_extent_mm(spec):
    if spec["kind"] == "give_way_rb":
        w = float(spec["w"])
        return w, w * math.sqrt(3) / 2
    return _draft_extent(spec)


OPAQUE_KINDS = {"text", "blade", "parking", "direction", "threshold", "advisory", "bus_stop", "no_stopping", "chevron",
                "chevron_split", "one_way", "olb_priority"}
DENSITY = {"text": (0.34, 512), "blade": (0.42, 600), "parking": (0.40, 400), "direction": (0.34, 900), "threshold": (0.28, 768)}
_render_v2 = render


def render(spec):
    """Render at a per-kind texel density (text-heavy plates are many and large; symbols get more texels)."""
    global PX_PER_MM, MAX_PX
    old = (PX_PER_MM, MAX_PX)
    PX_PER_MM, MAX_PX = DENSITY.get(spec["kind"], (0.52, 1024))
    try:
        return _render_v2(spec)
    finally:
        PX_PER_MM, MAX_PX = old


def is_opaque(spec):
    return spec["kind"] in OPAQUE_KINDS or (spec["kind"] == "hazard" and str(spec.get("hazard", "")).startswith(("bridge_end", "culvert")))


# ------------------------------------------------------------------------------------------ v55 designs for the most
# common council sign types that were text plates (ranked by record count)
def cyclist_glyph(f, cx, cy, s, fill):
    r = s * 0.13
    w = s * 0.035
    f.arc(cx - s * 0.2, cy + s * 0.12, r, 0, 360, fill, w)
    f.arc(cx + s * 0.2, cy + s * 0.12, r, 0, 360, fill, w)
    f.line([(cx - s * 0.2, cy + s * 0.12), (cx - s * 0.02, cy + s * 0.12), (cx + s * 0.11, cy - s * 0.06), (cx - s * 0.11, cy - s * 0.06), (cx - s * 0.2, cy + s * 0.12)], fill, w)
    f.line([(cx + s * 0.11, cy - s * 0.06), (cx + s * 0.2, cy + s * 0.12)], fill, w)
    f.circle(cx + s * 0.03, cy - s * 0.33, s * 0.06, fill)
    f.line([(cx + s * 0.0, cy - s * 0.25), (cx - s * 0.06, cy - s * 0.08), (cx + s * 0.06, cy + s * 0.04)], fill, s * 0.065)
    f.line([(cx + s * 0.0, cy - s * 0.21), (cx + s * 0.11, cy - s * 0.10)], fill, s * 0.045)


def face_disc_symbol(w, h, symbol):
    """Blue mandatory disc with a white symbol (pedestrians only / cycle lane)."""
    f = Face(w, h)
    d = min(w, h)
    cx, cy = w / 2, h / 2
    f.circle(cx, cy, d / 2, "white")
    f.circle(cx, cy, d / 2 * 0.95, "blue")
    if symbol == "cycle":
        cyclist_glyph(f, cx, cy, d * 0.95, "white")
    else:
        person(f, cx, cy + d * 0.30, d * 0.60, fill="white")
    return f.finish()


def face_shared_path(w, h):
    """Shared path: blue plate, pedestrian above cyclist separated by a white line."""
    f = Face(w, h)
    plate_rect(f, "blue", "white", min(w, h) * 0.03)
    f.rect(min(w, h) * 0.06, min(w, h) * 0.06, w - min(w, h) * 0.06, h - min(w, h) * 0.06, "blue", r=min(w, h) * 0.05)
    person(f, w / 2, h * 0.45, h * 0.32, fill="white")
    f.rect(w * 0.15, h * 0.49, w * 0.85, h * 0.51, "white")
    cyclist_glyph(f, w / 2, h * 0.74, min(w, h * 0.5) * 0.9, "white")
    return f.finish()


def face_no_exit(w, h, bg="white", fg="black"):
    """No exit (council records white/black): T symbol, red cross-bar, NO EXIT legend."""
    f = Face(w, h)
    plate_rect(f, bg, fg, min(w, h) * 0.03)
    f.rect(min(w, h) * 0.06, min(w, h) * 0.06, w - min(w, h) * 0.06, h - min(w, h) * 0.06, bg, r=min(w, h) * 0.05)
    f.rect(w * 0.44, h * 0.22, w * 0.56, h * 0.68, fg)
    f.rect(w * 0.24, h * 0.14, w * 0.76, h * 0.24, "red")
    f.text(w / 2, h * 0.82, "NO EXIT", h * 0.10, fg, weight=760, max_w_mm=w * 0.84)
    return f.finish()


def wheelchair(f, cx, cy, s, fill):
    f.circle(cx - s * 0.02, cy - s * 0.36, s * 0.07, fill)
    f.line([(cx - s * 0.04, cy - s * 0.26), (cx - s * 0.06, cy + s * 0.02), (cx + s * 0.18, cy + s * 0.02), (cx + s * 0.26, cy + s * 0.22)], fill, s * 0.07)
    f.arc(cx - s * 0.04, cy + s * 0.14, s * 0.2, 100, 400, fill, s * 0.05)


def face_disabled(w, h, arrow=None):
    f = Face(w, h)
    plate_rect(f, "white", "black", min(w, h) * 0.02)
    f.rect(min(w, h) * 0.04, min(w, h) * 0.04, w - min(w, h) * 0.04, h - min(w, h) * 0.04, "white", r=min(w, h) * 0.04)
    f.text(w / 2, h * 0.22, "P", h * 0.20, "green", weight=780)
    f.rect(w * 0.2, h * 0.38, w * 0.8, h * 0.38 + w * 0.6, "blue", r=w * 0.04)
    wheelchair(f, w / 2, h * 0.38 + w * 0.3, w * 0.55, "white")
    if arrow in ("left", "right", "both"):
        ay = h * 0.90
        if arrow in ("left", "both"):
            arrow_path(f, [(w / 2 if arrow == "both" else w * 0.82, ay), (w * 0.16, ay)], h * 0.025, "black", w * 0.13, h * 0.07)
        if arrow in ("right", "both"):
            arrow_path(f, [(w / 2 if arrow == "both" else w * 0.18, ay), (w * 0.84, ay)], h * 0.025, "black", w * 0.13, h * 0.07)
    return f.finish()


def face_fingerboard(w, h, text, bg, fg, point="right", chevron=False):
    """Fingerboard / position sign: rectangular board with a pointed end towards the destination."""
    f = Face(w, h)
    tip = h * 0.5
    if point == "right":
        f.poly([(0, 0), (w - tip, 0), (w, h / 2), (w - tip, h), (0, h)], fg)
        b = h * 0.06
        f.poly([(b, b), (w - tip - b * 0.4, b), (w - b * 1.4, h / 2), (w - tip - b * 0.4, h - b), (b, h - b)], bg)
        f.text(b * 2.5, h / 2, text, h * 0.46, fg, weight=700, max_w_mm=w - tip - b * 5, anchor="lm")
    else:
        f.poly([(w, 0), (tip, 0), (0, h / 2), (tip, h), (w, h)], fg)
        b = h * 0.06
        f.poly([(w - b, b), (tip + b * 0.4, b), (b * 1.4, h / 2), (tip + b * 0.4, h - b), (w - b, h - b)], bg)
        f.text(w - b * 2.5, h / 2, text, h * 0.46, fg, weight=700, max_w_mm=w - tip - b * 5, anchor="rm")
    return f.finish()


def face_school_zone(w, h, num, lines):
    """School zone (variable/fixed): white board, SCHOOL, speed roundel, times."""
    f = Face(w, h)
    plate_rect(f, "white", "black", min(w, h) * 0.015)
    f.rect(min(w, h) * 0.03, min(w, h) * 0.03, w - min(w, h) * 0.03, h - min(w, h) * 0.03, "white", r=min(w, h) * 0.03)
    f.rect(w * 0.06, h * 0.04, w * 0.94, h * 0.17, "fluoro", r=w * 0.02)
    f.text(w / 2, h * 0.105, "SCHOOL", h * 0.07, "black", weight=780, max_w_mm=w * 0.8)
    d = w * 0.62
    cy = h * 0.20 + d / 2
    f.circle(w / 2, cy, d / 2, "red")
    f.circle(w / 2, cy, d / 2 * 0.80, "white")
    f.text(w / 2, cy, str(num), d * 0.40, "black", weight=760, narrow=0.86)
    for i, ln in enumerate(lines[:3]):
        f.text(w / 2, h * 0.70 + i * h * 0.09, ln, h * 0.05, "black", weight=700, max_w_mm=w * 0.86)
    return f.finish()


def face_no_symbol_plate(w, h, symbol, lines, arrow=None):
    """White plate, red ring-and-slash over a symbol (P, taxi, tent), legend below, optional arrow."""
    f = Face(w, h)
    plate_rect(f, "white", "black", min(w, h) * 0.015)
    f.rect(min(w, h) * 0.03, min(w, h) * 0.03, w - min(w, h) * 0.03, h - min(w, h) * 0.03, "white", r=min(w, h) * 0.03)
    d = min(w * 0.66, h * 0.45)
    cx, cy = w / 2, h * 0.06 + d / 2
    if symbol == "tent":
        f.poly([(cx - d * 0.28, cy + d * 0.2), (cx, cy - d * 0.25), (cx + d * 0.28, cy + d * 0.2)], "black")
        f.poly([(cx - d * 0.06, cy + d * 0.2), (cx, cy + d * 0.02), (cx + d * 0.06, cy + d * 0.2)], "white")
    else:
        f.text(cx, cy, "P" if symbol == "P" else "TAXI", d * (0.5 if symbol == "P" else 0.22), "black", weight=780)
    f.ring(cx, cy, d / 2, d / 2 * 0.84, "red", "white") if False else None
    f.arc(cx, cy, d / 2 * 0.92, 0, 360, "red", d * 0.08)
    f.line([(cx - d * 0.32, cy - d * 0.32), (cx + d * 0.32, cy + d * 0.32)], "red", d * 0.08, round_caps=False)
    y0 = h * 0.06 + d + h * 0.06
    n = max(1, len(lines))
    for i, ln in enumerate(lines[:3]):
        f.text(w / 2, y0 + i * h * 0.1, ln, h * 0.06, "black", weight=760, max_w_mm=w * 0.88)
    if arrow in ("left", "right", "both", "down"):
        ay = h * 0.90
        if arrow == "down":
            arrow_path(f, [(w / 2, h * 0.80), (w / 2, h * 0.95)], w * 0.04, "black", h * 0.06, w * 0.14)
        else:
            if arrow in ("left", "both"):
                arrow_path(f, [(w / 2 if arrow == "both" else w * 0.82, ay), (w * 0.16, ay)], h * 0.025, "black", w * 0.13, h * 0.07)
            if arrow in ("right", "both"):
                arrow_path(f, [(w / 2 if arrow == "both" else w * 0.18, ay), (w * 0.84, ay)], h * 0.025, "black", w * 0.13, h * 0.07)
    return f.finish()


_render_v3 = render


def render(spec):
    k = spec["kind"]
    w, h = float(spec["w"]), float(spec["h"])
    global PX_PER_MM, MAX_PX
    old = (PX_PER_MM, MAX_PX)
    PX_PER_MM, MAX_PX = (0.40, 640) if k == "fingerboard" else (0.50, 900)
    try:
        if k == "disc_symbol":
            return face_disc_symbol(w, h, spec["symbol"])
        if k == "shared_path":
            return face_shared_path(w, h)
        if k == "no_exit":
            return face_no_exit(w, h, spec.get("bg", "white"), spec.get("fg", "black"))
        if k == "disabled":
            return face_disabled(w, h, spec.get("arrow"))
        if k == "fingerboard":
            return face_fingerboard(w, h, spec["text"], spec.get("bg", "yellow"), spec.get("fg", "black"), spec.get("point", "right"))
        if k == "school_zone":
            return face_school_zone(w, h, spec.get("num", 40), spec.get("lines", []))
        if k == "no_symbol":
            return face_no_symbol_plate(w, h, spec["symbol"], spec.get("lines", []), spec.get("arrow"))
    finally:
        PX_PER_MM, MAX_PX = old
    return _render_v3(spec)


OPAQUE_KINDS |= {"shared_path", "no_exit", "disabled", "school_zone", "no_symbol"}
