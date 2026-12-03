#!/usr/bin/env python3
"""NZ-Drive v55 roadside hardware placement (civil-structures agent).

Writes ue5/NZDrive/Content/NZData/civil_roadside.json: instanced groups for edge marker posts, W-beam guardrail runs
with terminals, rural post-and-wire road-boundary fences with gates, QLDC streetlights at their real positions and
types, Aurora/OSM power poles with conductors, culvert headwalls and traffic-signal poles.

Evidence and rules (data/work/civil/standards.md):
  EMP     TCD Rule W20-3 / TCD Manual Part 5 Tables 3-6, 3-7 (spacing by radius, pairs, outside only on local curves)
  W-beam  M23: bridge approaches (length of need 30 m + MSKT), embankments > 3 m within 6 m of the seal, lake edges
  Fence   8-wire post-and-batten at the legal road boundary (one chain, 20.1 m reserve) on rural roads, OSM gates
  Lights  QLDC RAMM streetlights (3,418 in map) with pole model, luminaire make/model and mounting height
  Power   OSM power=minor_line geometry (pole at each vertex), QLDC "Power" pole lights, OSM transformers
All heights are sampled from the game DEM (Queenstown_Height_16bit.png) the landscape is built from.
"""
import collections
import hashlib
import json
import math
import os
import sys

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "ue5/NZDrive/Content/Python"))
import nz_road_xsection as xsec  # noqa: E402
from extract_nz_signage import Net, in_map, norm_name  # noqa: E402

NZDATA = os.path.join(ROOT, "ue5/NZDrive/Content/NZData")
OUT = os.path.join(NZDATA, "civil_roadside.json")
REPORT = os.path.join(ROOT, "data/work/civil/roadside_report.json")

Image.MAX_IMAGE_PIXELS = None


class DEM:
    def __init__(self):
        m = json.load(open(os.path.join(NZDATA, "map_manifest.json")))
        im = Image.open(os.path.join(NZDATA, "Queenstown_Height_16bit.png"))
        self.a = np.asarray(im, dtype=np.float64)
        self.h, self.w = self.a.shape
        self.sx, self.sy, self.sz = m["landscape_scale_x"], m["landscape_scale_y"], m["landscape_scale_z"]
        self.oz = m["landscape_origin_z_cm"]
        self.hx = (self.w - 1) * self.sx * 0.5
        self.hy = (self.h - 1) * self.sy * 0.5
        self.lake = m["lake_wakatipu_z_cm"]

    def z(self, x, y):
        fx = (x + self.hx) / self.sx
        fy = (y + self.hy) / self.sy
        ix = int(max(0, min(self.w - 2, math.floor(fx))))
        iy = int(max(0, min(self.h - 2, math.floor(fy))))
        tx = max(0.0, min(1.0, fx - ix))
        ty = max(0.0, min(1.0, fy - iy))
        a = self.a
        # landscape triangulation: split along the diagonal like ULandscape (upper-left / lower-right)
        z00, z10, z01, z11 = a[iy, ix], a[iy, ix + 1], a[iy + 1, ix], a[iy + 1, ix + 1]
        if tx > ty:
            v = z00 + (z10 - z00) * tx + (z11 - z10) * ty
        else:
            v = z00 + (z01 - z00) * ty + (z11 - z01) * tx
        return self.oz + (v - 32768.0) * (self.sz / 128.0)


