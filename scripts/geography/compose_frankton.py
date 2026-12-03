#!/usr/bin/env python3
"""Side-by-side for the Frankton Arm viewpoint: real photograph (Bendemeer, Frankton Rd hillside, Wikimedia Commons),
real-terrain render at the same pose, game camera at the photo pose (+ real DEM skyline in red), driver seat and
chase camera on Frankton Road. Output: data/work/geography/compare_frankton_arm.jpg"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from PIL import Image, ImageDraw
from compose_sheets import skyline_overlay, fit
from geo_common import WORK

C = WORK / "captures"
p = next(q for q in json.loads((WORK / "ref/ref_poses.json").read_text()) if q["ref"] == 16)
refs = json.loads((WORK / "ref/refs.json").read_text())
W, H = 960, 540
panels = [(fit(Image.open(refs[16]["file"]), W, H), f"REAL photo: Bendemeer, Frankton Rd hillside ({refs[16]['license']}, Wikimedia Commons)"),
          (fit(Image.open(WORK / "demview/ref16.png"), W, H), "REAL terrain render, same pose (LiDAR + LINZ 8 m DEM)")]
g = C / "geo_frankton_arm_photopose.png"
if g.exists():
    im = skyline_overlay(Image.open(g).convert("RGB"), p["x"], p["y"], p["z_cm"] / 100, p["heading"], p["hfov"], p["pitch"])
    panels.append((fit(im, W, H), f"GAME at the photo position, heading {p['heading']:.0f} deg, hFOV {p['hfov']:.0f} (red = real DEM skyline)"))
for n, lab in (("driver", "GAME driver seat on Frankton Road (SH6A)"), ("chase", "GAME chase camera on Frankton Road")):
    f = C / f"geo_frankton_arm_{n}.png"
    if f.exists():
        panels.append((fit(Image.open(f), W, H), lab))
rows = (len(panels) + 1) // 2
sheet = Image.new("RGB", (2 * W, rows * (H + 26)), "white"); d = ImageDraw.Draw(sheet)
for i, (im, lab) in enumerate(panels):
    x0, y0 = (i % 2) * W, (i // 2) * (H + 26)
    sheet.paste(im, (x0, y0 + 26)); d.text((x0 + 6, y0 + 7), lab, fill=0)
out = WORK / "compare_frankton_arm.jpg"
sheet.save(out, quality=90)
print(out)
