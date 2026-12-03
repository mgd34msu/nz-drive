#!/usr/bin/env python3
"""Re-run scripts/nzbld/classify.py over data/work/buildings/records.json (no data re-join) and print stats."""
import collections, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nzbld import common as C, classify
p = os.path.join(C.WORK, "records.json")
d = json.load(open(p))
classify.calibrate_roofs(d["records"])
for r in d["records"]:
    classify.classify(r)
json.dump(d, open(p, "w"), separators=(",", ":"))
cnt = collections.Counter(r["type"] for r in d["records"])
print(dict(cnt.most_common()))
by = collections.defaultdict(collections.Counter)
for r in d["records"]:
    by[r.get("suburb")][r["type"]] += 1
for s, c in sorted(by.items(), key=lambda kv: -sum(kv[1].values())):
    print(s, dict(c.most_common(8)))
