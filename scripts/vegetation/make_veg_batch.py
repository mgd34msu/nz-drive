#!/usr/bin/env python3
"""Capture batches for vegetation scratch levels: the area's road cameras at the Playable preset (fps), plus extra views."""
import json, sys
area, quality = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "Playable")
tag2 = sys.argv[3] if len(sys.argv) > 3 else ""
m = json.load(open("/home/buzzkill/Projects/nz-drive/ue5/NZDrive/Content/NZData/map_manifest.json"))
A = m["streaming"]["test_areas"][area]
shots = []
for i, c in enumerate(A["cameras"]):
    for cam, tag in ((0, "chase"), (4, "cockpit")):
        shots.append({"teleport": c["teleport"], "lane_offset": 110, "cam": cam, "car": 0, "time": 16.55, "quality": quality,
                      "output": f"/home/buzzkill/Projects/nz-drive/screenshots/wip/veg_{area}_{i + 1}_{tag}_{quality.lower()}{tag2}.png"})
out = f"/home/buzzkill/Projects/nz-drive/data/work/vegetation/batch_{area}_{quality.lower()}{tag2}.json"
json.dump(shots, open(out, "w"), indent=1)
print(out)
