"""Street-level reference photographs from KartaView (formerly OpenStreetCam; imagery CC BY-SA 4.0).

KartaView has drive-through coverage of Queenstown, Frankton, Kelvin Heights and Arrowtown (April 2019). Each photo
has a position and heading, so it can be matched to the real building footprints it shows.

  .venv/bin/python -I scripts/nzarch/kartaview.py index            query a grid over the built-up areas -> photos.json
  .venv/bin/python -I scripts/nzarch/kartaview.py match [types]     photo <-> building pairs (house seen 8-30 m to the side)
  .venv/bin/python -I scripts/nzarch/kartaview.py sheets <type> [era] [n]   download thumbs of the best pairs, contact sheet
  .venv/bin/python -I scripts/nzarch/kartaview.py keep <type> <pair_idx,...>   full-size copies into
                                                                    data/reference/buildings/<type>/ + sources.csv
Generic user agent; responses cached under data/work/buildings/kartaview/.
"""
import csv
import hashlib
import json
import math
import os
import subprocess
import sys
import time

import requests

REPO = "/home/buzzkill/Projects/nz-drive"
sys.path.insert(0, os.path.join(REPO, "scripts", "landmarks"))
import lmframe  # noqa: E402

W = os.path.join(REPO, "data", "work", "buildings", "kartaview")
REC = os.path.join(REPO, "data", "work", "buildings", "records.json")
REF = os.path.join(REPO, "data", "reference", "buildings")
API = "https://api.kartaview.org/2.0/photo/"
S = requests.Session()
S.headers["User-Agent"] = "ReferencePhotoStudy/1.0 (generic research client)"
_last = [0.0]


def get_json(params):
    key = hashlib.sha1(json.dumps(params, sort_keys=True).encode()).hexdigest()
    cp = os.path.join(W, "cache", key + ".json")
    if os.path.exists(cp):
        with open(cp) as f:
            return json.load(f)
    for attempt in range(6):
        w = 1.0 - (time.time() - _last[0])
        if w > 0:
            time.sleep(w)
        _last[0] = time.time()
        try:
            r = S.get(API, params=params, timeout=60)
            if r.status_code == 200:
                d = r.json()
                if (d.get("status") or {}).get("httpCode") != 200:
                    print("api error", d.get("status"), flush=True)
                    return None
                os.makedirs(os.path.dirname(cp), exist_ok=True)
                with open(cp, "w") as f:
                    json.dump(d, f)
                return d
            print("http", r.status_code, r.text[:200], flush=True)
        except Exception as e:  # noqa
            print("retry", e, flush=True)
        time.sleep(3 * (attempt + 1))
    return None


def load_recs():
    with open(REC) as f:
        return json.load(f)["records"]


RES_TYPES = ("house_classic", "house_modern", "house_hillside", "cottage", "townhouse", "farm_house", "garage", "shed",
             "commercial_low", "industrial", "apartment", "bigbox", "woolshed", "hay_barn", "implement_shed")


def index():
    recs = load_recs()
    cells = {}
    for r in recs:
        if r.get("type") not in RES_TYPES:
            continue
        k = (int(math.floor(r["cx"] / 650)), int(math.floor(r["cy"] / 650)))
        cells[k] = cells.get(k, 0) + 1
    pts = [((k[0] + 0.5) * 650, (k[1] + 0.5) * 650) for k, c in cells.items() if c >= 4]
    print(len(pts), "query cells", flush=True)
    photos = {}
    for i, (e, n) in enumerate(pts):
        lat, lon = lmframe.game_m_to_ll(e, n)
        page = 1
        while True:
            d = get_json({"lat": round(lat, 6), "lng": round(lon, 6), "radius": 480, "itemsPerPage": 150, "page": page})
            if not d:
                break
            res = d.get("result", {})
            for p in res.get("data", []):
                photos[p["id"]] = {k: p.get(k) for k in ("id", "lat", "lng", "heading", "dateAdded", "fileurlProc",
                                                         "fileurlLTh", "fileurlTh", "fileurl", "sequenceId", "imageProcUrl", "imageLthUrl", "shotDate",
                                                         "sequenceIndex", "width", "height", "autoImgProcessingResult",
                                                         "projection", "fieldOfView")}
            if not res.get("hasMoreData") or page >= 15:
                break
            page += 1
        if i % 10 == 0:
            print(i, len(photos), flush=True)
    os.makedirs(W, exist_ok=True)
    with open(os.path.join(W, "photos.json"), "w") as f:
        json.dump(list(photos.values()), f)
    print("photos", len(photos))


