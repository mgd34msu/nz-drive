"""Shotover St / Camp St corner (streetscape landmark). First building: 25 Shotover St (LINZ 4735622).

Evidence: queenstown_centre_02 and _01 (camera on Shotover St looking SW; matched by projecting the footprints:
the grey two-storey block on the west corner is 4735622). Its main face is the Camp St face (edge 6, 21 m),
the Shotover St face (edge 3, 14.5 m) is seen edge-on, the corner between them is notched back (edges 4, 5).
LiDAR (2021): eave 9.0 m, ridge 11.6 m above the low (Shotover) corner; the ground rises 3.7 m up Camp St.
Photo: shopfront ground floor of light grey panels and glazing; a charcoal band with a thin red stripe at
first-floor level carrying the yellow 'SBS Bank' signs; a flat grey canopy over the bank entrance; upper floor in
blue-grey painted weatherboard with tall punched windows (Dental Centre / Aon signs); hipped dark grey roof.
"""
import streetkit as SK

DOC = __doc__


def materials(K):
    K.material("render", base=(0.74, 0.74, 0.72), tex="plaster", tile=2.5, rough=0.8, grime=0.3, base_grime=0.2)
    K.material("weatherboard_bluegrey", base=(0.30, 0.34, 0.38), tex="planks", tile=1.6, rough=0.6, nstr=0.8, grime=0.3)
    K.material("panel_lightgrey", base=(0.70, 0.71, 0.71), tex="plaster", tile=2.0, rough=0.55, grime=0.25, base_grime=0.25)
    K.material("band_charcoal", base=(0.12, 0.12, 0.13), rough=0.5)
    K.material("stripe_red", base=(0.45, 0.04, 0.05), rough=0.5)
    K.material("frame_dark", base=(0.10, 0.10, 0.11), rough=0.45, metal=0.3)
    K.material("glass", base=(0.45, 0.50, 0.52), glass=True, transmission=0.5, spec=0.9)
    K.material("interior", base=(0.08, 0.08, 0.08), rough=0.9)
    K.material("interior_ceiling", base=(0.7, 0.7, 0.7), rough=0.9, emission=((1.0, 0.95, 0.85), 0.25))
    K.material("shop_interior", base=(0.18, 0.17, 0.16), rough=0.9)
    K.material("shop_interior_ceiling", base=(0.8, 0.8, 0.8), rough=0.9, emission=((1.0, 0.95, 0.85), 0.6))
    K.material("sign_panel", base=(0.95, 0.80, 0.10), rough=0.5)
    K.material("sign_text", base=(0.35, 0.05, 0.05), rough=0.5)
    K.material("sign_panel_blue", base=(0.20, 0.40, 0.65), rough=0.5)
    K.material("sign_text_white", base=(0.92, 0.92, 0.92), rough=0.5)
    K.material("roof_iron", base=(0.20, 0.21, 0.22), tex="ribbed", rough=0.5, metal=0.6)
    K.material("roof_soffit", base=(0.6, 0.6, 0.6), rough=0.8)
    K.material("verandah", base=(0.45, 0.47, 0.49), rough=0.5, metal=0.5)
    K.material("verandah_soffit", base=(0.75, 0.75, 0.75), rough=0.7)
    K.material("roof_membrane", base=(0.3, 0.3, 0.3), rough=0.8)


SPECS = [
    dict(id="4735622", street=["Camp Street", "Shotover Street"], front_edges=[3, 4, 5, 6], floors=[5.9, 3.9], top=9.8,
         wall="weatherboard_bluegrey", side_wall="render",
         ground=dict(type="shopfront", bay=3.4, door_every=2, stall=0.25, frame="frame_dark", pier="panel_lightgrey"),
         fascia=dict(h=0.9, mat="band_charcoal", sign="SBS Bank", sign_mat="sign_panel", text_mat="sign_text",
                     size=0.42, sign_w=3.3, depth=0.15),
         upper=dict(type="punched", bay=2.7, w=1.05, h=1.75, sill=1.1, frame="frame_dark"),
         roof=dict(type="hip", pitch=18, mat="roof_iron", overhang=0.55)),
]


def build(K, S):
    materials(K)
    mb = K.MB()
    fps = {fp["id"]: fp for fp in S["footprints"]}
    done = []
    for spec in SPECS:
        fp = fps[spec["id"]]
        zfloor = spec.get("floor", 1.2)
        fronts = SK.build_building(K, mb, S, fp, spec, zfloor)
        done.append((spec["id"], fronts))
        # extras for this building: red stripe under the band, bank canopy, upper-floor signs
        poly = K.ccw([tuple(p) for p in fp["poly"]])
        n = len(poly)
        E = [K.Edge(poly[i], poly[(i + 1) % n]) for i in range(n)]
        for i in fronts:
            e = E[i]
            zf1 = zfloor + spec["floors"][0]
            e.box(mb, 0.0, e.L, zf1 - 0.9, zf1 - 0.8, 0.15, 0.17, "stripe_red")
        if spec["id"] == "4735622":
            e = max((E[i] for i in fronts), key=lambda x: x.L)       # the Camp St face
            zf1 = zfloor + spec["floors"][0]
            e.box(mb, e.L * 0.35 - 2.2, e.L * 0.35 + 2.2, zf1 - 1.75, zf1 - 1.6, 0.0, 2.2, "verandah")
            e.box(mb, e.L * 0.35 - 2.2, e.L * 0.35 + 2.2, zf1 - 1.9, zf1 - 1.6, 2.05, 2.2, "verandah")
            e.box(mb, e.L * 0.78 - 1.4, e.L * 0.78 + 1.4, zf1 + 2.75, zf1 + 3.2, 0.0, 0.06, "sign_panel_blue")
            K.text_on(mb, e, "Dental Centre", e.L * 0.78, zf1 + 2.85, 0.28, "sign_text_white", font="sans", o=0.06,
                      extrude=0.01, width=2.5)
    # corner buildings not yet specified from photographs: grey massing at their LiDAR height (context only)
    ctx = K.MB()
    spec_ids = {sp["id"] for sp in SPECS}
    for fp in S["footprints"]:
        if fp["id"] not in spec_ids:
            poly = K.ccw([tuple(p) for p in fp["poly"]])
            ctx.prism(poly, -0.8, float((fp.get("record") or {}).get("EAVE") or 7.0) + 0.5, "context")
    build.context = ctx
    return mb
