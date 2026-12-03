"""Frontal views: per building the KartaView frame taken from in front of its street face (camera within 35 deg of the
facade normal, 10-32 m away, building within 45 deg of the heading). Large thumbs + labelled sheets.
  .venv/bin/python -I scripts/nzarch/kv_front.py <types> <n> <prefix> [era]"""
import json, math, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, "/home/buzzkill/Projects/nz-drive/scripts/nzarch")
import kartaview as KV
types = set(sys.argv[1].split(",")); n = int(sys.argv[2]); pref = sys.argv[3]
era = sys.argv[4] if len(sys.argv) > 4 else None
P = json.load(open(os.path.join(KV.W, "photos.json")))
R = [r for r in KV.load_recs() if r.get("type") in types and r.get("front_pt") and r["area"] >= 50 and (era is None or r.get("era") == era)]
cams = []
for p in P:
    if p.get("heading") is None:
        continue
    e, nn = KV.lmframe.ll_to_game_m(float(p["lat"]), float(p["lng"]))
    cams.append((e, nn, float(p["heading"]), p))
grid = {}
for c in cams:
    grid.setdefault((int(c[0] // 40), int(c[1] // 40)), []).append(c)
best = {}
for r in R:
    fx, fy = r["front_pt"][0] - r["cx"], r["front_pt"][1] - r["cy"]
    fl = math.hypot(fx, fy)
    if fl < 1e-3:
        continue
    fx, fy = fx / fl, fy / fl
    gx, gy = int(r["cx"] // 40), int(r["cy"] // 40)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for (e, nn, hd, p) in grid.get((gx + dx, gy + dy), []):
                vx, vy = e - r["cx"], nn - r["cy"]
                d = math.hypot(vx, vy)
                if not 10 <= d <= 32:
                    continue
                ang = math.degrees(math.acos(max(-1, min(1, (vx * fx + vy * fy) / d))))
                if ang > 35:
                    continue
                rel = (math.degrees(math.atan2(-vx, -vy)) - hd + 540) % 360 - 180
                if abs(rel) > 45:
                    continue
                sc = ang + 0.6 * abs(rel) + abs(d - 18)
                if r["id"] not in best or sc < best[r["id"]][0]:
                    best[r["id"]] = (sc, p, r, d, rel, ang)
sel = sorted(best.values(), key=lambda t: t[0])[:n]
print(len(best), "buildings with a frontal frame")
d = os.path.join(KV.W, "lth"); os.makedirs(d, exist_ok=True)
def job(t):
    f = os.path.join(d, f"{t[1]['id']}.jpg")
    return (t, f) if KV.fetch(t[1].get("imageLthUrl") or t[1].get("fileurlLTh"), f) else None
with ThreadPoolExecutor(4) as ex:
    got = [g for g in ex.map(job, sel) if g]
out = []
for t, f in got:
    sc, p, r, dd, rel, ang = t
    out.append(dict(photo=p["id"], bid=r["id"], type=r["type"], era=r.get("era"), dist=round(dd, 1), rel=round(rel), ang=round(ang),
                    form=r.get("FORM"), H=r.get("H"), area=r["area"], addr=(r.get("lot") or {}).get("addr"), date=p.get("shotDate"),
                    seq=p["sequenceId"], idx=p["sequenceIndex"], url=p.get("imageProcUrl"), lth=p.get("imageLthUrl")))
json.dump(out, open(os.path.join(KV.W, pref + ".json"), "w"), indent=0)
for k in range(0, len(got), 30):
    args = []
    for j, (t, f) in enumerate(got[k:k + 30]):
        q = out[k + j]
        args += ["-label", f"{k+j} {q['bid']} {q['type'][:8]} {q['era']} {q['dist']}m", f]
    o = os.path.join(KV.W, f"{pref}_{k//30:02d}.jpg")
    subprocess.run(["magick", "montage", *args, "-resize", "400x225", "-tile", "6x", "-geometry", "+2+2", "-pointsize", "15", "-background", "#111", "-fill", "yellow", o])
    print(o)
