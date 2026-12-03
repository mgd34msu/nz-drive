"""Whole-house assembly for NZ house archetypes (Blender side, uses bk.py and nzbld.roof).

Spec (dict; metres; local frame x east, y north, z up; ground z = 0 along the front):
  walls      CCW footprint of the outer wall line; edge i runs walls[i] -> walls[i+1], outward normal (dy, -dx)
  roof       dict(form='hip'|'gable'|'asym_gable', pitch, overhang (eaves), rake_overhang, colour=sRGB,
             fascia_h, lichen, fade, poly=footprint for the roof (defaults to walls);
             asym_gable: ridge_x, ridge_z (roof top at the ridge), slope_l, slope_r (rise/run), rectangular walls)
  bands      default wall make-up [(z0, z1, material), ...] from below ground to above the ridge
  edges      {i: dict(bands=..., openings=[...], strings=[...], decals=[...])}
  openings   dict(kind='window'|'slider'|'door'|'alu_door'|'garage'|'roller'|'bay', u0, u1, z0, z1, ...)
  extras     downpipes, aerial, chimney, flue, slabs, letterbox, meter, heat pump, boxes
  materials  colours (sRGB) for paint, joinery, trim, spouting, garage door, sills
"""
import math
import sys

from mathutils import Vector

sys.path.insert(0, "/home/buzzkill/Projects/nz-drive/scripts")
from nzbld import roof as R  # noqa: E402

import bk  # noqa: E402


def _area(poly):
    a = 0.0
    for i in range(len(poly)):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % len(poly)]
        a += x0 * y1 - x1 * y0
    return a / 2


def ccw(poly):
    return poly if _area(poly) > 0 else list(reversed(poly))


def _pip(x, y, poly):
    c = False
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            c = not c
    return c


