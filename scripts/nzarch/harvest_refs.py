"""Harvest candidate photographs of individual ordinary buildings (houses, sheds, shops) for the archetype method.

  .venv/bin/python -I scripts/nzarch/harvest_refs.py cands <set> [...]     query, download thumbs, contact sheets
  .venv/bin/python -I scripts/nzarch/harvest_refs.py keep <set> <type> <idx,idx,...>   1600 px copies into
                                                         data/reference/buildings/<type>/ + sources.csv

Sources: Wikimedia Commons (geosearch around residential areas, text search) and Openverse (CC Flickr etc.).
Generic user agent, cached (uses data/work/reference/scripts/commons.py and openverse.py helpers).
Candidates: data/work/buildings/refcands/<set>/{cands.json, c###.jpg, sheet_##.jpg}
"""
import csv
import html
import json
import os
import re
import subprocess
import sys

REPO = "/home/buzzkill/Projects/nz-drive"
sys.path.insert(0, os.path.join(REPO, "data", "work", "reference", "scripts"))
import commons  # noqa: E402
import openverse  # noqa: E402

WORK = os.path.join(REPO, "data", "work", "buildings", "refcands")
REF = os.path.join(REPO, "data", "reference", "buildings")

# set -> dict(geo=[(lat, lon, radius_m)], commons=[text], ov=[text], where=label)
SETS = {
    "local_houses": dict(
        where="Queenstown / Frankton / Fernhill / Kelvin Heights / Arthurs Point / Arrowtown / Lake Hayes",
        geo=[(-45.0330, 168.6700, 900), (-45.0290, 168.6450, 700), (-45.0170, 168.7230, 900),
             (-45.0420, 168.7000, 1200), (-44.9880, 168.6750, 800), (-44.9420, 168.8300, 900),
             (-44.9800, 168.7950, 1200), (-45.0100, 168.7600, 1000)],
        commons=["house Queenstown New Zealand", "Frankton Queenstown house", "Fernhill Queenstown",
                 "Kelvin Heights Queenstown", "Arthurs Point house", "Arrowtown house", "Lake Hayes Estate house",
                 "Queenstown street houses", "Queenstown suburb"],
        ov=["Queenstown house", "Queenstown street houses", "Frankton house", "Arrowtown house", "Kelvin Heights",
            "Fernhill Queenstown", "Queenstown suburb", "Arthurs Point"]),
    "cats": dict(
        where="New Zealand (Commons categories; town per photo)",
        geo=[],
        cats=[("Brick houses in New Zealand", 2), ("Houses in the Southland Region", 2), ("Houses in Dunedin", 1),
              ("Bungalows in New Zealand", 1), ("Houses in New Zealand by city by material", 2),
              ("White houses in New Zealand", 1), ("Blue houses in New Zealand", 1),
              ("House at 47 Hallenstein Street, Queenstown", 0)],
        commons=[], ov=[]),
    "otago_houses": dict(
        where="Otago and Southland",
        geo=[],
        commons=["Cromwell New Zealand house", "Wanaka house", "Alexandra Otago house", "Invercargill house",
                 "Gore New Zealand house", "Dunedin suburban house", "Mosgiel house", "Oamaru house",
                 "Te Anau house", "Balclutha house", "Ranfurly house", "Clyde Otago house", "Roxburgh house"],
        ov=["Invercargill house", "Wanaka house", "Cromwell house", "Dunedin house", "Alexandra house Otago",
            "Gore Southland house", "Te Anau house", "Mosgiel house", "Oamaru house"]),
    "nz_houses": dict(
        where="elsewhere in New Zealand",
        geo=[],
        commons=["brick house New Zealand", "New Zealand bungalow 1970s", "state house New Zealand",
                 "New Zealand weatherboard house", "New Zealand suburban house", "Christchurch house brick",
                 "New Zealand house corrugated iron roof", "Timaru house", "Ashburton house", "Nelson house New Zealand",
                 "Hamilton New Zealand house", "Palmerston North house", "Group Architects house",
                 "Lockwood house", "ranch slider"],
        ov=["New Zealand house", "brick house New Zealand", "kiwi house", "New Zealand suburb house",
            "weatherboard house New Zealand", "New Zealand state house", "Christchurch house",
            "Timaru house", "New Zealand bungalow", "New Zealand 1970s house", "Lockwood house",
            "New Zealand home street", "Kiwi bach", "NZ house garage"]),
    "farm": dict(
        where="Otago, Southland, New Zealand",
        geo=[],
        commons=["woolshed New Zealand", "woolshed Otago", "hay barn New Zealand", "implement shed New Zealand",
                 "farm shed Otago", "shearing shed New Zealand", "Central Otago farm buildings", "Southland farm shed"],
        ov=["woolshed", "shearing shed New Zealand", "hay barn New Zealand", "farm shed New Zealand",
            "Otago farm shed", "Southland barn", "New Zealand farm building", "Central Otago woolshed"]),
}


