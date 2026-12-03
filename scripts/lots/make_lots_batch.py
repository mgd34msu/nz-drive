#!/usr/bin/env python3
"""Capture batch for a lots scratch test: the area's road cameras from the chase and cockpit views (Showcase), plus
the same cameras at the Playable preset for the frame-time measurement.
Usage: make_lots_batch.py <area> <out.json>   -> screenshots/wip/lots_<area>_<n>_<chase|cockpit>.png, lots_<area>_<n>_playable.png"""
import json
import sys

area, out = sys.argv[1], sys.argv[2]
m = json.load(open("/home/buzzkill/Projects/nz-drive/ue5/NZDrive/Content/NZData/map_manifest.json"))
A = m["streaming"]["test_areas"][area]
W = "/home/buzzkill/Projects/nz-drive/screenshots/wip"
shots = []
for i, c in enumerate(A["cameras"]):
    for cam, tag in ((0, "chase"), (4, "cockpit")):
        shots.append({"teleport": c["teleport"], "lane_offset": 110, "cam": cam, "car": 0, "time": 16.55, "quality": "Showcase",
                      "output": f"{W}/lots_{area}_{i + 1}_{tag}.png"})
for i, c in enumerate(A["cameras"]):
    shots.append({"teleport": c["teleport"], "lane_offset": 110, "cam": 0, "car": 0, "time": 16.55, "quality": "Playable",
                  "output": f"{W}/lots_{area}_{i + 1}_playable.png"})
json.dump(shots, open(out, "w"), indent=1)
print(len(shots), "shots ->", out)
