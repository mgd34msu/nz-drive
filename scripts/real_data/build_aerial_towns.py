#!/usr/bin/env python3
"""Product 1b: native 0.1 m aerial imagery (Queenstown 0.1m Urban Aerial Photos 2026) for the three towns,
resampled (Lanczos) into the game frame so pixel rows/cols follow game +Y / +X exactly.

Outputs data/real/aerial/towns/<town>/:
  t_rRR_cCC.jpg  4096x4096 tiles at 0.1 m (409.6 m per tile)
  index.json     tile grid -> game cm mapping, capture dates, source tiles
  preview_1m.jpg the whole town box at 1.0015 m (409 px per tile)
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import warnings
warnings.filterwarnings("ignore")

import numpy as np
from affine import Affine
from PIL import Image

from common import REAL, HX, HY, latlon_to_game_cm
from rasterops import load_index, mosaic, Resampling

OUT = REAL / "aerial" / "towns"
RES = 0.1
T = 4096
TAG = "otago__queenstown_2026_0.1m__rgb__2193"
# lon_w, lat_s, lon_e, lat_n
TOWNS = {
    "queenstown_central": (168.6520, -45.0365, 168.6760, -45.0205),
    "frankton_fivemile_remarkablespark": (168.7180, -45.0330, 168.7560, -45.0090),
    "arrowtown": (168.8170, -44.9520, 168.8460, -44.9380),
}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def main():
    idx = load_index(TAG)
    names = sys.argv[1:] or list(TOWNS)
    for name in names:
        lon0, lat0, lon1, lat1 = TOWNS[name]
        x0, y0 = latlon_to_game_cm(lat1, lon0)
        x1, y1 = latlon_to_game_cm(lat0, lon1)
        x0, y0 = max(float(x0), -HX), max(float(y0), -HY)
        x1, y1 = min(float(x1), HX), min(float(y1), HY)
        tile_cm = T * RES * 100
        nx = int(np.ceil((x1 - x0) / tile_cm))
        ny = int(np.ceil((y1 - y0) / tile_cm))
        d = OUT / name
        d.mkdir(parents=True, exist_ok=True)
        tiles = []
        P = T // 10
        prev = np.zeros((ny * P, nx * P, 3), np.uint8)
        for j in range(ny):
            for i in range(nx):
                tx0 = x0 + i * tile_cm
                ty0 = y0 + j * tile_cm
                fn = d / f"t_r{j:02d}_c{i:02d}.jpg"
                tr = Affine(RES, 0, tx0 / 100.0, 0, -RES, -ty0 / 100.0)  # eqc metres, north-up
                if not fn.exists():
                    # source items whose lon/lat bbox intersects this tile
                    from common import game_cm_to_latlon
                    la0, lo0 = game_cm_to_latlon(tx0, ty0 + tile_cm)
                    la1, lo1 = game_cm_to_latlon(tx0 + tile_cm, ty0)
                    its = [it for it in idx["items"] if not (it["bbox"][2] < lo0 or it["bbox"][0] > lo1 or
                                                            it["bbox"][3] < la0 or it["bbox"][1] > la1)]
                    dst = np.zeros((3, T, T), np.uint8)
                    filled = np.zeros((T, T), bool)
                    mosaic(its, dst, filled, tr, RES, resampling=Resampling.lanczos, workers=4,
                           max_src_res=0.1, log=lambda *a: None)
                    Image.fromarray(np.moveaxis(dst, 0, -1)).save(fn, quality=90)
                    cov = float(filled.mean())
                else:
                    cov = None
                im = Image.open(fn)
                prev[j * P:(j + 1) * P, i * P:(i + 1) * P] = np.array(im.resize((P, P), Image.BOX))
                tiles.append({"file": fn.name, "row": j, "col": i, "x0_cm": tx0, "y0_cm": ty0, "coverage": cov})
                log(name, fn.name)
        Image.fromarray(prev).save(d / "preview_1m.jpg", quality=90)
        (d / "index.json").write_text(json.dumps({
            "town": name, "source": TAG, "source_title": "Queenstown 0.1m Urban Aerial Photos (2026)",
            "capture_dates": "2026-02-12 .. 2026-03-02 (collection interval)", "licence": "CC BY 4.0 (LINZ)",
            "pixel_size_cm": RES * 100, "tile_px": T, "tiles_x": nx, "tiles_y": ny,
            "x0_cm": x0, "y0_cm": y0, "mapping": "X_cm = x0_cm(tile) + (col + 0.5) * 10 ; Y_cm = y0_cm(tile) + (row + 0.5) * 10",
            "tiles": tiles}, indent=1))


if __name__ == "__main__":
    main()
