#!/usr/bin/env python3
"""Render each candidate LINZ imagery collection over the game extent at 8 m/px for dataset selection."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
from PIL import Image
from common import CACHE, grid
from rasterops import load_index, mosaic

TAGS = ["otago__queenstown_2026_0.1m__rgb__2193", "otago__otago_2025-2026_0.15m__rgb__2193",
        "otago__otago_2017-2019_0.3m__rgb__2193", "otago__otago_2019-2021_0.3m__rgb__2193",
        "otago__queenstown_2021_0.1m__rgb__2193", "otago__otago_2025_0.2m__rgb__2193"]
res = float(sys.argv[1]) if len(sys.argv) > 1 else 8.0
W, H, tr = grid(res)
for t in TAGS:
    out = CACHE / "previews" / f"{t}_{int(res)}m.jpg"
    if out.exists():
        continue
    idx = load_index(t)
    dst = np.zeros((3, H, W), np.uint8)
    filled = np.zeros((H, W), bool)
    mosaic(idx["items"], dst, filled, tr, res, resampling=__import__("rasterio").enums.Resampling.average)
    Image.fromarray(np.moveaxis(dst, 0, -1)).save(out, quality=90)
    print(t, "filled %.1f%%" % (filled.mean() * 100))
