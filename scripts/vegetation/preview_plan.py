#!/usr/bin/env python3
"""Plan-view previews of the vegetation placement over test areas (offline check before any game run).

Each image: ground-cover class (as the ground material will be told) underneath, roads (no-growth mask) grey,
hedge modules as dark lines, every placed tree/shrub as a disc of its crown diameter coloured by model archetype.
Output: data/work/vegetation/preview/plan_<area>.png and plan_sheet.jpg
"""
import json
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vegdata as V  # noqa: E402
import species as S  # noqa: E402

OUT = V.WORK / "preview"
OUT.mkdir(parents=True, exist_ok=True)


def ll(lat, lon):
    x, y = V.latlon_to_game_cm(lat, lon)
    return float(x), float(y)


def road_mid(name):
    for nm, kind, hw, c, br in V.road_centrelines():
        if nm == name:
            m = c[len(c) // 2]
            return float(m[0]), float(m[1])
    return None


def test_area(name):
    b = V.manifest()["streaming"]["test_areas"][name]["bounds_cm"]
    return (0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3]))


AREAS = {
    "rural_speargrass": test_area("rural_speargrass"),
    "malaghans_road": road_mid("Malaghans Road"),
    "arrowtown": test_area("arrowtown"),
    "qt_hill": test_area("qt_hill"),
    "bobs_peak": ll(-45.0255, 168.6600),
    "crown_zigzag": test_area("crown_zigzag"),
    "shotover_delta": ll(-45.0170, 168.7570),
    "qt_centre": test_area("qt_centre"),
}

ARCH_RGB = {
    "DFIR": (10, 50, 25), "WILD_YOUNG": (40, 90, 45), "PINE": (30, 75, 40), "MACRO": (25, 60, 35),
    "LOMBARDY": (150, 200, 40), "POPLAR": (110, 170, 60), "BIG_DECID": (70, 140, 50), "WILLOW": (130, 190, 120),
    "BIRCH": (200, 220, 120), "SMALL_DECID": (170, 120, 60), "BEECH": (60, 90, 40), "CABBAGE": (230, 230, 60),
    "FLAX": (200, 60, 200), "SHRUB_GREEN": (90, 120, 40), "SHRUB_GREY": (150, 140, 110), "FERN": (120, 160, 60),
    "HEDGE_CLIPPED": (0, 30, 0), "HEDGE_NATURAL": (60, 40, 10),
}
LC_RGB = {0: (0, 0, 0), 1: (118, 160, 60), 2: (150, 200, 100), 3: (200, 180, 120), 4: (140, 125, 80), 5: (60, 90, 60),
          6: (90, 140, 110), 7: (125, 118, 120), 8: (175, 168, 160), 9: (215, 210, 195), 10: (70, 110, 190),
          11: (250, 250, 250), 12: (95, 95, 95), 13: (200, 90, 90)}


_P = {}


def render(name, cx, cy, half_m=500, px=1000):
    if not _P:
        d = np.load(V.WORK / "placements.npz")
        _P.update({k: d[k] for k in ("x", "y", "cd", "arch", "keep")})
    P = _P
    s = px / (2 * half_m * 100.0)
    x0, y0 = cx - half_m * 100, cy - half_m * 100
    lc, g = V.landcover()
    gc = (np.arange(px) + 0.5) / s + x0
    gr = (np.arange(px) + 0.5) / s + y0
    ci, ri = g.ij(gc, np.zeros_like(gc))[0], g.ij(np.zeros_like(gr), gr)[1]
    sub = lc[np.ix_(ri, ci)]
    lut = np.zeros((256, 3), np.uint8)
    for k, v in LC_RGB.items():
        lut[k] = v
    img = lut[sub]
    gm, vg = V.growth_mask()
    gi, gj = vg.ij(gc, np.zeros_like(gc))[0], vg.ij(np.zeros_like(gr), gr)[1]
    road = gm[np.ix_(gj, gi)] == 0
    img[road] = (70, 70, 70)
    im = Image.fromarray(img)
    d = ImageDraw.Draw(im)
    # hedges
    hm = np.load(V.WORK / "hedge_modules.npz")
    sel = (np.abs(hm["x"] - cx) < half_m * 100) & (np.abs(hm["y"] - cy) < half_m * 100)
    for i in np.where(sel)[0]:
        a = math.radians(float(hm["yaw"][i]))
        L = float(hm["len"][i]) * 50
        px0 = ((hm["x"][i] - math.cos(a) * L - x0) * s, (hm["y"][i] - math.sin(a) * L - y0) * s)
        px1 = ((hm["x"][i] + math.cos(a) * L - x0) * s, (hm["y"][i] + math.sin(a) * L - y0) * s)
        arch = S.ARCHETYPES[int(hm["arch"][i])][0]
        d.line([px0, px1], fill=ARCH_RGB[arch], width=max(2, int(float(hm["w"][i]) * 100 * s)))
    keep = P["keep"] & (np.abs(P["x"] - cx) < half_m * 100) & (np.abs(P["y"] - cy) < half_m * 100)
    idx = np.where(keep)[0]
    idx = idx[np.argsort(-P["cd"][idx])]
    for i in idx:
        r = max(1.0, 0.5 * float(P["cd"][i]) * 100 * s)
        u, v = (P["x"][i] - x0) * s, (P["y"][i] - y0) * s
        col = ARCH_RGB[S.ARCHETYPES[int(P["arch"][i])][0]]
        d.ellipse([u - r, v - r, u + r, v + r], fill=col, outline=(0, 0, 0))
    d.rectangle([0, 0, px, 22], fill=(255, 255, 255))
    d.text((6, 5), f"{name}  {2 * half_m} m square, north up; trees {len(idx)}, hedge modules {int(sel.sum())}", fill=(0, 0, 0))
    im.save(OUT / f"plan_{name}.png")
    return im


def legend(w=1000):
    im = Image.new("RGB", (w, 120), "white")
    d = ImageDraw.Draw(im)
    for k, (nm, col) in enumerate(ARCH_RGB.items()):
        x, y = 10 + (k % 6) * 165, 8 + (k // 6) * 22
        d.rectangle([x, y, x + 16, y + 16], fill=col, outline=(0, 0, 0))
        d.text((x + 22, y + 3), nm, fill=(0, 0, 0))
    names = {1: "pasture", 2: "lawn", 3: "tussock/dry", 4: "scrub", 5: "conifer", 6: "broadleaf", 7: "rock", 8: "scree", 9: "gravel", 10: "water", 12: "sealed", 13: "building"}
    for k, (cid, nm) in enumerate(names.items()):
        x, y = 10 + (k % 6) * 165, 78 + (k // 6) * 20
        d.rectangle([x, y, x + 16, y + 14], fill=LC_RGB[cid], outline=(0, 0, 0))
        d.text((x + 22, y + 2), "ground: " + nm, fill=(0, 0, 0))
    return im


def main():
    ims = []
    for nm, c in AREAS.items():
        if c is None:
            print("no area", nm)
            continue
        print(nm, c)
        ims.append(render(nm, *c).resize((500, 500)))
    cols = 4
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (500 * cols, 500 * rows + 120), "white")
    for k, im in enumerate(ims):
        sheet.paste(im, ((k % cols) * 500, (k // cols) * 500))
    sheet.paste(legend(), (0, 500 * rows))
    sheet.save(OUT / "plan_sheet.jpg", quality=90)
    with open(OUT / "areas.json", "w") as f:
        json.dump(AREAS, f, indent=1)


if __name__ == "__main__":
    main()
