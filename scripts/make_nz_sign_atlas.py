#!/usr/bin/env python3
"""Shop fascia lettering atlas for the generated buildings: 32 generic (invented, non-brand) trade names,
white lettering on black (a mask; the material colours the board from the building's vertex colour and picks
light or dark lettering by contrast).  2048 x 2048, 2 columns x 16 rows, each cell 1024 x 128 (8:1).
Font: Barlow (SIL OFL 1.1, already in the project under Content/HUD/Fonts).
Output: data/assets/buildings_tex/T_NZB_SignAtlas.png
"""
import os

import numpy as np
import skia

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FONT = os.path.join(REPO, "ue5", "NZDrive", "Content", "HUD", "Fonts", "BarlowHUDSemiCondensed-SemiBold.ttf")
OUT = os.path.join(REPO, "data", "assets", "buildings_tex", "T_NZB_SignAtlas.png")
NAMES = [
    "LAKESIDE OUTDOOR", "ALPINE CAFE", "BAKERY", "PHARMACY", "GELATO", "SKI & BIKE HIRE", "BOOKSHOP", "WINE CELLAR",
    "SOUVENIRS", "MERINO STORE", "BURGER BAR", "THAI KITCHEN", "PIZZERIA", "ESPRESSO", "REAL ESTATE", "TRAVEL CENTRE",
    "ADVENTURE TOURS", "JEWELLERS", "BOUTIQUE", "DAIRY", "BUTCHERY", "ICE CREAM", "SUSHI", "OPTOMETRIST",
    "HAIR STUDIO", "GALLERY", "PUB & GRILL", "NOODLE BAR", "FUDGE SHOP", "OUTDOOR CLOTHING", "BANK", "MEDICAL CENTRE",
]


def main():
    W, H = 2048, 2048
    cw, ch = 1024, 128
    surf = skia.Surface(W, H)
    c = surf.getCanvas()
    c.clear(skia.ColorBLACK)
    tf = skia.Typeface.MakeFromFile(FONT)
    for i, name in enumerate(NAMES):
        col, row = i % 2, i // 2
        x0, y0 = col * cw, row * ch
        size = 86.0
        font = skia.Font(tf, size)
        w = font.measureText(name)
        if w > cw - 80:
            size *= (cw - 80) / w
            font = skia.Font(tf, size)
            w = font.measureText(name)
        paint = skia.Paint(AntiAlias=True, Color=skia.ColorWHITE)
        c.drawString(name, x0 + (cw - w) / 2, y0 + ch / 2 + size * 0.36, font, paint)
    img = surf.makeImageSnapshot()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    img.save(OUT, skia.kPNG)
    print("wrote", OUT, len(NAMES), "names")


if __name__ == "__main__":
    main()
