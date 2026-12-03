#!/usr/bin/env python3
"""Plan-view previews of the lot plan over the real parcels (lots agent).

Each sheet: [aerial 1 m (analysis reference only, never shown in game) | lot plan] for a window, then a strip of
the reference photos of the same streets. Output: data/work/lots/preview/plan_<name>.jpg
Run after build_lot_plan.py:  .venv/bin/python scripts/lots/render_plan_preview.py [names...]
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lots_common as L  # noqa: E402

R = L.REPO
import os
SC = float(os.environ.get("NZ_LOTS_PREVIEW_SC", "3.0"))          # px per metre
HALF = float(os.environ.get("NZ_LOTS_PREVIEW_HALF", "110.0"))      # window half size (m)

# name: (lat, lon, [reference photos])
SITES = {
    "qt_hill_melbourne_dublin_block": (-45.0321, 168.6683, ["queenstown_hill_frankton_rd/queenstown_hill_frankton_rd_04*", "queenstown_hill_frankton_rd/queenstown_hill_frankton_rd_01*", "queenstown_hill_frankton_rd/queenstown_hill_frankton_rd_02*"]),
    "qt_hill_dublin_melbourne": (-45.0336, 168.6688, ["queenstown_hill_frankton_rd/queenstown_hill_frankton_rd_04*", "queenstown_hill_frankton_rd/queenstown_hill_frankton_rd_01*", "queenstown_hill_frankton_rd/queenstown_hill_frankton_rd_02*"]),
    "qt_hallenstein": (-45.0300, 168.6640, ["queenstown_hill_frankton_rd/queenstown_hill_frankton_rd_09*", "queenstown_hill_frankton_rd/queenstown_hill_frankton_rd_03*"]),
    "qt_central": (-45.0318, 168.6610, ["queenstown_centre/queenstown_centre_01*", "queenstown_centre/queenstown_centre_04*", "queenstown_centre/queenstown_centre_11*"]),
    "frankton": (-45.0192, 168.7318, ["frankton/frankton_04*", "frankton/frankton_01*", "queenstown_hill_frankton_rd/queenstown_hill_frankton_rd_03*"]),
    "lake_hayes_estate": (-45.0030, 168.7880, ["lake_hayes_ladies_mile/lake_hayes_ladies_mile_10*", "lake_hayes_ladies_mile/lake_hayes_ladies_mile_11*"]),
    "arrowtown_buckingham": (-44.9387, 168.8328, ["arrowtown/arrowtown_02*", "arrowtown/arrowtown_15*", "arrowtown/arrowtown_17*"]),
    "arrowtown_centennial": (-44.9470, 168.8414, ["arrowtown/arrowtown_03*", "wakatipu_rural/wakatipu_rural_03*"]),
    "speargrass_flat": (-44.9632, 168.7947, ["wakatipu_rural/wakatipu_rural_02*", "wakatipu_rural/wakatipu_rural_04*", "nz_road_details/nz_road_details_15*"]),
    "malaghans_rd": (-44.9520, 168.7588, ["wakatipu_rural/wakatipu_rural_01*", "nz_road_details/nz_road_details_11*", "nz_road_details/nz_road_details_20*"]),
}

FCOL = {"paling_18": (150, 95, 50), "paling_12": (200, 140, 80), "picket_10": (255, 255, 255), "slat_12": (90, 60, 40),
        "slat_18": (60, 40, 25), "pool_12": (20, 20, 20), "postrail": (190, 190, 170), "postwire": (230, 200, 60),
        "chainlink": (160, 170, 180), "yard_rail": (200, 120, 60), "wall_block": (230, 120, 220), "wall_schist": (120, 120, 255)}
SCOL = {"concrete": (205, 205, 200), "asphalt": (75, 75, 78), "aggregate": (170, 160, 140), "pavers": (140, 120, 115),
        "gravel": (215, 205, 170), "schistflag": (150, 150, 160)}
CARCOL = {"hatch": (230, 40, 40), "sedan": (40, 90, 230), "suv": (240, 240, 60), "ute": (255, 140, 0), "van": (250, 250, 250), "camper": (0, 220, 220)}


def latlon(lat, lon):
    return L.latlon_to_m(lat, lon)


def aerial_crop(x0, y0, x1, y1):
    idx = json.load(open(R / "data/real/aerial/tiles_1m/index.json"))
    g = idx["grid"]
    c0 = int((x0 * 100 - g["x0_cm"]) / g["dx_cm"])
    r0 = int((y0 * 100 - g["y0_cm"]) / g["dy_cm"])
    w = int((x1 - x0) * 100 / g["dx_cm"])
    h = int((y1 - y0) * 100 / g["dy_cm"])
    out = Image.new("RGB", (w, h), (0, 0, 0))
    for t in idx["tiles"]:
        if t["col0"] + t["cols"] < c0 or t["col0"] > c0 + w or t["row0"] + t["rows"] < r0 or t["row0"] > r0 + h:
            continue
        im = Image.open(R / "data/real/aerial/tiles_1m" / t["file"]).convert("RGB")
        out.paste(im, (t["col0"] - c0, t["row0"] - r0))
    return out


def render(name, plan, parcels, bpolys, corridor):
    lat, lon, refs = SITES[name]
    cx, cy = latlon(lat, lon)
    x0, y0, x1, y1 = cx - HALF, cy - HALF, cx + HALF, cy + HALF
    W = int(2 * HALF * SC)

    def P(x, y):
        return ((x - x0) * SC, (y - y0) * SC)
    im = Image.new("RGB", (W, W), (96, 120, 70))
    d = ImageDraw.Draw(im, "RGBA")
    for g, band, _ in corridor:
        if not g.intersects(_box(x0, y0, x1, y1)):
            continue
        col = {"seal": (60, 60, 62), "kerb_channel": (180, 180, 180), "footpath": (170, 170, 165), "berm": (110, 150, 80), "shoulder": (130, 120, 100)}.get(band)
        if col is None:
            continue
        for poly in getattr(g, "geoms", [g]):
            if poly.geom_type == "Polygon":
                d.polygon([P(*c) for c in poly.exterior.coords], fill=col)
    for cls_, geom in plan.get("planting", []):
        cs = geom["coordinates"][0] if geom["type"] == "Polygon" else None
        if not cs or not any(x0 * 100 < c[0] < x1 * 100 and y0 * 100 < c[1] < y1 * 100 for c in cs):
            continue
        col = {"lawn": (120, 170, 80), "bed": (60, 95, 45)}.get(cls_)
        if col:
            d.polygon([P(c[0] / 100, c[1] / 100) for c in cs], fill=col)
    for s_ in plan.get("cp_lines", []):
        if x0 * 100 < s_[0] < x1 * 100 and y0 * 100 < s_[1] < y1 * 100:
            d.line([P(s_[0] / 100, s_[1] / 100), P(s_[2] / 100, s_[3] / 100)], fill=(235, 235, 235), width=1)
    for lot in plan["lots"]:
        if not (x0 - 60 < lot["cx"] < x1 + 60 and y0 - 60 < lot["cy"] < y1 + 60):
            continue
        dv = lot.get("driveway")
        if dv:
            for poly in _polys(dv["poly"]):
                d.polygon([P(*c) for c in poly[0]], fill=SCOL.get(dv["surface"], (200, 0, 200)))
            cxp = P(*dv["cross"])
            d.ellipse([cxp[0] - 3, cxp[1] - 3, cxp[0] + 3, cxp[1] + 3], outline=(255, 0, 0))
        pa = lot.get("path")
        if pa:
            d.line([P(*c) for c in pa["line"]], fill=SCOL.get(pa["surface"], (255, 0, 255)), width=max(2, int(1.0 * SC)))
    for pid, g in parcels:
        if g.intersects(_box(x0, y0, x1, y1)):
            d.line([P(*c) for c in g.exterior.coords], fill=(255, 255, 255, 70), width=1)
    for g in bpolys:
        if g.intersects(_box(x0, y0, x1, y1)):
            d.polygon([P(*c) for c in g.exterior.coords], fill=(170, 60, 50), outline=(40, 20, 20))
    for r in plan["fence_runs"]:
        pts = r["pts"]
        if not any(x0 - 5 < p[0] < x1 + 5 and y0 - 5 < p[1] < y1 + 5 for p in pts):
            continue
        w = max(2, int(SC * (0.8 if r["role"] == "front" else 0.5)))
        d.line([P(*p) for p in pts], fill=FCOL.get(r["type"], (255, 0, 255)), width=w)
    for wl in plan["walls"]:
        d.line([P(*p) for p in wl["pts"]], fill=(255, 30, 30), width=5)
    for mesh, lst in plan["props"].items():
        for t in lst:
            if not (x0 < t[0] < x1 and y0 < t[1] < y1):
                continue
            px, py = P(t[0], t[1])
            col = (255, 255, 0) if "Letterbox" in mesh else (0, 255, 0) if "Bin" in mesh else (0, 200, 255) if "Cloth" in mesh else (0, 120, 0) if "Tank" in mesh else (255, 255, 255)
            d.rectangle([px - 2, py - 2, px + 2, py + 2], fill=col)
    for c in plan["cars"] + plan.get("street_cars", []):
        if not (x0 < c["x"] < x1 and y0 < c["y"] < y1):
            continue
        a = math.radians(c["yaw"])
        ux, uy = math.cos(a), math.sin(a)
        vx, vy = -uy, ux
        hl, hw = 2.25, 0.9
        pts = [P(c["x"] + ux * sx * hl + vx * sy * hw, c["y"] + uy * sx * hl + vy * sy * hw) for sx, sy in ((1, 1), (1, -1), (-1, -1), (-1, 1))]
        d.polygon(pts, fill=CARCOL.get(c["cls"], (255, 0, 255)), outline=(0, 0, 0))
        nose = P(c["x"] + ux * hl, c["y"] + uy * hl)
        d.ellipse([nose[0] - 2, nose[1] - 2, nose[0] + 2, nose[1] + 2], fill=(0, 0, 0))
    ae = aerial_crop(x0, y0, x1, y1).resize((W, W))
    sheet = Image.new("RGB", (2 * W + 10, W + 330), (25, 25, 25))
    sheet.paste(ae, (0, 0))
    sheet.paste(im, (W + 10, 0))
    # legend
    dd = ImageDraw.Draw(sheet)
    try:
        f = ImageFont.truetype(str(R / "data/assets/civil/fonts/Overpass-VF.ttf"), 14)
    except Exception:
        f = ImageFont.load_default()
    dd.text((8, 6), f"{name}: aerial 1 m (analysis reference only)", fill=(255, 255, 0), font=f)
    dd.text((W + 18, 6), "lot plan (fences by type, red = retaining wall, driveways by surface, cars)", fill=(255, 255, 0), font=f)
    lx = 8
    for k, c in FCOL.items():
        dd.rectangle([lx, W + 4, lx + 12, W + 14], fill=c)
        dd.text((lx + 15, W + 1), k, fill=(220, 220, 220), font=f)
        lx += 15 + int(dd.textlength(k, font=f)) + 12
    # reference photos
    x = 0
    for pat in refs:
        fs = sorted((R / "data/reference").glob(pat + ".jpg"))
        if not fs:
            continue
        ph = Image.open(fs[0]).convert("RGB")
        ph.thumbnail((int((2 * W + 10) / max(1, len(refs))) - 6, 300))
        sheet.paste(ph, (x, W + 24))
        x += ph.width + 6
    out = L.WORK / "preview" / f"plan_{name}{os.environ.get('NZ_LOTS_PREVIEW_TAG', '')}.jpg"
    sheet.save(out, quality=88)
    return out


def _box(x0, y0, x1, y1):
    from shapely.geometry import box
    return box(x0, y0, x1, y1)


def _polys(gj):
    if gj["type"] == "Polygon":
        return [gj["coordinates"]]
    if gj["type"] == "MultiPolygon":
        return gj["coordinates"]
    return []


def main():
    from shapely.geometry import Polygon
    names = sys.argv[1:] or list(SITES)
    plan = json.load(open(L.WORK / "plan/lots_plan.json"))
    sc = L.WORK / "plan/street_cars.json"
    if sc.exists():
        plan["street_cars"] = json.load(open(sc))["cars"]
    pl = L.NZDATA / "lots_planting.geojson"
    if pl.exists():
        plan["planting"] = [(f["properties"]["class"], f["geometry"]) for f in json.load(open(pl))["features"] if f["properties"]["class"] in ("lawn", "bed")]
    cpp = L.OUT_DIR / "lots_carparks.json"
    if cpp.exists():
        plan["cp_lines"] = json.load(open(cpp))["lines"]
    parcels = [(pid, p["geom"] if p["geom"].geom_type == "Polygon" else max(p["geom"].geoms, key=lambda q: q.area)) for pid, p in L.read_parcels().items()]
    bpolys = []
    for b in L.read_buildings():
        g = Polygon(b["poly"])
        if g.is_valid:
            bpolys.append(g)
    corridor = L.read_road_corridor()
    for n in names:
        print(render(n, plan, parcels, bpolys, corridor))


if __name__ == "__main__":
    main()
