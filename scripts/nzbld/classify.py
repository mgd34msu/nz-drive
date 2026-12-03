"""Choose a regional building type and a deterministic style for one building record, from evidence.

Evidence used (all optional): footprint area and shape, QLDC 3D roof form and heights, LiDAR heights,
measured roof colour, OSM building/amenity/shop tags, district-plan zone, parcel land use and
improvement description, suburb, neighbourhood density.  The same building id always gets the same
result (seeded by the id), so the generator is reproducible.
"""
import collections
import math
import os

from .common import Rng

# ---------------------------------------------------------------------------------------------
# Palettes (linear-ish sRGB 0..1).  Roof palette = COLORSTEEL / long-run steel colours common in
# Otago; wall paints = typical Resene exterior choices on Wakatipu houses.
ROOF_PALETTE = {
    "ironsand": (0.20, 0.20, 0.20), "ebony": (0.13, 0.13, 0.14), "grey_friars": (0.27, 0.28, 0.29),
    "thunder_grey": (0.36, 0.37, 0.37), "windsor_grey": (0.46, 0.47, 0.46), "gull_grey": (0.62, 0.63, 0.62),
    "sandstone_grey": (0.53, 0.51, 0.47), "titania": (0.80, 0.78, 0.72), "desert_sand": (0.70, 0.64, 0.53),
    "karaka": (0.20, 0.26, 0.21), "permanent_green": (0.20, 0.33, 0.24), "mist_green": (0.50, 0.57, 0.50),
    "lichen": (0.48, 0.47, 0.37), "pioneer_red": (0.45, 0.17, 0.14), "scoria": (0.42, 0.22, 0.18),
    "new_denim": (0.24, 0.30, 0.36), "lignite": (0.27, 0.22, 0.19), "gravel": (0.33, 0.33, 0.30),
    "zincalume": (0.66, 0.67, 0.66), "galv_weathered": (0.52, 0.52, 0.50), "rust": (0.42, 0.26, 0.16),
    "terracotta_tile": (0.55, 0.30, 0.22), "charcoal_tile": (0.24, 0.24, 0.24), "brown_tile": (0.36, 0.26, 0.20),
}
WALL_WHITES = [(0.86, 0.85, 0.80), (0.90, 0.89, 0.85), (0.82, 0.80, 0.74), (0.84, 0.83, 0.79)]
WALL_CREAMS = [(0.85, 0.80, 0.66), (0.80, 0.75, 0.62), (0.88, 0.84, 0.72), (0.78, 0.74, 0.65)]
WALL_GREYS = [(0.55, 0.55, 0.53), (0.42, 0.43, 0.42), (0.66, 0.66, 0.63), (0.31, 0.32, 0.32), (0.70, 0.69, 0.66)]
WALL_DARKS = [(0.13, 0.13, 0.14), (0.18, 0.18, 0.18), (0.22, 0.23, 0.22), (0.16, 0.17, 0.19)]
WALL_GREENS = [(0.46, 0.50, 0.42), (0.36, 0.40, 0.33), (0.56, 0.60, 0.52)]
WALL_HERITAGE = [(0.86, 0.83, 0.74), (0.74, 0.68, 0.55), (0.58, 0.20, 0.17), (0.32, 0.40, 0.33), (0.82, 0.78, 0.64)]
WALL_PASTEL_OLD = [(0.82, 0.78, 0.62), (0.72, 0.76, 0.70), (0.78, 0.70, 0.58), (0.70, 0.73, 0.76), (0.86, 0.82, 0.70)]
BRICK_TINTS = [(1.0, 1.0, 1.0), (0.95, 0.85, 0.78), (0.80, 0.72, 0.68), (0.55, 0.50, 0.48), (1.05, 0.95, 0.85), (0.42, 0.40, 0.40)]
CEDAR_TINTS = [(1.0, 1.0, 1.0), (0.85, 0.78, 0.70), (0.62, 0.58, 0.55), (0.95, 0.92, 0.85), (0.45, 0.42, 0.40)]
SCHIST_TINTS = [(1.0, 1.0, 1.0), (0.94, 0.92, 0.88), (1.04, 1.02, 0.98), (0.88, 0.88, 0.86)]
JOINERY = {"white": (0.88, 0.88, 0.86), "black": (0.06, 0.06, 0.07), "bronze": (0.20, 0.16, 0.12),
           "silver": (0.62, 0.63, 0.64), "grey": (0.30, 0.31, 0.32), "timber_white": (0.90, 0.89, 0.85)}
