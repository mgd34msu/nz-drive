"""Eichardt's Private Hotel, 1 Marine Parade, Queenstown (LINZ outline 4726060).

Evidence
- Footprint: LINZ/QLDC outline (7 vertices). e1 = v1->v2 is the Queenstown Mall face (20.9 m, faces NW),
  e2 = v2->v3 the Marine Parade face (32.4 m, faces SW, lake side); v3-v4-v5 a 4.7 m set-back at the south end.
- Heights: LiDAR (2021) top 9.46 m, eave 7.67 m; nDSM 8.2-9.3 m over the front wings. Photo
  queenstown_centre_11 (camera recovered from the two vanishing points: f = 1546 px, 13.7 m from the west
  corner): pedestal tops 9.37 m, cornice top 8.4 m, first-floor string course 4.0 m, upper sills 4.85 m,
  heads 7.05 m, frieze lettering 7.35-7.85 m.
- Composition (photos queenstown_centre_05, _11): two storeys of white-painted channelled render; quoined
  corner pier; bracketed (modillion) cornice; balustraded parapet between pedestals with urn finials;
  "EICHARDT'S PRIVATE HOTEL." in black serif capitals on the frieze of both street faces; a segmental
  pediment with a shell over the middle of the Marine Parade parapet; a cast-iron lace balcony on brackets
  over the first 10 m of Marine Parade and a small one on the south set-back; a Tuscan portico with a
  balustraded balcony part-way along the Mall face with a lantern on a scroll bracket; shopfront with an
  entablature fascia at the Mall corner; dark green joinery; flagpole on the roof.
"""
import math

DOC = __doc__

WALL_TOP = 8.40
CORNICE_Z0 = 7.86
ARCH_Z = 7.08
FLOOR1 = 4.0
SILL_UP, HEAD_UP = 4.85, 7.02


def materials(K):
    K.material("eich_wall", base=(0.80, 0.795, 0.765), tex="plaster", tile=3.0, rough=0.8, nstr=0.3, grime=0.22, base_grime=0.14, use_diff=False)
    K.material("eich_quoin", base=(0.575, 0.57, 0.545), tex="ashlar", rough=0.8, nstr=1.0, grime=0.22, base_grime=0.14)
    K.material("trim", base=(0.86, 0.855, 0.82), rough=0.6, grime=0.22, base_grime=0.08)
    K.material("plinth", base=(0.62, 0.62, 0.60), tex="plaster", tile=2.0, rough=0.75, nstr=0.3, grime=0.2, base_grime=0.25)
    K.material("column_stone", base=(0.55, 0.55, 0.52), tex="plaster", tile=2.0, rough=0.7, nstr=0.3)
    K.material("joinery", base=(0.02, 0.05, 0.035), rough=0.4, spec=0.5)
    K.material("door", base=(0.02, 0.05, 0.035), rough=0.35, spec=0.5, coat=0.3)
    K.material("iron", base=(0.04, 0.06, 0.05), rough=0.5, metal=0.4)
    K.material("lettering", base=(0.025, 0.025, 0.03), rough=0.45)
    K.material("glass", base=(0.55, 0.60, 0.60), glass=True, transmission=0.55, spec=0.9)
    K.material("interior", base=(0.07, 0.065, 0.06), rough=0.9)
    K.material("interior_ceiling", base=(0.75, 0.72, 0.66), rough=0.9, emission=((1.0, 0.92, 0.78), 0.08))
    K.material("roof_iron", base=(0.38, 0.40, 0.40), tex="corrugated", rough=0.55, metal=0.6)
    K.material("flagpole", base=(0.85, 0.85, 0.85), rough=0.35)
    K.material("niche", base=(0.55, 0.55, 0.53), rough=0.8)
    K.material("lantern_glass", base=(0.9, 0.85, 0.7), rough=0.1, emission=((1.0, 0.85, 0.6), 0.0))
    K.lace_material("lace", (0.05, 0.08, 0.065))


def quoins(K, mb, e, u_corner_at_start, z0, z1, long=1.45, short=1.05, course=0.45, depth=0.045, phase=0):
    """Alternating long/short blocks at one end of an edge (start if u_corner_at_start else end)."""
    k = phase
    z = z0
    while z + course <= z1 + 1e-6:
        w = long if k % 2 == 0 else short
        if u_corner_at_start:
            e.box(mb, 0.0, w - 0.012, z + 0.012, z + course - 0.012, 0.0, depth, "eich_quoin")
        else:
            e.box(mb, e.L - w + 0.012, e.L, z + 0.012, z + course - 0.012, 0.0, depth, "eich_quoin")
        z += course
        k += 1


