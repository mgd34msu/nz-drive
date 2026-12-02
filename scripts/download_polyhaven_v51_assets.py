#!/usr/bin/env python3
"""
Download CC0 (Public Domain) Poly Haven 2K photogrammetry 3D models for v51:
  - Alpine Cliffs & Gorge Rock Faces: rock_face_01, rock_face_02, coastal_cliff_01, coast_rocks_02
  - Real Urban Street Furniture (Queenstown / Arrowtown / Frankton):
      painted_wooden_bench, modular_street_seating, metal_trash_can,
      standing_chalkboard_01, wooden_picnic_table, fire_hydrant, modular_electricity_poles
License: CC0 1.0 Universal (Public Domain) — https://polyhaven.com/license
"""
import json
import os
import urllib.request

OUT_ROOT = "/home/buzzkill/Projects/nz-drive/data/assets/polyhaven_v51"
os.makedirs(OUT_ROOT, exist_ok=True)

ASSETS = [
    "rock_face_01",
    "rock_face_02",
    "coastal_cliff_01",
    "coast_rocks_02",
    "painted_wooden_bench",
    "modular_street_seating",
    "metal_trash_can",
    "standing_chalkboard_01",
    "wooden_picnic_table",
    "fire_hydrant",
    "modular_electricity_poles",
]

HEADERS = {"User-Agent": "nz-drive/1.0 (https://github.com/mgd34msu/nz-drive)"}


def fetch_json(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8"))


def download_file(url, dest):
    if os.path.exists(dest) and os.path.getsize(dest) > 100:
        return
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=45) as resp:
        with open(dest, "wb") as f:
            f.write(resp.read())


def download_asset(asset_id):
    dest_dir = os.path.join(OUT_ROOT, asset_id)
    gltf_dst = os.path.join(dest_dir, f"{asset_id}_2k.gltf")
    if os.path.exists(gltf_dst):
        print(f"[PolyHaven] Cached: {asset_id}")
        return
    files = fetch_json(f"https://api.polyhaven.com/files/{asset_id}")
    gltf_block = files.get("gltf", {})
    # Prefer 2k, fall back to 1k or 4k
    res_key = "2k" if "2k" in gltf_block else ("1k" if "1k" in gltf_block else next(iter(gltf_block.keys()), None))
    if not res_key:
        print(f"[PolyHaven] Skipping {asset_id}: no glTF available")
        return
    entry = gltf_block[res_key].get("gltf", {})
    main_url = entry.get("url")
    if not main_url:
        print(f"[PolyHaven] Skipping {asset_id}: missing main URL")
        return
    main_name = os.path.basename(main_url.split("?")[0])
    download_file(main_url, os.path.join(dest_dir, main_name))
    for rel_path, inc in entry.get("include", {}).items():
        inc_url = inc.get("url")
        if inc_url:
            download_file(inc_url, os.path.join(dest_dir, rel_path))
    print(f"[PolyHaven] Downloaded {asset_id} ({res_key} glTF + {len(entry.get('include', {}))} files) -> {dest_dir}")


if __name__ == "__main__":
    for aid in ASSETS:
        try:
            download_asset(aid)
        except Exception as e:
            print(f"[PolyHaven] Error downloading {aid}: {e}")
    print("[PolyHaven] All CC0 v51 photogrammetry downloads complete!")
