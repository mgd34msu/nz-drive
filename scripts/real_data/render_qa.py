#!/usr/bin/env python3
"""QA renders for the real-data products (data/real/qa/).

a_aerial4k_roads.jpg               4k aerial mosaic with the game road network (roads_ue5.json) drawn over it
b_<area>_1m_overlay.jpg            1500 x 1000 m crops at 1 m/px with roads (red, true width), OSM building
                                   footprints (yellow) and QLDC parcels (cyan); b_<area>_1m_plain.jpg without overlay
c_<area>_landcover_vs_aerial.jpg   land-cover preview beside the aerial for the same crop
c_landcover_full_4k.png            whole-extent land-cover preview with legend
d_<area>_trees.jpg                 canopy-derived tree points (circle = crown, colour = type) over the aerial
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import rasterio
from rasterio.windows import Window
from PIL import Image, ImageDraw, ImageFont

from common import REAL, QA, REPO, NZDATA, HX, HY, grid, latlon_to_game_cm
sys.path.insert(0, str(Path(__file__).resolve().parent))

Image.MAX_IMAGE_PIXELS = None
W1, H1, _ = grid(1.0)
DX1, DY1 = 2 * HX / W1, 2 * HY / H1

AREAS = {
    # name: (centre lat, centre lon)
    "queenstown_central": (-45.0320, 168.6610),
    "frankton_roundabout": (-45.0200, 168.7330),
}
TREE_AREA = ("rural_shelterbelts_speargrass", (-44.9790, 168.7560))
TREE_COL = {"conifer": (20, 90, 255), "columnar": (255, 230, 0), "broadleaf": (255, 60, 60), "shrub": (200, 120, 255)}


def font(sz=22):
    for p in ("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/noto/NotoSans-Bold.ttf"):
        if Path(p).exists():
            return ImageFont.truetype(p, sz)
    return ImageFont.load_default()


def crop_window(lat, lon, w_m=1500, h_m=1000):
    x, y = latlon_to_game_cm(lat, lon)
    c = int(round((float(x) + HX) / DX1)) - w_m // 2
    r = int(round((float(y) + HY) / DY1)) - h_m // 2
    c = max(0, min(W1 - w_m, c))
    r = max(0, min(H1 - h_m, r))
    return c, r, w_m, h_m


def read_aerial(c, r, w, h):
    with rasterio.open(REAL / "aerial/aerial_1m.tif") as a:
        return np.moveaxis(a.read(window=Window(c, r, w, h)), 0, -1)


def to_px(xs, ys, c0=0, r0=0, sx=1.0, sy=1.0):
    return [((x + HX) / DX1 * sx - c0, (y + HY) / DY1 * sy - r0) for x, y in zip(xs, ys)]


def draw_roads(d, c0, r0, s=1.0, color=(255, 30, 30), width_scale=True, alpha_w=None):
    roads = json.loads((NZDATA / "roads_ue5.json").read_text())
    for rd in roads:
        pts = to_px([p[0] for p in rd["points_cm"]], [p[1] for p in rd["points_cm"]], c0, r0, s, s)
        if len(pts) < 2:
            continue
        wpx = max(1, int(round(rd.get("width_cm", 700) / 100 * s * 0.25))) if width_scale else 1
        d.line(pts, fill=color, width=wpx)


def road_sets():
    """engineered = roads_engineered.json (fixed frame); street = all ways of data/cache/osm/queenstown_roads.json."""
    from roadframe import RoadFrame
    rf = RoadFrame()
    eng = [(np.array(l.coords), w) for l, w in zip(rf.el, rf.ew)]
    st = [(np.array(l.coords), w) for l, w in zip(rf.sl, rf.sw)]
    return eng, st


def draw_centrelines(d, c0, r0, s=1.0):
    eng, st = road_sets()
    for xy, w in st:
        d.line(to_px(xy[:, 0], xy[:, 1], c0, r0, s, s), fill=(255, 150, 0), width=1)
    for xy, w in eng:
        d.line(to_px(xy[:, 0], xy[:, 1], c0, r0, s, s), fill=(255, 20, 20), width=2)


def osm_building_rings():
    env = json.loads((REPO / "data/cache/osm/queenstown_env.json").read_text())
    out = []
    for e in env["elements"]:
        if "building" in e.get("tags", {}) and len(e.get("geometry", [])) >= 3:
            xs, ys = latlon_to_game_cm(np.array([p["lat"] for p in e["geometry"]]), np.array([p["lon"] for p in e["geometry"]]))
            out.append((xs, ys))
    return out


def parcel_rings(bounds):
    f = REAL / "vectors/qldc/parcels_all_game.geojson"
    if not f.exists():
        return []
    x0, y0, x1, y1 = bounds
    out = []
    for ft in json.loads(f.read_text())["features"]:
        g = ft.get("geometry")
        if not g:
            continue
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        for poly in polys:
            for ring in poly:
                a = np.asarray(ring)[:, :2]
                if a[:, 0].max() < x0 or a[:, 0].min() > x1 or a[:, 1].max() < y0 or a[:, 1].min() > y1:
                    continue
                out.append((a[:, 0], a[:, 1]))
    return out


def render_a():
    im = Image.open(REAL / "aerial/aerial_4k.jpg").convert("RGB")
    s = im.size[0] / W1
    d = ImageDraw.Draw(im)
    draw_centrelines(d, 0, 0, s)
    d.rectangle([10, 10, 1250, 50], fill=(0, 0, 0))
    d.text((18, 16), "Aerial 1 m mosaic (4k). red = roads_engineered.json, orange = all ways of queenstown_roads.json", fill="white", font=font(22))
    im.save(QA / "a_aerial4k_roads.jpg", quality=92)


def render_b():
    bld = osm_building_rings()
    for name, (lat, lon) in AREAS.items():
        c, r, w, h = crop_window(lat, lon)
        img = Image.fromarray(read_aerial(c, r, w, h))
        img.save(QA / f"b_{name}_1m_plain.jpg", quality=92)
        ov = img.copy()
        d = ImageDraw.Draw(ov, "RGBA")
        x0 = -HX + c * DX1; y0 = -HY + r * DY1
        bounds = (x0, y0, x0 + w * DX1, y0 + h * DY1)
        for xs, ys in parcel_rings(bounds):
            d.line(to_px(xs, ys, c, r), fill=(0, 255, 255, 200), width=1)
        for xs, ys in bld:
            if xs.max() < bounds[0] or xs.min() > bounds[2] or ys.max() < bounds[1] or ys.min() > bounds[3]:
                continue
            d.polygon(to_px(xs, ys, c, r), outline=(255, 235, 0, 255))
        eng, st = road_sets()
        for xy, wcm in st:
            pts = to_px(xy[:, 0], xy[:, 1], c, r)
            d.line(pts, fill=(255, 150, 0, 90), width=max(2, int(wcm / 100)))
            d.line(pts, fill=(255, 150, 0, 255), width=1)
        for xy, wcm in eng:
            pts = to_px(xy[:, 0], xy[:, 1], c, r)
            d.line(pts, fill=(255, 0, 0, 110), width=max(2, int(wcm / 100)))
            d.line(pts, fill=(255, 0, 0, 255), width=1)
        for ft in json.loads((REAL / "corridor/kerb_channel.geojson").read_text())["features"]:
            g = ft["geometry"]
            parts = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"]
            for part in parts:
                a = np.asarray(part)
                if a[:, 0].max() < bounds[0] or a[:, 0].min() > bounds[2] or a[:, 1].max() < bounds[1] or a[:, 1].min() > bounds[3]:
                    continue
                d.line(to_px(a[:, 0], a[:, 1], c, r), fill=(255, 0, 255, 255), width=1)
        d.rectangle([0, 0, 1500, 34], fill=(0, 0, 0, 170))
        d.text((8, 6), f"{name}: 1 m/px. red = roads_engineered (game width), orange = other OSM ways (game/default width), "
                       f"magenta = QLDC kerb, yellow = OSM buildings, cyan = parcels", fill="white", font=font(15))
        ov.save(QA / f"b_{name}_1m_overlay.jpg", quality=92)


LC_PATH = REAL / "landcover/landcover_2m.png"


def lc_palette():
    leg = json.loads((REAL / "landcover/landcover_legend.json").read_text())
    pal = np.zeros((256, 3), np.uint8)
    for k in leg["classes"]:
        pal[k["id"]] = k["rgb"]
    return pal, leg


def render_c():
    if not LC_PATH.exists():
        return
    pal, leg = lc_palette()
    lc = np.array(Image.open(LC_PATH))
    H2, W2 = lc.shape
    for name, (lat, lon) in list(AREAS.items()) + [TREE_AREA]:
        c, r, w, h = crop_window(lat, lon)
        aer = read_aerial(c, r, w, h)
        # land cover at 2 m -> nearest to the 1 m crop
        cc = np.clip(((np.arange(c, c + w) + 0.5) * DX1 / (2 * HX / W2)).astype(int), 0, W2 - 1)
        rr = np.clip(((np.arange(r, r + h) + 0.5) * DY1 / (2 * HY / H2)).astype(int), 0, H2 - 1)
        lci = pal[lc[rr][:, cc]]
        out = Image.new("RGB", (w * 2 + 10, h + 40), (255, 255, 255))
        out.paste(Image.fromarray(aer), (0, 40))
        out.paste(Image.fromarray(lci), (w + 10, 40))
        d = ImageDraw.Draw(out)
        d.text((8, 8), f"{name}: aerial (left) vs land cover 2 m (right)", fill="black", font=font(22))
        _legend(d, leg, w * 2 - 330, 50)
        out.save(QA / f"c_{name}_landcover_vs_aerial.jpg", quality=92)
    full = Image.fromarray(pal[lc]).resize((4096, int(round(4096 * H2 / W2))), Image.NEAREST)
    d = ImageDraw.Draw(full)
    _legend(d, leg, 3700, 20)
    full.save(QA / "c_landcover_full_4k.png")


def _legend(d, leg, x, y):
    f = font(16)
    d.rectangle([x - 8, y - 8, x + 320, y + 24 * len(leg["classes"]) + 4], fill=(255, 255, 255))
    for i, k in enumerate(leg["classes"]):
        d.rectangle([x, y + i * 24, x + 28, y + i * 24 + 18], fill=tuple(k["rgb"]), outline=(0, 0, 0))
        d.text((x + 36, y + i * 24), f"{k['id']:2d} {k['name']}", fill="black", font=f)


def render_d():
    import csv
    f = REAL / "vegetation/trees.csv"
    if not f.exists():
        return
    name, (lat, lon) = TREE_AREA
    c, r, w, h = crop_window(lat, lon, 1200, 800)
    img = Image.fromarray(read_aerial(c, r, w, h)).resize((w * 2, h * 2), Image.LANCZOS)
    x0 = -HX + c * DX1; y0 = -HY + r * DY1; x1 = x0 + w * DX1; y1 = y0 + h * DY1
    d = ImageDraw.Draw(img, "RGBA")
    n = 0
    with open(f) as fh:
        for row in csv.DictReader(fh):
            x, y = float(row["x_cm"]), float(row["y_cm"])
            if not (x0 <= x < x1 and y0 <= y < y1):
                continue
            px, py = (x - x0) / DX1 * 2, (y - y0) / DY1 * 2
            rad = float(row["crown_diam_m"]) / 2 * 2
            col = TREE_COL.get(row["type"], (255, 255, 255))
            d.ellipse([px - rad, py - rad, px + rad, py + rad], outline=col + (255,), width=2)
            d.ellipse([px - 2, py - 2, px + 2, py + 2], fill=col + (255,))
            n += 1
    hf = REAL / "vegetation/hedges_shelterbelts.geojson"
    nh = 0
    if hf.exists():
        for ft in json.loads(hf.read_text())["features"]:
            a = np.asarray(ft["geometry"]["coordinates"])
            if a[:, 0].max() < x0 or a[:, 0].min() > x1 or a[:, 1].max() < y0 or a[:, 1].min() > y1:
                continue
            pts = [((x - x0) / DX1 * 2, (y - y0) / DY1 * 2) for x, y in a[:, :2]]
            col = (0, 255, 0, 255) if ft["properties"]["class"] == "hedge" else (255, 255, 255, 255)
            d.line(pts, fill=col, width=4)
            nh += 1
    d.rectangle([0, 0, w * 2, 40], fill=(0, 0, 0, 170))
    d.text((8, 8), f"{name}: {nh} hedge (green) / shelterbelt (white) lines; {n} canopy-derived trees (circle = crown diameter). blue conifer, yellow columnar/poplar, "
                   f"red broadleaf/willow, violet shrub. 0.5 m/px display", fill="white", font=font(20))
    img.save(QA / f"d_{name}_trees.jpg", quality=92)
    # second panel: CHM of the same area
    with rasterio.open(REAL / "vegetation/chm_1m.tif") as a:
        chm = a.read(1, window=Window(c, r, w, h))
    v = np.clip(np.nan_to_num(chm) / 30.0, 0, 1)
    rgb = (np.stack([v, v ** 0.5, 1 - v], -1) * 255).astype(np.uint8)
    rgb[np.nan_to_num(chm) < 1.0] = 0
    Image.fromarray(rgb).save(QA / f"d_{name}_chm.png")


if __name__ == "__main__":
    which = sys.argv[1:] or ["a", "b", "c", "d"]
    for k in which:
        globals()[f"render_{k}"]()
        print("rendered", k)
