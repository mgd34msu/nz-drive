"""NZ building kit v1: authored joinery and fixtures at real NZ unit sizes, for the building generator to place.

Run ONLY under the lock (Blender):
  NZ_MIN_AVAIL_GB=6 scripts/ue_lock.sh data/tools/blender-4.5.9-linux-x64/blender -b -noaudio \
      --python scripts/build_nz_building_kit.py

Output: data/assets/buildings_kit/<part>.glb and data/assets/buildings_kit/kit.json

Conventions (all parts): metres; pivot at the bottom centre of the opening ON THE WALL FACE; local +X along the wall
(left to right seen from outside), +Y out of the wall, +Z up.  Glass is its own material slot ("glass", UV1 = pane
0..1, UV2 = pane size, so the generator's interior shader works); frames are "frame" (coloured per building by
material instance), flashings "flash", sills "sill", timber "timber", door leaves "door", hardware "metal".
Sizes follow common NZ joinery modules (aluminium: 600..3000 wide, 600..2100 high; ranch sliders 2400..4800 x 2050;
doors 860 x 2040 + frame; garage doors 2500 / 4800 x 2100).
"""
import json
import math
import os

import bmesh
import bpy

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(REPO, "data", "assets", "buildings_kit")
os.makedirs(OUT, exist_ok=True)

MATS = ["frame", "glass", "flash", "sill", "timber", "door", "metal", "rubber", "appliance", "grille"]


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for m in MATS:
        mat = bpy.data.materials.new(m)
        mat.use_nodes = True