TRIM_WHITE = (0.90, 0.89, 0.86)


def _srgb_to_lin(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


ROOF_LUM_CAL = None
ROOF_TARGET_Q = [0.0, 0.10, 0.25, 0.40, 0.55, 0.70, 0.82, 0.92, 1.0]
ROOF_TARGET_L = [0.10, 0.14, 0.19, 0.23, 0.28, 0.35, 0.45, 0.58, 0.72]


def calibrate_roofs(records):
    """Set the brightness calibration from all measured roof colours (call before classifying a batch)."""
    global ROOF_LUM_CAL
    import numpy as _np
    ls = []
    for r in records:
        c = (r.get("facts") or {}).get("roof_rgb_median") or r.get("roof_rgb")
        if c:
            ls.append((0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]) / 255.0)
    if len(ls) > 100:
        ROOF_LUM_CAL = (list(_np.quantile(_np.array(ls), ROOF_TARGET_Q)), ROOF_TARGET_L)


def snap_roof_colour(rgb, rng, era, mat):
    """Measured aerial roof colour (0-255 sRGB) -> nearest plausible roof finish colour (sRGB 0..1)."""
    if rgb is None:
        if era == "new":
            return rng.choice(["ironsand", "ebony", "grey_friars", "thunder_grey"])
        return rng.choice(["grey_friars", "karaka", "pioneer_red", "windsor_grey", "lichen", "zincalume"])
    r, g, b = [c / 255.0 for c in rgb]
    if ROOF_LUM_CAL is not None:
        # rank-match measured roof brightness to the brightness distribution of real roof finishes: the aerial
        # mosaic is lifted and sun glare on steel reads near-white, while most Wakatipu roofs are mid to dark
        import numpy as _np
        mq, tq = ROOF_LUM_CAL
        lum = 0.3 * r + 0.59 * g + 0.11 * b
        tl = float(_np.interp(lum, mq, tq))
        k = tl / max(lum, 1e-3)
        mean = (r + g + b) / 3.0
        sat = 1.6  # restore chroma lost to haze
        r, g, b = [min(1.0, max(0.0, (mean + (c - mean) * sat) * k)) for c in (r, g, b)]
    else:
        r, g, b = [min(1.0, max(0.0, (c - 0.08) * 1.12)) for c in (r, g, b)]
    best, bd = None, 1e9
    for name, (pr, pg, pb) in ROOF_PALETTE.items():
        if mat == "tile" and not name.endswith("_tile") and name not in ("ironsand", "grey_friars", "lichen"):
            continue
        if mat != "tile" and name.endswith("_tile"):
            continue
        # weighted distance (luma + chroma)
        dl = (0.3 * (r - pr) + 0.59 * (g - pg) + 0.11 * (b - pb))
        dc = ((r - g) - (pr - pg)) ** 2 + ((b - g) - (pb - pg)) ** 2
        d = 3.0 * dl * dl + dc
        if d < bd:
            best, bd = name, d
    return best