FIELDS = ("id", "lat", "lng", "heading", "dateAdded", "fileurlProc", "fileurlLTh", "fileurlTh", "fileurl", "sequenceId",
          "imageProcUrl", "imageLthUrl", "shotDate", "sequenceIndex", "width", "height", "autoImgProcessingResult",
          "projection", "fieldOfView")


def sequences():
    """Every photo of every sequence seen by the grid query (the radius query returns a sparse subset)."""
    with open(os.path.join(W, "photos.json")) as f:
        photos = {p["id"]: p for p in json.load(f)}
    seqs = sorted({p["sequenceId"] for p in photos.values()})
    print(len(seqs), "sequences", flush=True)
    for i, sq in enumerate(seqs):
        page = 1
        while True:
            d = get_json({"sequenceId": sq, "itemsPerPage": 150, "page": page})
            if not d:
                break
            res = d.get("result", {})
            for p in res.get("data", []):
                photos[p["id"]] = {k: p.get(k) for k in FIELDS}
            if not res.get("hasMoreData") or page >= 40:
                break
            page += 1
        print(i, sq, len(photos), flush=True)
    with open(os.path.join(W, "photos.json"), "w") as f:
        json.dump(list(photos.values()), f)
    print("photos", len(photos))


def match(types=None):
    with open(os.path.join(W, "photos.json")) as f:
        photos = json.load(f)
    recs = [r for r in load_recs() if (types is None or r.get("type") in types)]
    grid = {}
    for r in recs:
        grid.setdefault((int(r["cx"] // 40), int(r["cy"] // 40)), []).append(r)
    pairs = []
    for p in photos:
        if p.get("heading") is None:
            continue
        e, n = lmframe.ll_to_game_m(float(p["lat"]), float(p["lng"]))
        hd = float(p["heading"])
        gx, gy = int(e // 40), int(n // 40)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for r in grid.get((gx + dx, gy + dy), []):
                    vx, vy = r["cx"] - e, r["cy"] - n
                    d = math.hypot(vx, vy)
                    if not (7 <= d <= 32):
                        continue
                    brg = math.degrees(math.atan2(vx, vy)) % 360
                    rel = (brg - hd + 540) % 360 - 180
                    if not (12 <= abs(rel) <= 55):
                        continue
                    # prefer buildings that fill the side of the frame: area / distance^2, mid relative bearing
                    score = min(r["area"], 250) / (d * d) * (1.0 - abs(abs(rel) - 32) / 60)
                    pairs.append(dict(photo=p["id"], bid=r["id"], type=r.get("type"), era=r.get("era"),
                                      dist=round(d, 1), rel=round(rel, 1), score=round(score, 3),
                                      area=r["area"], H=r.get("H"), form=r.get("FORM"), addr=(r.get("lot") or {}).get("addr"),
                                      roof_rgb=r.get("roof_rgb"), lat=p["lat"], lng=p["lng"], heading=hd,
                                      url=p.get("imageProcUrl") or p.get("fileurlProc"), th=p.get("imageLthUrl") or p.get("fileurlLTh"),
                                      date=p.get("shotDate") or p.get("dateAdded"),
                                      seq=p.get("sequenceId"), blurred=p.get("autoImgProcessingResult")))
    # best photo per building
    best = {}
    for q in pairs:
        if q["bid"] not in best or q["score"] > best[q["bid"]]["score"]:
            best[q["bid"]] = q
    out = sorted(best.values(), key=lambda q: -q["score"])
    with open(os.path.join(W, "pairs.json"), "w") as f:
        json.dump(out, f, indent=0)
    from collections import Counter
    print(len(photos), "photos;", len(out), "buildings seen;", Counter((q["type"], q["era"]) for q in out).most_common(30))


def fetch(url, path):
    if os.path.exists(path):
        return True
    for attempt in range(4):
        try:
            r = S.get(url, timeout=60)
            if r.status_code == 200 and len(r.content) > 2000:
                with open(path, "wb") as f:
                    f.write(r.content)
                return True
        except Exception:  # noqa
            pass
        time.sleep(2 * (attempt + 1))
    return False


def sheets(typ, era=None, n=60):
    with open(os.path.join(W, "pairs.json")) as f:
        pairs = json.load(f)
    sel = [(i, q) for i, q in enumerate(pairs) if q["type"] == typ and (era is None or q["era"] == era)][:n]
    d = os.path.join(W, "thumbs")
    os.makedirs(d, exist_ok=True)
    files = []
    for i, q in sel:
        p = os.path.join(d, f"{q['photo']}.jpg")
        if fetch(q["url"] or q["th"], p):
            files += ["(", p, "-resize", "400x300", "-gravity", "northwest", "-fill", "yellow", "-undercolor", "#000a",
                      "-pointsize", "16", "-annotate", "+3+3", f"{i} {q['bid']} {q['era']} {q['dist']}m {q['rel']:+.0f}", ")"]
    out = os.path.join(W, f"sheet_{typ}_{era or 'all'}.jpg")
    subprocess.run(["magick", "montage", *files, "-tile", "5x", "-geometry", "+2+2", "-background", "#111", out], check=False)
    print(out)


def screen(types, n=120, dmax=22.0, per_sheet=40, tag="screen"):
    """Large thumbnails (1280 px) of the best pairs for the given types, 4 parallel downloads, labelled sheets."""
    from concurrent.futures import ThreadPoolExecutor
    with open(os.path.join(W, "pairs.json")) as f:
        pairs = json.load(f)
    sel = [(i, q) for i, q in enumerate(pairs) if q["type"] in types and q["dist"] <= dmax and q["area"] >= 60][:n]
    d = os.path.join(W, "lth")
    os.makedirs(d, exist_ok=True)

    def job(iq):
        i, q = iq
        p = os.path.join(d, f"{q['photo']}.jpg")
        return (i, q, p) if fetch(q["th"], p) else None
    with ThreadPoolExecutor(4) as ex:
        got = [g for g in ex.map(job, sel) if g]
    outs = []
    for k in range(0, len(got), per_sheet):
        args = []
        for i, q, p in got[k:k + per_sheet]:
            args += ["-label", f"{i} {q['type'][:9]} {q['era']} {q['dist']}m {q['rel']:+.0f}", p]
        out = os.path.join(W, f"{tag}_{k // per_sheet:02d}.jpg")
        subprocess.run(["magick", "montage", *args, "-resize", "400x225", "-tile", "5x", "-geometry", "+2+2",
                        "-pointsize", "15", "-background", "#111", "-fill", "yellow", out], check=False)
        outs.append(out)
        print(out)


def keep(typ, idxs):
    with open(os.path.join(W, "pairs.json")) as f:
        pairs = json.load(f)
    d = os.path.join(REF, typ)
    os.makedirs(d, exist_ok=True)
    sp = os.path.join(d, "sources.csv")
    rows = []
    if os.path.exists(sp):
        with open(sp) as f:
            rows = list(csv.DictReader(f))
    for i in idxs:
        q = pairs[i]
        if any(r.get("page", "").endswith(str(q["photo"])) for r in rows):
            continue
        fn = f"{typ}_kv_{q['photo']}.jpg"
        src = os.path.join(W, "thumbs", f"{q['photo']}.jpg")
        if not fetch(q["url"], src):
            print("fail", i)
            continue
        subprocess.run(["magick", src, "-quality", "92", os.path.join(d, fn)], check=False)
        rows.append(dict(file=fn, set="kartaview", cand=str(i), title=f"KartaView photo {q['photo']}",
                         page=f"https://kartaview.org/details/{q['seq']}/{q['photo']}", author="KartaView contributor",
                         licence="CC BY-SA 4.0", date=q["date"], lat=q["lat"], lon=q["lng"],
                         where=f"{q['addr']} (building {q['bid']}, {q['type']}, era {q['era']}, {q['dist']} m, "
                               f"heading {q['heading']:.0f})", note=""))
        print(fn)
    keys = ["file", "set", "cand", "title", "page", "author", "licence", "date", "lat", "lon", "where", "note"]
    with open(sp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    c = sys.argv[1]
    if c == "index":
        index()
    elif c == "sequences":
        sequences()
    elif c == "match":
        match(set(sys.argv[2].split(",")) if len(sys.argv) > 2 else None)
    elif c == "sheets":
        sheets(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] != "all" else None,
               int(sys.argv[4]) if len(sys.argv) > 4 else 60)
    elif c == "screen":
        screen(set(sys.argv[2].split(",")), int(sys.argv[3]) if len(sys.argv) > 3 else 120,
               tag=sys.argv[4] if len(sys.argv) > 4 else "screen")
    elif c == "near":
        # frames within r metres of a lat/lon or game-metre position, nearest first
        import math as _m
        a, b = float(sys.argv[2]), float(sys.argv[3])
        r = float(sys.argv[4]) if len(sys.argv) > 4 else 25.0
        e, n = (a, b) if abs(a) > 1000 else lmframe.ll_to_game_m(a, b)
        P = json.load(open(os.path.join(W, "photos.json")))
        hits = []
        for p in P:
            pe, pn = lmframe.ll_to_game_m(float(p["lat"]), float(p["lng"]))
            d = _m.hypot(pe - e, pn - n)
            if d <= r:
                hits.append((d, p))
        for d, p in sorted(hits, key=lambda t: t[0])[:int(sys.argv[5]) if len(sys.argv) > 5 else 30]:
            print(f"{d:6.1f} m  id {p['id']}  seq {p['sequenceId']}/{p['sequenceIndex']}  heading {p['heading']}  "
                  f"{p.get('shotDate')}  {p.get('imageLthUrl') or p.get('fileurlLTh')}")
    elif c == "building":
        # frames that show a building (by record id), best first, from the full pair search
        bid = sys.argv[2]
        import math as _m
        r = next(x for x in load_recs() if x["id"] == bid)
        P = json.load(open(os.path.join(W, "photos.json")))
        hits = []
        for p in P:
            if p.get("heading") is None:
                continue
            pe, pn = lmframe.ll_to_game_m(float(p["lat"]), float(p["lng"]))
            vx, vy = r["cx"] - pe, r["cy"] - pn
            d = _m.hypot(vx, vy)
            rel = (_m.degrees(_m.atan2(vx, vy)) - float(p["heading"]) + 540) % 360 - 180
            if d <= 45 and abs(rel) <= 60:
                hits.append((abs(abs(rel) - 35) + abs(d - 15), d, rel, p))
        for sc, d, rel, p in sorted(hits, key=lambda t: t[0])[:20]:
            print(f"{d:5.1f} m rel {rel:+4.0f}  id {p['id']}  seq {p['sequenceId']}/{p['sequenceIndex']}  "
                  f"{p.get('shotDate')}  {p.get('imageLthUrl') or p.get('fileurlLTh')}")
    elif c == "keep":
        keep(sys.argv[2], [int(x) for x in sys.argv[3].split(",")])


def keep_frame(typ, pid, where, note=""):
    """Copy one downloaded full-size frame into data/reference/buildings/<typ>/ with a sources.csv row."""
    P = {p["id"]: p for p in json.load(open(os.path.join(W, "photos.json")))}
    p = P[pid]
    src = os.path.join(W, "thumbs", f"{pid}.jpg")
    if not os.path.exists(src):
        src = os.path.join(W, "lth", f"{pid}.jpg")
    d = os.path.join(REF, typ)
    os.makedirs(d, exist_ok=True)
    fn = f"{typ}_kv_{pid}.jpg"
    subprocess.run(["magick", src, "-quality", "92", os.path.join(d, fn)], check=False)
    sp = os.path.join(d, "sources.csv")
    keys = ["file", "set", "cand", "title", "page", "author", "licence", "date", "lat", "lon", "where", "note"]
    rows = list(csv.DictReader(open(sp))) if os.path.exists(sp) else []
    rows = [r for r in rows if r.get("file") != fn]
    rows.append(dict(file=fn, set="kartaview", cand=pid, title=f"KartaView photo {pid}",
                     page=f"https://kartaview.org/details/{p['sequenceId']}/{p['sequenceIndex']}",
                     author="KartaView contributor", licence="CC BY-SA 4.0", date=p.get("shotDate"), lat=p["lat"],
                     lon=p["lng"], where=where, note=note))
    with open(sp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(os.path.join(d, fn))


if __name__ == "__main__" and sys.argv[1] == "keep_frame":
    keep_frame(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5] if len(sys.argv) > 5 else "")
