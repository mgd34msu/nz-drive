"""Harvest open photographs of each landmark from Wikimedia Commons (throttled, cached, generic UA).

  python3 -I scripts/landmarks/harvest.py cands [key ...]   # query, download 400 px thumbs, contact sheet
  python3 -I scripts/landmarks/harvest.py keep <key> <idx,idx,...>   # fetch 1600 px copies into data/reference/landmarks/<key>/

Candidates: data/work/landmarks/cands/<key>/{cands.json, t###.jpg, sheet.jpg}
Kept photos: data/reference/landmarks/<key>/<key>_<nn>.jpg + sources.csv (title, page, author, licence, date, coords).
Uses data/work/reference/scripts/commons.py (generic user agent, on-disk API cache, back-off on HTTP 429).
"""
import csv
import html
import json
import math
import os
import re
import sys
import time

REPO = "/home/buzzkill/Projects/nz-drive"
sys.path.insert(0, os.path.join(REPO, "data", "work", "reference", "scripts"))
sys.path.insert(0, os.path.join(REPO, "scripts", "landmarks"))
import commons  # noqa: E402

WORK = os.path.join(REPO, "data", "work", "landmarks", "cands")
REF = os.path.join(REPO, "data", "reference", "landmarks")

# key -> (search phrases, (lat, lon) for a geosearch, radius m)
Q = {
    "steamer_wharf": (["Steamer Wharf Queenstown"], (-45.03335, 168.65773), 80),
    "airport_terminal": (["Queenstown Airport terminal", "Queenstown Airport building"], (-45.02197, 168.73958), 150),
    "paknsave": (["Pak'nSave Queenstown", "PAK'nSAVE Frankton"], (-45.01086, 168.74919), 120),
    "bunnings": (["Bunnings Queenstown", "Bunnings Frankton"], (-45.00833, 168.74752), 120),
    "mitre10": (["Mitre 10 Mega Queenstown"], (-45.01001, 168.75052), 100),
    "lakes_museum": (["Lakes District Museum Arrowtown", "Bank of New Zealand Arrowtown"], (-44.93851, 168.83331), 50),
    "eichardts": (["Eichardt's Queenstown", "Eichardts Hotel"], (-45.03280, 168.66062), 50),
    "st_peters": (["St Peter's Church Queenstown", "St Peters Anglican Queenstown"], (-45.03266, 168.66246), 50),
    "memorial_centre": (["Queenstown Memorial Hall", "Queenstown Memorial Centre"], (-45.02948, 168.66081), 60),
    "hilton": (["Hilton Queenstown", "Kawarau Village Queenstown"], (-45.02865, 168.72798), 150),
    "st_josephs": (["St Joseph's Church Queenstown"], (-45.03131, 168.66545), 50),
    "skyline": (["Skyline Queenstown gondola", "Skyline Queenstown restaurant", "Bob's Peak Queenstown"], (-45.02668, 168.64938), 120),
    "skyline_base": (["Skyline Gondola base Brecon Street"], (-45.02846, 168.65614), 60),
    "new_world": (["New World Remarkables Park"], (-45.02575, 168.74154), 100),
    "remarkables_park": (["Remarkables Park Town Centre"], (-45.0258, 168.7440), 150),
    "royal_oak": (["Royal Oak Hotel Arrowtown"], (-44.93877, 168.83241), 40),
    "new_orleans": (["New Orleans Hotel Arrowtown"], (-44.93833, 168.83172), 40),
    "st_patricks": (["St Patrick's Church Arrowtown"], (-44.94003, 168.83399), 50),
    "police": (["Queenstown courthouse", "Queenstown Police Station"], (-45.03205, 168.66308), 50),
    "bathhouse": (["Bathhouse Queenstown", "Queenstown bath house"], (-45.03433, 168.66208), 40),
    "oaks_shores": (["Oaks Shores Queenstown"], (-45.03435, 168.67853), 100),
    "shotover_jet": (["Shotover Jet base", "Shotover Jet Arthurs Point"], (-44.98717, 168.67133), 120),
    "bp_frankton": (["BP Frankton Queenstown"], (-45.01522, 168.73189), 60),
    "st_shotover": (["Shotover Street Queenstown"], (-45.0313, 168.6595), 120),
    "st_beach": (["Beach Street Queenstown"], (-45.0328, 168.6585), 100),
    "st_camp": (["Camp Street Queenstown"], (-45.0315, 168.6615), 100),
    "st_buckingham": (["Buckingham Street Arrowtown"], (-44.9385, 168.8320), 150),
    "aqualand": (["Alpine Aqualand", "Queenstown Events Centre"], (-45.01640, 168.73702), 150),
}

