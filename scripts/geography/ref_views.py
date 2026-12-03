#!/usr/bin/env python3
"""Reference-photo camera poses (position = photo GPS, heading set by landmark / skyline fit) -> free-cam batch items.
Appends to the given batch JSON files. Heading choices are documented per photo."""
import json, math, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import horizon
from geo_common import WORK, REPO, latlon_to_game_cm

def bearing(a, b):
    ax, ay = (float(v) for v in latlon_to_game_cm(*a)); bx, by = (float(v) for v in latlon_to_game_cm(*b))
    return math.degrees(math.atan2(bx - ax, -(by - ay))) % 360

refs = json.loads((WORK / "ref/refs.json").read_text())
P = lambda i: (float(refs[i]["lat"]), float(refs[i]["lon"]))
# idx: (heading deg from north clockwise, hfov, pitch, eye z override m or None, reason)
POSES = {
    0: (169.0, 45.0, 1.0, None, "Lake Hayes from its north end looking south (skyline fit, first pass)"),
    5: (bearing(P(5), (-45.0714, 168.8078)), 45.0, 0.0, None, "Crown Range road: towards the Remarkables"),
    6: (bearing(P(6), (-44.9914, 168.8262)), 45.0, -2.0, None, "Crown Range road: Morven Hill"),
    9: (60.0, 42.0, 0.0, 320.4, "Kawarau Falls bridge, downstream (skyline fit, cost 0.1 deg, repeatable)"),
    10: (330.0, 40.0, 2.0, 324.8, "Lower Shotover bridge looking upstream (skyline fit, both photos)"),
    12: (bearing(P(12), (-44.9158, 168.7396)), 45.0, 3.0, None, "towards Coronet Peak summit"),
    13: (bearing(P(13), (-45.027, 168.651)), 50.0, 8.0, None, "Shotover/Rees St towards Bob's Peak / Ben Lomond"),
    16: (115.5, 38.0, 0.0, None, "Bendemeer, Frankton Rd hillside, across Frankton Arm (skyline fit, repeatable)"),
}
out = []
for i, (hd, fov, pitch, ez, why) in POSES.items():
    la, lo = P(i)
    x, y = (float(v) for v in latlon_to_game_cm(la, lo))
    z = (ez if ez is not None else horizon.ground(x, y) + 1.6) * 100
    yaw_ue = (hd - 90.0)  # UE yaw: 0 = +X east, 90 = +Y south; compass 0 = north -> -90
    out.append({"ref": i, "title": refs[i]["title"], "photo": refs[i]["file"], "heading": hd, "hfov": fov, "pitch": pitch, "why": why,
                "x": x, "y": y, "z_cm": z, "yaw_ue": yaw_ue})
(WORK / "ref/ref_poses.json").write_text(json.dumps(out, indent=1))
for bf, tag in [(a.split(":")[0], a.split(":")[1]) for a in sys.argv[1:]]:
    b = json.loads(Path(bf).read_text())
    b = [it for it in b if "ref_" not in it["output"]]
    for p in out:
        b.append({"quality": "Showcase", "time": 14.5, "car": 0, "teleport": [p["x"], p["y"] + 3000, p["z_cm"] + 200, 0.0],
                  "cam": 0, "hide_hud": True, "free_cam": [p["x"], p["y"], p["z_cm"], p["pitch"], p["yaw_ue"], p["hfov"]],
                  "output": str(REPO / f"screenshots/wip/geo_{tag}_ref{p['ref']:02d}.png")})
    Path(bf).write_text(json.dumps(b, indent=1))
    print(bf, len(b))