# ----------------------------------------------------------------------------------------------- materials
def make_materials(spec):
    cfg = spec.get("materials", {})
    bk.std_materials(cfg)
    for pal in ("red_brown", "tan", "cream", "dark"):
        bk.material("brick_" + pal, tex="brick_" + pal, rough=0.85, nstr=1.2, base_grime=0.35, grime_h=0.7,
                    ao_grime=0.25, vary=0.06, vary_scale=0.6, streaks=0.10)
    paint = bk.srgb(cfg.get("paint_rgb", (226, 222, 208)))
    lum = sum(bk.srgb((150, 148, 142))) / 3
    bk.material("block_paint", tex="conc_block", tint=tuple(c / lum for c in paint), rough=0.8, nstr=1.5,
                base_grime=0.35, grime_h=0.7, ao_grime=0.3, vary=0.06, vary_scale=0.7, streaks=0.14,
                chalk=cfg.get("chalk", 0.18), patches=cfg.get("patches", 0.5), cavity=cfg.get("cavity", 0.12))
    bk.material("weatherboard", base=paint, rough=0.6, base_grime=0.3, grime_h=0.6, ao_grime=0.4, vary=0.06,
                vary_scale=0.5, streaks=0.10, chalk=cfg.get("chalk", 0.18), patches=cfg.get("patches", 0.5))
    bk.material("sheet_paint", base=tuple(c * 0.98 for c in paint), rough=0.65, ao_grime=0.35, vary=0.06,
                vary_scale=0.8, streaks=0.12, chalk=cfg.get("chalk", 0.18), patches=cfg.get("patches", 0.5))
    trim = bk.srgb(cfg.get("trim_rgb", (232, 230, 222)))
    tsat = cfg.get("trim_sat", 0.8)
    bk.material("fascia", base=trim, rough=0.62, vary=0.08, ao_grime=0.25, streaks=0.12, chalk=0.2, sat=tsat)
    bk.material("barge", base=trim, rough=0.62, vary=0.08, streaks=0.12, chalk=0.2, sat=tsat)
    bk.material("soffit", base=bk.srgb(cfg.get("soffit_rgb", (222, 220, 212))), rough=0.7, ao_grime=0.35)
    bk.material("gutter", base=bk.srgb(cfg.get("gutter_rgb", (214, 212, 204))), rough=0.5, vary=0.06, streaks=0.15,
                chalk=0.15, sat=tsat)
    bk.material("alu", base=bk.srgb(cfg.get("alu_rgb", (64, 54, 44))), metal=0.75, rough=0.38)
    bk.material("door", base=bk.srgb(cfg.get("door_rgb", (96, 62, 38))), rough=0.45, coat=0.3, vary=0.05)
    bk.material("door_frame", base=bk.srgb(cfg.get("door_frame_rgb", cfg.get("paint_rgb", (232, 230, 222)))), rough=0.5)
    bk.material("glass_obscure", base=(0.6, 0.62, 0.62), rough=0.35, spec=0.6)
    bk.material("garage_door", base=bk.srgb(cfg.get("garage_rgb", (222, 218, 206))), rough=0.55, metal=0.1,
                vary=0.08, base_grime=0.35, grime_h=0.6, streaks=0.18, chalk=0.22, sat=tsat)
    bk.material("sill_paint", base=bk.srgb(cfg.get("sill_rgb", (232, 230, 222))), rough=0.6, ao_grime=0.3,
                chalk=0.25, sat=tsat)
    bk.material("flashing_bay", base=bk.srgb(cfg.get("bay_cap_rgb", (228, 228, 224))), rough=0.4, metal=0.1)
    bk.material("terracotta", base=bk.srgb((150, 78, 52)), rough=0.8)
    bk.material("flashing", base=(0.2, 0.2, 0.2), rough=0.5)
    bk.material("brick_chimney", tex="brick_" + cfg.get("chimney_pal", "red_brown"), rough=0.85, ao_grime=0.3,
                vary=0.08, streaks=0.2)
    bk.material("timber_post", base=bk.srgb(cfg.get("post_rgb", (232, 230, 222))), rough=0.6, vary=0.05)
    bk.curtain_material("nets", bk.srgb((215, 214, 206)), alpha=0.6, sheer=True)
    bk.curtain_material("drape", bk.srgb(cfg.get("drape_rgb", (120, 104, 78))))
    bk.material("blind", base=bk.srgb(cfg.get("blind_rgb", (196, 186, 164))), rough=0.85)
    rr = bk.srgb(spec["roof"].get("colour", (90, 60, 50)))
    bk.roof_material("roof", rr, fade=spec["roof"].get("fade", 0.18), lichen=spec["roof"].get("lichen", 0.4),
                     rust=spec["roof"].get("rust", 0.0))
    bk.material("flashing_roof", base=bk.srgb(cfg.get("flashing_rgb", spec["roof"].get("colour", (90, 60, 50)))),
                rough=0.55, metal=0.15, streaks=0.12, chalk=0.2, sat=tsat)
    bk.material("pvc_grey", base=bk.srgb((150, 152, 150)), rough=0.5)
    bk.material("gully", base=bk.srgb((120, 118, 112)), rough=0.8, ao_grime=0.4)
    bk.material("deck", base=bk.srgb((120, 96, 70)), tex="planks", tile=2.0, tint=(0.75, 0.68, 0.6), rough=0.8,
                ao_grime=0.3)
    bk.material("line", base=(0.6, 0.6, 0.6), rough=0.4)
    bk.material("meter", base=bk.srgb((180, 182, 178)), rough=0.5)
    bk.material("heatpump", base=bk.srgb((232, 232, 228)), rough=0.4)
    bk.material("grille", base=(0.02, 0.02, 0.02), rough=0.6, metal=0.3)
    bk.material("letterbox", base=bk.srgb(cfg.get("letterbox_rgb", (150, 30, 28))), rough=0.45, metal=0.2)


# ----------------------------------------------------------------------------------------------- roofs
def asym_gable(walls, rs):
    xs = [p[0] for p in walls]
    ys = [p[1] for p in walls]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    ov, rov = rs.get("overhang", 0.45), rs.get("rake_overhang", 0.3)
    X0, X1, Y0, Y1 = x0 - ov, x1 + ov, y0 - rov, y1 + rov
    xr, zr = rs["ridge_x"], rs["ridge_z"]
    zl = zr - rs["slope_l"] * (xr - X0)
    zrr = zr - rs["slope_r"] * (X1 - xr)
    roof = R.Roof()
    roof.kind = "gable"
    roof.outline = [(X0, Y0), (X1, Y0), (X1, Y1), (X0, Y1)]
    roof.faces.append(R._face_dict([(X0, Y0, zl), (xr, Y0, zr), (xr, Y1, zr), (X0, Y1, zl)]))
    roof.faces.append(R._face_dict([(xr, Y0, zr), (X1, Y0, zrr), (X1, Y1, zrr), (xr, Y1, zr)]))
    return R._finish(roof)