def strip(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


def fetch_thumb(url):
    """Thumbnail fetch with a 1.5 s spacing (the 6 s Openverse API spacing is not needed for image hosts)."""
    import time
    for attempt in range(6):
        w = 1.5 - (time.time() - _T[0])
        if w > 0:
            time.sleep(w)
        _T[0] = time.time()
        try:
            r = openverse.S.get(url, timeout=40)
            if r.status_code == 200:
                return r.content
            if r.status_code == 429:
                time.sleep(min(int(r.headers.get("retry-after", "30") or 30), 300) + 2)
                continue
            return None
        except Exception:  # noqa
            time.sleep(3 * (attempt + 1))
    return None


_T = [0.0]


def cands(name):
    S = SETS[name]
    out_dir = os.path.join(WORK, name)
    os.makedirs(out_dir, exist_ok=True)
    titles = []
    for lat, lon, rad in S["geo"]:
        try:
            titles += commons.geosearch(lat, lon, min(rad, 10000))
        except Exception as e:  # noqa
            print("geo fail", e)
    for cat, depth in S.get("cats", []):
        try:
            titles += sorted(commons.cat_members(cat, depth, max_files=400))
        except Exception as e:  # noqa
            print("cat fail", cat, e)
    for q in S["commons"]:
        try:
            titles += commons.search_files(q, 60)
        except Exception as e:  # noqa
            print("search fail", q, e)
    seen = set()
    titles = [t for t in titles if not (t in seen or seen.add(t))]
    titles = [t for t in titles if t.lower().endswith((".jpg", ".jpeg", ".png"))]
    info = commons.imageinfo(titles, thumbw=480) if titles else {}
    C = []
    for t in titles:
        i = info.get(t)
        if not i or (i.get("w") or 0) < 900:
            continue
        m = i["meta"]
        C.append(dict(src="commons", title=t, page=i["page"], thumb=i["thumburl"], url=i["url"],
                      author=strip(m.get("Artist"))[:120], licence=strip(m.get("LicenseShortName")),
                      date=strip(m.get("DateTimeOriginal"))[:20], lat=i.get("lat"), lon=i.get("lon"),
                      desc=strip(m.get("ImageDescription"))[:200], w=i["w"], h=i["h"]))
    for q in S["ov"]:
        try:
            res = openverse.search(q)
        except Exception as e:  # noqa
            print("ov fail", q, e)
            continue
        for r in res:
            if r.get("source") == "wikimedia" or r.get("license") not in openverse.OK:
                continue
            key = r.get("foreign_landing_url")
            if key in seen:
                continue
            seen.add(key)
            lic = r["license"]
            C.append(dict(src="openverse:" + str(r.get("source")), title=r.get("title"), page=key,
                          thumb=r.get("thumbnail") or r.get("url"), url=r.get("url"), author=r.get("creator"),
                          licence=(f"CC {lic.upper()} {r.get('license_version') or ''}".strip()
                                   if lic not in ("cc0", "pdm") else lic.upper()),
                          date="", lat=None, lon=None, desc=q, w=r.get("width"), h=r.get("height")))
    print(f"{name}: {len(C)} candidates; downloading thumbs", flush=True)
    good = []
    for c in C:
        k = len(good)
        p = os.path.join(out_dir, f"c{k:03d}.jpg")
        if not os.path.exists(p):
            b = fetch_thumb(c["thumb"])
            if not b or len(b) < 3000:
                continue
            with open(p, "wb") as f:
                f.write(b)
            subprocess.run(["magick", p, "-resize", "360x360>", "-quality", "85", p], check=False)
        c["idx"] = k
        good.append(c)
    with open(os.path.join(out_dir, "cands.json"), "w") as f:
        json.dump(good, f, indent=1)
    sheets(name, good)


def sheets(name, good):
    out_dir = os.path.join(WORK, name)
    per = 30
    for s in range(0, len(good), per):
        files = []
        for c in good[s:s + per]:
            p = os.path.join(out_dir, f"c{c['idx']:03d}.jpg")
            lab = f"c{c['idx']:03d}"
            files += ["(", p, "-resize", "300x220", "-background", "#222", "-gravity", "center", "-extent", "300x220",
                      "-fill", "yellow", "-pointsize", "20", "-gravity", "northwest", "-annotate", "+4+2", lab, ")"]
        out = os.path.join(out_dir, f"sheet_{s // per:02d}.jpg")
        subprocess.run(["magick", "montage", *[x for x in files], "-tile", "6x", "-geometry", "+3+3",
                        "-background", "#111", out], check=False)
        print(out)


def keep(name, typ, idxs):
    with open(os.path.join(WORK, name, "cands.json")) as f:
        good = {c["idx"]: c for c in json.load(f)}
    d = os.path.join(REF, typ)
    os.makedirs(d, exist_ok=True)
    sp = os.path.join(d, "sources.csv")
    rows = []
    if os.path.exists(sp):
        with open(sp) as f:
            rows = list(csv.DictReader(f))
    n = len(rows)
    for i in idxs:
        c = good[i]
        if any(r["page"] == c["page"] for r in rows):
            continue
        n += 1
        fn = f"{typ}_{n:02d}.jpg"
        url = c["url"]
        if c["src"] == "commons":
            info = commons.imageinfo([c["title"]], thumbw=1600)
            url = info[c["title"]]["thumburl"] or url
        b = openverse.get(url, binary=True)
        if not b:
            print("fail", i)
            n -= 1
            continue
        p = os.path.join(d, fn)
        with open(p, "wb") as f:
            f.write(b)
        subprocess.run(["magick", p, "-resize", "1600x1600>", "-quality", "90", p], check=False)
        rows.append(dict(file=fn, set=name, cand=f"c{i:03d}", title=c["title"], page=c["page"], author=c["author"],
                         licence=c["licence"], date=c["date"], lat=c["lat"], lon=c["lon"], where=SETS[name]["where"],
                         note=""))
        print(fn, c["title"])
    with open(sp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "cands":
        for nm in sys.argv[2:]:
            cands(nm)
    elif cmd == "keep":
        keep(sys.argv[2], sys.argv[3], [int(x) for x in sys.argv[4].split(",")])
