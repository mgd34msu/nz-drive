"""Streetscape kit: one building of a block face from a photo-derived spec, on its real footprint.

A block-face model (models/qt_*.py, at_*.py) lists one spec per building id. For each footprint the frontage
edges are the edges facing the named street (outward normal toward the street line, midpoint within `reach`
metres of it); the other edges get plain party / rear walls. Heights come from the spec (photo, matched camera)
checked against the LiDAR facts in the record (H = top, EAVE).

Spec keys (all optional except id):
  id, street, reach (m, default 9), front_edges (explicit list of edge indices)
  floors: [ground, upper, ...] storey heights (m); top: wall/parapet top above the floor line (default sum+0.6)
  wall: material name (defined by the model) ; side_wall: material for party/rear walls
  ground: {"type": "shopfront"|"plain"|"windows", "bay": 3.2, "door_every": 2, "stall": 0.45, "frame": mat,
           "glass": mat, "transom": 0.5}
  fascia: {"h": 0.7, "mat": mat, "sign": "TEXT", "sign_mat": mat, "text_mat": mat, "font": "sans_bold", "size": 0.4}
  verandah: {"depth": 2.6, "z": 3.3, "mat": mat, "posts": False, "post_mat": mat, "fascia_h": 0.35,
             "sign": "TEXT" (on the verandah fascia), "text_mat": mat, "roof_mat": mat}
  upper: {"type": "punched"|"ribbon"|"sash"|"arched"|"bay_window", "bay": 3.2, "w": 1.4, "h": 1.6, "sill": 0.9,
          "frame": mat, "surround": mat or None, "balcony": {"depth": 1.2, "rail_mat": mat} or None}
  roof: {"type": "parapet"|"hip"|"gable"|"skillion", "pitch": 20, "mat": mat, "overhang": 0.5, "parapet_mat": mat,
         "cornice": mat or None}
"""
import math
import sys

sys.path.insert(0, "/home/buzzkill/Projects/nz-drive/scripts")


