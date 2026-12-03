"""Openverse query -> thumbs contact sheet (light; generic UA; cached through data/work/reference/scripts/openverse.py).
  .venv/bin/python -I scripts/nzarch/ov_query.py <set_name> "<query>" ["<query>" ...]
Writes data/work/buildings/refcands/<set>/cands.json, thumbs and sheet_*.jpg (labelled c###)."""
import json, os, subprocess, sys
sys.path.insert(0, "/home/buzzkill/Projects/nz-drive/data/work/reference/scripts")
sys.path.insert(0, "/home/buzzkill/Projects/nz-drive/scripts/nzarch")
import openverse
import harvest_refs as H
name = sys.argv[1]
out = os.path.join(H.WORK, name); os.makedirs(out, exist_ok=True)
C, seen = [], set()
for q in sys.argv[2:]:
    for page in (1, 2):
        try:
            res = openverse.search(q, pages=page)
        except Exception as e:
            print("fail", q, e); continue
        for r in res:
            k = r.get("foreign_landing_url")
            if k in seen or r.get("license") not in openverse.OK:
                continue
            seen.add(k)
            lic = r["license"]
            C.append(dict(src="openverse:" + str(r.get("source")), title=r.get("title"), page=k, thumb=r.get("thumbnail") or r.get("url"),
                          url=r.get("url"), author=r.get("creator"), licence=(f"CC {lic.upper()} {r.get('license_version') or ''}".strip() if lic not in ("cc0", "pdm") else lic.upper()),
                          date="", lat=None, lon=None, desc=q, w=r.get("width"), h=r.get("height")))
good = []
for c in C:
    k = len(good); p = os.path.join(out, f"c{k:03d}.jpg")
    if not os.path.exists(p):
        b = H.fetch_thumb(c["thumb"])
        if not b or len(b) < 3000:
            continue
        open(p, "wb").write(b)
    c["idx"] = k; good.append(c)
json.dump(good, open(os.path.join(out, "cands.json"), "w"), indent=1)
H.SETS[name] = dict(where="see query", geo=[], commons=[], ov=sys.argv[2:])
for k in range(0, len(good), 60):
    args = []
    for c in good[k:k + 60]:
        args += ["-label", f"c{c['idx']:03d}", os.path.join(out, f"c{c['idx']:03d}.jpg")]
    o = os.path.join(out, f"sheet_{k // 60:02d}.jpg")
    subprocess.run(["magick", "montage", *args, "-resize", "220x160", "-tile", "10x", "-geometry", "+1+1", "-pointsize", "11", "-background", "#111", "-fill", "yellow", o])
    print(o)
