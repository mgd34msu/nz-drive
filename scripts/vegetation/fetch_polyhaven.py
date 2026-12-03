#!/usr/bin/env python3
"""Download CC0 Poly Haven vegetation models and ground textures used by the vegetation pipeline (re-runnable, cached).

Models  -> data/assets/vegetation/polyhaven/<id>/<id>_<res>.gltf (+ .bin + textures)
Textures-> data/assets/vegetation/textures/<id>_<res>_{diff,nor_dx,arm}.jpg
Licence: CC0 (https://polyhaven.com/license). Recorded in CREDITS.md.
"""
import json
import os
import sys
import time
import urllib.request

ROOT = "/home/buzzkill/Projects/nz-drive/data/assets/vegetation"
UA = {"User-Agent": "open-data-fetch/1.0"}

MODELS = {  # id: resolution
    "pine_tree_01": "2k", "fir_tree_01": "2k", "fir_sapling_medium": "2k", "fir_sapling": "2k",
    "pine_sapling_medium": "2k", "pine_sapling_small": "2k", "searsia_lucida": "2k", "searsia_burchellii": "2k",
    "wild_rooibos_bush": "2k", "island_tree_01": "2k", "island_tree_02": "2k", "island_tree_03": "2k",
    "jacaranda_tree": "2k", "tree_small_02": "2k",
}
TEXTURES = {
    "forest_leaves_04": "2k", "dry_riverbed_rock": "2k", "rocks_ground_02": "2k", "dry_ground_rocks": "2k",
    "grass_path_2": "2k", "sparse_grass": "2k", "rock_face_03": "2k", "forest_floor": "2k", "aerial_grass_rock": "2k",
}


def get(url, path, tries=4):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=120) as r, open(path + ".part", "wb") as f:
                f.write(r.read())
            os.replace(path + ".part", path)
            return path
        except Exception as ex:
            print(f"  retry {k + 1} {url}: {ex}")
            time.sleep(3 * (k + 1))
    raise RuntimeError(f"download failed {url}")


def files(asset_id):
    req = urllib.request.Request(f"https://api.polyhaven.com/files/{asset_id}", headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def fetch_model(aid, res):
    d = os.path.join(ROOT, "polyhaven", aid)
    fl = files(aid)
    g = fl["gltf"].get(res) or fl["gltf"][sorted(fl["gltf"])[0]]
    main = g["gltf"]
    get(main["url"], os.path.join(d, os.path.basename(main["url"])))
    for rel, inc in (main.get("include") or {}).items():
        get(inc["url"], os.path.join(d, rel))
    print(f"model {aid} ok")


def fetch_texture(tid, res):
    d = os.path.join(ROOT, "textures")
    fl = files(tid)
    for key, mapname in (("Diffuse", "diff"), ("nor_dx", "nor_dx"), ("arm", "arm")):
        m = fl.get(key) or fl.get(mapname)
        if not m:
            continue
        e = m.get(res) or m[sorted(m)[0]]
        e = e.get("jpg") or e.get("png")
        get(e["url"], os.path.join(d, f"{tid}_{res}_{mapname}." + e["url"].rsplit(".", 1)[-1]))
    print(f"texture {tid} ok")


def main():
    only = set(sys.argv[1:])
    for aid, res in MODELS.items():
        if not only or aid in only:
            fetch_model(aid, res)
    for tid, res in TEXTURES.items():
        if not only or tid in only:
            fetch_texture(tid, res)


if __name__ == "__main__":
    main()
