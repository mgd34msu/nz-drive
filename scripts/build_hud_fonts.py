#!/usr/bin/env python3
"""
Fetch (once, cached under data/cache/fonts/barlow) and install the HUD typeface.

Barlow by Jeremy Tribby, SIL Open Font Licence 1.1 (no Reserved Font Name), from the
Google Fonts repository. The HUD uses one family in four styles:
  Barlow Medium, Barlow SemiBold, Barlow Semi Condensed Medium, Barlow Semi Condensed SemiBold.

Slate's canvas text path does not apply OpenType features, so this script makes the
tabular figures (the font's own `tnum` glyphs) the default digits, which keeps the speed
readout from jittering as it changes. The modified fonts are renamed "Barlow HUD" and
installed with the licence to ue5/NZDrive/Content/HUD/Fonts/.
"""
import os
import shutil
import urllib.request

from fontTools.ttLib import TTFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "data", "cache", "fonts", "barlow")
OUT = os.path.join(ROOT, "ue5", "NZDrive", "Content", "HUD", "Fonts")
BASE_URL = "https://github.com/google/fonts/raw/main/ofl"
STYLES = [
    ("barlow", "Barlow-Medium"),
    ("barlow", "Barlow-SemiBold"),
    ("barlowsemicondensed", "BarlowSemiCondensed-Medium"),
    ("barlowsemicondensed", "BarlowSemiCondensed-SemiBold"),
]


def fetch(url, dst):
    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        return
    req = urllib.request.Request(url, headers={"User-Agent": "font-fetch"})
    with urllib.request.urlopen(req, timeout=60) as r, open(dst, "wb") as f:
        f.write(r.read())


def tnum_map(font):
    """Return {default digit glyph: tabular glyph} from the font's GSUB 'tnum' feature."""
    gsub = font["GSUB"].table
    mapping = {}
    for fr in gsub.FeatureList.FeatureRecord:
        if fr.FeatureTag != "tnum":
            continue
        for li in fr.Feature.LookupListIndex:
            lookup = gsub.LookupList.Lookup[li]
            for st in lookup.SubTable:
                if lookup.LookupType == 7:
                    st = st.ExtSubTable
                if hasattr(st, "mapping"):
                    mapping.update(st.mapping)
    return mapping


def main():
    os.makedirs(CACHE, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    fetch(f"{BASE_URL}/barlow/OFL.txt", os.path.join(CACHE, "OFL.txt"))
    for fam, name in STYLES:
        src = os.path.join(CACHE, f"{name}.ttf")
        fetch(f"{BASE_URL}/{fam}/{name}.ttf", src)
        font = TTFont(src)
        sub = tnum_map(font)
        for table in font["cmap"].tables:
            for cp in range(ord("0"), ord("9") + 1):
                g = table.cmap.get(cp)
                if g in sub:
                    table.cmap[cp] = sub[g]
        # rename: "Barlow" -> "Barlow HUD" (modified version, OFL 1.1)
        for rec in font["name"].names:
            if rec.nameID in (1, 3, 4, 6, 16):
                s = rec.toUnicode()
                s = s.replace("Barlow", "Barlow HUD", 1) if rec.nameID != 6 else s.replace("Barlow", "BarlowHUD", 1)
                rec.string = s
        out_name = name.replace("Barlow", "BarlowHUD", 1) + ".ttf"
        font.save(os.path.join(OUT, out_name))
        print(f"[hudfonts] {out_name}: {len(sub)} tabular digits made default")
    shutil.copy2(os.path.join(CACHE, "OFL.txt"), os.path.join(OUT, "OFL.txt"))


if __name__ == "__main__":
    main()
