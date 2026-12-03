"""Archetype comparison sheet: reference photograph(s) beside the matched render(s).

  .venv/bin/python -I scripts/nzarch/sheet.py <out.jpg> <title> <photo>|<render>|<photo caption>|<render caption> [...]
Each pair becomes one row (photo left, render right, both scaled to the same height).
"""
import sys

from PIL import Image, ImageDraw, ImageFont

FONT = "/usr/share/fonts/gsfonts/NimbusSans-Regular.otf"
FONTB = "/usr/share/fonts/gsfonts/NimbusSans-Bold.otf"


def font(p, s):
    try:
        return ImageFont.truetype(p, s)
    except Exception:  # noqa
        return ImageFont.load_default()


def label(im, text, f):
    d = ImageDraw.Draw(im)
    x0, y0, x1, y1 = d.textbbox((0, 0), text, font=f)
    d.rectangle((6, 6, 6 + x1 - x0 + 14, 6 + y1 - y0 + 12), fill=(20, 20, 20))
    d.text((13, 10 - y0 + 2), text, font=f, fill=(255, 255, 255))


def main():
    out, title = sys.argv[1], sys.argv[2]
    rows = []
    H = 820
    for spec in sys.argv[3:]:
        parts = spec.split("|")
        f = font(FONT, 22)
        if len(parts) == 2:
            a = Image.open(parts[0]).convert("RGB")
            a = a.resize((int(a.width * H / a.height), H), Image.LANCZOS)
            label(a, parts[1], f)
            rows.append((a, None))
            continue
        ph, rd, cph, crd = parts
        a = Image.open(ph).convert("RGB")
        b = Image.open(rd).convert("RGB")
        a = a.resize((int(a.width * H / a.height), H), Image.LANCZOS)
        b = b.resize((int(b.width * H / b.height), H), Image.LANCZOS)
        label(a, cph, f)
        label(b, crd, f)
        rows.append((a, b))
    W = max(a.width + (b.width + 12 if b else 0) for a, b in rows)
    TH = 64
    sheet = Image.new("RGB", (W, TH + sum(H + 12 for _ in rows)), (28, 28, 28))
    d = ImageDraw.Draw(sheet)
    d.text((14, 16), title, font=font(FONTB, 30), fill=(240, 240, 240))
    y = TH
    for a, b in rows:
        sheet.paste(a, (0, y))
        if b:
            sheet.paste(b, (a.width + 12, y))
        y += H + 12
    sheet.save(out, quality=90)
    print(out)


if __name__ == "__main__":
    main()
