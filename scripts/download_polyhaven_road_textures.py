#!/usr/bin/env python3
"""Fetch the CC0 Poly Haven scanned textures used by the v55 road surface, kerb and footpath.

Re-runnable: files already cached under data/assets/polyhaven_roads are skipped.
Licence: CC0 1.0 (https://polyhaven.com/license). Recorded in CREDITS.md.

  tarred_gravel       2.2 m  chip seal (tar + stone chips)     -> base road surface
  clean_asphalt       2.1 m  asphaltic concrete               -> fresh patches, town streets
  brushed_concrete_2  2.5 m  broom-finished concrete           -> footpaths
  rough_concrete      1.23 m cast concrete                      -> kerb and channel, bridge concrete
"""
import json
import os
import sys
import urllib.request

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "assets", "polyhaven_roads")
ASSETS = ["tarred_gravel", "clean_asphalt", "brushed_concrete_2", "rough_concrete"]
MAPS = {"Diffuse": "diff", "nor_dx": "nor", "Rough": "rough"}
RES = "2k"
UA = {"User-Agent": "Mozilla/5.0"}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read()


def main():
    os.makedirs(OUT, exist_ok=True)
    for a in ASSETS:
        files = json.loads(get(f"https://api.polyhaven.com/files/{a}"))
        for key, suffix in MAPS.items():
            dst = os.path.join(OUT, f"{a}_{RES}_{suffix}.jpg")
            if os.path.exists(dst) and os.path.getsize(dst) > 1000:
                continue
            blk = files.get(key, {}).get(RES, {})
            url = (blk.get("jpg") or blk.get("png") or {}).get("url")
            if not url:
                print(f"[roads-tex] {a}: no {key} at {RES}", file=sys.stderr)
                continue
            data = get(url)
            if url.endswith(".png"):
                from PIL import Image
                import io
                Image.open(io.BytesIO(data)).convert("RGB").save(dst, quality=95)
            else:
                with open(dst, "wb") as f:
                    f.write(data)
            print(f"[roads-tex] {dst}")
    print("[roads-tex] done")


if __name__ == "__main__":
    main()
