"""Close side views: per building the KartaView frame where it is 8-16 m away and 35-70 deg off the heading.
  .venv/bin/python -I scripts/nzarch/kv_close.py <types> <n> <out_prefix>"""
import json, math, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, "/home/buzzkill/Projects/nz-drive/scripts/nzarch")
import kartaview as KV
types = set(sys.argv[1].split(",")); n = int(sys.argv[2]); pref = sys.argv[3]
P = json.load(open(os.path.join(KV.W, "photos.json")))
R = [r for r in KV.load_recs() if r.get("type") in types and r["area"] >= 70]
grid = {}
for r in R:
    grid.setdefault((int(r["cx"] // 30), int(r["cy"] // 30)), []).append(r)
best = {}
for p in P:
    if p.get("heading") is None or p.get("autoImgProcessingResult") is None:
        continue
    e, nn = KV.lmframe.ll_to_game_m(float(p["lat"]), float(p["lng"]))
    hd = float(p["heading"])
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for r in grid.get((int(e // 30) + dx, int(nn // 30) + dy), []):
                vx, vy = r["cx"] - e, r["cy"] - nn
                d = math.hypot(vx, vy)
                if not 8 <= d <= 17:
                    continue
                rel = (math.degrees(math.atan2(vx, vy)) - hd + 540) % 360 - 180
                if not 30 <= abs(rel) <= 65:
                    continue
                sc = abs(abs(rel) - 45) + abs(d - 12) * 2
                if r["id"] not in best or sc < best[r["id"]][0]:
                    best[r["id"]] = (sc, p, r, d, rel)
sel = sorted(best.values(), key=lambda t: t[0])[:n]
d = os.path.join(KV.W, "lth"); os.makedirs(d, exist_ok=True)
def job(t):
    sc, p, r, dd, rel = t
    f = os.path.join(d, f"{p['id']}.jpg")
    return (t, f) if KV.fetch(p.get("imageLthUrl") or p.get("fileurlLTh"), f) else None
with ThreadPoolExecutor(4) as ex:
    got = [g for g in ex.map(job, sel) if g]
out = []
for t, f in got:
    sc, p, r, dd, rel = t
    out.append(dict(photo=p["id"], bid=r["id"], type=r["type"], era=r.get("era"), dist=round(dd, 1), rel=round(rel), addr=(r.get("lot") or {}).get("addr"), date=p.get("shotDate"), seq=p["sequenceId"]))
json.dump(out, open(os.path.join(KV.W, pref + ".json"), "w"), indent=0)
for k in range(0, len(got), 30):
    args = []
    for j, (t, f) in enumerate(got[k:k + 30]):
        q = out[k + j]
        args += ["-label", f"{k+j} {q['bid']} {q['era']} {q['dist']}m {q['rel']:+d}", f]
    o = os.path.join(KV.W, f"{pref}_{k//30:02d}.jpg")
    subprocess.run(["magick", "montage", *args, "-resize", "400x225", "-tile", "5x", "-geometry", "+2+2", "-pointsize", "15", "-background", "#111", "-fill", "yellow", o])
    print(o)