class Part:
    def __init__(self, name):
        self.name = name
        self.bm = bmesh.new()
        self.uv0 = self.bm.loops.layers.uv.new("UVMap")
        self.uv1 = self.bm.loops.layers.uv.new("UVMap.001")
        self.uv2 = self.bm.loops.layers.uv.new("UVMap.002")
        self.mat_ids = {m: i for i, m in enumerate(MATS)}

    def box(self, mat, x0, x1, y0, y1, z0, z1, bevel=0.0):
        """axis-aligned box with optional 45-degree chamfer on the outward (+y) edges."""
        bm = self.bm
        c = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
        v = [bm.verts.new(p) for p in c]
        faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        for f in faces:
            face = bm.faces.new([v[i] for i in f])
            face.normal_update()
            face.material_index = self.mat_ids[mat]
            for lp in face.loops:
                co = lp.vert.co
                n = face.normal
                if abs(n.z) > 0.5:
                    lp[self.uv0].uv = (co.x, co.y)
                elif abs(n.x) > 0.5:
                    lp[self.uv0].uv = (co.y, co.z)
                else:
                    lp[self.uv0].uv = (co.x, co.z)
        return v

    def quad_glass(self, x0, x1, z0, z1, y):
        bm = self.bm
        vs = [bm.verts.new((x0, y, z0)), bm.verts.new((x1, y, z0)), bm.verts.new((x1, y, z1)), bm.verts.new((x0, y, z1))]
        f = bm.faces.new(vs)
        f.normal_update()
        f.material_index = self.mat_ids["glass"]
        w, h = x1 - x0, z1 - z0
        for lp, (a, b) in zip(f.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
            lp[self.uv0].uv = (lp.vert.co.x, lp.vert.co.z)
            lp[self.uv1].uv = (a, b)
            lp[self.uv2].uv = (w, h)
        if f.normal.y < 0:
            f.normal_flip()

    def finish(self):
        bm = self.bm
        me = bpy.data.meshes.new(self.name)
        bm.to_mesh(me)
        bm.free()
        for m in MATS:
            me.materials.append(bpy.data.materials[m])
        ob = bpy.data.objects.new(self.name, me)
        bpy.context.scene.collection.objects.link(ob)
        for poly in me.polygons:
            poly.use_smooth = False
        return ob


def frame_rect(p, x0, x1, z0, z1, fw, y_front, depth, mat="frame"):
    """rectangular frame (4 members) occupying [x0,x1]x[z0,z1], face at y_front, going back by depth."""
    yb = y_front - depth
    p.box(mat, x0, x1, yb, y_front, z0, z0 + fw)
    p.box(mat, x0, x1, yb, y_front, z1 - fw, z1)
    p.box(mat, x0, x0 + fw, yb, y_front, z0 + fw, z1 - fw)
    p.box(mat, x1 - fw, x1, yb, y_front, z0 + fw, z1 - fw)


def alu_window(w, h, kind="awning"):
    """NZ aluminium joinery: 51 mm frame set in a 90 mm reveal, head flashing, sloped sill flashing, awning sash with
    its own 32 mm frame above a fixed pane (or side-by-side panes on wide units), weather seals."""
    p = Part(f"alu_{kind}_{int(w * 1000)}x{int(h * 1000)}")
    hw = w / 2
    rev = 0.09
    # reveal liner (timber jamb boxing) inside the opening
    p.box("timber", -hw, hw, -rev - 0.02, -0.0, 0.0, 0.012)
    p.box("timber", -hw, hw, -rev - 0.02, -0.0, h - 0.012, h)
    p.box("timber", -hw, -hw + 0.012, -rev - 0.02, 0.0, 0.0, h)
    p.box("timber", hw - 0.012, hw, -rev - 0.02, 0.0, 0.0, h)
    # outer frame
    fw = 0.051
    yf = -0.03
    frame_rect(p, -hw + 0.012, hw - 0.012, 0.012, h - 0.012, fw, yf, 0.10)
    # sash division
    inner_x0, inner_x1 = -hw + 0.012 + fw, hw - 0.012 - fw
    inner_z0, inner_z1 = 0.012 + fw, h - 0.012 - fw
    panes = []
    if kind == "awning" and h >= 0.9:
        tz = inner_z1 - min(0.6, (inner_z1 - inner_z0) * 0.38)
        p.box("frame", inner_x0, inner_x1, yf - 0.09, yf + 0.005, tz - 0.02, tz + 0.02)  # transom
        # top light: opening awning sash with its own frame, slightly proud
        ncol = max(1, int(round(w / 1.2)))
        for k in range(ncol):
            a = inner_x0 + (inner_x1 - inner_x0) * k / ncol
            b = inner_x0 + (inner_x1 - inner_x0) * (k + 1) / ncol
            frame_rect(p, a + 0.004, b - 0.004, tz + 0.024, inner_z1 - 0.004, 0.032, yf + 0.012, 0.05)
            panes.append((a + 0.036, b - 0.036, tz + 0.056, inner_z1 - 0.036))
            if k > 0:
                p.box("frame", a - 0.012, a + 0.012, yf - 0.09, yf + 0.004, inner_z0, tz - 0.02)
        nfix = max(1, int(round(w / 1.8)))
        for k in range(nfix):
            a = inner_x0 + (inner_x1 - inner_x0) * k / nfix
            b = inner_x0 + (inner_x1 - inner_x0) * (k + 1) / nfix
            if k > 0:
                p.box("frame", a - 0.02, a + 0.02, yf - 0.09, yf + 0.004, inner_z0, tz - 0.02)
            panes.append((a + 0.01, b - 0.01, inner_z0 + 0.005, tz - 0.025))
    elif kind == "slider":
        # ranch slider: two leaves, the inner one sliding behind, 45 mm leaf frames, low threshold
        mid = 0.0
        frame_rect(p, inner_x0, mid + 0.02, inner_z0, inner_z1, 0.045, yf - 0.015, 0.045)
        frame_rect(p, mid - 0.02, inner_x1, inner_z0, inner_z1, 0.045, yf - 0.055, 0.045)
        panes += [(inner_x0 + 0.045, mid - 0.025, inner_z0 + 0.045, inner_z1 - 0.045),
                  (mid + 0.025, inner_x1 - 0.045, inner_z0 + 0.045, inner_z1 - 0.045)]
        p.box("metal", -0.01 - 0.03, -0.01, yf - 0.01, yf + 0.02, h * 0.45, h * 0.45 + 0.18)  # handle
    else:  # fixed / casement grid
        ncol = max(1, int(round(w / 0.9)))
        for k in range(ncol):
            a = inner_x0 + (inner_x1 - inner_x0) * k / ncol
            b = inner_x0 + (inner_x1 - inner_x0) * (k + 1) / ncol
            if k > 0:
                p.box("frame", a - 0.02, a + 0.02, yf - 0.09, yf + 0.004, inner_z0, inner_z1)
            panes.append((a + 0.01, b - 0.01, inner_z0 + 0.005, inner_z1 - 0.005))
    for a, b, c, d in panes:
        p.quad_glass(a, b, c, d, yf - 0.05)
        # glazing beads / seals
        p.box("rubber", a, b, yf - 0.052, yf - 0.044, c, c + 0.008)
        p.box("rubber", a, b, yf - 0.052, yf - 0.044, d - 0.008, d)
    # head flashing (folded alu over the head, 20 mm upstand behind cladding)
    p.box("flash", -hw - 0.03, hw + 0.03, -0.01, 0.035, h + 0.0, h + 0.012)
    p.box("flash", -hw - 0.03, hw + 0.03, 0.025, 0.035, h - 0.012, h + 0.012)
    # sill: sloped alu sill flashing with drip edge
    p.box("sill", -hw - 0.02, hw + 0.02, -0.04, 0.045, -0.03, -0.012)
    p.box("sill", -hw - 0.02, hw + 0.02, 0.035, 0.045, -0.05, -0.012)
    p.box("sill", -hw - 0.022, -hw + 0.004, -0.04, 0.045, -0.03, 0.01)
    p.box("sill", hw - 0.004, hw + 0.022, -0.04, 0.045, -0.03, 0.01)
    return p


def timber_sash(w, h):
    """Double-hung timber sash with horns, 4-pane (cottages, villas): facings, sill with drip, meeting rail."""
    p = Part(f"timber_sash_{int(w * 1000)}x{int(h * 1000)}")
    hw = w / 2
    # facings (architraves) on the wall face
    p.box("frame", -hw - 0.1, -hw, 0.0, 0.022, -0.02, h + 0.1)
    p.box("frame", hw, hw + 0.1, 0.0, 0.022, -0.02, h + 0.1)
    p.box("frame", -hw - 0.12, hw + 0.12, 0.0, 0.03, h, h + 0.12)          # head facing
    p.box("frame", -hw - 0.14, hw + 0.14, 0.0, 0.035, h + 0.12, h + 0.14)  # head cap
    p.box("sill", -hw - 0.08, hw + 0.08, -0.05, 0.06, -0.05, 0.0)           # sill
    # boxing
    frame_rect(p, -hw, hw, 0.0, h, 0.04, -0.02, 0.12)
    mid = h * 0.5
    # lower sash (front) and upper sash (behind)
    frame_rect(p, -hw + 0.04, hw - 0.04, 0.04, mid + 0.02, 0.055, -0.05, 0.045)
    frame_rect(p, -hw + 0.04, hw - 0.04, mid - 0.02, h - 0.04, 0.055, -0.095, 0.045)
    # glazing bars
    p.box("frame", -0.012, 0.012, -0.08, -0.05, 0.095, mid - 0.035)
    p.box("frame", -0.012, 0.012, -0.125, -0.095, mid + 0.035, h - 0.095)
    # horns on the upper sash
    p.box("frame", -hw + 0.04, -hw + 0.095, -0.125, -0.095, mid - 0.09, mid - 0.02)
    p.box("frame", hw - 0.095, hw - 0.04, -0.125, -0.095, mid - 0.09, mid - 0.02)
    for (a, b) in ((-hw + 0.095, -0.012), (0.012, hw - 0.095)):
        p.quad_glass(a, b, 0.095, mid - 0.035, -0.075)
        p.quad_glass(a, b, mid + 0.035, h - 0.095, -0.12)
    p.box("metal", -0.03, 0.03, -0.05, -0.03, mid + 0.02, mid + 0.04)  # sash lock
    return p


def entry_door(style):
    """Front doors (860 x 2040 leaf in a 2100 frame): 'panel' 4-panel timber, 'modern' flush with glass strip."""
    w, h = 0.95, 2.1
    p = Part(f"door_{style}")
    hw = w / 2
    frame_rect(p, -hw, hw, 0.0, h, 0.045, -0.02, 0.11)
    p.box("sill", -hw - 0.03, hw + 0.03, -0.12, 0.05, -0.02, 0.025)  # threshold
    leaf_y = -0.07
    p.box("door", -hw + 0.045, hw - 0.045, leaf_y - 0.04, leaf_y, 0.025, h - 0.045)
    if style == "panel":
        for (x0, x1, z0, z1) in ((-0.34, -0.04, 0.15, 0.95), (0.04, 0.34, 0.15, 0.95), (-0.34, -0.04, 1.1, 1.9), (0.04, 0.34, 1.1, 1.9)):
            p.box("door", x0, x1, leaf_y, leaf_y + 0.008, z0, z1)              # raised field
            p.box("door", x0 - 0.02, x1 + 0.02, leaf_y, leaf_y + 0.004, z0 - 0.02, z0)  # moulding lines
            p.box("door", x0 - 0.02, x1 + 0.02, leaf_y, leaf_y + 0.004, z1, z1 + 0.02)
    else:
        p.quad_glass(0.22, 0.32, 0.25, 1.95, leaf_y + 0.002)
        p.box("metal", 0.2, 0.218, leaf_y, leaf_y + 0.06, 0.8, 1.4)  # long pull handle
    p.box("metal", -0.36, -0.34, leaf_y, leaf_y + 0.05, 1.0, 1.04)
    return p


def garage_door(w):
    """Sectional garage door (4 panels with V-grooves and stucco ribs), timber/steel jambs and head."""
    h = 2.1
    p = Part(f"garage_sectional_{int(w * 1000)}")
    hw = w / 2
    frame_rect(p, -hw, hw, 0.0, h, 0.06, 0.0, 0.14)
    y = -0.1
    n = 4
    for k in range(n):
        z0 = 0.005 + k * (h - 0.07) / n
        z1 = z0 + (h - 0.07) / n - 0.012
        p.box("door", -hw + 0.06, hw - 0.06, y - 0.04, y, z0, z1)
        # decorative ribs on each panel
        for r in range(3):
            zr = z0 + (z1 - z0) * (r + 1) / 4
            p.box("door", -hw + 0.1, hw - 0.1, y, y + 0.004, zr - 0.004, zr + 0.004)
    p.box("rubber", -hw + 0.06, hw - 0.06, y - 0.03, y + 0.002, 0.0, 0.012)
    return p


def heat_pump():
    p = Part("heat_pump")
    w, d, h = 0.80, 0.30, 0.62
    p.box("appliance", -w / 2, w / 2, 0.02, 0.02 + d, 0.12, 0.12 + h)
    # fan grille: rings and spokes in front of a dark disc
    cx, cz, r = -0.08, 0.12 + h / 2, 0.22
    p.box("grille", cx - r, cx + r, 0.02 + d, 0.02 + d + 0.004, cz - r, cz + r)
    for k in range(1, 5):
        rr = r * k / 4
        for j in range(16):
            a0, a1 = 2 * math.pi * j / 16, 2 * math.pi * (j + 1) / 16
            x0, z0 = cx + rr * math.cos(a0), cz + rr * math.sin(a0)
            x1, z1 = cx + rr * math.cos(a1), cz + rr * math.sin(a1)
            p.box("metal", min(x0, x1) - 0.003, max(x0, x1) + 0.003, 0.02 + d + 0.004, 0.02 + d + 0.01, min(z0, z1) - 0.003, max(z0, z1) + 0.003)
    # side vents and feet
    for k in range(8):
        p.box("grille", w / 2 - 0.002, w / 2 + 0.002, 0.06, 0.28, 0.2 + k * 0.05, 0.22 + k * 0.05)
    p.box("metal", -w / 2 + 0.05, -w / 2 + 0.1, 0.0, 0.34, 0.0, 0.12)
    p.box("metal", w / 2 - 0.1, w / 2 - 0.05, 0.0, 0.34, 0.0, 0.12)
    p.box("rubber", -0.3, -0.27, 0.05, 0.08, 0.2, 0.45)  # pipe cover
    return p


def meter_box():
    p = Part("meter_box")
    p.box("appliance", -0.22, 0.22, 0.0, 0.09, 0.0, 0.55)
    p.box("appliance", -0.2, 0.2, 0.09, 0.1, 0.03, 0.52)
    p.box("metal", 0.15, 0.18, 0.1, 0.11, 0.24, 0.3)
    return p


def spouting_bracket():
    """Quarter-round spouting bracket every 600 mm (generator places along gutters)."""
    p = Part("spout_bracket")
    p.box("flash", -0.012, 0.012, 0.0, 0.13, -0.17, -0.165)
    p.box("flash", -0.012, 0.012, 0.125, 0.135, -0.17, -0.02)
    return p


def export(p, info):
    ob = p.finish()
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    path = os.path.join(OUT, f"{p.name}.glb")
    bpy.ops.export_scene.gltf(filepath=path, use_selection=True, export_format="GLB", export_yup=True, export_texcoords=True,
                              export_normals=True, export_materials="EXPORT", export_apply=False)
    info[p.name] = {"file": path, "tris": sum(len(f.vertices) - 2 for f in ob.data.polygons)}
    bpy.data.objects.remove(ob)


def main():
    reset()
    info = {}
    widths = [0.6, 0.9, 1.2, 1.5, 1.8, 2.4, 3.0, 3.6]
    heights = [0.6, 0.9, 1.2, 1.5, 1.8, 2.1, 2.4]
    for w in widths:
        for h in heights:
            if h > 1.0 and w < 0.6:
                continue
            export(alu_window(w, h, "awning"), info)
            export(alu_window(w, h, "fixed"), info)
    for w in (1.8, 2.4, 3.0, 3.6, 4.8):
        export(alu_window(w, 2.05, "slider"), info)
    for w in (0.6, 0.75, 0.85, 0.9):
        for h in (1.2, 1.35, 1.45, 1.5, 1.6):
            export(timber_sash(w, h), info)
    for st in ("panel", "modern"):
        export(entry_door(st), info)
    for w in (2.5, 4.8):
        export(garage_door(w), info)
    export(heat_pump(), info)
    export(meter_box(), info)
    export(spouting_bracket(), info)
    with open(os.path.join(OUT, "kit.json"), "w") as f:
        json.dump({"doc": __doc__, "materials": MATS, "parts": info}, f, indent=1)
    print("kit parts", len(info))


main()