def upper_window(K, mb, e, uc, w=1.0, z0=SILL_UP, z1=HEAD_UP, hood="cornice"):
    u0, u1 = uc - w / 2, uc + w / 2
    K.window(mb, e, u0, u1, z0, z1, reveal=0.22, cols=1, rows=2, frame=0.075)
    K.surround(mb, e, u0, u1, z0, z1, w=0.15, d=0.06, mat="trim", sill=True, hood=hood)
    # apron panel below the sill
    e.box(mb, u0 - 0.05, u1 + 0.05, z0 - 0.55, z0 - 0.12, 0.0, 0.03, "trim")
    return (u0, u1, z0, z1)


def ground_window(K, mb, e, uc, w=1.0, z0=1.0, z1=3.2):
    u0, u1 = uc - w / 2, uc + w / 2
    K.window(mb, e, u0, u1, z0, z1, reveal=0.22, cols=1, rows=2, frame=0.075)
    K.surround(mb, e, u0, u1, z0, z1, w=0.14, d=0.05, mat="trim", sill=True, hood="cornice")
    return (u0, u1, z0, z1)


def pedestal(K, mb, e, uc, w=0.72, z0=WALL_TOP, z1=9.37, finial=True, o=0.25):
    e.box(mb, uc - w / 2, uc + w / 2, z0, z1 - 0.12, o - 0.32, o + 0.32, "trim")
    e.box(mb, uc - w / 2 - 0.06, uc + w / 2 + 0.06, z1 - 0.12, z1, o - 0.38, o + 0.38, "trim")
    if finial:
        x, y = e.xy(uc, o)
        K.finial(mb, x, y, z1, 0.95, "trim")


def parapet(K, mb, e, u0, u1, peds, finials, o=0.25, skip=()):
    """Balustrade runs between pedestals at the given u positions."""
    pts = sorted(set([u0, u1] + list(peds)))
    for i, uc in enumerate(pts):
        if uc in skip:
            continue
        pedestal(K, mb, e, uc, finial=(uc in finials), o=o, w=(1.1 if uc in (0.0, e.L) else 0.72))
    for a, b in zip(pts[:-1], pts[1:]):
        a2, b2 = a + 0.36, b - 0.36
        if b2 - a2 > 0.3:
            K.balustrade(mb, e, a2, b2, WALL_TOP, 0.86, o=o, mat="trim", spacing=0.27)


def modillions(mb, e, u0, u1, step=0.5):
    n = int((u1 - u0) / step)
    for k in range(n + 1):
        u = u0 + k * (u1 - u0) / max(n, 1)
        e.box(mb, u - 0.06, u + 0.06, 7.97, 8.14, 0.08, 0.52, "trim")


