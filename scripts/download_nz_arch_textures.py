#!/usr/bin/env python3
"""
Download REAL CC0 Photogrammetry PBR Architectural Textures from Poly Haven (api.polyhaven.com)
for authentic Southern New Zealand (Queenstown / Frankton / Five Mile / Arrowtown) 3D buildings:
  - weathered_plank_siding : Queenstown stained cedar / macrocarpa weatherboard
  - stacked_stone_wall     : Central Otago stacked schist masonry
  - painted_plaster_wall   : Queenstown modern alpine architectural plaster
  - black_painted_planks   : Contemporary Remarkables Park charred-larch cladding
  - precast_concrete_wall  : Queenstown CBD / Five Mile architectural concrete
  - grey_roof_01           : Dark alpine Colorsteel / standing-seam roofing
  - oak_wood_planks        : Warm NZ timber decks, soffits & veranda posts
All downloaded at native 1K JPG (diff + nor_dx + rough) -> photorealistic & VRAM-friendly on 512MB Radeon 760M!
"""

import json
import os
import urllib.request

OUT_DIR = "/home/buzzkill/Projects/nz-drive/data/assets/textures_arch_1k"
os.makedirs(OUT_DIR, exist_ok=True)

ASSETS = [
    "weathered_plank_siding",
    "stacked_stone_wall",
    "painted_plaster_wall",
    "black_painted_planks",
    "precast_concrete_wall",
    "grey_roof_01",
    "oak_wood_planks",
    "castle_wall_slates",  # thin stacked slate courses: the closest CC0 match to Otago schist walls (2.5 m tile)
    "red_brick_03",        # 1 m tile, clay brick with mortar relief
]

HEADERS = {"User-Agent": "NZDrive-UE5/1.0"}


def fetch_json(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def download(url, dest):
    if os.path.exists(dest) and os.path.getsize(dest) > 10000:
        print(f"  [cached] {os.path.basename(dest)}")
        return
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    with open(dest, "wb") as f:
        f.write(data)
    print(f"  [saved]  {os.path.basename(dest)} ({len(data)//1024} KB)")


def pick_url(files_dict, map_keys, res="1k"):
    for mk in map_keys:
        if mk in files_dict:
            res_dict = files_dict[mk].get(res) or files_dict[mk].get("2k")
            if not res_dict:
                continue
            for fmt in ("jpg", "png"):
                if fmt in res_dict and "url" in res_dict[fmt]:
                    return res_dict[fmt]["url"], fmt
    return None, None


def main():
    for name in ASSETS:
        print(f"[PolyHaven] Fetching {name}...")
        files = fetch_json(f"https://api.polyhaven.com/files/{name}")
        for suffix, keys in (
            ("diff", ["Diffuse", "diffuse", "albedo"]),
            ("nor",  ["nor_dx", "nor_gl"]),
            ("rough", ["Rough", "roughness", "arm"]),
        ):
            url, fmt = pick_url(files, keys, res="1k")
            if not url:
                print(f"  [WARN] Missing {suffix} for {name}")
                continue
            dest = os.path.join(OUT_DIR, f"{name}_1k_{suffix}.{fmt}")
            download(url, dest)
    print(f"[PolyHaven] All 7 real photogrammetry architectural PBR sets ready in {OUT_DIR}!")


if __name__ == "__main__":
    main()