def _seg_d(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 < 1e-9 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def street_dist(S, name, p):
    best = 1e9
    for r in S["roads"]:
        if r["name"] != name:
            continue
        pts = r["pts"]
        for i in range(len(pts) - 1):
            best = min(best, _seg_d(p, pts[i], pts[i + 1]))
    return best


def frontage_edges(K, S, poly, street, reach=9.0, min_len=1.5):
    """Indices of edges facing `street`: midpoint within reach of the street centreline and the outward
    normal pointing at it."""
    n = len(poly)
    out = []
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        e = K.Edge(a, b)
        if e.L < min_len:
            continue
        m = e.xy(e.L / 2)
        d0 = street_dist(S, street, m)
        d1 = street_dist(S, street, e.xy(e.L / 2, 3.0))
        if d0 < reach and d1 < d0 - 1.5:
            out.append(i)
    return out


def _bays(L, bay, margin=0.35):
    n = max(1, int(round((L - 2 * margin) / bay)))
    w = (L - 2 * margin) / n
    return [(margin + k * w, margin + (k + 1) * w) for k in range(n)]


def build_building(K, mb, S, fp, spec, zfloor):
    """Build one building. fp: footprint dict from site.json; zfloor: floor level (m above z0)."""
    poly = K.ccw([tuple(p) for p in fp["poly"]])
    n = len(poly)
    E = [K.Edge(poly[i], poly[(i + 1) % n]) for i in range(n)]
    floors = spec.get("floors", [4.0, 3.3])
    zt = zfloor + spec.get("top", sum(floors) + 0.6)
    wall = spec.get("wall", "render")
    side = spec.get("side_wall", wall)
    zb = -0.8
    fronts = spec.get("front_edges")
    if fronts is None:
        streets = spec["street"] if isinstance(spec["street"], (list, tuple)) else [spec["street"]]
        fronts = sorted({i for st in streets for i in frontage_edges(K, S, poly, st, spec.get("reach", 12.0))})
    G = spec.get("ground", {"type": "shopfront"})
    F = spec.get("fascia")
    V = spec.get("verandah")
    U = spec.get("upper", {"type": "punched"})
    zf1 = zfloor + floors[0]
    for i, e in enumerate(E):
        if e.L < 0.05:
            continue
        if i not in fronts:
            ops = []
            if spec.get("rear_windows", True) and e.L > 4 and len(floors) > 1:
                for (u0, u1) in _bays(e.L, 4.0, 0.8):
                    uc = (u0 + u1) / 2
                    for k in range(1, len(floors)):
                        z0 = zfloor + sum(floors[:k]) + 0.9
                        K.window(mb, e, uc - 0.55, uc + 0.55, z0, z0 + 1.3, reveal=0.12, cols=1, rows=1,
                                 meeting_rail=False, interior=False, frame_mat=U.get("frame", "frame_dark"))
                        ops.append((uc - 0.55, uc + 0.55, z0, z0 + 1.3))
            K.wall(mb, e, zb, zt, ops, side, reveal=0.12)
            continue
        ops = []
        # ---------------- ground floor
        gt = G.get("type", "shopfront")
        top_g = zf1 - (F.get("h", 0.7) if F else 0.3)
        if gt == "shopfront":
            bays = _bays(e.L, G.get("bay", 3.2), G.get("margin", 0.3))
            de = G.get("door_every", 2)
            for k, (u0, u1) in enumerate(bays):
                a, b = u0 + 0.12, u1 - 0.12
                if de and k % de == 0 and (b - a) > 1.6:
                    dw = min(1.1, (b - a) * 0.4)
                    K.door(mb, e, a, a + dw, zfloor, top_g - 0.05, reveal=0.25, leaves=1, glass_top=0.85,
                           panel_mat=G.get("frame", "frame_dark"), frame_mat=G.get("frame", "frame_dark"),
                           glass_mat=G.get("glass", "glass"), transom=G.get("transom", 0.0))
                    ops.append((a, a + dw, zfloor, top_g - 0.05))
                    a = a + dw + 0.12
                st = G.get("stall", 0.45)
                K.window(mb, e, a, b, zfloor + st, top_g - 0.05, reveal=0.2, cols=G.get("cols", 1), rows=1,
                         meeting_rail=False, frame=0.07, frame_mat=G.get("frame", "frame_dark"),
                         glass_mat=G.get("glass", "glass"), interior_mat=G.get("interior", "shop_interior"))
                ops.append((a, b, zfloor + st, top_g - 0.05))
                # pier between bays
                e.box(mb, u1 - 0.12, u1 + 0.12, zfloor, top_g, 0.0, 0.06, G.get("pier", wall))
        elif gt == "windows":
            for (u0, u1) in _bays(e.L, G.get("bay", 3.2), 0.6):
                uc = (u0 + u1) / 2
                w = G.get("w", 1.2)
                K.window(mb, e, uc - w / 2, uc + w / 2, zfloor + 0.9, top_g - 0.3, reveal=0.2, cols=1, rows=2,
                         frame_mat=G.get("frame", "frame_dark"), glass_mat=G.get("glass", "glass"))
                ops.append((uc - w / 2, uc + w / 2, zfloor + 0.9, top_g - 0.3))
        # ---------------- upper floors
        ut = U.get("type", "punched")
        for k in range(1, len(floors)):
            z0f = zfloor + sum(floors[:k])
            if ut == "ribbon":
                a, b = 0.4, e.L - 0.4
                z0, z1 = z0f + U.get("sill", 0.8), z0f + floors[k] - U.get("head_gap", 0.35)
                K.window(mb, e, a, b, z0, z1, reveal=0.12, cols=max(1, int((b - a) / U.get("mullion", 1.5))), rows=1,
                         meeting_rail=False, frame=0.06, bar=0.06, frame_mat=U.get("frame", "frame_dark"),
                         glass_mat=U.get("glass", "glass"))
                ops.append((a, b, z0, z1))
                continue
            for (u0, u1) in _bays(e.L, U.get("bay", 3.2), U.get("margin", 0.5)):
                uc = (u0 + u1) / 2
                w, h = U.get("w", 1.3), U.get("h", 1.6)
                z0 = z0f + U.get("sill", 0.9)
                z1 = min(z0 + h, z0f + floors[k] - 0.25)
                if ut == "arched":
                    K.window(mb, e, uc - w / 2, uc + w / 2, z0, z1, reveal=0.2, cols=U.get("cols", 3), rows=2,
                             meeting_rail=False, frame_mat=U.get("frame", "frame_dark"), glass_mat=U.get("glass", "glass"))
                else:
                    K.window(mb, e, uc - w / 2, uc + w / 2, z0, z1, reveal=0.18, cols=U.get("cols", 1),
                             rows=U.get("rows", 2 if ut == "sash" else 1), meeting_rail=(ut == "sash"),
                             frame_mat=U.get("frame", "frame_dark"), glass_mat=U.get("glass", "glass"))
                if U.get("surround"):
                    K.surround(mb, e, uc - w / 2, uc + w / 2, z0, z1, w=0.12, d=0.05, mat=U["surround"], sill=True,
                               hood=U.get("hood"))
                ops.append((uc - w / 2, uc + w / 2, z0, z1))
                bal = U.get("balcony")
                if bal:
                    dp = bal.get("depth", 1.1)
                    e.box(mb, uc - w / 2 - 0.4, uc + w / 2 + 0.4, z0f - 0.12, z0f + 0.05, 0.0, dp, bal.get("slab_mat", wall))
                    e.box(mb, uc - w / 2 - 0.4, uc + w / 2 + 0.4, z0f + 0.95, z0f + 1.02, dp - 0.06, dp, bal.get("rail_mat", "frame_dark"))
                    for uu in (uc - w / 2 - 0.4, uc + w / 2 + 0.4):
                        e.box(mb, uu - 0.03, uu + 0.03, z0f, z0f + 1.0, 0.0, dp, bal.get("rail_mat", "frame_dark"))
                    e.quad(mb, uc - w / 2 - 0.4, uc + w / 2 + 0.4, z0f + 0.05, z0f + 0.95, dp - 0.03, bal.get("panel_mat", "glass"))
        K.wall(mb, e, zb, zt, ops, wall, reveal=0.18)
        # ---------------- fascia / sign band over the shopfront
        if F:
            fh = F.get("h", 0.7)
            e.box(mb, 0.0, e.L, zf1 - fh, zf1, 0.0, F.get("depth", 0.12), F.get("mat", wall))
            if F.get("sign"):
                sw = min(e.L - 1.0, F.get("sign_w", len(F["sign"]) * F.get("size", 0.4) * 0.75 + 0.6))
                uc = F.get("sign_u", e.L / 2)
                e.box(mb, uc - sw / 2, uc + sw / 2, zf1 - fh + 0.08, zf1 - 0.08, 0.12, 0.17, F.get("sign_mat", "sign_panel"))
                K.text_on(mb, e, F["sign"], uc, zf1 - fh / 2 - F.get("size", 0.4) * 0.36, F.get("size", 0.4),
                          F.get("text_mat", "sign_text"), font=F.get("font", "sans_bold"), o=0.17, extrude=0.012, width=sw - 0.3)
        # ---------------- verandah over the footpath
        if V:
            dp, zv = V.get("depth", 2.6), zfloor + V.get("z", floors[0] - 0.5)
            fhv = V.get("fascia_h", 0.35)
            e.box(mb, -0.02, e.L + 0.02, zv, zv + 0.12, 0.0, dp, V.get("roof_mat", V.get("mat", "verandah")))
            e.box(mb, -0.02, e.L + 0.02, zv - fhv + 0.12, zv + 0.12, dp - 0.08, dp, V.get("mat", "verandah"))
            e.box(mb, -0.02, e.L + 0.02, zv - 0.04, zv, 0.0, dp - 0.08, V.get("soffit_mat", "verandah_soffit"))
            if V.get("posts"):
                for (u0, u1) in _bays(e.L, V.get("post_bay", 3.5), 0.15):
                    for uu in (u0,):
                        e.box(mb, uu - 0.06, uu + 0.06, zfloor - 0.3, zv, dp - 0.3, dp - 0.18, V.get("post_mat", "verandah"))
                e.box(mb, e.L - 0.21, e.L - 0.09, zfloor - 0.3, zv, dp - 0.3, dp - 0.18, V.get("post_mat", "verandah"))
            else:
                # cantilever: tie rods back to the wall
                for (u0, u1) in _bays(e.L, 3.0, 0.3):
                    a = e.P(u0, zv + 1.4, 0.02)
                    b = e.P(u0, zv + 0.1, dp - 0.15)
                    _rod(mb, a, b, 0.025, V.get("rod_mat", "frame_dark"))
            if V.get("sign"):
                K.text_on(mb, e, V["sign"], e.L / 2, zv - fhv + 0.12 + 0.06, min(0.26, fhv * 0.7), V.get("text_mat", "sign_text"),
                          font="sans_bold", o=dp, extrude=0.01, width=e.L - 1.0)
    # ---------------- roof
    R = spec.get("roof", {"type": "parapet"})
    rt = R.get("type", "parapet")
    from nzbld import roof as RR
    if rt == "parapet":
        inner = RR.offset_polygon(poly, -0.25)
        zr = zt - R.get("parapet_h", 0.6)
        mb.poly([(x, y, zr) for x, y in inner], R.get("mat", "roof_membrane"))
        mb.sweep(poly, [(-0.25, zt - 0.05), (0.03, zt - 0.05), (0.03, zt + 0.05), (-0.25, zt + 0.05)],
                 R.get("parapet_mat", wall), closed=True)
        if R.get("cornice"):
            mb.sweep(poly, [(0.0, zt - 0.45), (0.08, zt - 0.45), (0.22, zt - 0.25), (0.22, zt - 0.12), (0.0, zt - 0.1)],
                     R["cornice"], closed=True)
    else:
        ov = R.get("overhang", 0.45)
        if rt == "hip":
            rf = RR.skeleton_roof(poly, zt, R.get("pitch", 20), ov)
        elif rt == "gable":
            rf = RR.skeleton_roof(poly, zt, R.get("pitch", 25), ov, gable=True, prefer_bearing=R.get("bearing"))
        else:
            rf = RR.planar_roof(poly, zt, R.get("pitch", 6), ov, "mono", R.get("bearing", 0.0))
        if rf is None:
            rf = RR.flat_roof(poly, zt, ov, 0.0)
        for f in rf.faces:
            pts = [tuple(p) for p in f["pts"]]
            mb.poly(pts, R.get("mat", "roof_iron"))
            mb.poly([(x, y, z - 0.12) for x, y, z in reversed(pts)], R.get("soffit_mat", "roof_soffit"))
        for a, b in rf.eaves:
            _beam(mb, a, b, 0.22, 0.05, R.get("fascia_mat", "frame_dark"))
        if rt == "gable":
            # gable infill walls up to the roof plane on the edges under rakes
            for i, e in enumerate(E):
                prof = rf.profile_along(e.p0, e.p1)
                if max(z for _, z in prof) > zt + 0.3:
                    pts = [e.P(t * e.L, z - 0.02) for t, z in prof]
                    ring = [e.P(0, zt), e.P(e.L, zt)] + [p for p in reversed(pts) if p[2] > zt + 0.01]
                    if len(ring) >= 3:
                        mb.poly(ring, wall if i in fronts else side)
    return fronts


def _rod(mb, a, b, r, mat):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy) or 1e-6
    # simple square rod as a thin prism between a and b
    n = (dy / L * r, -dx / L * r)
    pts = [(a[0] - n[0], a[1] - n[1], a[2]), (a[0] + n[0], a[1] + n[1], a[2]), (b[0] + n[0], b[1] + n[1], b[2]), (b[0] - n[0], b[1] - n[1], b[2])]
    mb.poly(pts, mat)
    mb.poly(list(reversed(pts)), mat)


def _beam(mb, a, b, h, d, mat):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy) or 1e-6
    nx, ny = dy / L * d, -dx / L * d
    pts = [(a[0], a[1], a[2] - h), (b[0], b[1], b[2] - h), (b[0], b[1], b[2]), (a[0], a[1], a[2])]
    mb.poly(pts, mat)
    mb.poly([(x + nx, y + ny, z) for x, y, z in reversed(pts)], mat)