PHOTO_EXT = (".jpg", ".jpeg", ".png")


def strip(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


def cands(keys):
    from PIL import Image, ImageDraw
    for key in keys:
        phrases, (lat, lon), rad = Q[key]
        out = os.path.join(WORK, key)
        os.makedirs(out, exist_ok=True)
        info = {}
        for ph in phrases:
            try:
                info.update(commons.g_search(ph, max_pages=1))
            except Exception as e:  # noqa
                print("search fail", key, ph, e, file=sys.stderr)
        try:
            info.update(commons.g_geo(lat, lon, rad))
        except Exception as e:  # noqa
            print("geo fail", key, e, file=sys.stderr)
        items = [v for v in info.values() if (v.get("title") or "").lower().endswith(PHOTO_EXT)]
        # nearest first when coordinates exist, then search order
        def dist(v):
            if v.get("lat") is None:
                return 5000.0
            return math.hypot((v["lat"] - lat) * 111000, (v["lon"] - lon) * 78600)
        items.sort(key=dist)
        items = items[:48]
        for i, v in enumerate(items):
            v["idx"] = i
            v["dist_m"] = round(dist(v), 1)
        with open(os.path.join(out, "cands.json"), "w") as f:
            json.dump(items, f, indent=1)
        thumbs = []
        for v in items:
            url = v.get("thumburl") or v.get("url")
            if not url:
                continue
            # Commons only serves standard thumbnail widths (250, 330, 500, 960, 1280, 1920)
            url = url.split("?")[0]
            url = re.sub(r"/\d+px-", "/500px-", url) if "px-" in url else url
            dest = os.path.join(out, f"t{v['idx']:03d}.jpg")
            if not os.path.exists(dest):
                time.sleep(2.0)
                commons.download(url, dest)
            if os.path.exists(dest):
                thumbs.append((v, dest))
        # contact sheet
        W, H, cols = 400, 300, 6
        rows = max(1, math.ceil(len(thumbs) / cols))
        sheet = Image.new("RGB", (W * cols, (H + 30) * rows), (20, 20, 20))
        dr = ImageDraw.Draw(sheet)
        for j, (v, p) in enumerate(thumbs):
            try:
                im = Image.open(p).convert("RGB")
            except Exception:  # noqa
                continue
            im.thumbnail((W, H))
            x, y = (j % cols) * W, (j // cols) * (H + 30)
            sheet.paste(im, (x, y))
            dr.text((x + 4, y + H + 2), f"{v['idx']} {v['dist_m']:.0f}m {v['title'][5:50]}", fill=(255, 255, 0))
        sheet.save(os.path.join(out, "sheet.jpg"), quality=85)
        print(key, len(items), "candidates", flush=True)


def keep(key, idxs):
    out_dir = os.path.join(REF, key)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(WORK, key, "cands.json")) as f:
        items = {v["idx"]: v for v in json.load(f)}
    src = os.path.join(out_dir, "sources.csv")
    rows = []
    if os.path.exists(src):
        with open(src) as f:
            rows = list(csv.DictReader(f))
    have = {r["source_page"] for r in rows}
    n = len(rows)
    for i in idxs:
        v = items[i]
        if v.get("page") in have:
            continue
        url = v.get("thumburl") or v.get("url")
        url = (url or "").split("?")[0]
        if (v.get("w") or 0) <= 1920:
            url = (v.get("url") or url).split("?")[0]
        elif "px-" in url:
            url = re.sub(r"/\d+px-", "/1920px-", url)
        n += 1
        fn = f"{key}_{n:02d}.jpg"
        time.sleep(4.0)
        if not commons.download(url, os.path.join(out_dir, fn)):
            print("download failed", key, i)
            n -= 1
            continue
        m = v.get("meta") or {}
        rows.append({"file": fn, "title": v["title"], "source_page": v.get("page"), "author": strip(m.get("Artist")),
                     "licence": strip(m.get("LicenseShortName")), "licence_url": strip(m.get("LicenseUrl")),
                     "date": strip(m.get("DateTimeOriginal")), "lat": v.get("lat"), "lon": v.get("lon"),
                     "description": strip(m.get("ImageDescription"))[:300]})
        print("kept", key, fn, v["title"], flush=True)
    with open(src, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["file", "title", "source_page", "author", "licence", "licence_url", "date", "lat", "lon", "description"])
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    if sys.argv[1] == "cands":
        cands(sys.argv[2:] or list(Q))
    elif sys.argv[1] == "keep":
        keep(sys.argv[2], [int(x) for x in sys.argv[3].split(",") if x])