def make_roof(spec, walls, z_e):
    rs = spec["roof"]
    form = rs.get("form", "hip")
    if form == "asym_gable":
        return asym_gable(walls, rs)
    rpoly = ccw([tuple(p) for p in rs.get("poly", walls)])
    roof = R.skeleton_roof(rpoly, z_e, rs.get("pitch", 18.0), rs.get("overhang", 0.55), gable=(form == "gable"),
                           prefer_bearing=rs.get("ridge_bearing"))
    if roof is None:
        raise RuntimeError("roof skeleton failed")
    return roof


def _orient(roof, a, b):
    """(a, b) ordered so that the edge's right-hand normal points out of the roof outline."""
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy) or 1e-9
    nx, ny = dy / L, -dx / L
    if _pip(mx + nx * 0.05, my + ny * 0.05, roof.outline):
        return b, a
    return a, b


# ----------------------------------------------------------------------------------------------- build
def build(spec):
    mb = bk.MB()
    make_materials(spec)
    walls = ccw([tuple(p) for p in spec["walls"]])
    fz = spec.get("floor_z", 0.3)
    rs = spec["roof"]
    fascia_h = rs.get("fascia_h", 0.20)
    z_e = fz + spec.get("stud", 2.4) + spec.get("plate", 0.15) + fascia_h - 0.03
    roof = make_roof(spec, walls, z_e)
    for f in roof.faces:
        bk.corrugated_face(mb, f, "roof")
    bk.roof_underside(mb, roof, 0.03, "soffit")
    for a, b in roof.ridges:
        bk.capping(mb, a, b, "flashing_roof", roof=roof)
    roof.rakes = [_orient(roof, a, b) for a, b in roof.rakes]
    roof.eaves = [_orient(roof, a, b) for a, b in roof.eaves]
    for a, b in roof.rakes:
        _barge(mb, a, b, h=rs.get("barge_h", 0.2))
    eaves = bk.fascia_and_gutter(mb, roof, fascia_h=fascia_h, gutter=rs.get("gutter", True))
    n = len(walls)
    edges = spec.get("edges", {})
    meta = dict(openings=[], walls=walls)
    drop = rs.get("drop", 0.22)       # roof top to the underside of the soffit lining at the wall line
    for i in range(n):
        e = bk.Edge(walls[i], walls[(i + 1) % n])
        if e.L < 0.05:
            continue
        ed = edges.get(i, {})
        prof = roof.profile_along(e.p0, e.p1)
        zs = [z for _, z in prof]
        if max(zs) - min(zs) < 0.03:
            # eave side: the wall stops at the horizontal soffit, which runs out to the back of the fascia
            mx, my = e.xy(e.L / 2, 0.0)
            zo, ov = None, 0.0
            for ee, zf, zt in eaves:
                d = (mx - ee.p0[0]) * ee.n[0] + (my - ee.p0[1]) * ee.n[1]
                if abs(ee.t[0] * e.t[0] + ee.t[1] * e.t[1]) > 0.95 and -1.5 < d < 0.0:
                    zo, ov = zf + 0.02, -d
            if zo is None:
                zo = min(zs) - drop
            top = [(0.0, zo), (e.L, zo)]
            if ov > 0.05:
                mb.quad(e.P(-ov, zo, 0.0), e.P(e.L + ov, zo, 0.0), e.P(e.L + ov, zo, ov - 0.025),
                        e.P(-ov, zo, ov - 0.025), "soffit")
        else:
            top = [(t * e.L, z - drop) for t, z in prof]
            rov = rs.get("rake_overhang", rs.get("overhang", 0.45))
            for (ua, za), (ub, zb) in zip(top[:-1], top[1:]):
                mb.quad(e.P(ua, za, 0.0), e.P(ub, zb, 0.0), e.P(ub, zb + 0.06, rov - 0.03),
                        e.P(ua, za + 0.06, rov - 0.03), "soffit")
        bands = ed.get("bands", spec.get("bands", [(-0.3, 9.0, "weatherboard")]))
        rects = [((op["u0"], op["u1"], op["z0"], op["z1"]), op) for op in ed.get("openings", [])]
        bk.wall_bands(mb, e, top, [r for r, _ in rects], bands, reveal=spec.get("reveal", 0.1))
        ztop_min = min(z for _, z in top)
        if len(top) > 2 or abs(top[0][1] - top[-1][1]) > 0.05:
            # streaks under the barge on gable walls: water and dirt running off the rake
            import random as _r
            rr = _r.Random(i * 13 + 5)
            for (ua, za), (ub, zb) in zip(top[:-1], top[1:]):
                L = ub - ua
                k = max(1, int(L / 1.4))
                for j in range(k):
                    a = ua + L * j / k
                    b = a + L / k * rr.uniform(0.6, 1.0)
                    fa = za + (zb - za) * (a - ua) / max(L, 1e-6)
                    fb = za + (zb - za) * (b - ua) / max(L, 1e-6)
                    _decal(mb, e, a, b, 0.0, rr.uniform(0.25, 0.7), 0.004, "decal_streak", top=(fa - 0.01, fb - 0.01))
        for (z0, z1, proud, mat) in ed.get("strings", spec.get("strings", [])):
            if z0 < ztop_min:
                e.box(mb, 0.0, e.L, z0, min(z1, ztop_min), 0.0, proud, mat)
        for rect, op in rects:
            _insert(mb, e, rect, op, spec)
            meta["openings"].append(dict(edge=i, kind=op["kind"], rect=rect))
        for dec in ed.get("decals", []):
            _decal(mb, e, *dec)
    for x in spec.get("extras", []):
        _extra(mb, x, spec, roof, walls)
    return mb, roof, meta


