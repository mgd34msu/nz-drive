#!/usr/bin/env python3
"""Street-level evidence for lot frontages from KartaView frames (CC BY-SA 4.0, reference only).

For every planned lot with a road frontage on the given streets, pick the dashcam frame that sees the frontage best
(6-28 m away, 20-70 deg off the heading), download the 1280 px frame (cached in the buildings agent's KartaView
cache), mark each lot's frontage on it with a numbered label, and write review sheets. Observations are then
recorded by hand in data/work/lots/evidence/kartaview_frontages.json and read by build_lot_plan.py.

  .venv/bin/python -I scripts/lots/kv_frontages.py "Melbourne Street,Dublin Street,Hallenstein Street" [hfov_deg]
Output: data/work/lots/kv/sheet_<nn>.jpg, data/work/lots/kv/index.json
"""
import json
import math
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, "/home/buzzkill/Projects/nz-drive/scripts/nzarch")
import lots_common as L  # noqa: E402
import kartaview as KV  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402
from shapely.geometry import Point  # noqa: E402

OUT = L.WORK / "kv"


def main():
    streets = [s.strip().lower() for s in sys.argv[1].split(",")]
    hfov = float(sys.argv[2]) if len(sys.argv) > 2 else 95.0
    f_px = 640.0 / math.tan(math.radians(hfov / 2))
    OUT.mkdir(parents=True, exist_ok=True)
    plan = json.load(open(L.WORK / "plan/lots_plan.json"))
    lots = {l["pid"]: l for l in plan["lots"]}
    F = L.read_frontages()
    targets = []
    for pid, lst in F.items():
        if pid not in lots:
            continue
        for g, p in lst:
            if (p.get("street") or "").lower() in streets and g.length > 3:
                m = g.interpolate(0.5, normalized=True)
                targets.append((pid, m.x, m.y, p.get("street"), p.get("address")))
    P = json.load(open(os.path.join(KV.W, "photos.json")))
    frames = []
    xs = [t[1] for t in targets]
    ys = [t[2] for t in targets]
    if not targets:
        print("no frontages")
        return
    bx0, bx1, by0, by1 = min(xs) - 40, max(xs) + 40, min(ys) - 40, max(ys) + 40
    for ph in P:
        x, y = L.latlon_to_m(float(ph["lat"]), float(ph["lng"]))
        if bx0 <= x <= bx1 and by0 <= y <= by1:
            frames.append((ph, x, y, float(ph["heading"])))
    best = {}
    for (pid, mx, my, st, addr) in targets:
        cand = None
        for ph, x, y, h in frames:
            dx, dy = mx - x, my - y
            d = math.hypot(dx, dy)
            if not 6 <= d <= 28:
                continue
            b = math.degrees(math.atan2(dx, -dy))
            rel = (b - h + 180) % 360 - 180
            if not 20 <= abs(rel) <= 70:
                continue
            score = abs(abs(rel) - 40) / 30 + abs(d - 13) / 10 + (0.3 if str(ph.get("shotDate", ""))[:4] < "2019" else 0)
            if cand is None or score < cand[0]:
                cand = (score, ph, d, rel)
        if cand:
            best.setdefault(cand[1]["id"], (cand[1], []))[1].append((pid, cand[2], cand[3], st, addr))
    try:
        font = ImageFont.truetype(str(L.REPO / "data/assets/civil/fonts/Overpass-VF.ttf"), 26)
    except Exception:
        font = ImageFont.load_default()
    index = {"frames": [], "lots": {}}
    imgs = []
    n = 0
    for fid, (ph, items) in sorted(best.items(), key=lambda kv: -len(kv[1][1])):
        fp = os.path.join(KV.W, "lth", f"{fid}.jpg")
        if not KV.fetch(ph.get("imageLthUrl") or ph.get("fileurlLTh"), fp):
            continue
        im = Image.open(fp).convert("RGB").resize((1280, 720))
        d = ImageDraw.Draw(im)
        for (pid, dist, rel, st, addr) in items:
            n += 1
            fwd = dist * math.cos(math.radians(rel))
            x = 640 + f_px * math.tan(math.radians(rel))
            y = 360 + f_px * 1.4 / max(fwd, 2.0)
            x, y = max(20, min(1260, x)), max(20, min(700, y))
            d.ellipse([x - 9, y - 9, x + 9, y + 9], outline=(255, 255, 0), width=3)
            d.text((x + 10, y - 34), str(n), fill=(255, 255, 0), font=font, stroke_width=3, stroke_fill=(0, 0, 0))
            index["lots"][str(n)] = {"pid": pid, "frame": fid, "dist_m": round(dist, 1), "rel_deg": round(rel, 1), "street": st, "address": addr,
                                     "page": f"https://kartaview.org/details/{ph['sequenceId']}/{ph['sequenceIndex']}"}
        d.text((10, 10), f"frame {fid} {str(ph.get('shotDate', ''))[:10]} heading {ph['heading']}", fill=(255, 255, 255), font=font, stroke_width=2, stroke_fill=(0, 0, 0))
        imgs.append(im)
        index["frames"].append({"id": fid, "lots": [i[0] for i in items]})
    for k in range(0, len(imgs), 2):
        pair = imgs[k:k + 2]
        sheet = Image.new("RGB", (1280, 720 * len(pair)))
        for j, im in enumerate(pair):
            sheet.paste(im, (0, 720 * j))
        sheet.save(OUT / f"sheet_{k // 2:02d}.jpg", quality=82)
    json.dump(index, open(OUT / "index.json", "w"), indent=1)
    print(f"{len(targets)} frontages, {len(index['lots'])} seen in {len(imgs)} frames -> {(len(imgs) + 1) // 2} sheets in {OUT}")


if __name__ == "__main__":
    main()