def iron_balcony(K, mb, e, u0, u1, zf, proj=1.35, posts=5):
    """Cast-iron balcony: deck, fascia, scroll brackets, posts with ball tops, lace panels, top rail."""
    e.box(mb, u0, u1, zf - 0.10, zf, 0.0, proj, "iron")
    e.box(mb, u0, u1, zf - 0.28, zf - 0.10, proj - 0.06, proj, "iron")
    n = posts
    for k in range(n):
        u = u0 + 0.08 + k * (u1 - u0 - 0.16) / (n - 1)
        e.box(mb, u - 0.05, u + 0.05, zf, zf + 1.12, proj - 0.12, proj - 0.02, "iron")
        x, y = e.xy(u, proj - 0.07)
        mb.lathe([(0.06, 0), (0.07, 0.05), (0.075, 0.1), (0.04, 0.16), (0.0, 0.17)], (x, y, zf + 1.12), "iron", seg=10)
        # bracket: a quarter-circle web under the deck
        for j in range(6):
            a0 = j / 6 * math.pi / 2
            a1 = (j + 1) / 6 * math.pi / 2
            r = 0.9
            ua, za = r * (1 - math.cos(a0)), r * (1 - math.sin(a0))
            ub, zb = r * (1 - math.cos(a1)), r * (1 - math.sin(a1))
            # curve from the wall (o=0, z=zf-0.9) out to the deck edge (o=0.9, z=zf)
            e.box(mb, u - 0.025, u + 0.025, zf - 0.1 - za - 0.04, zf - 0.1 - za + 0.04, ua, max(ub, ua + 0.05), "iron")
        e.box(mb, u - 0.025, u + 0.025, zf - 1.0, zf - 0.1, 0.0, 0.06, "iron")
    # lace panels (alpha-masked) on the three open sides and top rail
    e.quad(mb, u0 + 0.08, u1 - 0.08, zf + 0.1, zf + 1.0, proj - 0.07, "lace")
    e.quad(mb, u0 + 0.08, u1 - 0.08, zf + 0.1, zf + 1.0, proj - 0.071, "lace", flip=True)
    for uu in (u0 + 0.05, u1 - 0.05):
        P = e.P
        mb.quad(P(uu, zf + 0.1, 0.05), P(uu, zf + 0.1, proj - 0.1), P(uu, zf + 1.0, proj - 0.1), P(uu, zf + 1.0, 0.05), "lace")
        mb.quad(P(uu, zf + 1.0, 0.05), P(uu, zf + 1.0, proj - 0.1), P(uu, zf + 0.1, proj - 0.1), P(uu, zf + 0.1, 0.05), "lace")
    e.box(mb, u0, u1, zf + 1.0, zf + 1.1, proj - 0.12, proj - 0.02, "iron")
    e.box(mb, u0, u1, zf + 0.04, zf + 0.12, proj - 0.10, proj - 0.04, "iron")
    for uu in (u0 + 0.05, u1 - 0.05):
        e.box(mb, uu - 0.04, uu + 0.04, zf + 1.0, zf + 1.1, 0.0, proj - 0.02, "iron")


def portico(K, mb, e, u0, u1, proj=2.6):
    """Tuscan portico with a balustraded balcony on top."""
    zt = 3.65
    # entablature on three sides
    e.box(mb, u0 - 0.15, u1 + 0.15, zt, zt + 0.55, 0.0, proj + 0.15, "trim")
    e.box(mb, u0 - 0.25, u1 + 0.25, zt + 0.55, zt + 0.7, 0.0, proj + 0.25, "trim")
    for uc in (u0 + 0.3, u1 - 0.3):
        for oc in (proj - 0.3,):
            x, y = e.xy(uc, oc)
            K.column(mb, x, y, 0.15, zt - 0.15, 0.24, "column_stone")
        x, y = e.xy(uc, 0.3)
        e.box(mb, uc - 0.3, uc + 0.3, 0.15, zt, 0.0, 0.12, "trim")   # responding pilaster
    # column plinths
    for uc in (u0 + 0.3, u1 - 0.3):
        e.box(mb, uc - 0.38, uc + 0.38, 0.0, 0.18, proj - 0.68, proj + 0.08, "plinth")
    # balcony balustrade on top (front and two returns)
    zb = zt + 0.7
    e.box(mb, u0 - 0.25, u1 + 0.25, zb, zb + 0.08, 0.0, proj + 0.25, "trim")
    K.balustrade(mb, e, u0 - 0.1, u1 + 0.1, zb + 0.08, 0.95, o=proj + 0.05, mat="trim", spacing=0.27)
    import bl_kit as _K
    side0 = _K.Edge(e.xy(u0 - 0.05, 0.0), e.xy(u0 - 0.05, proj + 0.05))
    side1 = _K.Edge(e.xy(u1 + 0.05, proj + 0.05), e.xy(u1 + 0.05, 0.0))
    K.balustrade(mb, side0, 0.25, side0.L - 0.25, zb + 0.08, 0.95, o=0.0, mat="trim", spacing=0.27)
    K.balustrade(mb, side1, 0.25, side1.L - 0.25, zb + 0.08, 0.95, o=0.0, mat="trim", spacing=0.27)
    for uc in (u0 - 0.05, u1 + 0.05):
        x, y = e.xy(uc, proj + 0.05)
        e.box(mb, uc - 0.22, uc + 0.22, zb + 0.08, zb + 1.1, proj - 0.17, proj + 0.27, "trim")
    # ceiling of the portico
    e.box(mb, u0, u1, zt - 0.05, zt, 0.0, proj, "trim")
    # lantern on a scroll bracket at the outer front column
    x, y = e.xy(u0 - 0.6, proj + 0.4)
    lantern(K, mb, x, y, 2.4)