def _barge(mb, a, b, h=0.2, t=0.03):
    A, B = Vector(a), Vector(b)
    e = bk.Edge((A.x, A.y), (B.x, B.y))
    za, zb = A.z, B.z
    box_sloped(mb, e, za - h, zb - h, za + 0.02, zb + 0.02, -t, 0.0, "barge")
    box_sloped(mb, e, za, zb, za + 0.03, zb + 0.03, -0.16, 0.012, "flashing_roof")


def box_sloped(mb, e, za0, zb0, za1, zb1, o0, o1, mat):
    P = e.P
    pts = [P(0, za0, o0), P(e.L, zb0, o0), P(e.L, zb0, o1), P(0, za0, o1),
           P(0, za1, o0), P(e.L, zb1, o0), P(e.L, zb1, o1), P(0, za1, o1)]
    F = [[1, 2, 3, 0], [7, 6, 5, 4], [4, 5, 1, 0], [2, 6, 7, 3], [3, 7, 4, 0], [5, 6, 2, 1]]
    mb.mesh(pts, F, mat)


def _decal(mb, e, u0, u1, z0, z1, o=0.004, mat="decal_streak", top=None):
    """Streak decal hanging from (u0..u1, z1) down to z0; the texture tiles in u (1 unit = 1.6 m) and is sampled
    at a position-dependent offset so no two decals look alike. top=(za, zb) gives a sloped top (under a barge)."""
    if z1 <= z0:
        return
    import random as _r
    rr = _r.Random(int(abs(e.p0[0] * 131 + e.p0[1] * 71 + u0 * 17 + z1 * 7) * 1000) % 100000)
    a0 = rr.uniform(0, 1)
    w = (u1 - u0) / 1.6
    za, zb = top if top else (z1, z1)
    L = z1 - z0
    A, B = e.P(u0, za - L, o), e.P(u1, zb - L, o)
    C, D = e.P(u1, zb, o), e.P(u0, za, o)
    mb.quad(A, B, C, D, mat, uv=[(a0, 0), (a0 + w, 0), (a0 + w, 1), (a0, 1)])


