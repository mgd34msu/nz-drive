"""Archetype house70_gable_block, matched to data/reference/buildings/house_classic/house_classic_01.jpg
(Te Anau, Southland; eddy_, CC BY-SA 2.0): 1970s single-storey house, painted concrete-block walls, asymmetric
low-pitch gable roof (17 deg) facing the street whose long slope sweeps down over the attached single garage,
red painted barges, red steel roller door, aluminium glazed side door, splayed aluminium bay window with
vertical blinds and a red sill, gable infill in flat sheet above a timber band, UHF aerial.

Dimensions from the photograph (front-on; scale from the 2.0 m side door, 56.5 px/m at the facade):
facade 9.0 m wide, ridge 6.35 m from the left corner and 4.05 m above ground, both slopes 0.30 (16.7 deg),
garage roller door 2.46 x 1.92 m, side door 0.84 x 2.0 m, bay 2.52 m wide, sill 1.05 m, head 2.62 m.
Depth (13 m) and the sides/back are not in the photograph: they follow the common plan (bedrooms and bathroom
down the right side, living/slider at the back) and are kept plain.
Camera (solved by hand from the photo: one-point perspective, horizon v=360, drive edges, footpath width):
f = 1250 px on a 1024 px frame (44 mm on 36 mm), at x 3.8 m, 22 m in front of the facade, 1.95 m above ground,
principal point at u 365 (the published photo is cropped right of centre).
"""
W, D = 9.0, 13.0
BLOCK = [(-0.3, 2.72, "block_paint"), (2.72, 9.0, "sheet_paint")]
SPEC = dict(
    walls=[(0, 0), (W, 0), (W, D), (0, D)],
    floor_z=0.15,
    reveal=0.1,
    bands=BLOCK,
    strings=[(2.70, 2.84, 0.022, "sheet_paint")],
    roof=dict(form="asym_gable", ridge_x=6.35, ridge_z=4.05, slope_l=0.30, slope_r=0.30, overhang=0.35,
              rake_overhang=0.30, colour=(118, 38, 34), lichen=0.35, fade=0.25, fascia_h=0.18, barge_h=0.22),
    materials=dict(paint_rgb=(232, 228, 212), trim_rgb=(160, 34, 30), soffit_rgb=(226, 222, 206),
                   gutter_rgb=(160, 34, 30), alu_rgb=(205, 207, 204), garage_rgb=(168, 32, 30),
                   sill_rgb=(168, 36, 32), bay_cap_rgb=(226, 226, 222), door_frame_rgb=(226, 220, 198),
                   blind_rgb=(196, 184, 160), letterbox_rgb=(150, 30, 28), flashing_rgb=(160, 34, 30),
                   streak_alpha=0.22),
    edges={
        0: dict(openings=[
            dict(kind="roller", u0=0.14, u1=2.60, z0=0.0, z1=1.92, head_board=[(0.07, 0.22, 0.03, "door_frame")]),
            dict(kind="alu_door", u0=2.74, u1=3.58, z0=0.02, z1=2.0, rail_z=1.02,
                 head_board=[(0.0, 0.16, 0.03, "door_frame")]),
            dict(kind="bay", u0=4.62, u1=7.14, z0=1.05, z1=2.62, proj=0.42),
        ]),
        # sides and back are not in the photograph: typical 1970s composition (bathroom/toilet high-lights,
        # bedroom windows, kitchen over the bench, ranch slider to a deck, laundry door in the garage, services)
        1: dict(openings=[
            dict(kind="window", u0=2.0, u1=3.8, z0=1.0, z1=2.2,
                 layout=[(1, [(1, "fixed")]), (1, [(2, "fixed"), (1, "awning")])], curtain=dict(kind="nets")),
            dict(kind="window", u0=5.0, u1=5.6, z0=1.55, z1=2.3, layout=[(1, [(1, "awning")])], obscure=True),
            dict(kind="window", u0=6.3, u1=6.75, z0=1.7, z1=2.3, layout=[(1, [(1, "awning")])], obscure=True),
            dict(kind="window", u0=8.0, u1=9.2, z0=1.05, z1=2.25, layout=[(1, [(2, "fixed"), (1, "awning")])],
                 curtain=dict(kind="drapes")),
            dict(kind="window", u0=10.6, u1=11.8, z0=1.05, z1=2.25, layout=[(1, [(2, "fixed"), (1, "awning")])],
                 curtain=dict(kind="nets")),
        ]),
        2: dict(openings=[
            dict(kind="window", u0=0.7, u1=2.5, z0=1.25, z1=2.25,
                 layout=[(1, [(1, "awning")]), (2, [(1, "fixed")]), (1, [(1, "awning")])]),
            dict(kind="slider", u0=3.0, u1=5.4, z0=0.15, z1=2.2, curtain=dict(kind="nets")),
            dict(kind="alu_door", u0=6.4, u1=7.2, z0=0.02, z1=2.0, rail_z=1.0),
            dict(kind="window", u0=7.7, u1=8.5, z0=1.1, z1=1.75, layout=[(1, [(1, "fixed")])]),
        ]),
        3: dict(openings=[
            dict(kind="window", u0=8.4, u1=9.6, z0=0.9, z1=1.6, layout=[(1, [(1, "fixed")])]),
        ]),
    },
    extras=[
        dict(kind="aerial", x=4.6, y=5.5, h=1.4, yaw=-95),
        dict(kind="downpipe", edge=1, u=12.75),
        dict(kind="downpipe", edge=3, u=0.25, eave_out=0.35),
        dict(kind="letterbox", x=3.05, y=-8.8, h=1.0),
        dict(kind="meter", edge=1, u=4.35),
        dict(kind="heatpump", edge=1, u=2.9),
        dict(kind="gully", edge=2, u=0.4),
        dict(kind="tap", edge=2, u=0.15),
        dict(kind="clothesline", edge=2, u=7.9, w=1.6, z=1.75, out=1.4),
        dict(kind="deck", poly=[(3.4, 13.0), (6.2, 13.0), (6.2, 15.2), (3.4, 15.2)], z=0.12),
        dict(kind="downpipe", edge=2, u=0.25),
    ],
)
LOT = dict(
    ground=(-40, -45, 50, 40),
    beds=[([(3.9, -0.9), (8.9, -0.9), (8.9, 0.0), (3.9, 0.0)])],
    concrete=[([(0.1, -10.5), (2.3, -10.5), (2.3, 0.0), (0.1, 0.0)], 0.03),
              ([(2.3, -1.2), (3.9, -1.2), (3.9, 0.0), (2.3, 0.0)], 0.03)],
    street=dict(y=-10.5, footpath=1.3, berm=0.0, road=8.5),
    opposite=True,
    fences=[dict(pts=[(-1.4, -2.0), (-1.4, 21.0)]), dict(pts=[(11.6, 4.0), (11.6, 21.0)]),
            dict(pts=[(-1.4, 21.0), (11.6, 21.0)])],
    hedges=[dict(pts=[(10.9, -9.5), (10.9, 3.5)], h=2.4, d=1.2)],
    plants=[("tree_small_02", 3.0, 24.0, 1.4, 20), ("tree_small_02", -6.0, 18.0, 1.1, 140),
            ("shrub_01", 5.0, -0.6, 0.8, 0), ("shrub_02", 7.6, -0.6, 0.7, 60)],
    # context masses where the photo has trees and hedges (left and behind); the house itself is left clear
)
ASPECT = 1024 / 678
F_PX, WPX = 1250.0, 1024.0
CAM = dict(pos=(3.8, -22.0, 1.95), look=(3.8, 10.0, 1.95), lens=F_PX / WPX * 36.0,
           shift=((512 - 365) / WPX, (360 - 339) / WPX), aspect=ASPECT)
SUN_HDRI = dict(name="bloem_olive_house", rot=99.0, strength=1.0, sun=[48.0, 225.0], cam_strength=0.32)  # HDRI sun at 225/48
GREY_HDRI = dict(name="alte_veste_station", rot=0.0, strength=1.3, overcast_bg=True, cam_strength=1.15)
VIEWS = [
    dict(name="matched_overcast", **CAM, hdri=GREY_HDRI, width=1536, samples=96, exposure=0.0),
    dict(name="matched_sun", **CAM, hdri=SUN_HDRI, width=1536, samples=96, exposure=-0.25),
    dict(name="street34_sun", pos=(14.0, -12.5, 1.6), look=(4.0, 4.0, 1.9), lens=26.0, hdri=SUN_HDRI,
         width=1536, samples=96, aspect=1.5, exposure=-0.25),
    dict(name="back34_sun", pos=(-5.0, 25.0, 1.6), look=(5.0, 9.0, 1.6), lens=26.0, hdri=SUN_HDRI,
         width=1536, samples=96, aspect=1.5, exposure=-0.25),
]
