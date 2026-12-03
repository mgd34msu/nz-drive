#!/usr/bin/env python3
"""
NZ-Drive signage builder (v55, civil-structures agent).

Rebuilds every road sign in the map from evidence, in this order of preference, and records the source per sign:
  1. qldc_ramm  - Queenstown Lakes District Council RAMM sign register (data/real/vectors/qldc/signs_game.geojson):
                  real position, sign type, legend, plate size, mounting height and post count (deduplicated by
                  sign_id; the export repeats each record three times).
  2. osm        - OpenStreetMap highway=give_way / stop nodes and maxspeed changes where RAMM has no matching sign
                  (state highways are Waka Kotahi assets and are mostly missing from the council register).
  3. rule:*     - Traffic Control Devices Rule / TCD Manual placement where neither source has the sign:
                  street-name blades at named intersections, speed-limit signs both sides at limit changes,
                  roundabout give-way, one-lane-bridge priority pairs, curve warning + advisory speed + chevron
                  alignment markers on substandard curves, route shields and green direction signs with network
                  distances to real destinations at state-highway junctions.

Each sign face is drawn as vector artwork (scripts/nz_sign_faces.py) and packed into texture atlases.

Outputs
  ue5/NZDrive/Content/NZData/civil_signs.json  - posts with plates (position, yaw, size, height, atlas rect, source)
  data/assets/civil/signs/NZSignAtlas_<n>.png  - 4096 px RGBA atlas pages (alpha = plate outline)
  ue5/NZDrive/Content/NZData/signs_ue5.json    - left untouched (legacy v54 format) unless --legacy is given
Coordinates: UE world cm, X east, Y south. Left-hand traffic: the driver's left of travel direction t=(tx,ty)
is (ty, -tx).
"""
import collections
import json
import math
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "ue5/NZDrive/Content/Python"))
import nz_road_xsection as xsec  # noqa: E402  (roads agent's cross-section rules, read only)

NZDATA = os.path.join(ROOT, "ue5/NZDrive/Content/NZData")
RAW_ROADS = os.path.join(NZDATA, "roads_ue5_raw.json")
ENG_ROADS = os.path.join(NZDATA, "roads_engineered.json")
RAMM = os.path.join(ROOT, "data/real/vectors/qldc/signs_game.geojson")
LIGHTS = os.path.join(ROOT, "data/real/vectors/qldc/streetlights_game.geojson")
OSM_CIVIL = os.path.join(ROOT, "data/cache/osm/civil/civil_osm.json")
OSM_ROADS = os.path.join(ROOT, "data/cache/osm/queenstown_roads.json")
MANIFEST = os.path.join(NZDATA, "map_manifest.json")
OUT_JSON = os.path.join(NZDATA, "civil_signs.json")
ATLAS_DIR = os.path.join(ROOT, "data/assets/civil/signs")
NOTES = os.path.join(ROOT, "data/work/civil/signs_report.json")

HALF_X, HALF_Y = 944690.0, 612257.0
ATLAS = 4096
PAD = 6

# ---- mounting / offset standards (TCD Manual Part 1 & MOTSAM; see data/work/civil/standards.md)
URBAN_BOTTOM_CM = 210.0       # underside of lowest plate, urban (>= 2.0 m, 2.1 m where over a footpath/berm)
RURAL_BOTTOM_CM = 150.0       # rural: 1.5 m to underside
ISLAND_BOTTOM_CM = 30.0       # keep-left discs on islands
RURAL_POST_OFFSET_CM = 300.0  # post beyond seal edge, rural >= 70 km/h (sign edge 2-5 m from seal edge)
LOWSPEED_POST_OFFSET_CM = 200.0
URBAN_POST_OFFSET_CM = 90.0   # kerbed streets: 0.6 m behind the kerb face (kerb face = seal edge + 0.3 m)
MIN_CLEAR_CM = 55.0           # nothing closer than this to any seal edge
TURN_AWAY_DEG = 5.0           # plates turned ~5 deg away from the road to avoid specular glare


def in_map(x, y):
    return abs(x) < HALF_X and abs(y) < HALF_Y


# ======================================================================================= road network index
class Net:
    CELL = 2500.0

    def __init__(self, roads, built_ids):
        self.roads = roads
        self.segs = []
        self.grid = collections.defaultdict(list)
        self.built = built_ids
        for ri, r in enumerate(roads):
            xs = xsec.cross_section(r)
            r["_seal"] = float(xs["seal_half_m"]) * 100.0
            r["_kerb"] = bool(xs["kerb_left"] or xs["kerb_right"])
            r["_norm"] = norm_name(r.get("name", ""))
            p = r["points_cm"]
            n = len(p)
            closed = bool(r.get("closed_loop"))
            cum = 0.0
            for i in range(n if closed else n - 1):
                a, b = p[i], p[(i + 1) % n]
                dx, dy = b[0] - a[0], b[1] - a[1]
                L = math.hypot(dx, dy)
                if L < 5.0:
                    continue
                si = len(self.segs)
                self.segs.append((a[0], a[1], b[0], b[1], dx / L, dy / L, L, ri, cum, i))
                cum += L
                for cx in range(int(math.floor(min(a[0], b[0]) / self.CELL)) - 1, int(math.floor(max(a[0], b[0]) / self.CELL)) + 2):
                    for cy in range(int(math.floor(min(a[1], b[1]) / self.CELL)) - 1, int(math.floor(max(a[1], b[1]) / self.CELL)) + 2):
                        self.grid[(cx, cy)].append(si)
            r["_len"] = cum

    def near(self, x, y, radius=4000.0, name=None, pred=None):
        """Nearest segment -> (dist, seg_index, t, px, py). name: prefer that normalised road name."""
        best = None
        rc = int(radius // self.CELL) + 1
        cx0, cy0 = int(math.floor(x / self.CELL)), int(math.floor(y / self.CELL))
        seen = set()
        for cx in range(cx0 - rc, cx0 + rc + 1):
            for cy in range(cy0 - rc, cy0 + rc + 1):
                for si in self.grid.get((cx, cy), ()):
                    if si in seen:
                        continue
                    seen.add(si)
                    s = self.segs[si]
                    r = self.roads[s[7]]
                    if name is not None and r["_norm"] != name:
                        continue
                    if pred is not None and not pred(r):
                        continue
                    ax, ay, bx, by = s[0], s[1], s[2], s[3]
                    vx, vy = bx - ax, by - ay
                    l2 = vx * vx + vy * vy
                    t = max(0.0, min(1.0, ((x - ax) * vx + (y - ay) * vy) / l2))
                    px, py = ax + vx * t, ay + vy * t
                    d = math.hypot(x - px, y - py)
                    if d <= radius and (best is None or d < best[0]):
                        best = (d, si, t, px, py)
        return best

    def clearance(self, x, y, radius=3000.0, skip_ri=None):
        """Smallest (distance to centreline - seal half width) over all roads near (x, y)."""
        best = 1e9
        cx0, cy0 = int(math.floor(x / self.CELL)), int(math.floor(y / self.CELL))
        for cx in (cx0 - 1, cx0, cx0 + 1):
            for cy in (cy0 - 1, cy0, cy0 + 1):
                for si in self.grid.get((cx, cy), ()):
                    s = self.segs[si]
                    if skip_ri is not None and s[7] == skip_ri:
                        continue
                    vx, vy = s[2] - s[0], s[3] - s[1]
                    l2 = vx * vx + vy * vy
                    t = max(0.0, min(1.0, ((x - s[0]) * vx + (y - s[1]) * vy) / l2))
                    d = math.hypot(x - s[0] - vx * t, y - s[1] - vy * t) - self.roads[s[7]]["_seal"]
                    best = min(best, d)
        return best

    def walk(self, si, t, direction, dist):
        """Point and heading after walking dist cm along the road from segment si/t (direction +1/-1)."""
        s = self.segs[si]
        ri = s[7]
        r = self.roads[ri]
        p = r["points_cm"]
        ch = s[8] + s[6] * t + direction * dist
        ch = max(0.0, min(r["_len"], ch))
        return self.at_chainage(ri, ch)

    def at_chainage(self, ri, ch):
        r = self.roads[ri]
        p = r["points_cm"]
        acc = 0.0
        for i in range(len(p) - 1):
            a, b = p[i], p[i + 1]
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            if L < 1e-3:
                continue
            if acc + L >= ch or i == len(p) - 2:
                t = max(0.0, min(1.0, (ch - acc) / L))
                return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, (b[0] - a[0]) / L, (b[1] - a[1]) / L)
            acc += L
        return (p[-1][0], p[-1][1], 1.0, 0.0)

    def heading_change(self, ri, ch0, ch1):
        """Signed heading change (deg) from chainage ch0 to ch1 (positive = turning right in UE X-east/Y-south)."""
        a = self.at_chainage(ri, ch0)
        b = self.at_chainage(ri, ch1)
        h0 = math.atan2(a[3], a[2])
        h1 = math.atan2(b[3], b[2])
        d = math.degrees(h1 - h0)
        return (d + 180.0) % 360.0 - 180.0


ABBR = {"st": "street", "rd": "road", "ave": "avenue", "av": "avenue", "cr": "crescent", "cres": "crescent",
        "pl": "place", "dr": "drive", "tce": "terrace", "ln": "lane", "hwy": "highway", "ct": "court",
        "cl": "close", "pde": "parade", "gr": "grove", "wy": "way", "hts": "heights", "mt": "mount", "sq": "square"}


def norm_name(n):
    n = re.sub(r"\(.*?\)", "", (n or "").lower())
    n = re.sub(r"[^a-z0-9 ]", " ", n)
    words = [ABBR.get(w, w) for w in n.split()]
    return " ".join(words)