def h01(*k):
    return int(hashlib.md5(repr(k).encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


class Groups:
    """mesh name -> instances. Heights are stored RELATIVE TO THE GROUND (dz), so the game re-grounds every
    instance on whatever landscape is loaded (nz_civil probes the landscape at spawn time).
      point: [x, y, dz, yaw, pitch, roll, sx, sy, sz]
      span:  ["S", ax, ay, adz, bx, by, bdz, base_len, centred(0/1), flip(0/1), sy, sz]  (yaw/pitch/X scale from ends)"""

    def __init__(self, dem):
        self.g = collections.defaultdict(list)
        self.dem = dem

    def add(self, mesh, x, y, z, yaw=0.0, pitch=0.0, roll=0.0, sx=1.0, sy=1.0, sz=1.0):
        dz = z - self.dem.z(x, y)
        self.g[mesh].append([round(x, 1), round(y, 1), round(dz, 1), round(yaw, 2), round(pitch, 2), round(roll, 2), round(sx, 4), round(sy, 4), round(sz, 4)])

    def span(self, mesh, a, b, base_len, centred=False, sy=1.0, sz=1.0, flip=False):
        if math.hypot(b[0] - a[0], b[1] - a[1]) < 1.0:
            return
        adz = a[2] - self.dem.z(a[0], a[1])
        bdz = b[2] - self.dem.z(b[0], b[1])
        self.g[mesh].append(["S", round(a[0], 1), round(a[1], 1), round(adz, 1), round(b[0], 1), round(b[1], 1), round(bdz, 1),
                             float(base_len), 1 if centred else 0, 1 if flip else 0, sy, sz])


EMP_SH = ((30, 10), (40, 12.5), (60, 15), (80, 17.5), (100, 19), (150, 21), (200, 25), (300, 28), (400, 31), (600, 35), (800, 40), (1200, 45), (1e15, 50))


def radius_at(net, ri, ch, span=2000.0):
    L = net.roads[ri]["_len"]
    a, b = max(0.0, ch - span), min(L, ch + span)
    if b - a < 500.0:
        return 1e9, 0.0
    dh = net.heading_change(ri, a, b)
    if abs(dh) < 0.5:
        return 1e9, dh
    return (b - a) / 100.0 / math.radians(abs(dh)), dh


def main():
    dem = DEM()
    raw = [r for r in json.load(open(os.path.join(NZDATA, "roads_ue5_raw.json"))) if len(r.get("points_cm", [])) >= 2]
    eng = json.load(open(os.path.join(NZDATA, "roads_engineered.json")))
    built = set(r["id"] for r in eng["roads"])
    osm_roads = {w["id"]: w for w in json.load(open(os.path.join(ROOT, "data/cache/osm/queenstown_roads.json")))["elements"] if w["type"] == "way"}
    for r in raw:
        t = osm_roads.get(r["id"], {}).get("tags", {})
        r["_bridge"] = bool(r.get("bridge"))
        r["_rb"] = t.get("junction") == "roundabout"
        r["_ref"] = (r.get("ref_code") or t.get("ref") or "").strip()
    net = Net(raw, built)
    G = Groups(dem)
    st = collections.Counter()

    # junction vertices (shared between ways) and bridge ends: keep hardware clear of them
    shared = collections.defaultdict(set)
    for ri, r in enumerate(raw):
        for p in r["points_cm"]:
            shared[(round(p[0]), round(p[1]))].add(ri)
    junctions = [k for k, v in shared.items() if len(v) > 1]
    jgrid = collections.defaultdict(list)
    for (x, y) in junctions:
        jgrid[(int(x // 5000), int(y // 5000))].append((x, y))

    def near_junction(x, y, r):
        for cx in (int(x // 5000) - 1, int(x // 5000), int(x // 5000) + 1):
            for cy in (int(y // 5000) - 1, int(y // 5000), int(y // 5000) + 1):
                for (jx, jy) in jgrid.get((cx, cy), ()):
                    if (jx - x) ** 2 + (jy - y) ** 2 < r * r:
                        return True
        return False
    bridge_ends = []
    for r in raw:
        if r["_bridge"]:
            bridge_ends += [tuple(r["points_cm"][0][:2]), tuple(r["points_cm"][-1][:2])]

    def near_bridge(x, y, r):
        return any((bx - x) ** 2 + (by - y) ** 2 < r * r for bx, by in bridge_ends)

    def rural(r):
        xs = xsec.cross_section(r)
        return not (xs["kerb_left"] or xs["kerb_right"]) and not r.get("closed_loop") and not r["_rb"]

    # ------------------------------------------------------------------ edge marker posts
    for ri, r in enumerate(raw):
        xs = xsec.cross_section(r)
        if not xs["edge_marker_posts"] or r["_bridge"] or r["_rb"] or r["_len"] < 5000.0:
            continue
        is_sh = r["_ref"].startswith("SH")
        seal = r["_seal"]
        ch = 2000.0
        last = {+1: -1e9, -1: -1e9}
        while ch < r["_len"] - 1000.0:
            R, dh = radius_at(net, ri, ch)
            if is_sh:
                sp = next(s for (rr, s) in EMP_SH if R < rr) * 100.0
                sides = (+1, -1)
            else:
                if R > 600:
                    sp, sides = 10000.0, (+1, -1)
                elif R > 140:
                    sp, sides = 5000.0, ()
                else:
                    sp, sides = 2500.0, ()
                if R <= 600:
                    # outside of the curve only: dh>0 turns right (along point order) -> outside is the left (+1)
                    sides = (+1,) if dh > 0 else (-1,)
            if R > 1200 and not is_sh:
                sp = 10000.0
            x, y, tx, ty = net.at_chainage(ri, ch)
            if not near_junction(x, y, 3000.0) and not near_bridge(x, y, 1500.0):
                lx, ly = ty, -tx
                for s in sides:
                    if ch - last[s] < sp * 0.8:
                        continue
                    px, py = x + lx * s * (seal + 55.0), y + ly * s * (seal + 55.0)
                    if net.clearance(px, py) < 40.0:
                        continue
                    yaw = math.degrees(math.atan2(-ty * s, -tx * s))
                    variant = "SM_NZEdgeMarker_C" if R < 1200 else "SM_NZEdgeMarker_B"
                    gz = dem.z(px, py)
                    snow = "crown range" in (r.get("name") or "").lower() and gz > 70000.0
                    if snow:
                        variant = "SM_NZEdgeMarker_Snow"
                    G.add(variant, px, py, gz - 2.0, yaw)
                    last[s] = ch
                    st["emp"] += 1
            ch += min(sp, 2500.0) / 2.0 if sp > 2500 else sp

    # ------------------------------------------------------------------ Crown Range snow poles (both sides, 30 m, upper road)
    for ri, r in enumerate(raw):
        if "crown range" not in (r.get("name") or "").lower():
            continue
        ch = 1000.0
        while ch < r["_len"] - 1000.0:
            x, y, tx, ty = net.at_chainage(ri, ch)
            if dem.z(x, y) > 70000.0 and not near_junction(x, y, 2000.0):
                lx, ly = ty, -tx
                for s_ in (+1, -1):
                    px, py = x + lx * s_ * (r["_seal"] + 110.0), y + ly * s_ * (r["_seal"] + 110.0)
                    if net.clearance(px, py) > 60.0:
                        G.add("SM_NZSnowPole", px, py, dem.z(px, py), 0.0, (h01(ri, ch, s_) - 0.5) * 3.0)
                        st["snow_poles"] += 1
            ch += 3000.0

    # ------------------------------------------------------------------ guardrail runs
    runs = []   # (ri, side, ch0, ch1, reason)
    for ri, r in enumerate(raw):
        if r["_bridge"] or not rural(r) or int(r.get("speed_limit_kph", 50)) < 50 or r["_len"] < 3000.0:
            continue
        seal = r["_seal"]
        for s in (+1, -1):
            flags = []
            ch = 0.0
            while ch <= r["_len"]:
                x, y, tx, ty = net.at_chainage(ri, ch)
                lx, ly = ty, -tx
                zc = dem.z(x, y)
                z6 = dem.z(x + lx * s * (seal + 600.0), y + ly * s * (seal + 600.0))
                z3 = dem.z(x + lx * s * (seal + 250.0), y + ly * s * (seal + 250.0))
                drop = zc - min(z6, z3 + 40.0)
                lake = z6 < dem.lake + 150.0 and zc - z6 > 120.0
                Rb, dhb = radius_at(net, ri, ch, 2500.0)
                outside_bend = Rb < 120.0 and ((dhb > 0 and s > 0) or (dhb < 0 and s < 0)) and drop > 120.0
                flags.append((drop > 300.0 or lake or outside_bend) and not near_junction(x, y, 2500.0))
                ch += 500.0
            # fill gaps < 30 m, keep runs >= 20 m of hazard
            i = 0
            n = len(flags)
            while i < n:
                if flags[i]:
                    j = i
                    while j < n and flags[j]:
                        j += 1
                    k = j
                    while k < n and not flags[k] and k - j < 6:
                        k += 1
                    if k < n and flags[k] and k - j < 6:
                        for q in range(j, k):
                            flags[q] = True
                        continue
                    if (j - i) >= 4:
                        runs.append((ri, s, max(0.0, i * 500.0 - 1500.0), min(r["_len"], j * 500.0 + 1500.0), "embankment"))
                    i = j
                else:
                    i += 1
    # bridge approaches: 30 m + terminal on every rural/arterial road bridge, both sides, both ends
    for ri, r in enumerate(raw):
        if not r["_bridge"] or int(r.get("speed_limit_kph", 50)) < 50:
            continue
        p = r["points_cm"]
        for end in (0, -1):
            q = p[end]
            hit = None
            for rj in shared.get((round(q[0]), round(q[1])), ()):
                if rj != ri and not raw[rj]["_bridge"]:
                    hit = rj
            if hit is None:
                continue
            o = raw[hit]
            op = o["points_cm"]
            at_start = math.hypot(op[0][0] - q[0], op[0][1] - q[1]) < 10.0
            L = o["_len"]
            c0, c1 = (0.0, min(L, 4400.0)) if at_start else (max(0.0, L - 4400.0), L)
            for s in (+1, -1):
                runs.append((hit, s, c0, c1, "bridge_approach_" + ("start" if at_start else "end")))
    for (ri, s, c0, c1, why) in runs:
        r = raw[ri]
        is_sh = r["_ref"].startswith("SH")
        seal = r["_seal"]
        off = seal + 70.0
        post = "SM_NZGuardPostSteel" if is_sh else "SM_NZGuardPostTimber"
        rail_z = 79.0 if is_sh else 55.0
        posts = []
        ch = c0
        while ch <= c1:
            x, y, tx, ty = net.at_chainage(ri, ch)
            lx, ly = ty, -tx
            # flare the last 4 posts at each end out by up to 60 cm (terminal flare)
            fl = 0.0
            from_end = min(ch - c0, c1 - ch)
            if from_end < 4 * 190.5:
                fl = (4 * 190.5 - from_end) / (4 * 190.5) * 60.0
            px, py = x + lx * s * (off + fl), y + ly * s * (off + fl)
            if net.clearance(px, py, skip_ri=ri) < 50.0:
                posts.append(None)
            else:
                posts.append((px, py, dem.z(px, py), tx, ty))
            ch += 190.5
        # split at blocked posts
        seg = []
        for pt in posts + [None]:
            if pt is not None:
                seg.append(pt)
                continue
            if len(seg) >= 8:
                for k, (px, py, pz, tx, ty) in enumerate(seg):
                    # post faces: rail on traffic side (-Y of the post mesh = towards the road)
                    yaw = math.degrees(math.atan2(ty, tx)) if s < 0 else math.degrees(math.atan2(-ty, -tx))
                    G.add(post, px, py, pz, yaw)
                    if k + 1 < len(seg):
                        a = (px, py, pz + rail_z)
                        b = (seg[k + 1][0], seg[k + 1][1], seg[k + 1][2] + rail_z)
                        dx, dy = b[0] - a[0], b[1] - a[1]
                        yaw_b = math.degrees(math.atan2(dy, dx))
                        # bay mesh traffic face at -Y: mirror for the right side of travel
                        L = math.hypot(dx, dy)
                        pitch = math.degrees(math.atan2(b[2] - a[2], L))
                        G.span("SM_NZWBeamBay", a, b, 190.5, centred=True, flip=(s > 0))
                st["guardrail_m"] += 1.905 * (len(seg) - 1)
                # ends: approach end gets an MSKT head facing traffic, the other end a trailing anchor
                for (e, nxt, head) in ((seg[0], seg[1], True), (seg[-1], seg[-2], True)):
                    dx, dy = e[0] - nxt[0], e[1] - nxt[1]
                    yaw_out = math.degrees(math.atan2(dy, dx))
                    # head mesh: traffic face at -Y, delineator at -X facing approaching traffic
                    if s > 0:
                        G.add("SM_NZGuardTerminalHead", e[0], e[1], e[2] + rail_z, yaw_out + 180.0, 0, 0, -1, 1, 1)
                    else:
                        G.add("SM_NZGuardTerminalHead", e[0], e[1], e[2] + rail_z, yaw_out + 180.0)
                    st["terminals"] += 1
                st["guardrail_runs_" + why.split("_")[0]] += 1
            seg = []

    # ------------------------------------------------------------------ rural post-and-wire road-boundary fences
    osm_civil = json.load(open(os.path.join(ROOT, "data/cache/osm/civil/civil_osm.json")))["elements"]
    m = json.load(open(os.path.join(NZDATA, "map_manifest.json")))
    c_lat, c_lon = m["center_lat"], m["center_lon"]

    from nz_civil_geo import ll2ue  # single frame conversion (NZ_FRAME=2 switches to frame v2)
    gates = [ll2ue(e["lat"], e["lon"]) for e in osm_civil if e["type"] == "node" and e.get("tags", {}).get("barrier") in ("gate",)]
    cattle = [ll2ue(e["lat"], e["lon"]) for e in osm_civil if e["type"] == "node" and e.get("tags", {}).get("barrier") == "cattle_grid"]

    def in_town(x, y):
        return any((x - cx) ** 2 + (y - cy) ** 2 < (rr * 1.05) ** 2 for cx, cy, rr in xsec.TOWN_ZONES)
    for ri, r in enumerate(raw):
        speed = int(r.get("speed_limit_kph", 50))
        kind = r.get("kind")
        if not rural(r) or r["_bridge"] or r["_len"] < 6000.0:
            continue
        if speed < 70 and kind != "Gravel":
            continue
        seal = r["_seal"]
        off = seal + 200.0 + 500.0 * h01("fence", r["id"])     # style guide: 2 to 7 m from the seal, road by road
        for s in (+1, -1):
            pts = []
            ch = 0.0
            while ch <= r["_len"]:
                x, y, tx, ty = net.at_chainage(ri, ch)
                lx, ly = ty, -tx
                px, py = x + lx * s * off, y + ly * s * off
                ok = not in_town(px, py) and not near_junction(x, y, 2600.0) and not near_bridge(x, y, 2500.0)
                if ok and net.clearance(px, py) < 300.0:
                    ok = False
                gz = dem.z(px, py) if ok else 0.0
                if ok and gz < dem.lake + 120.0:
                    ok = False
                if ok:
                    # skip steep ground (cliffs, gorges): slope across 5 m
                    g2 = dem.z(px + lx * s * 500.0, py + ly * s * 500.0)
                    if abs(g2 - gz) > 300.0:
                        ok = False
                if ok and any((gx - px) ** 2 + (gy - py) ** 2 < 1800.0 ** 2 for gx, gy in cattle):
                    ok = False
                pts.append((px, py, gz) if ok else None)
                ch += 500.0
            run = []
            for p in pts + [None]:
                if p is not None:
                    run.append(p)
                    continue
                if len(run) >= 4:
                    st["fence_runs"] += 1
                    for k, (px, py, pz) in enumerate(run):
                        lean = (h01(ri, s, k) - 0.5) * 3.0
                        G.add("SM_NZFencePost", px, py, pz - 2.0, h01(ri, k) * 360.0, lean, 0.0)
                        st["fence_posts"] += 1
                        if k + 1 < len(run):
                            q = run[k + 1]
                            gate_here = any((gx - (px + q[0]) / 2) ** 2 + (gy - (py + q[1]) / 2) ** 2 < 900.0 ** 2 for gx, gy in gates)
                            if gate_here:
                                G.span("SM_NZFarmGate", (px, py, pz), (q[0], q[1], q[2]), 500.0, centred=False)
                                st["gates"] += 1
                                continue
                            G.span("SM_NZFenceWires8", (px, py, pz), q, 100.0, centred=True)
                            for t in (1 / 3.0, 2 / 3.0):
                                wx, wy, wz = px + (q[0] - px) * t, py + (q[1] - py) * t, pz + (q[2] - pz) * t
                                G.add("SM_NZFenceWaratah", wx, wy, dem.z(wx, wy) - 1.0, math.degrees(math.atan2(q[1] - py, q[0] - px)) + 90.0 * t, (h01(ri, k, t) - 0.5) * 4.0)
                    st["fence_m"] += 5.0 * (len(run) - 1)
                run = []

    # ------------------------------------------------------------------ QLDC streetlights (real positions and types)
    lights = json.load(open(os.path.join(ROOT, "data/real/vectors/qldc/streetlights_game.geojson")))["features"]
    seen = set()
    power_light_pts = []
    for f in lights:
        p = f["properties"]
        if p["globalid"] in seen:
            continue
        seen.add(p["globalid"])
        x, y = f["geometry"]["coordinates"]
        if not in_map(x, y):
            continue
        pm = (p.get("pole_model") or "").strip()
        mk = (p.get("light_make") or "") + " " + (p.get("light_model") or "")
        purpose = p.get("pole_purpose") or ""
        if purpose == "Electrical distribution":
            power_light_pts.append((x, y, None))
            continue
        if pm.startswith("N/A") or "Inground" in mk or purpose == "Belisha Beacon":
            continue
        hit = net.near(x, y, 4000.0)
        yaw = 0.0
        if hit:
            yaw = math.degrees(math.atan2(hit[4] - y, hit[3] - x))
        z = dem.z(x, y)
        H = float(p.get("use_height") or 0) or 8.0
        H = max(3.5, min(13.0, H))
        if pm == "Power":
            power_light_pts.append((x, y, yaw))
            st["lights_on_power_poles"] += 1
            continue
        if pm == "Bollard":
            G.add("SM_NZBollardLight", x, y, z, yaw)
            st["lights_bollard"] += 1
            continue
        if pm == "Pipe CHS":
            G.add("SM_NZPipePoleUnit", x, y, z - 30.0, 0, 0, 0, 1, 1, (H * 100.0 + 30.0) / 100.0)
            G.add("SM_NZLightProjector", x, y, z + H * 100.0, yaw)
            if h01(x, y) > 0.5:
                G.add("SM_NZLightProjector", x, y, z + H * 100.0 - 60.0, yaw + 160.0)
            st["lights_projector"] += 1
            continue
        deco = pm.startswith("DEC") or pm.startswith("Decorative")
        outreach = "Outreach" in pm
        if deco and not outreach:
            Hd = min(H, 5.0) if H > 0 else 4.5
            G.add("SM_NZLightDecoBase", x, y, z, yaw)
            G.add("SM_NZLightColumnDecoUnit", x, y, z + 90.0, 0, 0, 0, 1, 1, (Hd * 100.0 - 150.0) / 100.0)
            G.add("SM_NZLightLanternTop", x, y, z + Hd * 100.0 - 60.0, yaw)
            st["lights_post_top"] += 1
            continue
        col = "SM_NZLightColumnDecoUnit" if deco else "SM_NZLightColumnUnit"
        G.add("SM_NZLightColumnBase" if not deco else "SM_NZLightDecoBase", x, y, z, yaw)
        G.add(col, x, y, z, 0, 0, 0, 1, 1, H)
        arm = "SM_NZLightArm_Cobra" if "Gough" in mk else ("SM_NZLightArm1m_LED" if H <= 6.5 else "SM_NZLightArm2m_LED")
        G.add(arm, x, y, z + H * 100.0 - 25.0, yaw)
        if "Double" in pm:
            G.add(arm, x, y, z + H * 100.0 - 25.0, yaw + 180.0)
        st["lights_column"] += 1

    # ------------------------------------------------------------------ power reticulation (OSM minor lines)
    pole_pts = {}
    lines = [e for e in osm_civil if e["type"] == "way" and e.get("tags", {}).get("power") in ("minor_line", "line")]
    for e in lines:
        if e["tags"].get("power") == "line":
            continue   # transmission towers not modelled
        g = [ll2ue(q["lat"], q["lon"]) for q in e.get("geometry", [])]
        g = [q for q in g if in_map(*q)]
        for i in range(len(g)):
            a = g[max(0, i - 1)]
            b = g[min(len(g) - 1, i + 1)]
            hd = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
            key = (round(g[i][0] / 50), round(g[i][1] / 50))
            pole_pts.setdefault(key, (g[i][0], g[i][1], hd))
        for i in range(len(g) - 1):
            a, b = g[i], g[i + 1]
            L = math.hypot(b[0] - a[0], b[1] - a[1]) / 100.0
            if L < 8.0 or L > 160.0:
                continue
            bucket = min((20, 35, 50, 70, 90, 120), key=lambda v: abs(v - L))
            za, zb = dem.z(*a), dem.z(*b)
            G.span(f"SM_NZConductorSpan_{bucket}m", (a[0], a[1], za), (b[0], b[1], zb), bucket * 100.0)
            st["conductor_spans"] += 1
    for (x, y, yaw) in power_light_pts:
        key = (round(x / 50), round(y / 50))
        if key not in pole_pts:
            hit = net.near(x, y, 4000.0)
            hd = math.degrees(math.atan2(hit[0] and net.segs[hit[1]][5], net.segs[hit[1]][4])) if hit else 0.0
            pole_pts[key] = (x, y, hd)
        if yaw is not None:
            G.add("SM_NZLightArm2m_LED", x, y, dem.z(x, y) + 760.0, yaw)
    transformers = [ll2ue(e["lat"], e["lon"]) for e in osm_civil if e["type"] == "node" and e.get("tags", {}).get("power") == "transformer"]
    for key, (x, y, hd) in pole_pts.items():
        z = dem.z(x, y)
        timber = h01(key) < 0.45
        G.add("SM_NZPowerPoleTimber" if timber else "SM_NZPowerPoleConcrete", x, y, z, hd + 90.0)
        G.add("SM_NZPowerPoleHead", x, y, z, hd + 90.0)
        if any((tx - x) ** 2 + (ty - y) ** 2 < 1500.0 ** 2 for tx, ty in transformers):
            G.add("SM_NZPoleTransformer", x, y, z, hd + 90.0)
        st["power_poles"] += 1

    # ------------------------------------------------------------------ culvert headwalls at RAMM culvert markers
    signs = json.load(open(os.path.join(ROOT, "data/real/vectors/qldc/signs_game.geojson")))["features"]
    done = set()
    for f in signs:
        p = f["properties"]
        if p["sign_type"] != "Culvert Position Marker" or p["sign_id"] in done:
            continue
        done.add(p["sign_id"])
        x, y = f["geometry"]["coordinates"]
        if not in_map(x, y):
            continue
        hit = net.near(x, y, 2500.0)
        if not hit:
            continue
        s = net.segs[hit[1]]
        r = raw[s[7]]
        lx, ly = s[5], -s[4]
        side = 1.0 if ((x - hit[3]) * lx + (y - hit[4]) * ly) >= 0 else -1.0
        off = r["_seal"] + 320.0
        hx, hy = hit[3] + lx * side * off, hit[4] + ly * side * off
        if net.clearance(hx, hy) < 150.0:
            continue
        yaw = math.degrees(math.atan2(ly * side, lx * side))
        G.add("SM_NZCulvertHeadwall", hx, hy, dem.z(hx, hy) - 45.0, yaw)
        st["culvert_headwalls"] += 1

    # ------------------------------------------------------------------ traffic signals (OSM nodes)
    for e in osm_civil:
        if e["type"] != "node":
            continue
        t = e.get("tags", {})
        if t.get("highway") != "traffic_signals" and t.get("crossing") != "traffic_signals":
            continue
        x, y = ll2ue(e["lat"], e["lon"])
        if not in_map(x, y):
            continue
        hit = net.near(x, y, 1500.0)
        if not hit:
            continue
        s = net.segs[hit[1]]
        r = raw[s[7]]
        tx, ty = s[4], s[5]
        lx, ly = ty, -tx
        for sgn in (+1, -1):
            # primary signal on the driver's left at the stop line, facing approaching traffic
            ax, ay = hit[3] - tx * sgn * 300.0, hit[4] - ty * sgn * 300.0
            px, py = ax + lx * sgn * (r["_seal"] + 60.0), ay + ly * sgn * (r["_seal"] + 60.0)
            if net.clearance(px, py) < 30.0:
                continue
            G.add("SM_NZTrafficSignalPole", px, py, dem.z(px, py), math.degrees(math.atan2(-ty * sgn, -tx * sgn)))
            st["signal_poles"] += 1

    # ground height for every sign post (civil_signs.json written by extract_nz_signage.py)
    sp = os.path.join(NZDATA, "civil_signs.json")
    if os.path.exists(sp):
        sd = json.load(open(sp))
        for p in sd["posts"]:
            p["z"] = round(dem.z(p["x"], p["y"]) - 2.0, 1)
        json.dump(sd, open(sp, "w"))
        st["sign_posts_grounded"] = len(sd["posts"])
    out = {"version": 1, "units": "cm UE world; instance = [x, y, z, yaw, pitch, roll, sx, sy, sz]", "groups": dict(G.g)}
    json.dump(out, open(OUT, "w"))
    rep = {k: (round(v, 1) if isinstance(v, float) else v) for k, v in st.items()}
    rep["instances"] = {k: len(v) for k, v in G.g.items()}
    os.makedirs(os.path.dirname(REPORT), exist_ok=True)
    json.dump(rep, open(REPORT, "w"), indent=1)
    print(json.dumps(rep, indent=1))


if __name__ == "__main__":
    main()
