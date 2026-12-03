"""PAK'nSAVE Queenstown, 302 Hawthorne Drive, Five Mile (LINZ outline 4679045).

Evidence
- Footprint: LINZ/QLDC outline, 85.7 x 54.7 m with a rounded south corner; the car park is on the NW side.
- LiDAR (2021) nDSM: a 9.4-9.9 m band 6-8 m deep along the whole NW edge e9 (v9->v10, 35.6 m): the
  entrance block; elsewhere walls 7.0-8.4 m; a low-pitch dual-pitch roof with its ridge (10.3-10.4 m)
  along the long axis (bearing ~46 deg). Ground: game terrain falls 1.1 m from NE to SW.
- Photo paknsave_01 (Commons, from the car park looking SE with the Remarkables behind): entrance block
  clad in dark bronze vertical long-run steel with a large yellow sign panel (black-ruled border, black
  "PAK'nSAVE" lettering) high in the middle, two rows of glazing below (shopfront and clerestory, thin
  aluminium mullions), floodlights on arms above the sign; long lower bronze-clad wings either side.
"""
import math

DOC = __doc__
FLOOR = 1.05


def materials(K):
    K.material("bronze_clad", base=(0.30, 0.22, 0.15), tex="ribbed", rough=0.5, metal=0.55, nstr=1.0)
    K.material("grey_clad", base=(0.36, 0.37, 0.37), tex="ribbed", rough=0.5, metal=0.55, nstr=1.0)
    K.material("sign_yellow", base=(1.0, 0.74, 0.0), rough=0.5)
    K.material("sign_black", base=(0.02, 0.02, 0.02), rough=0.4)
    K.material("alu", base=(0.55, 0.56, 0.57), rough=0.35, metal=0.9)
    K.material("glass", base=(0.35, 0.40, 0.42), glass=True)
    K.material("interior", base=(0.16, 0.16, 0.16), rough=0.9)
    K.material("interior_ceiling", base=(0.8, 0.8, 0.8), rough=0.9, emission=((1.0, 1.0, 0.97), 0.4))
    K.material("roof_iron", base=(0.48, 0.50, 0.50), tex="ribbed", rough=0.45, metal=0.7)
    K.material("concrete_base", base=(0.45, 0.45, 0.44), tex="concrete", rough=0.85)
    K.material("roller_door", base=(0.50, 0.51, 0.52), tex="ribbed", tile=0.8, rough=0.5, metal=0.6)
    K.material("solar", base=(0.02, 0.03, 0.06), rough=0.15, metal=0.3)
    K.material("plant", base=(0.70, 0.71, 0.70), rough=0.5, metal=0.5)
    K.material("alu_light", base=(0.72, 0.73, 0.74), rough=0.35, metal=0.8)
    K.material("door_glass", base=(0.04, 0.05, 0.055), rough=0.05, spec=0.9)
    K.material("trolley", base=(0.55, 0.56, 0.58), rough=0.4, metal=0.8)
    K.material("downpipe", base=(0.18, 0.15, 0.12), rough=0.5, metal=0.5)


def curtain_wall(K, mb, e, u0, u1, z0, z1, rows, pitch=1.6, depth=0.12):
    """Aluminium curtain wall: glass set `depth` back, mullions on a pitch, transoms at the given z."""
    o = -depth
    e.quad(mb, u0, u1, z0, z1, o, "glass")
    n = max(1, int(round((u1 - u0) / pitch)))
    for k in range(n + 1):
        u = u0 + k * (u1 - u0) / n
        e.box(mb, u - 0.04, u + 0.04, z0, z1, o - 0.02, 0.06, "alu")
    for z in [z0] + rows + [z1]:
        e.box(mb, u0, u1, z - 0.05, z + 0.05, o - 0.02, 0.07, "alu")
    # store interior: bright ceiling and a back wall 6 m in
    b = o - 6.0
    e.quad(mb, u0, u1, z0 - 0.2, z1 + 0.6, b, "interior")
    mb.quad(e.P(u0, z1 + 0.6, b), e.P(u1, z1 + 0.6, b), e.P(u1, z1 + 0.6, o - 0.05), e.P(u0, z1 + 0.6, o - 0.05),
            "interior_ceiling")