def lantern(K, mb, x, y, z):
    mb.lathe([(0.0, 0.0), (0.08, 0.02), (0.20, 0.12), (0.22, 0.2)], (x, y, z), "iron", seg=6)
    mb.lathe([(0.22, 0.0), (0.26, 0.55), (0.28, 0.58)], (x, y, z + 0.2), "lantern_glass", seg=6)
    mb.lathe([(0.30, 0.0), (0.32, 0.05), (0.18, 0.25), (0.05, 0.35), (0.06, 0.45), (0.0, 0.55)], (x, y, z + 0.78), "iron", seg=6)
    mb.box((x, y, z + 1.4), (0.05, 0.05, 0.5), "iron")


def aedicule(K, mb, e, pc):
    hw = 1.65
    z0, z1 = WALL_TOP, 10.25
    e.box(mb, pc - hw, pc + hw, z0, z1, -0.2, 0.40, "trim")
    # arched niche: dark recess panel + shell flutes radiating from the base centre
    zb = z0 + 0.35
    R = 0.85
    seg = 12
    for k in range(seg):
        a0, a1 = math.pi * k / seg, math.pi * (k + 1) / seg
        pts = [e.P(pc, zb, 0.405), e.P(pc + R * math.cos(a0), zb + R * math.sin(a0), 0.405),
               e.P(pc + R * math.cos(a1), zb + R * math.sin(a1), 0.405)]
        mb.poly(pts, "niche")
        um = pc + 0.55 * R * math.cos((a0 + a1) / 2)
        zm = zb + 0.55 * R * math.sin((a0 + a1) / 2)
        ang = (a0 + a1) / 2
        for j in range(4):
            r0, r1 = 0.12 + j * 0.18, 0.12 + (j + 1) * 0.18
            ua, za = pc + r0 * math.cos(ang), zb + r0 * math.sin(ang)
            ub, zz = pc + r1 * math.cos(ang), zb + r1 * math.sin(ang)
            e.box(mb, min(ua, ub) - 0.035, max(ua, ub) + 0.035, min(za, zz) - 0.035, max(za, zz) + 0.035, 0.40, 0.47 - j * 0.012, "trim")
    # arch moulding round the niche
    for k in range(seg):
        a0, a1 = math.pi * k / seg, math.pi * (k + 1) / seg
        ua, za = pc + (R + 0.08) * math.cos(a0), zb + (R + 0.08) * math.sin(a0)
        ub, zz = pc + (R + 0.08) * math.cos(a1), zb + (R + 0.08) * math.sin(a1)
        e.box(mb, min(ua, ub) - 0.06, max(ua, ub) + 0.06, min(za, zz) - 0.06, max(za, zz) + 0.06, 0.40, 0.50, "trim")
    for uc in (pc - 1.25, pc + 1.25):   # scroll consoles
        e.box(mb, uc - 0.14, uc + 0.14, z0 + 0.25, z1 - 0.1, 0.40, 0.62, "trim")
        e.box(mb, uc - 0.18, uc + 0.18, z1 - 0.35, z1 - 0.1, 0.40, 0.70, "trim")
    # entablature and triangular pediment
    e.box(mb, pc - hw - 0.15, pc + hw + 0.15, z1, z1 + 0.22, -0.25, 0.62, "trim")
    e.box(mb, pc - hw - 0.25, pc + hw + 0.25, z1 + 0.22, z1 + 0.32, -0.25, 0.75, "trim")
    zp = z1 + 0.32
    apex = zp + 0.85
    a, b2 = pc - hw - 0.25, pc + hw + 0.25
    for (oo0, oo1) in ((-0.2, 0.75),):
        F = [e.P(a, zp, oo1), e.P(b2, zp, oo1), e.P(pc, apex, oo1)]
        Bk = [e.P(a, zp, oo0), e.P(b2, zp, oo0), e.P(pc, apex, oo0)]
        mb.poly(F, "trim")
        mb.poly(list(reversed(Bk)), "trim")
        mb.quad(Bk[1], Bk[2], F[2], F[1], "trim")
        mb.quad(Bk[2], Bk[0], F[0], F[2], "trim")
    x, y = e.xy(pc, 0.3)
    K.finial(mb, x, y, apex - 0.05, 0.75, "trim")
    # quarter-round scroll wings with a roundel
    for sgn in (-1, 1):
        for k in range(8):
            a0, a1 = math.pi / 2 * k / 8, math.pi / 2 * (k + 1) / 8
            r = 0.95
            ua = pc + sgn * (hw + r - r * math.cos(a0))
            ub = pc + sgn * (hw + r - r * math.cos(a1))
            zt = z0 + r * math.sin(math.pi / 2 - a1) + 0.05
            e.box(mb, min(ua, ub), max(ua, ub), z0, zt, 0.0, 0.30, "trim")
        x, y = e.xy(pc + sgn * (hw + 0.35), 0.31)
        e.box(mb, pc + sgn * (hw + 0.35) - 0.16, pc + sgn * (hw + 0.35) + 0.16, z0 + 0.25, z0 + 0.57, 0.30, 0.36, "trim")