# ======================================================================================= faces & atlas
class FaceBook:
    def __init__(self):
        self.specs = []
        self.index = {}

    def get(self, spec):
        import nz_sign_faces as F
        spec = F.canonical(dict(spec))
        spec["w"] = int(round(float(spec["w"]) / 10.0) * 10)
        spec["h"] = int(round(float(spec["h"]) / 10.0) * 10)
        key = json.dumps(spec, sort_keys=True)
        if key not in self.index:
            self.index[key] = len(self.specs)
            self.specs.append(spec)
        return self.index[key]

    def build_atlas(self):
        """Pack faces into 4096 atlases: set 'R' (rectangular plates, opaque, saved RGB -> BC1 in game) and set 'M'
        (shaped plates with an alpha outline -> masked material)."""
        import nz_sign_faces as F
        from PIL import Image
        os.makedirs(ATLAS_DIR, exist_ok=True)
        for fn in os.listdir(ATLAS_DIR):
            if fn.startswith("NZSignAtlas") and fn.endswith(".png"):
                os.remove(os.path.join(ATLAS_DIR, fn))
        imgs, sets = [], []
        for s in self.specs:
            try:
                im = F.render(s)
            except Exception as ex:  # never lose a sign to an artwork bug: fall back to a text plate
                print("[NZSigns] face render failed", s, ex)
                im = F.render({"kind": "text", "w": s["w"], "h": s["h"] or s["w"], "lines": [s.get("kind", "?")], "bg": "white", "fg": "black"})
            imgs.append(im)
            sets.append("R" if F.is_opaque(s) else "M")
        rects = [None] * len(imgs)
        counts = {}
        for aset in ("R", "M"):
            idx = [i for i in range(len(imgs)) if sets[i] == aset]
            order = sorted(idx, key=lambda i: -imgs[i].height)
            pages = []
            page = Image.new("RGBA", (ATLAS, ATLAS), (0, 0, 0, 0))
            x = y = shelf = 0
            for i in order:
                im = imgs[i]
                w, h = im.width + 2 * PAD, im.height + 2 * PAD
                if x + w > ATLAS:
                    x, y, shelf = 0, y + shelf, 0
                if y + h > ATLAS:
                    pages.append(page)
                    page = Image.new("RGBA", (ATLAS, ATLAS), (0, 0, 0, 0))
                    x = y = shelf = 0
                rgb = im.convert("RGB").resize((w, h), Image.NEAREST)
                canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                canvas.paste(rgb, (0, 0))
                canvas.putalpha(0)
                canvas.paste(im, (PAD, PAD))
                if aset == "R":
                    # opaque set: fill transparent corners with the plate colour so square corners read cleanly
                    bgc = im.getpixel((im.width // 2, max(1, im.height // 30)))
                    solid = Image.new("RGBA", (w, h), bgc[:3] + (255,))
                    solid.alpha_composite(canvas)
                    canvas = solid
                page.paste(canvas, (x, y))
                rects[i] = (aset, len(pages), (x + PAD) / ATLAS, (y + PAD) / ATLAS, im.width / ATLAS, im.height / ATLAS)
                x += w
                shelf = max(shelf, h)
            if idx:
                pages.append(page)
            for k, pg in enumerate(pages):
                out = pg.convert("RGB") if aset == "R" else pg
                out.save(os.path.join(ATLAS_DIR, f"NZSignAtlas{aset}_{k}.png"))
            counts[aset] = len(pages)
        return rects, counts


# ======================================================================================= RAMM classification
def colour(c, default):
    import nz_sign_faces as F
    c = (c or "").strip().lower()
    return F.RAMM_COLOUR.get(c, default)


def num_in(s, default=None):
    m = re.search(r"(\d+)", s or "")
    return int(m.group(1)) if m else default


def clean_legend(s):
    s = (s or "").strip()
    if s.upper() in ("N/A", "NA", "NONE", "UNKNOWN", "NO LEGEND", "") or s.startswith("[") and s.endswith("]") and "symbol" in s.lower():
        return ""
    return s.replace("[", "").replace("]", "").replace('"', "").strip()


def arrow_from(s):
    s = (s or "").lower()
    if "double" in s or "both" in s or "<>" in s:
        return "both"
    if "left" in s or s.strip().startswith("<"):
        return "left"
    if "right" in s or ">" in s or "arrow" in s:
        return "right"
    return None


def split_lines(text, max_chars=18):
    words = text.split()
    lines, cur = [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > max_chars:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        lines.append(cur)
    return lines[:4]


SKIP_CLASSES = ("Temporary Warning Signs", "Water Safety Signage")
SKIP_TYPES = ("Stone Street Name", "Billboard", "Inground", "Bus timetable", "MS Parking Meter")

WARN_PICTO = [
    ("Curve - 15 to 90", "curve"), ("Curve - 90 to 120", "sharp"), ("Curve - Greater Than 120", "sharp"),
    ("Sharp Curve", "sharp"), ("Reverse Curves", "winding"), ("Reverse Curve", "reverse"), ("Winding Road", "winding"),
    ("Hump", "hump"), ("Children", "children"), ("Pedestrian Crossing", "pedestrian"), ("Pedestrians", "pedestrian"),
    ("Cyclists", "cyclist"), ("Horses", "horse"), ("Stock (Sheep)", "sheep"), ("Stock", "cattle"), ("Aircraft", "aircraft"),
    ("Trucks", "truck"), ("Slips/Falling", "rocks"), ("Slippery Surface", "slippery"),
    ("Road Narrows (Both", "narrows"), ("Road Narrows (Left", "narrows_r"), ("Steep Grade", "steep"), ("Two Way", "two_way"),
    ("Diverge", "diverge"), ("Merge", "merge"), ("Cross Roads", "priority_cross"), ("Side Road Junction", "side"),
    ("Tee Junction", "tee"), ("Rotary Junction", "roundabout"), ("Hidden Queue", "queue"), ("CATTLE STOP", "cattle_stop"),
    ("Give Way Ahead", "give_way_ahead"), ("Signals", "signals"),
]
WARN_TEXT = [("Stop Ahead", ["STOP", "AHEAD"]), ("SCHOOL", ["SCHOOL"]), ("Concealed Exit", ["CONCEALED", "EXIT"]),
             ("Uneven Surface", ["UNEVEN", "SURFACE"]), ("Fire Station", ["FIRE", "STATION"]), ("Gravel Road", ["GRAVEL", "ROAD"]),
             ("Road Narrows Ahead", ["ROAD", "NARROWS"]), ("Other Hazard", ["CAUTION"])]


def classify(p):
    """RAMM record -> list of plate dicts (face spec, physical size, role, facing mode, mount hint) or []."""
    cls = (p.get("sign_class") or "").strip()
    t = (p.get("sign_type") or "").strip()
    leg = p.get("legend_note") or ""
    leg2 = p.get("legend2_note") or ""
    w = float(p.get("sign_width") or 0) or 600.0
    h = float(p.get("sign_height") or 0) or 600.0
    w, h = max(120.0, min(6000.0, w)), max(50.0, min(4000.0, h))
    bg = colour(p.get("bground_colour"), "white")
    fg = colour(p.get("legend_colour"), "black")
    if bg == fg:
        fg = "white" if bg in ("blue", "green", "black", "red", "brown") else "black"
    gh = p.get("ground_height")
    gh = float(gh) / 10.0 if gh not in (None, "", "0") else None
    if cls in SKIP_CLASSES or any(s.lower() in t.lower() for s in SKIP_TYPES):
        return []
    out = []

    def plate(spec, role="primary", facing="traffic", fallback=False, size=None):
        out.append({"spec": spec, "role": role, "facing": facing, "gh": gh, "fallback": fallback})

    tl = t.lower()
    if t == "Street Name Sign":
        name = clean_legend(leg) or clean_legend(leg2) or p.get("road_id", "").title()
        bw = max(w, 600.0)
        bh = max(h, 150.0)
        plate({"kind": "blade", "w": bw, "h": bh, "name": name, "bg": bg if bg != "white" else "blue", "fg": "white" if bg != "white" else "black"}, "blade", "blade")
        out[-1]["blade_name"] = name
        return out
    if t.startswith("Advance Direction- Street name"):
        lines = split_lines(clean_legend(leg).replace(">", "").replace("<", ""), 22)
        plate({"kind": "text", "w": w, "h": h, "lines": lines, "bg": bg, "fg": fg, "arrow": arrow_from(leg)}, "primary")
        return out
    if t == "GIVE WAY":
        plate({"kind": "give_way", "w": min(max(w, 600), 1200), "h": 0})
        return out
    if t == "GIVEWAY ROUNDABOUT":
        gw = 865.0 if w < 1000 else 1200.0
        plate({"kind": "give_way_rb", "w": gw, "h": 0})
        return out
    if t == "STOP":
        plate({"kind": "stop", "w": min(max(w, 600), 1200), "h": min(max(w, 600), 1200)})
        return out
    if t.startswith("Speed Limit"):
        n = num_in(t) or num_in(leg)
        if not n:
            return []
        d = min(max(w, 450), 1200)
        plate({"kind": "speed", "w": d, "h": d, "num": n}, "speed")
        return out
    if t == "Speed Threshold":
        n = num_in(leg, 50)
        words = re.sub(r"^\D*\d+\s*", "", clean_legend(leg))
        lines = split_lines(words, 14)
        if h < 1500:
            plate({"kind": "speed", "w": max(w, 600), "h": max(w, 600), "num": n}, "speed")
        else:
            plate({"kind": "threshold", "w": w, "h": h, "num": n, "lines": lines}, "threshold")
        return out
    if t.startswith("Keep Left"):
        twin = "Twin" in t
        plate({"kind": "keep_left", "w": max(w, 300), "h": max(h, 600 if twin else 300), "twin": twin}, "island", "island")
        out[-1]["gh"] = gh if (gh is not None and gh < 120) else ISLAND_BOTTOM_CM
        return out
    if t == "NO ENTRY":
        plate({"kind": "no_entry", "w": max(w, 600), "h": max(w, 600)})
        return out
    if t == "ONE WAY":
        plate({"kind": "one_way", "w": 600, "h": 250, "dir": "right"}, "primary", "oneway")
        return out
    if t in ("No Left Turn", "No Right Turn", "No U Turn", "No Turns"):
        plate({"kind": "turn_ban", "w": max(w, 600), "h": max(w, 600), "turn": {"No Left Turn": "left", "No Right Turn": "right"}.get(t, "u")})
        return out
    if t in ("Turn Left", "Turn Right"):
        plate({"kind": "turn_only", "w": max(w, 600), "h": max(w, 600), "turn": "left" if "Left" in t else "right"})
        return out
    if t.startswith("Single Lane Bridge - Supplementary GIVE WAY") or t.startswith("Road Narrows - Supplementary GIVE WAY"):
        plate({"kind": "text", "w": max(w, 600), "h": max(h, 250), "lines": ["GIVE WAY"], "bg": "white", "fg": "red", "weight": 760}, "supp")
        return out
    if t.startswith("Single Lane Bridge - Give Way"):
        plate({"kind": "olb_giveway", "w": 600, "h": 600})
        return out
    if t.startswith("Single Lane - Priority"):
        plate({"kind": "olb_priority", "w": 450, "h": 500})
        return out
    if t == "Narrow Bridge":
        plate({"kind": "warning", "w": max(w, 600), "h": max(w, 600), "picto": "one_lane_bridge" if "one way" in leg.lower() else "narrow_bridge"}, "warning")
        return out
    if t.startswith("Curve Advisory Speed") or t.startswith("Hump Advisory"):
        n = num_in(t) or num_in(leg)
        if n:
            plate({"kind": "advisory", "w": max(w, 600), "h": max(min(h, w * 0.8), 400), "speed": n}, "supp")
        return out
    if t == "Single Chevron" or (t == "Chevron Board" and "SINGLE" in leg.upper()):
        # direction always from the road geometry for the traffic the face serves (the legend is relative to the
        # register's carriageway direction, which is not reliable)
        plate({"kind": "chevron", "w": max(w, 400), "h": max(h, 600), "n": 1, "dir": "geom"}, "chevron")
        return out
    if t.startswith("Chevron Board"):
        n = max(1, int(round(w / 600.0)))
        if "<" in leg and ">" in leg:
            plate({"kind": "chevron_split", "w": w, "h": h, "n": max(2, n)}, "chevron")
        else:
            d = "left" if "<" in leg else ("right" if ">" in leg else "geom")
            plate({"kind": "chevron", "w": w, "h": h, "n": n, "dir": d}, "chevron")
        return out
    for key, pic in WARN_PICTO:
        if cls in ("Permanent Warning", "Warning Miscellaneous") and key.lower() in tl:
            if pic in ("curve", "sharp", "reverse", "side"):
                spec = {"kind": "warning", "w": max(min(w, 1200), 600), "h": max(min(w, 1200), 600), "picto": pic + "_geom"}
                if "left" in leg.lower() or "Left" in t:
                    spec["picto"] = pic + "_l" if pic != "side" else "side_l"
            else:
                spec = {"kind": "warning", "w": max(min(w, 1200), 600), "h": max(min(w, 1200), 600), "picto": pic, "bg": "fluoro" if bg == "fluoro" else "yellow"}
            plate(spec, "warning")
            return out
    for key, lines in WARN_TEXT:
        if cls in ("Permanent Warning", "Warning Miscellaneous") and key.lower() in tl:
            plate({"kind": "warning_text", "w": max(min(w, 1200), 600), "h": max(min(w, 1200), 600), "lines": lines, "bg": "fluoro" if bg == "fluoro" else "yellow"}, "warning")
            return out
    if t == "Culvert Position Marker":
        plate({"kind": "hazard", "w": 150, "h": max(h, 1000), "hazard": "culvert"}, "marker", "traffic")
        out[-1]["gh"] = 0.0
        out[-1]["marker"] = "culvert"
        return out
    if t == "Obstruction Marker":
        plate({"kind": "hazard", "w": 150, "h": 375, "hazard": "obstruction"}, "marker", "island")
        out[-1]["gh"] = gh if gh is not None else 100.0
        return out
    if t == "Bridge End Marker":
        plate({"kind": "hazard", "w": 150, "h": 900, "hazard": "bridge_end"}, "marker", "traffic")
        out[-1]["gh"] = 50.0
        return out
    if t == "Delineator Post":
        return []
    if t == "Belisha Beacon Disk":
        return [{"spec": None, "role": "belisha", "facing": "traffic", "gh": 250.0, "fallback": False}]
    # ---- v55 designed artwork for the most common former text-plate types (ranked by record count)
    if cls == "Regulatory General" and t == "Pedestrians":
        plate({"kind": "disc_symbol", "w": max(w, 400), "h": max(w, 400), "symbol": "ped"})
        return out
    if t in ("Cycle Lane", "Cycles Only"):
        plate({"kind": "disc_symbol", "w": max(w, 400), "h": max(w, 400), "symbol": "cycle"})
        return out
    if t.startswith("Shared Pedestrian and Cycle Path"):
        plate({"kind": "shared_path", "w": max(w, 400), "h": max(h, 600)})
        return out
    if t == "NO EXIT" and cls == "Information signs":
        plate({"kind": "no_exit", "w": max(w, 600), "h": max(h, 600), "bg": bg if bg != fg else "white", "fg": fg})
        return out
    if t.startswith("Disabled Parking"):
        plate({"kind": "disabled", "w": max(w, 300), "h": max(h, 440), "arrow": arrow_from(leg) if "arrow" in t.lower() or "arrow" in leg.lower() else None})
        return out
    if t in ("YELLOW FINGERBOARD", "Special Finger Board", "Position sign - One line description with chevron", "One service with chevron",
             "Feature name with arrow", "Two services with chevron"):
        txt = clean_legend(leg) or clean_legend(leg2) or t
        txt = txt.replace(">", "").replace("<", "").strip()
        point = "left" if ("<" in leg or (p.get("indicating_dir") == "Left")) else "right"
        fb_bg = {"YELLOW FINGERBOARD": "yellow"}.get(t, "brown" if cls == "Tourist" or bg == "brown" else ("blue" if cls == "Motorist Services" else bg))
        fb_fg = "black" if fb_bg == "yellow" else "white"
        plate({"kind": "fingerboard", "w": max(w, 900), "h": max(h, 200), "text": txt, "bg": fb_bg, "fg": fb_fg, "point": point}, "primary", "traffic")
        return out
    if t in ("School zone fixed", "Kura School variable"):
        n = num_in(leg, 40)
        times = re.findall(r"\d+[.:]?\d*\s*-\s*\d+[.:]?\d*\s*(?:am|pm)", leg)
        plate({"kind": "school_zone", "w": max(w, 860), "h": max(h, 1500), "num": n if n in (20, 30, 40) else 40, "lines": times[:2] + ["School Days"]})
        return out
    if t.startswith("TAXI STAND"):
        plate({"kind": "no_symbol", "w": max(w, 300), "h": max(h, 360), "symbol": "taxi", "lines": ["TAXI", "STAND"], "arrow": arrow_from(leg)})
        return out
    if t == "No Freedom Camping Zone":
        plate({"kind": "no_symbol", "w": max(w, 600), "h": max(h, 900), "symbol": "tent", "lines": ["NO FREEDOM", "CAMPING"]})
        return out
    if t.startswith("BUS STOP"):
        plate({"kind": "bus_stop", "w": max(w, 300), "h": max(h, 440)}, "primary")
        return out
    if t.startswith("No Stopping"):
        if "ENDS" in t or "Specified" in t or "FOR" in t:
            plate({"kind": "text", "w": max(w, 300), "h": max(h, 200), "lines": split_lines(clean_legend(leg) or "NO STOPPING", 12), "bg": "white", "fg": "red"}, "primary")
        else:
            plate({"kind": "no_stopping", "w": max(w, 300), "h": max(h, 360), "arrow": arrow_from(leg)}, "primary")
        return out
    if t.startswith("Restricted Parking") or t in ("Parking",) or t.startswith("Disabled Parking") or t.startswith("Motorcycle Parking") \
            or t.startswith("LOADING ZONE") or t.startswith("TAXI STAND") or t.startswith("Loading Zone") or t.startswith("CLEARWAY") \
            or t.startswith("Authorised Vehicles") or t.startswith("Custom"):
        lg = clean_legend(leg)
        if t.startswith("LOADING ZONE") or t.startswith("Loading Zone"):
            lines = ["LOADING", "ZONE"] + split_lines(re.sub(r"(?i)loading zone", "", lg), 12)[:2]
        elif t.startswith("TAXI"):
            lines = ["TAXI", "STAND"]
        elif t.startswith("Disabled"):
            lines = ["P", "MOBILITY"]
        elif t.startswith("Motorcycle"):
            lines = ["P", "MOTOR", "CYCLES"]
        else:
            m = re.search(r"P\s*(\d+)\s*(hrs?|min)?", lg, re.I)
            lines = [("P" + m.group(1)) if m else "P"] + [x for x in split_lines(re.sub(r"(?i)\bP\s*\d+\s*(hrs?|min)?", "", lg).replace("+", " "), 12) if not x.lower().startswith("arrow")][:2]
        def tidy(t):
            t = re.sub(r"(?i)\b(arrow|time period|with)\b|[+/]|<-+|-+>|\[|\]", " ", t).replace("retrun", "return")
            return re.sub(r"\s+", " ", t).strip(" -")
        lines = [tidy(x) for x in lines]
        lines = [x for x in lines if x and re.search(r"[A-Za-z0-9]", x)] or ["P"]
        if len(lines[0]) > 5:
            lines = ["P"] + split_lines(tidy(lg), 12)[:2]
        plate({"kind": "parking", "w": max(w, 300), "h": max(h, 400), "lines": lines, "bg": bg if bg != "white" else "white",
               "fg": fg if bg != "white" else "green", "arrow": arrow_from(leg)}, "primary", "traffic")
        return out
    if t.startswith("No Exit Supplementary") or t.startswith("Private Supplementary"):
        plate({"kind": "text", "w": 600, "h": 150, "lines": ["NO EXIT" if "Exit" in t else "PRIVATE"], "bg": bg, "fg": fg}, "blade_supp", "blade")
        return out
    if cls in ("Guide", "Information signs", "Information General") and any(k in t for k in ("DESTINATION", "Destination", "Intersection Direction", "Advance direction", "PLACE NAME", "CONFIRMATORY", "Advanced lane")):
        lines = []
        for part in re.split(r",|;|\|", clean_legend(leg)):
            part = part.strip()
            if not part:
                continue
            ar = "left" if part.startswith("<") else ("right" if part.endswith(">") else None)
            part = part.strip("<> ")
            m = re.search(r"\s(\d+)\s*(k|km)?$", part, re.I)
            dist = ""
            if m:
                dist = m.group(1)
                part = part[:m.start()].strip()
            lines.append({"name": part.title() if part.isupper() and len(part) > 3 else part, "dist": dist, "arrow": ar})
        if not lines:
            lines = [{"name": t, "dist": ""}]
        plate({"kind": "direction", "w": w, "h": h, "lines": lines[:5], "bg": bg if bg in ("green", "blue", "brown") else "green", "fg": "white"}, "direction")
        return out
    # everything else with a legend: a text plate in the recorded colours, size and legend (artwork fallback)
    lg = clean_legend(leg) or clean_legend(leg2) or t.strip()
    lines = split_lines(lg.upper() if cls.startswith("Regulatory") else lg, 16 if w <= 900 else 26)
    shape_bg = bg
    if cls == "Tourist":
        shape_bg, fg = "brown", "white"
    if cls in ("Motorist Services", "Facilities", "Services"):
        shape_bg, fg = "blue", "white"
    custom = any(k in t for k in ("User Defined", "User defined", "Supplementary", "Zone Begins", "ENDS", "CLEARWAY", "Authorised", "TOURIST DRIVE",
                                  "CAR PARK", "Custom", "LOADING ZONE", "Loading Zone", "Bridge Name", "Billboard", "Information", "PLACE NAME", "ROAD INFORMATION"))
    plate({"kind": "text", "w": w, "h": h, "lines": lines, "bg": shape_bg, "fg": fg, "arrow": arrow_from(leg) if ("arrow" in tl or "chevron" in tl or ">" in leg or "<" in leg) else None},
          "primary", "traffic", fallback=not custom)
    return out


SIGN_CLASS_OF = {"give_way": "regulatory", "stop": "regulatory", "speed": "regulatory", "threshold": "regulatory",
                 "keep_left": "regulatory", "no_entry": "regulatory", "one_way": "regulatory", "turn_ban": "regulatory",
                 "turn_only": "regulatory", "roundabout_plate": "regulatory", "disc_symbol": "regulatory", "shared_path": "regulatory",
                 "no_exit": "information", "disabled": "parking_kerbside", "fingerboard": "direction", "school_zone": "regulatory", "no_symbol": "parking_kerbside", "olb_priority": "one_lane_bridge",
                 "olb_giveway": "one_lane_bridge", "warning": "warning", "warning_text": "warning", "advisory": "warning",
                 "chevron": "chevron_cam", "chevron_split": "chevron_cam", "blade": "street_name", "direction": "direction",
                 "shield": "route_shield", "hazard": "hazard_marker", "bus_stop": "parking_kerbside", "no_stopping": "parking_kerbside",
                 "parking": "parking_kerbside", "text": "information"}


# ======================================================================================= placement
class Placer:
    def __init__(self, net, faces):
        self.net = net
        self.faces = faces
        self.posts = []

    def side_and_dir(self, x, y, hit):
        d, si, t, px, py = hit
        s = self.net.segs[si]
        tx, ty = s[4], s[5]
        lx, ly = ty, -tx
        side = 1.0 if ((x - px) * lx + (y - py) * ly) >= 0 else -1.0   # +1 = left of point order
        return tx, ty, lx, ly, side

    def place_point(self, x, y, hit, offset_cm=None, keep_real=True):
        """Return a legal post position on the same side as (x, y): the real point if it clears every carriageway,
        otherwise pushed out to the standard offset."""
        d, si, t, px, py = hit
        s = self.net.segs[si]
        r = self.net.roads[s[7]]
        tx, ty, lx, ly, side = self.side_and_dir(x, y, hit)
        seal = r["_seal"]
        speed = int(r.get("speed_limit_kph", 50))
        if offset_cm is None:
            if r["_kerb"]:
                offset_cm = seal + URBAN_POST_OFFSET_CM
            elif speed >= 70:
                offset_cm = seal + RURAL_POST_OFFSET_CM
            else:
                offset_cm = seal + LOWSPEED_POST_OFFSET_CM
        if keep_real and self.net.clearance(x, y) >= MIN_CLEAR_CM and d < offset_cm + 1500.0:
            return x, y, side, tx, ty, False
        nx, ny = px + lx * side * offset_cm, py + ly * side * offset_cm
        moved = True
        if self.net.clearance(nx, ny) < MIN_CLEAR_CM:
            for extra in (60.0, 150.0, 300.0):
                qx, qy = px + lx * side * (offset_cm + extra), py + ly * side * (offset_cm + extra)
                if self.net.clearance(qx, qy) >= MIN_CLEAR_CM:
                    return qx, qy, side, tx, ty, moved
        return nx, ny, side, tx, ty, moved

    def yaw_facing(self, tx, ty, side, mode):
        """Yaw (deg) of the plate's face normal. side +1 = left of point order."""
        if mode in ("island",):
            side = -side
        # sign on the driver's left of travel direction faces that traffic: travel = +t if side=+1 else -t
        trav = (tx, ty) if side > 0 else (-tx, -ty)
        nx, ny = -trav[0], -trav[1]
        yaw = math.degrees(math.atan2(ny, nx))
        # turn away from the road (towards the roadside) by a few degrees
        return yaw + (TURN_AWAY_DEG if side > 0 else -TURN_AWAY_DEG) * (1 if mode != "island" else 0), trav

    def add_post(self, x, y, plates, src, road, post_kind="chs76", meta=None):
        self.posts.append({"x": round(x, 1), "y": round(y, 1), "post": post_kind, "plates": plates, "src": src, "road": road, **(meta or {})})


def stack_plates(entries, urban):
    """Order plates on one post bottom-to-top and assign underside heights (cm above ground)."""
    def rank(e):
        return {"marker": 0, "island": 0, "supp": 1, "blade_supp": 6, "speed": 3, "threshold": 3, "primary": 3, "warning": 3,
                "chevron": 3, "direction": 3, "belisha": 9, "blade": 8}.get(e["role"], 3)
    entries = sorted(entries, key=rank)
    if not entries:
        return []
    explicit = [e["gh"] for e in entries if e.get("gh") is not None and e["role"] not in ("blade", "blade_supp")]
    large = any(e["w_cm"] * e["h_cm"] > 9000.0 for e in entries if e["role"] not in ("blade", "blade_supp"))
    base_default = (250.0 if urban == "kerb" else (210.0 if large else 200.0)) if urban else (210.0 if large else 150.0)
    if all(e["role"] == "chevron" for e in entries if e["role"] not in ("blade", "blade_supp")) and not urban:
        base_default = 120.0
    if entries[0]["role"] in ("marker", "island"):
        z = entries[0].get("gh") or 0.0
    else:
        # RAMM records 2500 mm for most signs (a register default); use the TCD minimum unless the record differs
        g = min(explicit) if explicit else base_default
        z = base_default if (g is None or abs(g - 250.0) < 1 or g < 40.0) else max(g, 60.0)
    out = []
    blade_layer = 0
    for e in entries:
        if e["role"] in ("blade", "blade_supp"):
            continue
        e["z"] = z
        z += e["h_cm"] + 5.0
        out.append(e)
    blades = [e for e in entries if e["role"] in ("blade", "blade_supp")]
    if blades:
        zb = max(z, 250.0 if urban else 230.0)
        # supplementary NO EXIT plates sit under their blade; blades stacked crossing at the post top
        main = [b for b in blades if b["role"] == "blade"]
        sup = [b for b in blades if b["role"] == "blade_supp"]
        for b in sup:
            b["z"] = zb
            zb += b["h_cm"] + 3.0
            out.append(b)
        for b in main:
            b["z"] = zb
            zb += b["h_cm"] + 2.0
            out.append(b)
    return out


def main():
    import nz_sign_faces as F  # noqa: F401  (fail early if Pillow/font missing)
    raw = [r for r in json.load(open(RAW_ROADS)) if len(r.get("points_cm", [])) >= 2]
    eng = json.load(open(ENG_ROADS))
    built = set(r["id"] for r in eng["roads"])
    # merge engineered attributes (oneway, lanes, closed_loop, roundabout) onto the raw ways
    eng_by_id = {r["id"]: r for r in eng["roads"]}
    for r in raw:
        e = eng_by_id.get(r["id"])
        if e:
            for k in ("oneway", "lanes", "closed_loop", "is_roundabout", "is_urban"):
                if k in e:
                    r[k] = e[k]
    osm_ways = {w["id"]: w for w in json.load(open(OSM_ROADS))["elements"] if w["type"] == "way"}
    for r in raw:
        t = osm_ways.get(r["id"], {}).get("tags", {})
        r["_oneway"] = t.get("oneway") == "yes" or r.get("oneway") is True
        r["_lanes"] = int(t.get("lanes", "2").split(";")[0]) if str(t.get("lanes", "2")).split(";")[0].isdigit() else 2
        r["_bridge"] = bool(r.get("bridge"))
        r["_priority"] = t.get("priority")
        r["_ref"] = (r.get("ref_code") or t.get("ref") or "").strip()
        r["_rb"] = t.get("junction") == "roundabout" or bool(r.get("is_roundabout"))
    net = Net(raw, built)
    built_net = Net([r for r in raw if r["id"] in built], built)
    faces = FaceBook()
    P = Placer(net, faces)
    stats = collections.Counter()

    # lights (posts with 0 sign posts are usually on a light/power pole)
    poles = []
    try:
        for f in json.load(open(LIGHTS))["features"]:
            x, y = f["geometry"]["coordinates"]
            poles.append((x, y))
    except Exception:
        pass
    pole_grid = collections.defaultdict(list)
    for (x, y) in poles:
        pole_grid[(int(x // 500), int(y // 500))].append((x, y))

    def near_pole(x, y, r=250.0):
        best = None
        for cx in (int(x // 500) - 1, int(x // 500), int(x // 500) + 1):
            for cy in (int(y // 500) - 1, int(y // 500), int(y // 500) + 1):
                for (px, py) in pole_grid.get((cx, cy), ()):
                    d = math.hypot(px - x, py - y)
                    if d < r and (best is None or d < best[0]):
                        best = (d, px, py)
        return best

    # ------------------------------------------------------------------ junction legs (facing rule for give way / stop)
    vroads = collections.defaultdict(set)
    for ri_, r_ in enumerate(raw):
        for q in r_["points_cm"]:
            vroads[(round(q[0]), round(q[1]))].add(ri_)
    jlegs = collections.defaultdict(list)     # grid cell -> (jx, jy, ri, odx, ody)
    for ri_, r_ in enumerate(raw):
        pts_ = r_["points_cm"]
        for i_, q in enumerate(pts_):
            k_ = (round(q[0]), round(q[1]))
            if len(vroads[k_]) < 2 and not (i_ in (0, len(pts_) - 1) and len(vroads[k_]) >= 1 and False):
                continue
            for j_ in (i_ - 1, i_ + 1):
                if 0 <= j_ < len(pts_):
                    dx_, dy_ = pts_[j_][0] - q[0], pts_[j_][1] - q[1]
                    L_ = math.hypot(dx_, dy_)
                    if L_ > 1.0:
                        jlegs[(int(q[0] // 5000), int(q[1] // 5000))].append((q[0], q[1], ri_, dx_ / L_, dy_ / L_))

    def gw_rule(x, y, roundabout_only=False):
        """Give way / stop faces the driver arriving on the minor leg: pick the junction leg the sign stands to the
        right of (= driver's left when arriving), nearest laterally, within 60 m; normal points out along that leg."""
        best = None
        for cx in (int(x // 5000) - 1, int(x // 5000), int(x // 5000) + 1):
            for cy in (int(y // 5000) - 1, int(y // 5000), int(y // 5000) + 1):
                for (jx, jy, ri_, ox, oy) in jlegs.get((cx, cy), ()):
                    r_ = raw[ri_]
                    if r_["_rb"]:
                        continue
                    if roundabout_only and not any(raw[o]["_rb"] for o in vroads[(round(jx), round(jy))]):
                        continue
                    ax, ay = x - jx, y - jy
                    along = ax * ox + ay * oy
                    lat = ax * (-oy) + ay * ox          # > 0: right of the outward ray (UE left-handed XY)
                    if along < -200.0 or along > 6000.0 or abs(lat) > 1500.0:
                        continue
                    through = len([o for o in vroads[(round(jx), round(jy))] if norm_name(raw[o].get("name")) == r_["_norm"]]) > 1 or \
                        (0 < r_["points_cm"].index(next(q for q in r_["points_cm"] if round(q[0]) == round(jx) and round(q[1]) == round(jy))) < len(r_["points_cm"]) - 1)
                    score = abs(lat) + (0.0 if lat > 0 else 800.0) + (600.0 if through else 0.0) + max(0.0, along - 2500.0) * 0.2
                    if best is None or score < best[0]:
                        best = (score, math.degrees(math.atan2(oy, ox)), ri_, lat > 0)
        return best

    face_log = collections.Counter()
    face_cases = []
    P.gw_rule = gw_rule
    P.face_log = face_log
    P.face_cases = face_cases

    # ------------------------------------------------------------------ 1. RAMM
    feats = json.load(open(RAMM))["features"]
    uniq = {}
    for f in feats:
        uniq[f["properties"]["sign_id"]] = f
    groups = collections.defaultdict(list)
    for f in uniq.values():
        x, y = f["geometry"]["coordinates"]
        if not in_map(x, y):
            continue
        groups[(round(x / 40.0), round(y / 40.0))].append(f)
    ramm_index = collections.defaultdict(list)   # for coverage tests by later rules
    # facing yaw derived by the data agent from RAMM indicating_dir + the RAMM carriageway direction
    # (data/real/corridor/signs.geojson); used in place of the left-hand side rule wherever it exists
    corridor_yaw = {}
    try:
        for cf in json.load(open(os.path.join(ROOT, "data/real/corridor/signs.geojson")))["features"]:
            cp = cf["properties"]
            if cp.get("face_yaw_deg") is None or cp.get("facing_source") != "RAMM indicating_dir + carriageway direction":
                continue
            cx_, cy_ = cf["geometry"]["coordinates"]
            corridor_yaw[(round(cx_), round(cy_), (cp.get("sign_type") or "").strip(), cp.get("legend_note") or "")] = float(cp["face_yaw_deg"])
    except Exception as ex:
        print("[NZSigns] corridor facing not available:", ex)
    for key, fl in groups.items():
        x = sum(f["geometry"]["coordinates"][0] for f in fl) / len(fl)
        y = sum(f["geometry"]["coordinates"][1] for f in fl) / len(fl)
        road_name = norm_name(fl[0]["properties"].get("road_id", "").title())
        hit = net.near(x, y, 2500.0, name=road_name) or net.near(x, y, 4000.0)
        if not hit:
            stats["ramm_no_road"] += len(fl)
            continue
        entries = []
        any_post = False
        for f in fl:
            p = f["properties"]
            fx_, fy_ = f["geometry"]["coordinates"]
            ry = corridor_yaw.get((round(fx_), round(fy_), p["sign_type"].strip(), p.get("legend_note") or ""))
            for e in classify(p):
                e["type"] = p["sign_type"].strip()
                if ry is not None:
                    e["yaw_ramm"] = ry
                e["sid"] = p["sign_id"]
                e["dir"] = p.get("indicating_dir")
                entries.append(e)
            any_post = any_post or (p.get("post_count") not in ("0", None))
        if not entries:
            stats["ramm_skipped_records"] += len(fl)
            continue
        r = net.roads[net.segs[hit[1]][7]]
        urban = "kerb" if r["_kerb"] else (int(r.get("speed_limit_kph", 50)) < 70)
        # split: blade/island/marker entries ride on the shared post; markers become their own posts
        markers = [e for e in entries if e["role"] in ("marker",)]
        islands = [e for e in entries if e["role"] == "island"]
        rest = [e for e in entries if e["role"] not in ("marker", "island")]
        for e in entries:
            ramm_index[(int(x // 5000), int(y // 5000))].append((x, y, e["type"], e.get("blade_name")))
        for grp, mode in ((rest, "traffic"), (islands, "island")):
            if not grp:
                continue
            on_island = mode == "island"
            px_, py_, side, tx, ty, moved = (x, y) + P.side_and_dir(x, y, hit)[4:5] + P.side_and_dir(x, y, hit)[0:2] + (False,)
            plates = build_plates(P, grp, px_, py_, side, tx, ty, hit, urban, stats)
            if not plates:
                continue
            post_kind = "chs76"
            pole = near_pole(px_, py_)
            if not any_post and pole and pole[0] < 200:
                post_kind = "on_pole"
            if any(pl["w"] >= 120.0 for pl in plates if pl["kind"] not in ("blade",)) or len([1 for e in grp if e.get("role") == "threshold"]):
                post_kind = "twin_chs76"
            P.add_post(px_, py_, plates, "qldc_ramm", r.get("name", ""), post_kind, {"moved": moved, "built": r["id"] in built})
            stats["ramm_posts"] += 1
            stats["ramm_plates_with_ramm_facing"] += sum(1 for e in grp if e.get("yaw_ramm") is not None)
        for e in markers:
            mx, my, side, tx, ty, moved = (x, y) + P.side_and_dir(x, y, hit)[4:5] + P.side_and_dir(x, y, hit)[0:2] + (False,)
            plates = build_plates(P, [e], mx, my, side, tx, ty, hit, urban, stats)
            if plates:
                P.add_post(mx, my, plates, "qldc_ramm", r.get("name", ""), "marker_post" if e.get("marker") == "culvert" else "chs60", {"moved": moved, "built": r["id"] in built})
                stats["ramm_marker_posts"] += 1

    def ramm_has(x, y, types, radius):
        for cx in (int(x // 5000) - 1, int(x // 5000), int(x // 5000) + 1):
            for cy in (int(y // 5000) - 1, int(y // 5000), int(y // 5000) + 1):
                for (sx, sy, st, bn) in ramm_index.get((cx, cy), ()):
                    if math.hypot(sx - x, sy - y) < radius and any(tt in st for tt in types):
                        return True
        return False

    def existing_has(x, y, kinds, radius):
        for p in P.posts:
            if abs(p["x"] - x) < radius and abs(p["y"] - y) < radius and math.hypot(p["x"] - x, p["y"] - y) < radius:
                if any(pl["kind"] in kinds for pl in p["plates"]):
                    return True
        return False

    def rule_post(x, y, ri, travel, plate_specs, src, side_sign=+1, offset=None, mode="traffic"):
        """Place a post beside road ri for traffic travelling along `travel`, on the driver's left (side_sign=+1)
        or right (-1, e.g. the second sign of a gated pair)."""
        r = net.roads[ri]
        if not src.startswith("osm") and not r.get("_ref", "").startswith("SH"):
            # evidence rule (user): local roads are covered by the QLDC sign register; its silence is a record
            stats["rule_skipped_council_road"] += 1
            return None
        tx, ty = travel
        lx, ly = ty, -tx
        seal = r["_seal"]
        speed = int(r.get("speed_limit_kph", 50))
        off = offset if offset is not None else seal + (URBAN_POST_OFFSET_CM if r["_kerb"] else (RURAL_POST_OFFSET_CM if speed >= 70 else LOWSPEED_POST_OFFSET_CM))
        px_, py_ = x + lx * off * side_sign, y + ly * off * side_sign
        if net.clearance(px_, py_) < MIN_CLEAR_CM:
            ok = False
            for extra in (80.0, 200.0, 350.0):
                qx, qy = x + lx * (off + extra) * side_sign, y + ly * (off + extra) * side_sign
                if net.clearance(qx, qy) >= MIN_CLEAR_CM:
                    px_, py_, ok = qx, qy, True
                    break
            if not ok:
                stats["rule_blocked"] += 1
                return None
        nyaw = math.degrees(math.atan2(-ty, -tx)) + TURN_AWAY_DEG * side_sign
        urban = "kerb" if r["_kerb"] else (speed < 70)
        entries = []
        for spec, role in plate_specs:
            entries.append({"spec": spec, "role": role, "facing": mode, "gh": None, "fallback": False, "type": spec["kind"]})
        plates = []
        for e in entries:
            fi = faces.get(e["spec"])
            fw, fh = face_extent_cm(e["spec"])
            e["face"], e["w_cm"], e["h_cm"] = fi, fw, fh
        for e in stack_plates(entries, urban):
            plates.append({"face": e["face"], "kind": faces.specs[e["face"]]["kind"], "w": round(e["w_cm"], 1), "h": round(e["h_cm"], 1),
                           "z": round(e["z"], 1), "yaw": round(nyaw, 1), "double": False, "fallback": False})
        pk = "twin_chs76" if any(pl["w"] >= 120.0 for pl in plates) else "chs76"
        P.add_post(px_, py_, plates, src, r.get("name", ""), pk, {"built": r["id"] in built})
        return (px_, py_)

    # ------------------------------------------------------------------ 2. OSM give way / stop nodes
    osm = json.load(open(OSM_CIVIL))["elements"]
    m = json.load(open(MANIFEST))
    c_lat, c_lon = m["center_lat"], m["center_lon"]

    from nz_civil_geo import ll2ue  # single frame conversion (NZ_FRAME=2 switches to frame v2)

    for el in osm:
        if el["type"] != "node":
            continue
        hw = el.get("tags", {}).get("highway")
        if hw not in ("give_way", "stop"):
            continue
        x, y = ll2ue(el["lat"], el["lon"])
        if not in_map(x, y):
            continue
        types = ("GIVE WAY", "GIVEWAY") if hw == "give_way" else ("STOP",)
        if ramm_has(x, y, types, 3000.0):
            stats["osm_controls_covered_by_ramm"] += 1
            continue
        hit = net.near(x, y, 1500.0)
        if not hit:
            continue
        si = hit[1]
        ri = net.segs[si][7]
        r = net.roads[ri]
        if r["_rb"]:
            continue
        # traffic approaches the junction: direction tag, else towards the nearer way end (junctions are at way ends)
        s = net.segs[si]
        ch = s[8] + s[6] * hit[2]
        dtag = el.get("tags", {}).get("direction", "")
        if dtag == "forward":
            trav = (s[4], s[5])
        elif dtag == "backward":
            trav = (-s[4], -s[5])
        else:
            trav = (s[4], s[5]) if ch > r["_len"] * 0.5 else (-s[4], -s[5])
        spec = ({"kind": "give_way", "w": 750 if int(r.get("speed_limit_kph", 50)) <= 70 else 900, "h": 0}, "primary") if hw == "give_way" else \
               ({"kind": "stop", "w": 750 if int(r.get("speed_limit_kph", 50)) <= 70 else 900, "h": 750 if int(r.get("speed_limit_kph", 50)) <= 70 else 900}, "primary")
        if rule_post(hit[3], hit[4], ri, trav, [spec], "osm"):
            stats["osm_" + hw] += 1

    # ------------------------------------------------------------------ 3. roundabout approaches (rule: RG-6 + roundabout plate)
    rb_roads = [(ri, r) for ri, r in enumerate(raw) if r["_rb"]]
    rb_pts = set()
    for ri, r in rb_roads:
        for p in r["points_cm"]:
            rb_pts.add((round(p[0]), round(p[1])))
    for ri, r in enumerate(raw):
        if r["_rb"]:
            continue
        p = r["points_cm"]
        for end in (0, -1):
            q = p[end]
            if (round(q[0]), round(q[1])) not in rb_pts:
                continue
            if r["_oneway"] and end == 0:
                continue  # exit-only leg of a one-way pair
            ch = r["_len"] - 1200.0 if end == -1 else 1200.0
            if r["_len"] < 1500.0:
                continue
            x, y, tx, ty = net.at_chainage(ri, ch)
            trav = (tx, ty) if end == -1 else (-tx, -ty)
            if ramm_has(q[0], q[1], ("GIVE", "ROUNDABOUT"), 4000.0) or existing_has(x, y, ("give_way",), 2500.0):
                continue
            if rule_post(x, y, ri, trav, [({"kind": "give_way_rb", "w": 865, "h": 0}, "primary")], "rule:roundabout_give_way"):
                stats["rule_roundabout_give_way"] += 1
            # roundabout-ahead warning on rural/arterial approaches
            if int(r.get("speed_limit_kph", 50)) >= 70 and r["_len"] > 15000.0:
                ch2 = r["_len"] - 12000.0 if end == -1 else 12000.0
                x2, y2, tx2, ty2 = net.at_chainage(ri, ch2)
                trav2 = (tx2, ty2) if end == -1 else (-tx2, -ty2)
                if not existing_has(x2, y2, ("warning",), 4000.0):
                    if rule_post(x2, y2, ri, trav2, [({"kind": "warning", "w": 900, "h": 900, "picto": "roundabout"}, "warning")], "rule:roundabout_ahead"):
                        stats["rule_roundabout_ahead"] += 1

    # ------------------------------------------------------------------ 4. speed limit changes (both sides, TCD gated pairs)
    vert = collections.defaultdict(list)
    for ri, r in enumerate(raw):
        p = r["points_cm"]
        for end in (0, -1):
            vert[(round(p[end][0]), round(p[end][1]))].append((ri, end))
    for key, lst in vert.items():
        if len(lst) != 2:
            continue
        (ra, ea), (rb, eb) = lst
        A, B = raw[ra], raw[rb]
        sa, sb = int(A.get("speed_limit_kph", 50)), int(B.get("speed_limit_kph", 50))
        if sa == sb or A["_rb"] or B["_rb"] or norm_name(A.get("name")) != norm_name(B.get("name")) and A.get("_ref") != B.get("_ref"):
            continue
        for (ri, end, spd) in ((ra, ea, sa), (rb, eb, sb)):
            r = raw[ri]
            if r["_len"] < 2000.0:
                continue
            ch = 600.0 if end == 0 else r["_len"] - 600.0
            x, y, tx, ty = net.at_chainage(ri, ch)
            trav = (tx, ty) if end == 0 else (-tx, -ty)   # entering this way, away from the shared vertex
            if ramm_has(x, y, ("Speed Limit", "Speed Threshold"), 8000.0):
                stats["speed_change_covered_by_ramm"] += 1
                continue
            d = 750 if spd <= 50 else (900 if spd <= 80 else 1200)
            for side_sign in (+1,):
                if rule_post(x, y, ri, trav, [({"kind": "speed", "w": d, "h": d, "num": spd}, "speed")], "rule:speed_change_osm_maxspeed", side_sign=side_sign):
                    stats["rule_speed_signs"] += 1

    # ------------------------------------------------------------------ 5. street-name blades at named intersections
    shared = collections.defaultdict(set)
    for ri, r in enumerate(raw):
        for p in r["points_cm"]:
            shared[(round(p[0]), round(p[1]))].add(ri)
    done_j = []
    for key, ris in shared.items():
        names = {}
        for ri in ris:
            n = raw[ri].get("name") or ""
            if n and not raw[ri]["_rb"] and "roundabout" not in n.lower():
                names.setdefault(norm_name(n), ri)
        if len(names) < 2:
            continue
        jx, jy = key
        if any(math.hypot(jx - a, jy - b) < 2500.0 for a, b in done_j):
            continue
        done_j.append((jx, jy))
        if ramm_has(jx, jy, ("Street Name",), 3500.0):
            stats["junction_blades_covered_by_ramm"] += 1
            continue
        if os.environ.get("NZ_RULE_BLADES", "0") != "1":
            stats["junction_without_council_blade_left_empty"] += 1
            continue
        # corner post: on the minor road (lowest class), driver's left approaching the junction, set back past the
        # major road's seal edge
        order = {"Highway": 0, "Secondary": 1, "Tertiary": 2, "Residential": 3, "Gravel": 4}
        items = sorted(names.items(), key=lambda kv: order.get(raw[kv[1]].get("kind"), 5))
        major_ri = items[0][1]
        minor_ri = items[-1][1]
        mr = raw[minor_ri]
        p = mr["points_cm"]
        at_start = math.hypot(p[0][0] - jx, p[0][1] - jy) < math.hypot(p[-1][0] - jx, p[-1][1] - jy)
        back = raw[major_ri]["_seal"] + 300.0
        if mr["_len"] < back + 200.0:
            continue
        x, y, tx, ty = net.at_chainage(minor_ri, back if at_start else mr["_len"] - back)
        trav = (-tx, -ty) if at_start else (tx, ty)
        lx, ly = trav[1], -trav[0]
        off = mr["_seal"] + (URBAN_POST_OFFSET_CM if mr["_kerb"] else 150.0)
        bx, by = x + lx * off, y + ly * off
        if net.clearance(bx, by) < MIN_CLEAR_CM:
            bx, by = x - lx * off, y - ly * off
            if net.clearance(bx, by) < MIN_CLEAR_CM:
                stats["blade_blocked"] += 1
                continue
        plates = []
        zb = 250.0
        for nm, ri in items[:2]:
            rr = raw[ri]
            hit = net.near(bx, by, 6000.0, name=nm)
            if hit:
                s = net.segs[hit[1]]
                yaw = math.degrees(math.atan2(s[5], s[4])) + 90.0   # blade parallel to its street
            else:
                yaw = 0.0
            label = rr.get("name", "")
            fi = faces.get({"kind": "blade", "w": max(600, min(1200, 120 + 62 * len(label))), "h": 150, "name": label, "bg": "blue", "fg": "white"})
            fw, fh = max(600, min(1200, 120 + 62 * len(label))) / 10.0, 15.0
            plates.append({"face": fi, "kind": "blade", "w": round(fw, 1), "h": round(fh, 1), "z": zb, "yaw": round(yaw, 1), "double": True, "fallback": False})
            zb += fh + 2.0
        P.add_post(bx, by, plates, "rule:street_name_at_junction", mr.get("name", ""), "chs60", {"built": mr["id"] in built})
        stats["rule_junction_blades"] += 1

    # ------------------------------------------------------------------ 6. one-lane bridges: priority pairs where missing
    for ri, r in enumerate(raw):
        if not r["_bridge"] or r["_lanes"] != 1:
            continue
        p = r["points_cm"]
        for end in (0, -1):
            q = p[end]
            if ramm_has(q[0], q[1], ("Single Lane",), 6000.0):
                stats["olb_covered_by_ramm"] += 1
                continue
            # priority: OSM priority=forward means traffic travelling along the way has priority
            pri = r.get("_priority")
            trav_in = None
            # approach chainage 30 m before the bridge on the connecting road: use the bridge's own end tangent
            x, y, tx, ty = net.at_chainage(ri, 0.0 if end == 0 else r["_len"])
            trav_in = (tx, ty) if end == 0 else (-tx, -ty)
            has_priority = (pri == "forward" and end == 0) or (pri == "backward" and end == -1)
            ax, ay = x - trav_in[0] * 2500.0, y - trav_in[1] * 2500.0
            spec = ({"kind": "olb_priority", "w": 450, "h": 500}, "primary") if has_priority else ({"kind": "olb_giveway", "w": 600, "h": 600}, "primary")
            hit = net.near(ax, ay, 1500.0)
            if hit and rule_post(hit[3], hit[4], net.segs[hit[1]][7], trav_in, [spec], "rule:one_lane_bridge_priority"):
                stats["rule_olb"] += 1

    # ------------------------------------------------------------------ 7. curves: warning + advisory + CAM chevrons where RAMM has none
    for ri, r in enumerate(raw):
        speed = int(r.get("speed_limit_kph", 50))
        if speed < 70 or r["_len"] < 20000.0 or r["_rb"] or r["_kerb"]:
            continue
        L = r["_len"]
        step = 1000.0
        ch = 3000.0
        while ch < L - 3000.0:
            dh = net.heading_change(ri, ch - 2500.0, ch + 2500.0)
            if abs(dh) < 28.0:
                ch += step
                continue
            # expand the curve extent
            c0, c1 = ch, ch
            while c0 > 1500.0 and abs(net.heading_change(ri, c0 - 2000.0, c0)) > 6.0:
                c0 -= 1000.0
            while c1 < L - 1500.0 and abs(net.heading_change(ri, c1, c1 + 2000.0)) > 6.0:
                c1 += 1000.0
            total = net.heading_change(ri, c0, c1)
            arc = max(1000.0, c1 - c0)
            R_m = (arc / 100.0) / max(1e-3, math.radians(abs(total)))
            v_adv = math.sqrt(127.0 * R_m * (0.06 + (0.16 if R_m < 150 else 0.12)))
            adv = int(max(15, min(95, 5 * math.floor(v_adv / 5.0))))
            ch = c1 + step
            warrant = {15: 30, 20: 35, 25: 40, 30: 45, 35: 50, 40: 55, 45: 60, 50: 70, 55: 80, 60: 85, 65: 90, 70: 100, 75: 110}
            if speed < warrant.get(adv, 999) or abs(total) < 30.0:
                continue
            direction = "right" if total > 0 else "left"
            cx_, cy_, _, _ = net.at_chainage(ri, 0.5 * (c0 + c1))
            if ramm_has(cx_, cy_, ("Chevron", "Curve"), 15000.0) or existing_has(cx_, cy_, ("chevron",), 6000.0):
                stats["curve_covered_by_ramm"] += 1
                continue
            stats["rule_curves"] += 1
            for sgn in (+1, -1):   # both directions of travel
                dirn = direction if sgn > 0 else ("left" if direction == "right" else "right")
                start = c0 if sgn > 0 else c1
                diff = speed - adv
                warn_ch = start - sgn * 100.0 * (100 if diff <= 20 else 120 if diff <= 30 else 130 if diff <= 40 else 140 if diff <= 50 else 150 if diff <= 60 else 160)
                if 0 < warn_ch < L:
                    wx, wy, wtx, wty = net.at_chainage(ri, warn_ch)
                    trav = (wtx * sgn, wty * sgn)
                    picto = ("sharp_" if abs(total) > 80 else "curve_") + ("r" if dirn == "right" else "l")
                    if rule_post(wx, wy, ri, trav, [({"kind": "warning", "w": 750 if speed < 90 else 900, "h": 750 if speed < 90 else 900, "picto": picto}, "warning"),
                                                     ({"kind": "advisory", "w": 750 if speed < 90 else 900, "h": 500 if speed < 90 else 600, "speed": adv}, "supp")], "rule:curve_advisory_tcd"):
                        stats["rule_curve_warning_signs"] += 1
                # CAMs on the outside of the curve, visible from the approach: 3-6 boards
                n_cam = 3 if abs(total) < 60 else (4 if abs(total) < 100 else 6)
                cam_sp = max(1200.0, min(4500.0, (c1 - c0) / max(1, n_cam - 1)))
                for k in range(n_cam):
                    cc = c0 + k * cam_sp if sgn > 0 else c1 - k * cam_sp
                    if not (c0 - 1 <= cc <= c1 + 1):
                        break
                    qx, qy, qtx, qty = net.at_chainage(ri, cc)
                    trav = (qtx * sgn, qty * sgn)
                    # outside of a right-hand curve (for this traffic) is the driver's left; CAMs for a curve face
                    # traffic on the outside, so: right curve -> left side, left curve -> right side
                    side_sign = +1 if dirn == "right" else -1
                    if rule_post(qx, qy, ri, trav, [({"kind": "chevron", "w": 750, "h": 900, "n": 1, "dir": dirn}, "chevron")],
                                 "rule:curve_cam_tcd", side_sign=side_sign, offset=r["_seal"] + 160.0):
                        stats["rule_cam"] += 1

    # ------------------------------------------------------------------ 8a. roundabout central island chevron boards (W20-1.1)
    for isl in eng.get("roundabout_islands", []):
        ix, iy, irad = float(isl["x"]), float(isl["y"]), float(isl["radius_cm"])
        if ramm_has(ix, iy, ("Chevron Board",), irad + 600.0):
            stats["rb_chevrons_covered_by_ramm"] += 1
            continue
        for ri, r in enumerate(raw):
            if r["_rb"]:
                continue
            p = r["points_cm"]
            if not r.get("_ref", "").startswith("SH"):
                continue
            for end in (0, -1):
                q = p[end]
                d = math.hypot(q[0] - ix, q[1] - iy)
                if d > irad + 1600.0 or (r["_oneway"] and end == 0):
                    continue
                # board on the island edge facing the approaching traffic, its centre on the approach axis
                ax, ay = q[0] - ix, q[1] - iy
                L = math.hypot(ax, ay) or 1.0
                ux, uy = ax / L, ay / L
                bx, by = ix + ux * max(150.0, irad - 120.0), iy + uy * max(150.0, irad - 120.0)
                fi = faces.get({"kind": "chevron", "w": 1600, "h": 400, "n": 4, "dir": "right", "bg": "black", "fg": "white"})
                yaw = math.degrees(math.atan2(uy, ux))
                P.add_post(bx, by, [{"face": fi, "kind": "chevron", "w": 160.0, "h": 40.0, "z": 60.0, "yaw": round(yaw, 1), "double": False, "fallback": False}],
                           "rule:roundabout_island_chevron_w20_1_1", r.get("name", ""), "twin_chs76", {"built": r["id"] in built})
                stats["rule_rb_island_chevrons"] += 1

    # ------------------------------------------------------------------ 8b. bridge end markers (W20-5) and bridge name boards
    for ri, r in enumerate(raw):
        if not r["_bridge"] or r["_kerb"] or not r.get("_ref", "").startswith("SH"):
            continue
        p = r["points_cm"]
        bname = (osm_ways.get(r["id"], {}).get("tags", {}).get("bridge:name") or "").upper()
        for end in (0, -1):
            q = p[end]
            x, y, tx, ty = net.at_chainage(ri, 0.0 if end == 0 else r["_len"])
            trav = (tx, ty) if end == 0 else (-tx, -ty)      # traffic entering the bridge at this end
            if not ramm_has(q[0], q[1], ("Bridge End Marker",), 3000.0):
                for side_sign, hz in ((+1, "bridge_end_l"), (-1, "bridge_end_r")):
                    lx, ly = trav[1], -trav[0]
                    off = r["_seal"] + 35.0
                    bx, by = q[0] - trav[0] * 150.0 + lx * side_sign * off, q[1] - trav[1] * 150.0 + ly * side_sign * off
                    fi = faces.get({"kind": "hazard", "w": 150, "h": 900, "hazard": hz})
                    yaw = math.degrees(math.atan2(-trav[1], -trav[0]))
                    P.add_post(bx, by, [{"face": fi, "kind": "hazard", "w": 15.0, "h": 90.0, "z": 15.0, "yaw": round(yaw, 1), "double": False, "fallback": False}],
                               "rule:bridge_end_marker_w20_5", r.get("name", ""), "chs60", {"built": r["id"] in built})
                    stats["rule_bridge_end_markers"] += 1
            if bname and not ramm_has(q[0], q[1], ("Bridge Name",), 4000.0):
                lx, ly = trav[1], -trav[0]
                bx, by = q[0] - trav[0] * 900.0 + lx * (r["_seal"] + 250.0), q[1] - trav[1] * 900.0 + ly * (r["_seal"] + 250.0)
                if net.clearance(bx, by) > MIN_CLEAR_CM:
                    spec = {"kind": "text", "w": 1200, "h": 300, "lines": [bname.replace(" BRIDGE", "")], "bg": "yellow", "fg": "black"}
                    fi = faces.get(spec)
                    yaw = math.degrees(math.atan2(-trav[1], -trav[0])) + TURN_AWAY_DEG
                    P.add_post(bx, by, [{"face": fi, "kind": "text", "w": 120.0, "h": 30.0, "z": 150.0, "yaw": round(yaw, 1), "double": False, "fallback": False}],
                               "rule:bridge_name_board", r.get("name", ""), "twin_chs76", {"built": r["id"] in built})
                    stats["rule_bridge_name_boards"] += 1

    # ------------------------------------------------------------------ 8. state highway junctions: route shields + direction signs
    sh_signs = state_highway_guide_signs(raw, net, rule_post, faces, stats)

    # ------------------------------------------------------------------ resolve 'geom' faces & finish
    rects, n_pages = faces.build_atlas()
    for p in P.posts:
        for pl in p["plates"]:
            aset, pg, u0, v0, du, dv = rects[pl["face"]]
            pl["atlas"], pl["page"], pl["uv"] = aset, pg, [round(u0, 6), round(v0, 6), round(du, 6), round(dv, 6)]
            pl["class"] = SIGN_CLASS_OF.get(pl["kind"], "information")
        p["near_built"] = bool(built_net.near(p["x"], p["y"], 3500.0))
    out = {"version": 2, "units": "cm, UE world (X east, Y south)", "atlas_pages": n_pages, "atlas_size": ATLAS,
           "atlas_dir": os.path.relpath(ATLAS_DIR, ROOT), "posts": P.posts,
           "faces": [{"spec": s} for s in faces.specs]}
    json.dump(out, open(OUT_JSON, "w"))
    # report
    by_src = collections.Counter()
    by_class = collections.Counter()
    fallback = 0
    for p in P.posts:
        for pl in p["plates"]:
            by_src[p["src"].split(":")[0] if p["src"].startswith("rule") is False else p["src"]] += 1
            by_class[pl["class"]] += 1
            fallback += 1 if pl.get("fallback") else 0
    rep = {"posts": len(P.posts), "plates": sum(len(p["plates"]) for p in P.posts), "faces": len(faces.specs), "atlas_pages": n_pages,
           "plates_by_source": dict(by_src), "plates_by_class": dict(by_class), "text_fallback_plates": fallback, "stats": dict(stats),
           "posts_near_built_roads": sum(1 for p in P.posts if p["near_built"])}
    rep["facing_record_vs_rule"] = dict(face_log)
    os.makedirs(os.path.dirname(NOTES), exist_ok=True)
    json.dump(rep, open(NOTES, "w"), indent=1)
    json.dump(face_cases, open(os.path.join(os.path.dirname(NOTES), "sign_facing_cases.json"), "w"), indent=0)
    print(json.dumps(rep, indent=1))


def face_extent_cm(spec):
    import nz_sign_faces as F
    w, h = F.face_extent_mm(spec)
    return w / 10.0, h / 10.0


def build_plates(P, entries, x, y, side, tx, ty, hit, urban, stats):
    """Turn classified entries on one post into placed plates (face index, size, height, yaw)."""
    net, faces = P.net, P.faces
    si = hit[1]
    s = net.segs[si]
    ri = s[7]
    r = net.roads[ri]
    ready = []
    for e in entries:
        if e["role"] == "belisha":
            e["spec"] = {"kind": "hazard", "w": 380, "h": 380, "hazard": "belisha"}
        spec = dict(e["spec"])
        mode = e["facing"]
        yaw, trav = P.yaw_facing(tx, ty, side, mode)
        flag = "rule_left_side" if mode == "traffic" else ("rule_island" if mode == "island" else mode)
        if spec["kind"] in ("give_way", "stop", "give_way_rb") and getattr(P, "gw_rule", None):
            g = P.gw_rule(x, y, spec["kind"] == "give_way_rb")
            if g:
                yaw = g[1]
                flag = "rule_minor_leg" if g[3] else "rule_minor_leg_right_side"
        if e.get("yaw_ramm") is not None and mode in ("traffic", "island", "oneway") and spec["kind"] not in ("blade",):
            diff = abs((e["yaw_ramm"] - yaw + 180.0) % 360.0 - 180.0)
            use_record = diff <= 30.0
            cls = "record_agrees"
            if not use_record:
                others = [o for o in entries if o is not e and o.get("yaw_ramm") is not None]
                if diff > 150.0 and any(abs((o["yaw_ramm"] - yaw + 180.0) % 360.0 - 180.0) <= 30.0 for o in others):
                    cls, use_record = "back_to_back_assembly", True
                elif diff > 150.0 and (r.get("_oneway") or mode == "island"):
                    cls, use_record = "right_side_mount_oneway_or_island", True
                elif diff > 150.0 and spec["kind"] in ("chevron", "chevron_split") or (diff > 150.0 and "Curve" in str(e.get("type"))):
                    # a curve sign / CAM on the outside of a bend serves the traffic for which it stands on the right
                    a_ = math.radians(e["yaw_ramm"])
                    tr = (-math.cos(a_), -math.sin(a_))
                    sg = 1.0 if (tr[0] * s[4] + tr[1] * s[5]) > 0 else -1.0
                    ch_ = s[8] + s[6] * hit[2]
                    dh_ = net.heading_change(ri, ch_ - sg * 2000.0, ch_ + sg * 2000.0) * sg
                    on_left = ((x - hit[3]) * tr[1] + (y - hit[4]) * -tr[0]) > 0
                    if (dh_ < 0 and not on_left) or spec["kind"] != "chevron":
                        cls, use_record = "outside_of_curve_right_side", True
                else:
                    alt = P.net.near(x, y, 2500.0)
                    if alt and alt[1] != hit[1] and P.net.segs[alt[1]][7] != ri:
                        s2 = P.net.segs[alt[1]]
                        lx2, ly2 = s2[5], -s2[4]
                        side2 = 1.0 if ((x - alt[3]) * lx2 + (y - alt[4]) * ly2) >= 0 else -1.0
                        y2, _ = P.yaw_facing(s2[4], s2[5], side2, mode)
                        if abs((e["yaw_ramm"] - y2 + 180.0) % 360.0 - 180.0) <= 30.0:
                            cls, use_record = "wrong_road_matched", True
                    if not use_record:
                        cls = "bad_record_rule_used"
                if hasattr(P, "face_cases") and len(P.face_cases) < 3000:
                    P.face_cases.append({"sid": e.get("sid"), "type": e.get("type"), "x": round(x, 1), "y": round(y, 1), "road": r.get("name"),
                                         "record_yaw": e["yaw_ramm"], "rule_yaw": round(yaw, 1), "diff": round(diff, 1), "class": cls})
            if hasattr(P, "face_log"):
                P.face_log[cls] += 1
            if use_record:
                yaw = e["yaw_ramm"]
                flag = ("record" if cls == "record_agrees" else cls) + ("_island" if mode == "island" else "")
            a_ = math.radians(yaw)
            trav = (-math.cos(a_), -math.sin(a_))
        e["face_flag"] = flag
        # geometry-dependent artwork: curve direction ahead of the traffic this sign faces
        if spec["kind"] in ("warning", "chevron") and (str(spec.get("picto", "")).endswith("_geom") or spec.get("dir") == "geom"):
            ch = s[8] + s[6] * hit[2]
            sgn = 1.0 if (trav[0] * s[4] + trav[1] * s[5]) > 0 else -1.0
            look0, look1 = (0.0, 9000.0) if spec["kind"] == "warning" else (-2500.0, 2500.0)
            dh = net.heading_change(ri, ch + sgn * look0, ch + sgn * look1) * sgn
            right = dh > 0
            if spec["kind"] == "chevron":
                spec["dir"] = "right" if right else "left"
            else:
                base = spec["picto"][:-5]
                spec["picto"] = (("side_" + ("r" if right else "l")) if base == "side" else base + ("_r" if right else "_l"))
        if spec["kind"] == "one_way":
            # arrow points along the one-way direction, as seen on the face (face normal = yaw): travel is to the
            # face's right if cross(normal, travel) > 0 in UE's left-handed XY
            way_dir = (s[4], s[5])
            nrm = (math.cos(math.radians(yaw)), math.sin(math.radians(yaw)))
            spec["dir"] = "right" if (nrm[0] * way_dir[1] - nrm[1] * way_dir[0]) > 0 else "left"
            yaw += 90.0 * (1 if side > 0 else -1)   # one-way signs are mounted parallel to the road
        if spec["kind"] == "blade" or e["role"] == "blade_supp":
            nm = e.get("blade_name") or spec.get("name", "")
            h2 = net.near(x, y, 6000.0, name=norm_name(nm)) if nm else None
            if h2:
                s2 = net.segs[h2[1]]
                yaw = math.degrees(math.atan2(s2[5], s2[4])) + 90.0
            else:
                yaw = math.degrees(math.atan2(ty, tx)) + 90.0
        if spec["kind"] == "hazard" and spec.get("hazard") == "bridge_end":
            # W20-5: faces traffic approaching the nearest bridge; white stripes on the driver's left, yellow on the right
            bh = net.near(x, y, 8000.0, pred=lambda rr: rr["_bridge"])
            if bh:
                bs = net.segs[bh[1]]
                br = net.roads[bs[7]]
                mid = net.at_chainage(bs[7], br["_len"] * 0.5)
                btx, bty = bs[4], bs[5]
                if (mid[0] - x) * btx + (mid[1] - y) * bty < 0:
                    btx, bty = -btx, -bty
                yaw = math.degrees(math.atan2(-bty, -btx))
                left = ((x - bh[3]) * bty + (y - bh[4]) * -btx) > 0
                spec["hazard"] = "bridge_end_l" if left else "bridge_end_r"
                e["face_flag_override"] = "bridge_end_right_W20_5_2" if not left else None
            else:
                spec["hazard"] = "bridge_end_l"
        fi = faces.get(spec)
        fw, fh = face_extent_cm(spec)
        e["face"], e["w_cm"], e["h_cm"], e["yaw"] = fi, fw, fh, yaw
        ready.append(e)
    for e in ready:
        if e["role"] in ("blade", "blade_supp", "belisha") or e.get("spec", {}).get("kind") in ("blade",):
            continue
        typ = str(e.get("type") or "")
        if any(k in typ for k in ("FINGERBOARD", "Finger Board", "Position sign", "NO EXIT", "Feature name")):
            continue
        a_ = math.radians(e["yaw"])
        nrm = (math.cos(a_), math.sin(a_))
        h3 = net.near(x, y, 3000.0)
        if not h3:
            continue
        s3 = net.segs[h3[1]]
        if abs(nrm[0] * s3[4] + nrm[1] * s3[5]) >= 0.5:
            continue
        kind = faces.specs[e["face"]]["kind"]
        g = P.gw_rule(x, y, kind == "give_way_rb") if kind in ("give_way", "stop", "give_way_rb") and getattr(P, "gw_rule", None) else None
        if g:
            e["yaw"] = g[1]
            e["face_flag"] = "rule_minor_leg_snapped"
        else:
            lx3, ly3 = s3[5], -s3[4]
            side3 = 1.0 if ((x - h3[3]) * lx3 + (y - h3[4]) * ly3) >= 0 else -1.0
            e["yaw"], _ = P.yaw_facing(s3[4], s3[5], side3, "island" if e["facing"] == "island" else "traffic")
            e["face_flag"] = "rule_snapped_from_across" + ("_island" if e["facing"] == "island" else "")
        if hasattr(P, "face_log"):
            P.face_log["snapped_from_across_road"] += 1
    plates = []
    for e in stack_plates(ready, urban):
        plates.append({"face": e["face"], "kind": faces.specs[e["face"]]["kind"], "w": round(e["w_cm"], 1), "h": round(e["h_cm"], 1),
                       "z": round(e["z"], 1), "yaw": round(e["yaw"], 1), "double": e["role"] in ("blade", "blade_supp") or e["role"] == "belisha",
                       "fallback": bool(e.get("fallback")), "type": e.get("type", ""), "flag": e.get("face_flag_override") or e.get("face_flag", "")})
    return plates


# ======================================================================================= state-highway guide signs
TOWNS = {  # destination name -> UE cm point on the network (town centre / map-edge exits)
    "Queenstown": (-856458.0, 415409.0), "Frankton": (-300000.0, 255000.0), "Arrowtown": (523800.0, -551200.0),
    "Arthurs Point": (-781000.0, -40000.0), "Lake Hayes": (300000.0, -150000.0), "Airport": (-260000.0, 300000.0),
}
# off-map destinations: (exit point on the map edge as the road that leaves, real road distance from that exit)
EXITS = {
    "Cromwell": ((944000.0, None), 45.0), "Glenorchy": ((-944000.0, None), 38.0),
    "Wanaka": ((None, -612000.0), 52.0), "Invercargill": ((None, 612000.0), 168.0), "Te Anau": ((None, 612000.0), 152.0),
}


def state_highway_guide_signs(raw, net, rule_post, faces, stats):
    """SH route shields after every SH junction and green advance direction signs on SH approaches to junctions
    with other arterials, with real destinations and network distances (Dijkstra over the way graph)."""
    import heapq
    # graph over shared endpoints / vertices
    node_id = {}
    adj = collections.defaultdict(list)

    def nid(p):
        k = (round(p[0] / 50.0), round(p[1] / 50.0))
        if k not in node_id:
            node_id[k] = len(node_id)
        return node_id[k]
    for ri, r in enumerate(raw):
        p = r["points_cm"]
        for i in range(len(p) - 1):
            a, b = nid(p[i]), nid(p[i + 1])
            L = math.hypot(p[i + 1][0] - p[i][0], p[i + 1][1] - p[i][1])
            adj[a].append((b, L))
            adj[b].append((a, L))
    coords = {v: (k[0] * 50.0, k[1] * 50.0) for k, v in node_id.items()}

    def nearest_node(x, y):
        best, bn = 1e18, None
        for n, (cx, cy) in coords.items():
            d = (cx - x) ** 2 + (cy - y) ** 2
            if d < best:
                best, bn = d, n
        return bn

    def dijkstra(src):
        dist = {src: 0.0}
        pq = [(0.0, src)]
        while pq:
            d, u = heapq.heappop(pq)
            if d > dist.get(u, 1e18):
                continue
            for v, w in adj[u]:
                nd = d + w
                if nd < dist.get(v, 1e18):
                    dist[v] = nd
                    heapq.heappush(pq, (nd, v))
        return dist

    dest_nodes = {}
    for nm, (x, y) in TOWNS.items():
        dest_nodes[nm] = (nearest_node(x, y), 0.0)
    # map-edge exits: the SH/arterial node closest to that edge
    for nm, ((ex, ey), extra) in EXITS.items():
        best, bn = 1e18, None
        for n, (cx, cy) in coords.items():
            d = abs(cx - ex) if ex is not None else abs(cy - ey)
            if d < best:
                best, bn = d, n
        dest_nodes[nm] = (bn, extra)
    dmaps = {nm: dijkstra(n) for nm, (n, _) in dest_nodes.items()}

    sh = [(ri, r) for ri, r in enumerate(raw) if r.get("_ref", "").startswith("SH") and not r["_rb"]]
    ends = collections.defaultdict(list)
    for ri, r in enumerate(raw):
        p = r["points_cm"]
        for end in (0, -1):
            ends[nid(p[end])].append((ri, end))
    placed = 0
    for ri, r in sh:
        p = r["points_cm"]
        for end in (0, -1):
            n = nid(p[end])
            others = [(oj, oe) for (oj, oe) in ends[n] if oj != ri]
            if not others:
                continue
            if r["_len"] < 25000.0:
                continue
            # approach towards the junction along this SH way
            ch = r["_len"] - 15000.0 if end == -1 else 15000.0
            x, y, tx, ty = net.at_chainage(ri, ch)
            trav = (tx, ty) if end == -1 else (-tx, -ty)
            # destinations per leg leaving the junction
            lines = []
            for oj, oe in others[:3]:
                o = raw[oj]
                op = o["points_cm"]
                nxt = nid(op[1] if oe == 0 else op[-2])
                # choose the destination whose network distance from nxt is smallest relative to going via node n
                best = None
                for nm, dm in dmaps.items():
                    if nxt not in dm or n not in dm:
                        continue
                    if dm[nxt] < dm[n]:   # this leg leads towards nm
                        dkm = dm[nxt] / 100000.0 + dest_nodes[nm][1]
                        if best is None or dkm < best[1]:
                            best = (nm, dkm)
                if not best:
                    continue
                # turn direction of the leg relative to the approach
                lx, ly = op[1][0] - op[0][0], op[1][1] - op[0][1]
                if oe == -1:
                    lx, ly = op[-2][0] - op[-1][0], op[-2][1] - op[-1][1]
                cross = trav[0] * ly - trav[1] * lx
                dot = trav[0] * lx + trav[1] * ly
                arrow = "up" if dot > 0.7 * math.hypot(lx, ly) else ("right" if cross > 0 else "left")
                if any(l["name"] == best[0] for l in lines):
                    continue
                lines.append({"name": best[0], "dist": str(max(1, int(round(best[1])))), "arrow": arrow})
            if not lines:
                continue
            if any(math.hypot(x - q["x"], y - q["y"]) < 6000.0 for q in []):
                continue
            h = 300 * len(lines) + 300
            spec = {"kind": "direction", "w": 2400, "h": h, "lines": lines, "bg": "green", "fg": "white"}
            if rule_post(x, y, ri, trav, [(spec, "direction")], "rule:advance_direction_network_distance"):
                stats["rule_direction_signs"] += 1
                placed += 1
            # route shield confirmation 80 m after leaving the junction on this SH way (other traffic direction)
            ref = r["_ref"].replace("SH", "").strip()
            if ref:
                ch2 = 8000.0 if end == 0 else r["_len"] - 8000.0
                x2, y2, tx2, ty2 = net.at_chainage(ri, ch2)
                trav2 = (tx2, ty2) if end == 0 else (-tx2, -ty2)
                if rule_post(x2, y2, ri, trav2, [({"kind": "shield", "w": 390, "h": 390, "num": ref}, "primary")], "rule:route_shield_confirmation"):
                    stats["rule_route_shields"] += 1
    return placed


if __name__ == "__main__":
    main()