def build(K, S):
    materials(K)
    mb = K.MB()
    P = [tuple(p) for p in S["footprints"][0]["poly"]]
    n = len(P)
    E = [K.Edge(P[i], P[(i + 1) % n]) for i in range(n)]
    zb = -0.6
    WALL = FLOOR + 7.2
    # ------------------------------------------------------------- perimeter walls (bronze long-run)
    for i, e in enumerate(E):
        if e.L < 0.05:
            continue
        ops = []
        if i == 9:
            continue  # entrance block handled below
        if i == 11:   # SW part of the car-park face: glazed band under the canopy
            curtain_wall(K, mb, e, 0.6, 26.0, FLOOR, FLOOR + 3.0, [], pitch=1.6)
            ops.append((0.6, 26.0, FLOOR, FLOOR + 3.0))
        if i == 1:    # SE service face: roller doors and a dock
            for uc in (14.0, 22.0, 60.0):
                K.door(mb, e, uc - 2.0, uc + 2.0, FLOOR - 0.6, FLOOR + 4.2, reveal=0.15, leaves=1, glass_top=0.0,
                       panel_mat="roller_door")
                ops.append((uc - 2.0, uc + 2.0, FLOOR - 0.6, FLOOR + 4.2))
        K.wall(mb, e, zb, FLOOR + 0.25, [], "concrete_base")
        K.wall(mb, e, FLOOR + 0.25, WALL, [(a, b, max(c, FLOOR + 0.25), d) for (a, b, c, d) in ops], "bronze_clad", reveal=0.15)
        e.box(mb, 0.0, e.L, WALL, WALL + 0.25, -0.05, 0.08, "bronze_clad")   # parapet flashing
        if e.L > 10 and i != 11:
            e.box(mb, 0.0, e.L, FLOOR + 0.25, FLOOR + 1.2, 0.0, 0.05, "concrete_base")      # precast base panels
            for k in range(1, int(e.L / 12.0) + 1):                                        # downpipes
                u = k * e.L / (int(e.L / 12.0) + 1)
                e.box(mb, u - 0.06, u + 0.06, FLOOR - 0.2, WALL, 0.05, 0.17, "downpipe")
        if i == 12:   # Hawthorne Drive face (seen from the road): brand panel near the car-park corner, a fire door
            e.box(mb, 4.0, 18.0, FLOOR + 4.6, FLOOR + 6.9, 0.0, 0.15, "sign_yellow")
            K.text_on(mb, e, "PAK'nSAVE", 11.0, FLOOR + 5.05, 1.7, "sign_black", font="sans_narrow_bold", o=0.15,
                      extrude=0.02, width=12.0)
            K.door(mb, e, 30.0, 31.8, FLOOR, FLOOR + 2.3, reveal=0.1, leaves=2, glass_top=0.0, panel_mat="grey_clad")
        if i == 1:    # loading dock: concrete apron, dock levellers and bumpers under the roller doors
            for uc in (14.0, 22.0):
                e.box(mb, uc - 2.4, uc + 2.4, FLOOR - 1.2, FLOOR - 0.05, 0.0, 3.0, "concrete_base")
                e.box(mb, uc - 2.3, uc + 2.3, FLOOR + 4.3, FLOOR + 4.45, 0.0, 1.6, "grey_clad")
                for uu in (uc - 1.6, uc + 1.6):
                    e.box(mb, uu - 0.15, uu + 0.15, FLOOR - 0.9, FLOOR - 0.1, 0.0, 0.2, "sign_black")
    # ------------------------------------------------------------- entrance block on e9 (NW, 35.6 m), 8 m deep
    e = E[9]
    depth = 8.0
    ZT = FLOOR + 8.9
    K.wall(mb, e, zb, FLOOR + 0.1, [], "concrete_base")
    lo = (0.5, e.L - 0.5, FLOOR + 0.1, FLOOR + 3.1)     # shopfront band: wide bays, entrance doors
    hi = (0.5, e.L - 0.5, FLOOR + 3.8, FLOOR + 5.5)     # clerestory band: narrow panes
    K.wall(mb, e, FLOOR + 0.1, ZT, [lo, hi], "bronze_clad", reveal=0.12)
    curtain_wall(K, mb, e, lo[0], lo[1], lo[2], lo[3], [FLOOR + 2.55], pitch=3.1)
    curtain_wall(K, mb, e, hi[0], hi[1], hi[2], hi[3], [], pitch=1.55)
    e.box(mb, 0.3, e.L - 0.3, FLOOR + 3.1, FLOOR + 3.8, 0.0, 0.10, "alu_light")          # spandrel between the bands
    e.box(mb, 0.3, e.L - 0.3, FLOOR + 5.5, FLOOR + 5.7, 0.0, 0.35, "alu")
    # automatic sliding entrance doors (two sets) under a projecting entry canopy, trolley bay beside them
    for dc in (e.L * 0.5 - 4.0, e.L * 0.5 + 4.0):
        e.box(mb, dc - 1.6, dc + 1.6, FLOOR + 0.1, FLOOR + 2.45, -0.02, 0.02, "door_glass")
        e.box(mb, dc - 0.04, dc + 0.04, FLOOR + 0.1, FLOOR + 2.45, 0.0, 0.08, "alu")
        e.box(mb, dc - 1.7, dc + 1.7, FLOOR + 2.45, FLOOR + 2.7, 0.0, 0.25, "alu")
    ec0, ec1 = e.L * 0.5 - 7.0, e.L * 0.5 + 7.0
    e.box(mb, ec0, ec1, FLOOR + 3.15, FLOOR + 3.45, 0.0, 3.6, "grey_clad")                 # entry canopy
    e.box(mb, ec0, ec1, FLOOR + 3.0, FLOOR + 3.45, 3.45, 3.6, "sign_yellow")               # yellow canopy fascia
    for uu in (ec0 + 0.3, ec1 - 0.3):
        e.box(mb, uu - 0.12, uu + 0.12, FLOOR, FLOOR + 3.15, 3.2, 3.44, "alu")
    tb0, tb1 = 1.5, 7.5                                                                      # trolley bay
    e.box(mb, tb0, tb1, FLOOR + 2.6, FLOOR + 2.75, 0.0, 4.0, "grey_clad")
    for uu in (tb0 + 0.15, tb1 - 0.15):
        e.box(mb, uu - 0.06, uu + 0.06, FLOOR, FLOOR + 2.6, 3.7, 3.82, "alu")
    for k in range(5):
        ul = tb0 + 0.8 + k * 1.2
        e.box(mb, ul - 0.03, ul + 0.03, FLOOR, FLOOR + 1.0, 0.4, 3.6, "alu")              # trolley rails
    for k in range(4):                                                                       # parked trolleys
        ul = tb0 + 1.4 + k * 1.2
        e.box(mb, ul - 0.28, ul + 0.28, FLOOR + 0.25, FLOOR + 1.0, 0.5, 3.3, "trolley")
    # side returns and back of the block above the main roof
    side0 = K.Edge(e.xy(0.0, -depth), e.xy(0.0, 0.0))
    side1 = K.Edge(e.xy(e.L, 0.0), e.xy(e.L, -depth))
    back = K.Edge(e.xy(e.L, -depth), e.xy(0.0, -depth))
    for s in (side0, side1, back):
        K.wall(mb, s, FLOOR + 6.0, ZT, [], "bronze_clad")
    mb.poly([e.P(0, ZT, 0), e.P(e.L, ZT, 0), e.P(e.L, ZT, -depth), e.P(0, ZT, -depth)][::-1], "roof_iron")
    e.box(mb, -0.1, e.L + 0.1, ZT, ZT + 0.2, -depth, 0.12, "bronze_clad")
    # sign: yellow panel with black rule and lettering
    uc, sw, z0, z1 = e.L / 2, 17.9, FLOOR + 5.7, FLOOR + 8.85
    e.box(mb, uc - sw / 2, uc + sw / 2, z0, z1, 0.0, 0.18, "sign_yellow")
    bw, bh = 12.4, 2.3
    zc = (z0 + z1) / 2
    for (a, b, c, d) in ((uc - bw / 2, uc + bw / 2, zc + bh / 2 - 0.2, zc + bh / 2),
                         (uc - bw / 2, uc + bw / 2, zc - bh / 2, zc - bh / 2 + 0.2),
                         (uc - bw / 2, uc - bw / 2 + 0.2, zc - bh / 2, zc + bh / 2),
                         (uc + bw / 2 - 0.2, uc + bw / 2, zc - bh / 2, zc + bh / 2)):
        e.box(mb, a, b, c, d, 0.18, 0.21, "sign_black")
    # (border bars 0.12 thick; thicken)
    K.text_on(mb, e, "PAK'nSAVE", uc, zc - 0.82, 2.35, "sign_black", font="sans_narrow_bold", o=0.18, extrude=0.02, width=11.4,
              spacing=1.05)
    # floodlights on arms above the sign
    for du in (-5.0, 0.0, 5.0):
        e.box(mb, uc + du - 0.03, uc + du + 0.03, z1 + 0.05, z1 + 0.12, 0.1, 0.9, "alu")
        e.box(mb, uc + du - 0.18, uc + du + 0.18, z1 + 0.0, z1 + 0.12, 0.85, 1.05, "alu")
    # ------------------------------------------------------------- car-park canopy in front of the SW wing (e11; right of the photo)
    for i in (11,):
        e = E[i]
        d = 6.5
        zc0 = FLOOR + 3.6
        e.box(mb, 0.0, e.L, zc0, zc0 + 0.12, 0.0, d, "grey_clad")                 # roof sheet
        e.box(mb, 0.0, e.L, zc0 - 0.25, zc0 + 0.45, d - 0.15, d, "grey_clad")      # fascia
        nposts = max(2, int(e.L / 6.0) + 1)
        for k in range(nposts):
            u = 0.2 + k * (e.L - 0.4) / (nposts - 1)
            e.box(mb, u - 0.1, u + 0.1, FLOOR, zc0, d - 0.45, d - 0.25, "alu")
            e.box(mb, u - 0.08, u + 0.08, zc0 + 0.45, zc0 + 0.9, d - 0.3, d - 0.1, "grey_clad")
    # ------------------------------------------------------------- roof: low dual pitch, ridge along the long axis
    import sys
    sys.path.insert(0, "/home/buzzkill/Projects/nz-drive/scripts")
    from nzbld import roof as R
    inner = R.offset_polygon(P, -0.3)
    rf = R.planar_roof(inner, FLOOR + 7.0, 5.2, 0.0, "gable", 45.8)
    for f in rf.faces:
        mb.poly([tuple(p) for p in f["pts"]], "roof_iron")
    # rooftop: solar arrays and plant
    cx = sum(p[0] for p in P) / n
    cy = sum(p[1] for p in P) / n
    br = math.radians(45.8)
    ax = (math.sin(br), math.cos(br))
    ac = (-ax[1], ax[0])
    for r in range(-3, 4):
        for c in (-1, 1):
            off = c * 9.0
            px = cx + ac[0] * off + ax[0] * r * 6.0
            py = cy + ac[1] * off + ax[1] * r * 6.0
            z = rf.z_top(px, py)
            if z is not None:
                mb.box((px, py, z + 0.25), (2.0, 4.6, 0.12), "solar", rz=math.atan2(ax[1], ax[0]) + math.pi / 2)
    for k in range(7):   # rooftop plant: condensers and AHUs along the lower roof slope, refrigeration racks
        px = cx + ax[0] * (k * 7 - 21) + ac[0] * 17
        py = cy + ax[1] * (k * 7 - 21) + ac[1] * 17
        z = rf.z_top(px, py)
        if z is not None:
            mb.box((px, py, z + 0.75), (3.2, 1.8, 1.5), "plant", rz=math.atan2(ax[1], ax[0]))
            mb.box((px + ac[0] * 1.6, py + ac[1] * 1.6, z + 0.2), (3.6, 0.3, 0.4), "alu", rz=math.atan2(ax[1], ax[0]))
    for k in range(3):
        px = cx + ax[0] * (k * 9 - 9) - ac[0] * 19
        py = cy + ax[1] * (k * 9 - 9) - ac[1] * 19
        z = rf.z_top(px, py)
        if z is not None:
            mb.box((px, py, z + 1.0), (4.5, 2.4, 2.0), "plant", rz=math.atan2(ax[1], ax[0]))
    return mb