def rect_stats(poly):
    """(rectangularity, aspect, long side length, short side) using the min-area rotated rectangle."""
    n = len(poly)
    area = abs(sum(poly[i][0] * poly[(i + 1) % n][1] - poly[(i + 1) % n][0] * poly[i][1] for i in range(n))) * 0.5
    best = None
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        L = math.hypot(x1 - x0, y1 - y0)
        if L < 1e-6:
            continue
        ux, uy = (x1 - x0) / L, (y1 - y0) / L
        us = [(p[0] * ux + p[1] * uy) for p in poly]
        vs = [(-p[0] * uy + p[1] * ux) for p in poly]
        w, h = max(us) - min(us), max(vs) - min(vs)
        if best is None or w * h < best[0]:
            best = (w * h, w, h)
    if not best:
        return 1.0, 1.0, 1.0, 1.0
    a, w, h = best
    return area / max(a, 1e-6), max(w, h) / max(min(w, h), 1e-6), max(w, h), min(w, h)


def classify(r):
    rid = r["id"]
    rng = Rng(rid, "type")
    area = r["area"]
    poly = r["poly"]
    rectness, aspect, long_side, short_side = rect_stats(poly)
    r["rect"] = round(rectness, 3)
    r["aspect"] = round(aspect, 2)
    zone = r.get("zone") or ""
    suburb = r.get("suburb") or ""
    osm = r.get("osm", {})
    ob = osm.get("building", "yes")
    lot = r.get("lot", {})
    lu = (lot.get("landuse") or "")
    impr = (lot.get("impr") or "")
    q = r.get("q3d") or {}
    li = r.get("lidar") or {}
    facts = r.get("facts") or {}

    # ---------------- heights and roof form: best evidence per building ----------------
    # Sources: QLDC Buildings_3D (ESRI roof-form fit to the council LiDAR: form, ridge/eave height, fit rmse),
    # the generator's own LINZ LiDAR analysis (p98 top, p20 eave, ridge-axis end test), building_facts.json
    # (LiDAR + 0.1 m imagery; the only source that separates mono-pitch from flat).  Heights: QLDC where present,
    # else LiDAR.  Form: where QLDC and our LiDAR agree, that; where they differ, QLDC when its fit is good
    # (rmse < 0.5 m), else ours; facts' mono_pitch overrides a flat/low-pitch call.
    mode = os.environ.get("NZB_FORM_SOURCE", "combined")
    qf, lf = q.get("form"), li.get("form")
    ff = (facts.get("roof_form") or "").lower()
    if mode == "lidar":
        h, form = li.get("top"), lf
        eave = li.get("p20") if form in ("Gable", "Hip") else None
        r["form_src"] = "lidar"
    else:
        h = q.get("h") if (q.get("h") or 0) >= 1.8 else li.get("top")
        # vote: QLDC fit, our LiDAR end test, building_facts; ties go to QLDC (an aerial check of 20 disagreements
        # in central Queenstown found QLDC right in 10, our LiDAR test in 6)
        fF = ff.capitalize() if ff in ("flat", "gable", "hip") else None
        votes = collections.Counter(v for v in (qf, lf, fF) if v)
        if votes:
            best_n = max(votes.values())
            tops = [v for v, n in votes.items() if n == best_n]
            form = qf if qf in tops else (lf if lf in tops else tops[0])
            r["form_src"] = "agree" if best_n >= 2 else ("qldc" if form == qf else ("lidar" if form == lf else "facts"))
        else:
            form, r["form_src"] = None, "none"
        eave = q.get("eave") if (q.get("eave") or 0) > 1.5 else (li.get("p20") if form in ("Gable", "Hip") else None)
    if ff == "mono_pitch" and form in (None, "Flat", "Gable") and qf in (None, "Flat", "Gable"):
        form, r["form_src"] = "Mono", "facts_mono"
    elif ff in ("flat", "gable", "hip") and form is None:
        form, r["form_src"] = ff.capitalize(), "facts"
    if r.get("not_in_lidar"):
        # not in the 2021 LiDAR (built since): neighbourhood height, roof form from the type's usual form
        h = r.get("nb_top")
        form = None if ff in ("", "not_in_lidar", "no_lidar", "unknown_small", "complex", "flat") else form
        eave = None
    if (h is None or h < 1.8) and li.get("top") is not None and li["top"] > 2.0:
        h = li["top"]
    if h is None or h < 1.8:
        h = 2.6 if area < 30 else (4.8 if area < 400 else 7.0)
        r["h_src"] = "default"
    else:
        r["h_src"] = "neighbourhood" if r.get("not_in_lidar") else ("qldc_3d" if (q.get("h") or 0) >= 1.8 and mode != "lidar" else "lidar")
    h = min(float(h), 45.0)
    if form is None:
        form = "Flat" if (li.get("top") is not None and li.get("p20") is not None and li["top"] - li["p20"] < 0.6) else ("Gable" if aspect > 1.6 else "Hip")
        r["form_src"] = "lidar_guess"
    if eave is None or eave <= 0:
        eave = h if form == "Flat" else max(2.2, h - max(1.0, 0.25 * short_side))
    eave = min(float(eave), h)
    r["H"] = round(h, 2)
    r["EAVE"] = round(eave, 2)
    r["FORM"] = form

    # ---------------- era evidence ----------------
    roof_rgb = facts.get("roof_rgb_median") or r.get("roof_rgb")
    lum = None
    sat = 0.0
    if roof_rgb:
        lum = (0.3 * roof_rgb[0] + 0.59 * roof_rgb[1] + 0.11 * roof_rgb[2]) / 255.0
        mx, mn = max(roof_rgb), min(roof_rgb)
        sat = (mx - mn) / max(mx, 1)
    new_zones = ("Quail Rise", "Meadow Park", "Remarkables Park", "Bendemeer", "Arrowtown South",
                 "Frankton Flats", "Shotover Country", "Jacks Point")
    new_score = 0.0
    if any(z in zone for z in new_zones):
        new_score += 2.0
    if suburb in ("Lower Shotover", "Jacks Point", "Kawarau Falls"):
        new_score += 1.5
    if suburb == "Lake Hayes" and r.get("cover60", 0) > 0.12:
        new_score += 1.5  # Lake Hayes Estate (dense subdivision)
    if lum is not None:
        if lum < 0.24 and sat < 0.18:
            new_score += 1.2  # charcoal / black long-run: post-2000 default
        elif sat > 0.28 or lum > 0.55:
            new_score -= 1.0  # red/green/light roofs: older
    if form == "Hip":
        new_score -= 0.3
    if area > 230:
        new_score += 0.6
    if "Arrowtown Historic" in zone or "Arrowtown Town Centre" in zone:
        new_score -= 2.5
    era = "new" if new_score >= 1.5 else ("mid" if new_score > -1.5 else "old")
    if "Rural" in zone and new_score < 1.0:
        era = "mid"

    # ---------------- type ----------------
    t = None
    amen = osm.get("amenity", "")
    if ob in ("hangar",) or "Air Transport" in lu or "Airport" in zone:
        if area > 1500 or ob in ("terminal",) or "terminal" in (osm.get("name") or "").lower():
            t = "airport_terminal"
        elif area > 250:
            t = "hangar"
    # named non-residential uses from OSM override the land-use guess
    nm = (osm.get("name") or r.get("name") or "").lower()
    shop = osm.get("shop", "")
    tour = osm.get("tourism", "")
    if t is None and area > 40:
        if amen == "place_of_worship" or ob in ("church", "chapel") or "church" in nm:
            t = "church"
        elif amen in ("townhall", "community_centre", "library", "police", "fire_station", "courthouse", "clinic", "hospital", "doctors", "arts_centre", "theatre") \
                or any(k in nm for k in ("council", "memorial centre", "community centre", "library", "police", "fire station", "museum", "events centre")):
            t = "civic"
        elif tour in ("hotel", "motel", "hostel", "apartment", "guest_house"):
            t = "hotel" if (h > 7.0 or area > 400) else "townhouse"
        elif shop in ("doityourself", "supermarket", "hardware", "department_store", "furniture", "car") or ob in ("warehouse", "retail") and area > 1500:
            t = "bigbox" if area > 1200 else "commercial_low"
        elif amen in ("restaurant", "cafe", "pub", "bar", "fast_food", "bank", "pharmacy", "fuel") or shop or tour == "attraction":
            t = "commercial_cbd" if "Town Centre" in zone else "commercial_low"
    if t is None and (ob in ("school", "kindergarten") or amen in ("school", "kindergarten") or "Educational" in lu):
        t = "civic" if area > 60 else None
    if t is None and (ob == "church" or amen == "place_of_worship" or "Religious" in lu):
        t = "church" if area > 50 else None
    if t is None and (ob in ("hotel", "motel") or osm.get("tourism") in ("hotel", "motel", "apartment")):
        t = "hotel" if (h > 7.0 or area > 400) else "townhouse"
    if t is None and ob in ("apartments",):
        t = "apartment" if h > 7.5 else "townhouse"
    if t is None and ob in ("greenhouse",):
        t = "shed"
    if t is None and ob in ("garage", "garages", "carport"):
        t = "garage"
    if t is None and ob in ("shed", "hut", "cabin", "farm_auxiliary", "roof", "kiosk", "toilets"):
        t = "shed" if area < 60 else "implement_shed"

    town_centre = "Queenstown Town Centre" in zone
    arrow_centre = "Arrowtown Town Centre" in zone
    commercial_zone = any(z in zone for z in ("Business", "Corner Shopping", "Remarkables Park", "Frankton Flats", "Airport Mixed", "Industrial", "Resort"))
    rural = any(z in zone for z in ("Rural General", "Rural Lifestyle", "Gibbston", "Rural Visitor", "Rural Residential", "Deferred Rural", "Ferry Hill"))
    comm_lu = any(k in lu for k in ("Retail", "Commercial", "Services", "Wholesale", "Food, Drink", "Entertainment", "Medical"))
    ind_lu = any(k in lu for k in ("Industrial", "Depots", "Engineering", "Building Material", "Timber Products", "Other Industries", "Textiles", "Chemicals", "Road Transport", "Utility", "Electricity", "Water Supply", "Sanitary", "Gas", "Communications"))
    farm_lu = "Rural industry" in lu
    resid_lu = "Residential" in lu or "Lifestyle" in lu
    multi_lu = "Multi Unit" in lu or "Multi-unit" in lu or "APARTMENT" in impr or "Special Accommodation" in lu or "Public Communal" in lu

    if t is None:
        if area < 22:
            t = "shed"
        elif town_centre:
            if area < 45 and h < 4.5:
                t = "shed"
            elif resid_lu and not comm_lu and h < 7.5 and area < 260:
                t = "house_classic" if era != "new" else "townhouse"
            else:
                t = "commercial_cbd"
        elif arrow_centre:
            t = "shop_historic" if area > 30 else "shed"
        elif "Arrowtown Historic" in zone:
            if area < 40:
                t = "shed"
            elif area < 120 and h < 6.5:
                t = "cottage"
            else:
                t = "house_classic"
        elif area > 2500 or (area > 1200 and (commercial_zone or comm_lu)):
            t = "bigbox" if (comm_lu or "Remarkables Park" in zone or "Frankton Flats" in zone or "Business" in zone) and not ind_lu else "industrial"
        elif ind_lu or "Industrial" in zone:
            t = "industrial" if area > 60 else "shed"
        elif comm_lu or (commercial_zone and not resid_lu):
            if area < 40:
                t = "shed"
            elif h > 9.0 and multi_lu:
                t = "apartment"
            else:
                t = "commercial_low"
        elif farm_lu or rural:
            rank = r.get("lot_rank", 0)
            galv = lum is not None and lum > 0.42 and sat < 0.15
            if area < 40:
                t = "shed"
            elif rank > 0 and area < 75 and h < 4.2:
                t = "garage" if rng.random() < 0.5 else "implement_shed"
            elif rank > 0 or (area > 120 and form != "Hip" and h < 7.5 and (galv or form == "Flat" or area > 500) and farm_lu):
                # outbuilding on a rural block: barns, woolsheds, implement sheds
                if area > 600:
                    t = "hay_barn" if (rng.random() < 0.4 and aspect < 3.5) else "woolshed"
                elif form == "Flat" or aspect > 2.4:
                    t = "implement_shed"
                elif area < 110 and form == "Hip":
                    t = "garage"
                else:
                    t = rng.weighted([("woolshed", 0.30), ("implement_shed", 0.45), ("hay_barn", 0.25)])
            elif farm_lu and era != "new":
                t = "farm_house"
            else:
                # lifestyle-block dwelling: Wakatipu basin lifestyle houses are mostly large and recent
                t = "house_modern" if (era == "new" or area > 240 or (lum is not None and lum < 0.28)) else ("farm_house" if era == "old" else "house_classic")
        else:
            # residential land
            if area < 40 and not (r.get("lot_rank", 0) == 0 and h > 4.5):
                t = "shed"
            elif area < 85 and r.get("lot_rank", 0) > 0 and h < 4.6:
                t = "garage"
            elif area < 70 and (("FG" in impr or "OBS" in impr or "OB " in impr) or h < 3.6) and r.get("nb60", 0) > 0:
                t = "garage"
            elif multi_lu and h > 9.5:
                t = "apartment"
            elif multi_lu or ("High Density" in zone and area > 220 and h > 6.0):
                t = "townhouse" if h < 10.5 else "apartment"
            elif rural:
                t = "farm_house" if era != "new" else "house_modern"
            else:
                drop = (r.get("gz", {}).get("max", 0) - r.get("gz", {}).get("min", 0))
                real_drop = li.get("ground_drop", drop)
                hill = max(drop, real_drop) / max(math.sqrt(area), 1.0)
                hill_suburb = suburb in ("Queenstown", "Queenstown Hill", "Kelvin Heights", "Arthurs Point", "Kawarau Falls") or "High Density" in zone
                if hill_suburb and hill > 0.22 and (era == "new" or form == "Flat" or rng.random() < 0.45):
                    t = "house_hillside"
                elif era == "new":
                    t = "house_modern" if form != "Flat" or rng.random() < 0.5 else "house_hillside"
                elif era == "old" and area < 110 and "Arrowtown" in suburb:
                    t = "cottage"
                else:
                    t = "house_classic"
    r["type"] = t
    r["era"] = era
    r["style"] = make_style(r, t, era, rng)
    return r