def _insert(mb, e, rect, op, spec):
    u0, u1, z0, z1 = rect
    rv = spec.get("reveal", 0.1)
    o = -rv + 0.005
    k = op["kind"]
    if k == "window":
        bk.alu_window(mb, e, u0, u1, z0, z1, op.get("layout", [(1, [(1, "fixed")])]), o, curtain=op.get("curtain"),
                      glass_mat="glass_obscure" if op.get("obscure") else "glass", interior=not op.get("obscure"))
        if op.get("sill", True):
            e.box(mb, u0 - 0.04, u1 + 0.04, z0 - 0.04, z0, -rv, 0.04, op.get("sill_mat", "sill_paint"))
            _decal(mb, e, u0 + 0.05, u1 - 0.05, max(0.05, z0 - 0.9), z0 - 0.04)
    elif k == "bay":
        bk.splayed_bay(mb, e, u0, u1, z0, z1, op.get("proj", 0.42))
        _decal(mb, e, u0 + 0.1, u1 - 0.1, max(0.05, z0 - 1.0), z0 - 0.05)
    elif k == "slider":
        bk.ranch_slider(mb, e, u0, u1, z0, z1, o, panels=op.get("panels", 2), slide_side=op.get("slide", "right"),
                        curtain=op.get("curtain"))
    elif k == "door":
        bk.entry_door(mb, e, u0, u1, z0, z1, o, style=op.get("style", "lites"), sidelight=op.get("sidelight", 0.0))
    elif k == "alu_door":
        bk.alu_door(mb, e, u0, u1, z0, z1, o, rail_z=op.get("rail_z"))
    elif k == "garage":
        bk.garage_door_tilt(mb, e, u0, u1, z0, z1, o + 0.03, ribs=op.get("ribs", "horizontal"))
    elif k == "roller":
        bk.roller_door(mb, e, u0, u1, z0, z1, o + 0.03)
    for hb in op.get("head_board", []):
        e.box(mb, u0 - hb[0], u1 + hb[0], z1, z1 + hb[1], 0.0, hb[2], hb[3])


