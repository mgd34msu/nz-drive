#!/usr/bin/env python3
"""Side-by-side verification sheets: real photograph | game (new terrain) | game (v54 terrain) for each reference pose,
and driver | chase | eye (new) + eye (v54) for each road viewpoint. The real DEM skyline (horizon.py) is drawn over
the game captures in red so skyline agreement can be judged by eye.
Output: screenshots/wip/geo_cmp_*.jpg
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
from PIL import Image, ImageDraw

import horizon
from geo_common import WORK, REPO

WIP = REPO / "screenshots/wip"


def skyline_overlay(img, x, y, z_m, yaw_compass, hfov, pitch):
    W, H = img.size
    f = (W / 2) / math.tan(math.radians(hfov / 2))
    cols = np.arange(0, W, 4)
    az = (yaw_compass + np.degrees(np.arctan((cols - W / 2) / f))) % 360
    el = horizon.skyline(x, y, z_m, az)
    rows = H / 2 - f * np.tan(np.radians(el - pitch))
    d = ImageDraw.Draw(img)
    pts = [(int(c), int(r)) for c, r in zip(cols, rows) if -50 < r < H + 50]
    if len(pts) > 1:
        d.line(pts, fill=(255, 40, 40), width=2)
    return img


def fit(im, w, h):
    im = im.convert("RGB")
    s = min(w / im.width, h / im.height)
    im = im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))))
    c = Image.new("RGB", (w, h), (20, 20, 20)); c.paste(im, ((w - im.width) // 2, (h - im.height) // 2))
    return c


def main(tag_new="v1", tag_old="old"):
    poses = json.loads((WORK / "ref/ref_poses.json").read_text())
    W, H = 960, 540
    for p in poses:
        panels, labels = [], []
        ph = Path(p["photo"])
        panels.append(fit(Image.open(ph), W, H)); labels.append(f"REAL photo: {p['title'][5:60]}")
        dv = WORK / f"demview/ref{p['ref']:02d}.png"
        if dv.exists():
            panels.append(fit(Image.open(dv), W, H)); labels.append("REAL terrain render (LiDAR/8 m DEM, same pose)")
        for tag, lab in ((tag_new, "GAME 2 m LiDAR terrain + real water + far terrain"), (tag_old, "GAME v54 terrain")):
            g = WIP / f"geo_{tag}_ref{p['ref']:02d}.png"
            if g.exists():
                im = Image.open(g).convert("RGB")
                im = skyline_overlay(im, p["x"], p["y"], p["z_cm"] / 100, p["heading"], p["hfov"], p["pitch"])
                panels.append(fit(im, W, H)); labels.append(lab + " (red = real DEM skyline)")
        cols = 2
        rows = (len(panels) + 1) // 2
        sheet = Image.new("RGB", (W * cols, (H + 28) * rows), "white")
        d = ImageDraw.Draw(sheet)
        for i, (pn, lb) in enumerate(zip(panels, labels)):
            x0, y0 = (i % cols) * W, (i // cols) * (H + 28)
            sheet.paste(pn, (x0, y0 + 28)); d.text((x0 + 6, y0 + 8), lb, fill=0)
        out = WORK / f"compare_ref{p['ref']:02d}.jpg"
        sheet.save(out, quality=88)
        print(out)
    vps = json.loads((WORK / "viewpoints_v1.json").read_text())
    for v in vps:
        names = [(f"__dem__{v['name']}", "REAL terrain render, eye pose (LiDAR/8 m DEM)"), (f"geo_{tag_new}_{v['name']}_driver.png", "driver seat (2 m)"), (f"geo_{tag_new}_{v['name']}_chase.png", "chase cam (2 m)"),
                 (f"geo_{tag_new}_{v['name']}_eye.png", "eye 1.15 m (2 m) + real skyline"), (f"geo_{tag_old}_{v['name']}_eye.png", "eye 1.15 m (v54) + real skyline")]
        PAIRS = {"frankton_rd_remarkables": [16], "kawarau_falls_bridge": [9], "lower_shotover_bridge": [10], "sh6_lake_hayes": [0],
                 "crown_range_zigzag": [6], "malaghans_coronet": [12], "queenstown_bay_walter": [13]}
        panels = []
        refs = json.loads((WORK / "ref/refs.json").read_text())
        for r in PAIRS.get(v["name"], []):
            panels.append((fit(Image.open(refs[r]["file"]), 800, 450), f"REAL photo (Wikimedia Commons, {refs[r]['license']}): {refs[r]['title'][5:55]}"))
            g = WIP / f"geo_{tag_new}_ref{r:02d}.png"
            if g.exists():
                pp = next(q for q in poses if q["ref"] == r)
                im = skyline_overlay(Image.open(g).convert("RGB"), pp["x"], pp["y"], pp["z_cm"] / 100, pp["heading"], pp["hfov"], pp["pitch"])
                panels.append((fit(im, 800, 450), f"GAME at the photo's position/heading (hdg {pp['heading']:.0f} deg, hfov {pp['hfov']:.0f}) + real skyline"))
        for fn, lb in names:
            g = (WORK / f"demview/{fn[7:]}.png") if fn.startswith("__dem__") else WIP / fn
            if not g.exists():
                continue
            im = Image.open(g).convert("RGB")
            if "eye" in fn:
                yaw_c = (v["look_bearing"] + 90) % 360
                im = skyline_overlay(im, v["x"], v["y"], (v["ground_z_cm"] + 115) / 100, yaw_c, 60.0, 1.5)
            panels.append((fit(im, 800, 450), lb))
        if not panels:
            continue
        cols = 2
        rows = (len(panels) + 1) // 2
        sheet = Image.new("RGB", (800 * cols, (450 + 24) * rows), "white"); d = ImageDraw.Draw(sheet)
        for i, (pn, lb) in enumerate(panels):
            x0, y0 = (i % cols) * 800, (i // cols) * 474
            sheet.paste(pn, (x0, y0 + 24)); d.text((x0 + 6, y0 + 6), f"{v['name']}: {lb}", fill=0)
        out = WORK / f"compare_{v['name']}.jpg"
        sheet.save(out, quality=88)
        print(out)


if __name__ == "__main__":
    main(*sys.argv[1:])