def make_style(r, t, era, rng0):
    rid = r["id"]
    rng = Rng(rid, "style")
    form = r["FORM"]
    st = {}
    # ---- walls ----
    if t in ("house_classic", "farm_house"):
        wall = rng.weighted([("weatherboard", 0.42), ("brick", 0.30), ("plaster", 0.14), ("board_batten", 0.08), ("schist", 0.06)])
    elif t == "house_modern":
        wall = rng.weighted([("plaster", 0.30), ("brick", 0.18), ("weatherboard", 0.22), ("cedar", 0.14), ("board_batten", 0.08), ("schist", 0.08)])
    elif t == "house_hillside":
        wall = rng.weighted([("cedar", 0.32), ("metal", 0.18), ("plaster", 0.22), ("schist", 0.14), ("weatherboard", 0.14)])
    elif t == "cottage":
        wall = rng.weighted([("weatherboard", 0.62), ("schist", 0.30), ("brick", 0.08)])
    elif t == "shop_historic":
        wall = rng.weighted([("schist", 0.45), ("weatherboard", 0.30), ("plaster", 0.25)])
    elif t in ("commercial_cbd", "hotel", "apartment"):
        wall = rng.weighted([("plaster", 0.40), ("schist", 0.20), ("cedar", 0.14), ("concrete", 0.12), ("weatherboard", 0.08), ("metal", 0.06)])
    elif t == "townhouse":
        wall = rng.weighted([("plaster", 0.35), ("weatherboard", 0.25), ("cedar", 0.20), ("board_batten", 0.10), ("schist", 0.10)])
    elif t in ("commercial_low", "civic", "church"):
        wall = rng.weighted([("plaster", 0.35), ("concrete", 0.20), ("brick", 0.15), ("weatherboard", 0.15), ("schist", 0.10), ("metal", 0.05)])
        if t == "church":
            wall = rng.weighted([("schist", 0.45), ("weatherboard", 0.35), ("brick", 0.2)])
    elif t in ("bigbox", "airport_terminal"):
        wall = rng.weighted([("concrete", 0.5), ("metal", 0.5)])
    elif t in ("industrial", "hangar", "woolshed", "implement_shed", "hay_barn"):
        wall = rng.weighted([("metal", 0.85), ("concrete", 0.15)]) if t != "woolshed" else rng.weighted([("metal", 0.85), ("weatherboard", 0.15)])
    elif t == "garage":
        wall = rng.weighted([("metal", 0.35), ("weatherboard", 0.30), ("brick", 0.15), ("plaster", 0.15), ("schist", 0.05)])
    else:  # shed
        wall = rng.weighted([("metal", 0.6), ("weatherboard", 0.3), ("board_batten", 0.1)])
    st["wall"] = wall
    # secondary cladding (feature panels, garage wings, chimneys)
    wall2 = None
    if t in ("house_modern", "house_hillside", "townhouse", "commercial_cbd", "hotel", "apartment") and rng.chance(0.55):
        wall2 = rng.choice([w for w in ("schist", "cedar", "metal", "plaster", "board_batten") if w != wall])
    st["wall2"] = wall2

    def paint_for(w):
        if w in ("weatherboard", "plaster", "board_batten"):
            if t in ("cottage", "shop_historic", "church"):
                return rng.choice(WALL_HERITAGE + WALL_WHITES)
            if era == "new" or t in ("house_hillside", "townhouse", "apartment", "hotel"):
                return rng.weighted([(rng.choice(WALL_DARKS), 0.30), (rng.choice(WALL_GREYS), 0.32), (rng.choice(WALL_WHITES), 0.28), (rng.choice(WALL_CREAMS), 0.10)])
            return rng.weighted([(rng.choice(WALL_WHITES), 0.30), (rng.choice(WALL_CREAMS), 0.25), (rng.choice(WALL_PASTEL_OLD), 0.25), (rng.choice(WALL_GREYS), 0.12), (rng.choice(WALL_GREENS), 0.08)])
        if w == "brick":
            return rng.choice(BRICK_TINTS)
        if w == "cedar":
            return rng.choice(CEDAR_TINTS)
        if w == "schist":
            return rng.choice(SCHIST_TINTS)
        if w == "metal":
            if t in ("woolshed", "hay_barn", "implement_shed"):
                return rng.weighted([(ROOF_PALETTE["galv_weathered"], 0.45), (ROOF_PALETTE["pioneer_red"], 0.2), (ROOF_PALETTE["rust"], 0.15), (ROOF_PALETTE["karaka"], 0.1), (ROOF_PALETTE["zincalume"], 0.1)])
            return rng.choice([ROOF_PALETTE[k] for k in ("ironsand", "grey_friars", "thunder_grey", "windsor_grey", "gull_grey", "sandstone_grey", "karaka", "titania", "ebony")])
        if w == "concrete":
            return rng.choice([(0.72, 0.71, 0.68), (0.62, 0.62, 0.60), (0.80, 0.78, 0.72), (0.50, 0.51, 0.50)])
        return (0.8, 0.8, 0.8)

    st["wall_rgb"] = paint_for(wall)
    st["wall2_rgb"] = paint_for(wall2) if wall2 else None

    # ---- roof ----
    if form in ("Flat", "Mono") and t in ("commercial_cbd", "commercial_low", "bigbox", "apartment", "hotel", "civic", "airport_terminal") and form == "Flat":
        roof_mat = "membrane"
    elif form == "Mono":
        roof_mat = "trimdek" if era == "new" else "corrugate"
    elif form == "Flat":
        roof_mat = "membrane" if t in ("commercial_cbd", "commercial_low", "bigbox", "apartment", "hotel", "civic", "airport_terminal") else "trimdek"
    elif t in ("cottage", "shop_historic", "woolshed", "hay_barn", "implement_shed", "shed", "farm_house", "church"):
        roof_mat = "corrugate"
    elif era == "new" or t in ("house_hillside", "townhouse"):
        roof_mat = rng.weighted([("trimdek", 0.85), ("corrugate", 0.10), ("tile", 0.05)])
    elif t in ("house_classic",):
        roof_mat = rng.weighted([("corrugate", 0.45), ("tile", 0.35 if form == "Hip" else 0.15), ("trimdek", 0.30)])
    else:
        roof_mat = rng.weighted([("trimdek", 0.7), ("corrugate", 0.3)])
    st["roof_mat"] = roof_mat
    st["roof_colour"] = snap_roof_colour((r.get("facts") or {}).get("roof_rgb_median") or r.get("roof_rgb"), rng, era, roof_mat)
    st["roof_rgb"] = ROOF_PALETTE[st["roof_colour"]]

    # ---- joinery / trims ----
    if t in ("cottage", "shop_historic", "church") or (era == "old"):
        jo = rng.weighted([("timber_white", 0.6), ("white", 0.3), ("bronze", 0.1)])
    elif era == "new" or t in ("house_hillside", "commercial_cbd", "hotel", "apartment", "townhouse"):
        jo = rng.weighted([("black", 0.5), ("grey", 0.25), ("silver", 0.1), ("white", 0.15)])
    else:
        jo = rng.weighted([("bronze", 0.35), ("white", 0.30), ("silver", 0.25), ("black", 0.10)])
    st["joinery"] = jo
    st["joinery_rgb"] = JOINERY[jo]
    if era == "new" or t in ("house_hillside",):
        st["trim_rgb"] = rng.choice([st["roof_rgb"], st["roof_rgb"], WALL_DARKS[0], TRIM_WHITE])
    else:
        st["trim_rgb"] = rng.choice([TRIM_WHITE, TRIM_WHITE, st["wall_rgb"], (0.30, 0.32, 0.30)])
    st["spout_rgb"] = st["roof_rgb"] if rng.chance(0.6) else (0.90, 0.90, 0.88)
    # ---- features ----
    st["chimney"] = (t in ("cottage", "shop_historic") and rng.chance(0.7)) or (t in ("house_classic", "farm_house") and era == "old" and rng.chance(0.5))
    st["flue"] = t in ("house_classic", "house_modern", "house_hillside", "farm_house", "townhouse", "cottage") and not st["chimney"] and rng.chance(0.75)
    st["heatpump"] = t in ("house_classic", "house_modern", "house_hillside", "townhouse", "farm_house", "commercial_low", "commercial_cbd", "apartment") and rng.chance(0.75)
    st["verandah"] = (t == "cottage" and rng.chance(0.75)) or (t == "farm_house" and rng.chance(0.4)) or t in ("shop_historic",)
    st["deck"] = t in ("house_classic", "house_modern", "house_hillside", "farm_house", "townhouse") and rng.chance(0.6 if t != "house_hillside" else 0.9)
    st["garage_attached"] = t == "house_modern" or (t == "house_classic" and r["area"] > 150 and rng.chance(0.55)) or (t == "house_hillside" and rng.chance(0.6)) or (t == "townhouse" and rng.chance(0.6))
    st["seed"] = rng.s
    return st