def _extra(mb, x, spec, roof, walls):
    k = x["kind"]
    rs = spec["roof"]
    if k == "aerial":
        zr = roof.z_top(x["x"], x["y"])
        bk.tv_aerial(mb, x["x"], x["y"], zr, x.get("h", 1.6), math.radians(x.get("yaw", 0.0)))
    elif k == "chimney":
        zr = roof.z_top(x["x"], x["y"])
        bk.chimney_brick(mb, x["x"], x["y"], x.get("w", 0.6), x.get("d", 0.45), x.get("z0", 1.0), zr + x.get("above", 0.9))
    elif k == "flue":
        zr = roof.z_top(x["x"], x["y"])
        bk.flue(mb, x["x"], x["y"], zr, zr + x.get("h", 1.2))
    elif k == "downpipe":
        e = bk.Edge(walls[x["edge"]], walls[(x["edge"] + 1) % len(walls)])
        px, py = e.xy(x["u"])
        eo = x.get("eave_out", rs.get("overhang", 0.45))
        zt = roof.z_top(*e.xy(x["u"], eo - 0.05)) - 0.15
        bk.downpipe(mb, px, py, zt, 0.0, e.n, eave_out=eo)
        _decal(mb, e, x["u"] - 0.18, x["u"] + 0.18, 0.0, 0.6)
    elif k == "slab":
        mb.prism(x["poly"], x.get("z0", -0.2), x["z1"], x.get("mat", "concrete"))
    elif k == "letterbox":
        X, Y, H = x["x"], x["y"], x.get("h", 1.0)
        mb.box((X, Y, H / 2), (0.05, 0.05, H), "letterbox")
        mb.box((X, Y, H + 0.12), (0.3, 0.22, 0.24), "letterbox")
        a, b, c = H + 0.24, H + 0.36, 0.11
        mb.poly([(X - 0.15, Y - c, a), (X + 0.15, Y - c, a), (X, Y - c, b)], "letterbox")
        mb.poly([(X + 0.15, Y + c, a), (X - 0.15, Y + c, a), (X, Y + c, b)], "letterbox")
        mb.poly([(X + 0.15, Y - c, a), (X + 0.15, Y + c, a), (X, Y + c, b), (X, Y - c, b)], "letterbox")
        mb.poly([(X, Y - c, b), (X, Y + c, b), (X - 0.15, Y + c, a), (X - 0.15, Y - c, a)], "letterbox")
    elif k == "meter":
        e = bk.Edge(walls[x["edge"]], walls[(x["edge"] + 1) % len(walls)])
        e.box(mb, x["u"] - 0.22, x["u"] + 0.22, 1.1, 1.75, 0.0, 0.16, "meter")
    elif k == "heatpump":
        e = bk.Edge(walls[x["edge"]], walls[(x["edge"] + 1) % len(walls)])
        u = x["u"]
        e.box(mb, u - 0.42, u + 0.42, 0.1, 0.75, 0.05, 0.36, "heatpump")
        e.box(mb, u - 0.38, u + 0.1, 0.17, 0.68, 0.36, 0.365, "grille")
    elif k == "gully":
        # gully trap: concrete surround with a grate at ground, waste pipes from the wall dropping into it
        e = bk.Edge(walls[x["edge"]], walls[(x["edge"] + 1) % len(walls)])
        u = x["u"]
        e.box(mb, u - 0.2, u + 0.2, -0.05, 0.08, 0.15, 0.55, "gully")
        e.box(mb, u - 0.12, u + 0.12, 0.08, 0.085, 0.23, 0.47, "grille")
        for du, zp in ((-0.06, x.get("z_pipe", 0.6)), (0.07, x.get("z_pipe2", 0.45))):
            px, py = e.xy(u + du, 0.0)
            qx, qy = e.xy(u + du, 0.35)
            mb.tube([(px, py, zp), (qx, qy, zp), (qx, qy, 0.12)], 0.025, "pvc_grey", seg=8)
    elif k == "clothesline":
        # wall-mounted fold-down clothesline (two arms, lines between), common at the back of NZ houses
        e = bk.Edge(walls[x["edge"]], walls[(x["edge"] + 1) % len(walls)])
        u0, u1, z = x["u"] - x.get("w", 2.4) / 2, x["u"] + x.get("w", 2.4) / 2, x.get("z", 1.8)
        out = x.get("out", 1.6)
        for uu in (u0, u1):
            e.box(mb, uu - 0.04, uu + 0.04, z - 0.15, z + 0.05, 0.0, 0.06, "steel_galv")
            p0, p1 = e.P(uu, z, 0.05), e.P(uu, z - 0.25, out)
            mb.tube([p0, p1], 0.018, "steel_galv", seg=6)
        for k2 in range(6):
            t = (k2 + 1) / 7
            a, b = e.P(u0, z - 0.25 * t, out * t), e.P(u1, z - 0.25 * t, out * t)
            mb.tube([a, b], 0.003, "line", seg=4)
    elif k == "deck":
        poly = x["poly"]
        zt = x.get("z", spec.get("floor_z", 0.3) - 0.03)
        mb.prism(poly, zt - 0.15, zt, "deck")
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        for px in (min(xs) + 0.15, max(xs) - 0.15):
            for py in (min(ys) + 0.15, max(ys) - 0.15):
                mb.box((px, py, (zt - 0.15) / 2), (0.125, 0.125, max(0.05, zt - 0.15)), "deck")
    elif k == "steps":
        e = bk.Edge(walls[x["edge"]], walls[(x["edge"] + 1) % len(walls)])
        n_ = x.get("n", 2)
        rise = (x.get("z_top", spec.get("floor_z", 0.3)) - x.get("z_bot", 0.0)) / n_
        for j in range(n_):
            zt = x.get("z_bot", 0.0) + rise * (n_ - j)
            e.box(mb, x["u"] - x.get("w", 1.2) / 2, x["u"] + x.get("w", 1.2) / 2, -0.1, zt, x.get("o0", 0.0) + j * 0.3,
                  x.get("o0", 0.0) + (j + 1) * 0.3, x.get("mat", "concrete"))
    elif k == "tap":
        e = bk.Edge(walls[x["edge"]], walls[(x["edge"] + 1) % len(walls)])
        e.box(mb, x["u"] - 0.03, x["u"] + 0.03, 0.55, 0.62, 0.0, 0.08, "steel_galv")
    elif k == "box":
        mb.box(x["c"], x["s"], x["mat"], math.radians(x.get("rot", 0.0)))
