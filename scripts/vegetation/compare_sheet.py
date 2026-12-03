#!/usr/bin/env python3
"""Side-by-side sheet: vegetation scratch captures (top) beside reference photos of the same kind of place (bottom).
Usage: compare_sheet.py <area> -> screenshots/wip/veg_compare_<area>.jpg"""
import glob
import os
import sys

from PIL import Image, ImageDraw

R = "/home/buzzkill/Projects/nz-drive"
REFS = {
    "rural_speargrass": ["wakatipu_rural/wakatipu_rural_02_*", "wakatipu_rural/wakatipu_rural_01_*", "wakatipu_rural/wakatipu_rural_04_*",
                         "wakatipu_rural/wakatipu_rural_05_*"],
    "arrowtown": ["arrowtown/arrowtown_01_*", "arrowtown/arrowtown_02_*", "arrowtown/arrowtown_03_*", "arrowtown/arrowtown_21_*"],
    "qt_hill": ["queenstown_hill_frankton_rd/queenstown_hill_frankton_rd_01_*", "queenstown_hill_frankton_rd/queenstown_hill_frankton_rd_04_*",
                "queenstown_hill_frankton_rd/queenstown_hill_frankton_rd_09_*", "queenstown_hill_frankton_rd/queenstown_hill_frankton_rd_16_*"],
    "crown_zigzag": ["crown_range/crown_range_13_*", "crown_range/crown_range_01_*", "crown_range/crown_range_06_*", "wakatipu_rural/wakatipu_rural_09_*"],
}


def tile(path, w, h, label):
    im = Image.open(path).convert("RGB")
    s = max(w / im.width, h / im.height)
    im = im.resize((int(im.width * s) + 1, int(im.height * s) + 1))
    x0, y0 = (im.width - w) // 2, (im.height - h) // 2
    im = im.crop((x0, y0, x0 + w, y0 + h))
    d = ImageDraw.Draw(im)
    d.rectangle([0, h - 18, w, h], fill=(0, 0, 0))
    d.text((4, h - 15), label[:90], fill=(255, 255, 255))
    return im


def main():
    area = sys.argv[1]
    shots = sorted(glob.glob(f"{R}/screenshots/wip/veg_{area}_[0-9]_*.png"))
    shots = [s for s in shots if "playable" not in s]
    refs = [g for pat in REFS.get(area, []) for g in sorted(glob.glob(f"{R}/data/reference/{pat}"))[:1]]
    W, H = 480, 270
    cols = max(3, len(refs))
    rows_top = (len(shots) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * W, (rows_top + 1) * H + 24), (20, 20, 20))
    d = ImageDraw.Draw(sheet)
    d.text((6, 6), f"GAME (vegetation scratch, {area}) above; REAL photos of comparable places below", fill=(255, 255, 255))
    for k, p in enumerate(shots):
        sheet.paste(tile(p, W, H, os.path.basename(p)), ((k % cols) * W, 24 + (k // cols) * H))
    for k, p in enumerate(refs):
        sheet.paste(tile(p, W, H, os.path.basename(p)), (k * W, 24 + rows_top * H))
    out = f"{R}/screenshots/wip/veg_compare_{area}.jpg"
    sheet.save(out, quality=88)
    print(out)


if __name__ == "__main__":
    main()