def build(K, S):
    materials(K)
    mb = K.MB()
    P = [tuple(p) for p in S["footprints"][0]["poly"]]
    v = P
    E = [K.Edge(v[i], v[(i + 1) % len(v)]) for i in range(len(v))]
    e0, e1, e2, e3, e4, e5, e6 = E
    zb = -0.6
    # ---------------------------------------------------------------- Mall face e1 (u from v1; corner v2 at u = L)
    L1 = e1.L

    def m(u_from_v2):
        return L1 - u_from_v2
    ops1 = []
    # upper floor windows (u from the corner: 2.5, 5.3, then behind the portico 8.6, 10.6, then 13.6, 16.8, 19.4)
    for uc in (2.5, 5.3, 14.4, 17.0, 19.5):
        ops1.append(upper_window(K, mb, e1, m(uc)))
    for uc in (9.3, 11.5):  # French doors onto the portico balcony
        u0, u1 = m(uc) - 0.6, m(uc) + 0.6
        K.door(mb, e1, u0, u1, 4.45, 7.0, reveal=0.22, leaves=2, glass_top=0.75, panel_mat="door")
        K.surround(mb, e1, u0, u1, 4.45, 7.0, w=0.15, d=0.06, mat="trim", sill=False, hood="cornice")
        ops1.append((u0, u1, 4.45, 7.0))
    # ground floor: shopfront at the corner (u 1.55-2.75 window, 3.5-4.25 door, 4.9-6.1 window)
    for (a, b) in ((1.6, 2.75), (4.95, 6.1)):
        u0, u1 = m(b), m(a)
        K.window(mb, e1, u0, u1, 0.55, 3.25, reveal=0.15, cols=1, rows=1, frame=0.08, meeting_rail=False)
        e1.box(mb, u0 - 0.05, u1 + 0.05, 0.15, 0.55, 0.0, 0.05, "trim")
        ops1.append((u0, u1, 0.55, 3.25))
    u0, u1 = m(4.25), m(3.5)
    K.door(mb, e1, u0, u1, 0.15, 3.25, reveal=0.15, leaves=1, glass_top=0.55, transom=0.6)
    ops1.append((u0, u1, 0.15, 3.25))
    for (a, b) in ((2.75, 3.5), (4.25, 4.95), (6.1, 6.85)):
        e1.box(mb, m(b), m(a), 0.15, 3.35, 0.0, 0.10, "trim")      # pilasters
    e1.box(mb, m(6.9), m(1.45), 3.35, 4.0, 0.0, 0.22, "trim")        # fascia entablature
    e1.box(mb, m(6.95), m(1.4), 3.95, 4.05, 0.0, 0.30, "trim")
    K.text_on(mb, e1, "COUNTRY ROAD", m(4.2), 3.45, 0.50, "lettering", font="sans_narrow_bold", o=0.22, extrude=0.02, width=4.6)
    # beyond the portico: hotel ground floor windows
    for uc in (14.4, 17.0, 19.5):
        ops1.append(ground_window(K, mb, e1, m(uc)))
    # portico at u 7.05-12.25 from the corner, entrance door behind it
    u0, u1 = m(10.85), m(9.95)
    K.door(mb, e1, u0 - 0.35, u1 + 0.35, 0.15, 3.3, reveal=0.2, leaves=2, glass_top=0.5, transom=0.7)
    ops1.append((u0 - 0.35, u1 + 0.35, 0.15, 3.3))
    K.wall(mb, e1, zb, WALL_TOP, ops1, "eich_wall", reveal=0.22)
    portico(K, mb, e1, m(13.0), m(7.8))
    quoins(K, mb, e1, False, 0.6, ARCH_Z - 0.05)
    # ---------------------------------------------------------------- Marine Parade face e2 (u from the corner v2)
    ops2 = []
    up2 = (1.55, 5.5, 9.3, 13.05, 16.9, 20.9, 25.0, 29.1)
    for uc in up2:
        if uc in (5.5,):
            u0, u1 = uc - 0.55, uc + 0.55
            K.door(mb, e2, u0, u1, 4.15, 7.0, reveal=0.22, leaves=2, glass_top=0.75)
            K.surround(mb, e2, u0, u1, 4.15, 7.0, w=0.15, d=0.06, mat="trim", sill=False, hood="cornice")
            ops2.append((u0, u1, 4.15, 7.0))
        else:
            ops2.append(upper_window(K, mb, e2, uc))
    # ground floor: shop window near the corner, painted sign, door under the balcony, then sash windows
    # shop window beside the corner pier: deep reveal, low stallriser, tall single pane with a transom
    K.window(mb, e2, 0.95, 2.25, 0.6, 3.35, reveal=0.25, cols=1, rows=2, frame=0.08, meeting_rail=False)
    e2.box(mb, 0.9, 2.3, 3.35 - 0.62, 3.35 - 0.55, -0.22, -0.18, "joinery")
    ops2.append((0.95, 2.25, 0.6, 3.35))
    # narrow side door under the balcony with fanlight
    K.door(mb, e2, 5.05, 5.95, 0.15, 3.15, reveal=0.22, leaves=1, glass_top=0.0, transom=0.55)
    K.surround(mb, e2, 5.05, 5.95, 0.15, 3.15, w=0.14, d=0.05, mat="trim", sill=False, hood="cornice")
    ops2.append((5.05, 5.95, 0.15, 3.15))
    for uc in (9.3, 13.05, 20.9, 25.0, 29.1):
        ops2.append(ground_window(K, mb, e2, uc))
    K.door(mb, e2, 16.35, 17.45, 0.15, 3.3, reveal=0.22, leaves=2, glass_top=0.5, transom=0.65)
    K.surround(mb, e2, 16.35, 17.45, 0.15, 3.3, w=0.16, d=0.06, mat="trim", sill=False, hood="pediment")
    ops2.append((16.35, 17.45, 0.15, 3.3))
    K.text_on(mb, e2, "COUNTRY ROAD", 3.65, 2.25, 0.40, "lettering", font="sans_narrow_bold", o=0.0, extrude=0.02, width=3.2)
    K.wall(mb, e2, zb, WALL_TOP, ops2, "eich_wall", reveal=0.22)
    quoins(K, mb, e2, True, 0.6, ARCH_Z - 0.05, long=0.95, short=0.5, phase=1)
    iron_balcony(K, mb, e2, 0.35, 9.9, FLOOR1 + 0.05, proj=1.4, posts=5)
    # ---------------------------------------------------------------- south set-back e3, e4 and the rear e5, e6, e0
    ops3 = [upper_window(K, mb, e3, e3.L / 2), ground_window(K, mb, e3, e3.L / 2)]
    K.wall(mb, e3, zb, WALL_TOP, ops3, "eich_wall", reveal=0.22)
    ops4 = []
    u0, u1 = e4.L / 2 - 0.55, e4.L / 2 + 0.55
    K.door(mb, e4, u0, u1, 4.15, 7.0, reveal=0.22, leaves=2, glass_top=0.75)
    ops4.append((u0, u1, 4.15, 7.0))
    ops4.append(ground_window(K, mb, e4, e4.L / 2))
    K.wall(mb, e4, zb, WALL_TOP, ops4, "eich_wall", reveal=0.22)
    iron_balcony(K, mb, e4, 0.3, e4.L - 0.3, FLOOR1 + 0.05, proj=1.1, posts=3)
    for e in (e5, e0):
        ops = []
        n = max(1, int(e.L / 3.6))
        for k in range(n):
            uc = (k + 0.5) * e.L / n
            for (z0, z1) in ((1.0, 3.0), (SILL_UP, HEAD_UP)):
                K.window(mb, e, uc - 0.5, uc + 0.5, z0, z1, reveal=0.18, cols=1, rows=2)
                ops.append((uc - 0.5, uc + 0.5, z0, z1))
        K.wall(mb, e, zb, WALL_TOP, ops, "eich_wall", reveal=0.18)
    K.wall(mb, e6, zb, WALL_TOP, [], "eich_wall")
    # ---------------------------------------------------------------- horizontal mouldings (closed sweeps)
    K_plinth = [(0.0, zb), (0.06, zb), (0.06, 0.52), (0.03, 0.58), (0.0, 0.6)]
    mb.sweep(P, K_plinth, "plinth", closed=True)
    string = [(0.0, FLOOR1 - 0.06), (0.05, FLOOR1 - 0.06), (0.10, FLOOR1 + 0.02), (0.10, FLOOR1 + 0.12), (0.0, FLOOR1 + 0.16)]
    mb.sweep(P, string, "trim", closed=True)
    arch = [(0.0, ARCH_Z), (0.07, ARCH_Z), (0.07, ARCH_Z + 0.18), (0.10, ARCH_Z + 0.22), (0.10, ARCH_Z + 0.28), (0.0, ARCH_Z + 0.30)]
    mb.sweep(P, arch, "trim", closed=True)
    cornice = [(0.0, CORNICE_Z0), (0.08, CORNICE_Z0), (0.08, 7.95), (0.12, 7.97), (0.56, 8.14), (0.56, 8.20), (0.64, 8.27),
               (0.64, 8.34), (0.60, 8.40), (0.0, 8.40)]
    mb.sweep(P, cornice, "trim", closed=True)
    for e in (e1, e2, e3, e4):
        modillions(mb, e, 0.25, e.L - 0.25)
    # frieze lettering
    K.text_on(mb, e1, "EICHARDT'S  PRIVATE  HOTEL.", m(9.6), 7.36, 0.80, "lettering", font="serif_heavy", o=0.0, width=13.5, spacing=1.15)
    K.text_on(mb, e2, "EICHARDT'S  PRIVATE  HOTEL.", 16.9, 7.36, 0.80, "lettering", font="serif_heavy", o=0.0, width=14.5, spacing=1.15)
    # ---------------------------------------------------------------- parapets
    parapet(K, mb, e1, 0.0, L1, [m(4.3), m(7.8), m(13.0), m(15.8), m(18.2)], [L1, m(7.8), m(13.0), 0.0])
    parapet(K, mb, e2, 0.0, e2.L, [2.8, 7.2, 11.4, 14.4, 19.4, 22.9, 27.0], [11.4, e2.L], skip=(0.0,))
    parapet(K, mb, e3, 0.0, e3.L, [], [])
    parapet(K, mb, e4, 0.0, e4.L, [], [e4.L])
    for e in (e5, e6, e0):
        e.box(mb, 0.0, e.L, WALL_TOP, 9.0, -0.25, 0.05, "trim")
    # pedimented aedicule over the Marine Parade parapet (photo eichardts_03): a block with an arched niche
    # holding a scallop shell between two scroll consoles, an entablature, a triangular pediment with a finial
    # at the apex, and quarter-round scroll wings either side
    aedicule(K, mb, e2, 16.9)
    # ---------------------------------------------------------------- roof (hidden hip behind the parapet) and flagpole
    roof(K, mb, P)
    x, y = e1.xy(m(8.0), -2.5)
    mb.lathe([(0.09, 0.0), (0.07, 7.5), (0.05, 7.6), (0.09, 7.65), (0.0, 7.8)], (x, y, 8.2), "flagpole", seg=10)
    return mb


def roof(K, mb, P):
    import sys
    sys.path.insert(0, "/home/buzzkill/Projects/nz-drive/scripts")
    from nzbld import roof as R
    inner = R.offset_polygon(P, -0.35)
    rf = R.skeleton_roof(inner, 8.15, 9.0, 0.0)
    if rf is None:
        mb.poly([(x, y, 8.3) for x, y in inner], "roof_iron")
        return
    for f in rf.faces:
        mb.poly([tuple(p) for p in f["pts"]], "roof_iron")
