"""Blender kit for NZ house archetypes (runs inside Blender 4.5, scripted, under scripts/ue_lock.sh light lane).

Derived from the landmarks kit (scripts/landmarks/bl_kit.py: MB per material, facade Edge frames, metre UVs,
Nishita sky, matched camera) and extended for ordinary NZ houses: corrugated roof sheets with their real profile,
fascia, quad spouting, soffits, barges, ridge and hip capping, brick veneer with rowlock sills and steel lintels,
bevel-back weatherboards with facings, aluminium joinery (fixed, awning, ranch sliders), garage doors, chimneys,
downpipes, foundations, steps, decks, curtains and interiors, and weathering decals.

Local frame: metres, x east, y north, z up. Footprints CCW from above; an edge's outward normal is (dy, -dx).
"""
import math
import os

import bpy
from mathutils import Matrix, Vector

REPO = "/home/buzzkill/Projects/nz-drive"
TEXD = os.path.join(REPO, "data", "assets")
ATEX = os.path.join(REPO, "data", "assets", "buildings_arch", "tex")


# ----------------------------------------------------------------------------------------------- scene
def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for c in (bpy.data.objects, bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.curves,
              bpy.data.cameras, bpy.data.lights, bpy.data.worlds):
        for x in list(c):
            c.remove(x)
    _MATS.clear()


# ----------------------------------------------------------------------------------------------- materials
_MATS = {}

TEXLIB = {
    "plaster": (os.path.join(TEXD, "textures_arch_1k"), "painted_plaster_wall_1k", 3.0),
    "concrete": (os.path.join(TEXD, "textures_arch_1k"), "precast_concrete_wall_1k", 3.0),
    "planks": (os.path.join(TEXD, "textures_arch_1k"), "weathered_plank_siding_1k", 2.0),
    "corrugated": (os.path.join(TEXD, "textures_2k"), "corrugated_iron_02_2k", 1.5),
    "asphalt": (os.path.join(TEXD, "textures_2k"), "asphalt_04_2k", 4.0),
    "gravel": (os.path.join(TEXD, "textures_2k"), "gravel_road_2k", 3.0),
    "grass": (os.path.join(TEXD, "textures_2k"), "leafy_grass_2k", 2.5),
    "brick_red_brown": (ATEX, "brick_red_brown", (2.40, 2.408)),
    "brick_tan": (ATEX, "brick_tan", (2.40, 2.408)),
    "brick_cream": (ATEX, "brick_cream", (2.40, 2.408)),
    "brick_dark": (ATEX, "brick_dark", (2.40, 2.408)),
    "conc_block": (ATEX, "conc_block", 2.0),
    "wb_paint": (ATEX, "conc_block", 2.0),
}


def _img(path, noncolor=False):
    if not os.path.exists(path):
        print("[bk] missing texture", path)
        return None
    im = bpy.data.images.load(path, check_existing=True)
    if noncolor:
        im.colorspace_settings.name = "Non-Color"
    return im


def _find_tex(d, stem, suf):
    for ext in (".jpg", ".png"):
        p = os.path.join(d, f"{stem}_{suf}{ext}")
        if os.path.exists(p):
            return p
    return None


def srgb(c):
    """sRGB 0-255 (or 0-1) -> linear tuple."""
    out = []
    for v in c:
        v = v / 255.0 if max(c) > 1.0 else v
        out.append(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
    return tuple(out)


class NB:
    """Tiny node-graph helper."""

    def __init__(self, m):
        self.N = m.node_tree.nodes
        self.L = m.node_tree.links
        self.P = self.N.get("Principled BSDF")

    def new(self, t, **kw):
        n = self.N.new(t)
        for k, v in kw.items():
            if k.startswith("i_"):
                n.inputs[k[2:].replace("__", " ")].default_value = v
            else:
                setattr(n, k, v)
        return n

    def link(self, a, b):
        self.L.new(a, b)

    def math(self, op, a, b=None, clamp=False):
        n = self.new("ShaderNodeMath", operation=op, use_clamp=clamp)
        self._in(n.inputs[0], a)
        if b is not None:
            self._in(n.inputs[1], b)
        return n.outputs[0]

    def mix(self, fac, a, b, blend="MIX"):
        n = self.new("ShaderNodeMix", data_type="RGBA", blend_type=blend)
        self._in(n.inputs[0], fac)
        self._in(n.inputs[6], a)
        self._in(n.inputs[7], b)
        return n.outputs[2]

    def _in(self, sock, v):
        if isinstance(v, (int, float)):
            sock.default_value = v
        elif isinstance(v, tuple):
            sock.default_value = (*v, 1.0) if len(v) == 3 else v
        else:
            self.L.new(v, sock)

    def rgb(self, c):
        n = self.new("ShaderNodeRGB")
        n.outputs[0].default_value = (*c, 1.0)
        return n.outputs[0]

    def geo_z(self):
        g = self.new("ShaderNodeNewGeometry")
        s = self.new("ShaderNodeSeparateXYZ")
        self.link(g.outputs["Position"], s.inputs[0])
        return s.outputs["Z"]

    def obj_coord(self):
        t = self.new("ShaderNodeTexCoord")
        return t.outputs["Object"]

    def noise(self, vec, scale, detail=4.0, rough=0.55, scale_vec=None):
        if scale_vec is not None:
            mp = self.new("ShaderNodeMapping")
            mp.inputs["Scale"].default_value = scale_vec
            self.link(vec, mp.inputs["Vector"])
            vec = mp.outputs["Vector"]
        n = self.new("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = detail
        n.inputs["Roughness"].default_value = rough
        self.link(vec, n.inputs["Vector"])
        return n.outputs["Fac"]


def material(name, base=(0.8, 0.8, 0.8), tex=None, tile=None, rough=0.6, metal=0.0, nstr=1.0, tint=None,
             glass=False, alpha_tex=None, spec=0.5, coat=0.0, base_grime=0.0, grime_h=1.2, ao_grime=0.0,
             vary=0.0, vary_scale=1.5, uv_rot=0.0, streaks=0.0, emission=None, alpha=None, transmission=0.95,
             dirt_rgb=(0.05, 0.045, 0.035), chalk=0.0, patches=0.0, cavity=0.0, sat=1.0):
    """Principled material on UV0 (metres).
    tex: TEXLIB key; diffuse multiplied by `tint` (linear, 1 = as is) when given.
    base_grime: darkening towards the ground (splash zone up to grime_h); ao_grime: dirt in crevices;
    vary: low-frequency paint/fade variation; streaks: faint vertical weather streaks over the whole surface."""
    if name in _MATS:
        return _MATS[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nb = NB(m)
    P = nb.P
    P.inputs["Roughness"].default_value = rough
    P.inputs["Metallic"].default_value = metal
    try:
        P.inputs["Specular IOR Level"].default_value = spec
    except KeyError:
        pass
    if coat:
        P.inputs["Coat Weight"].default_value = coat
        P.inputs["Coat Roughness"].default_value = 0.15
    col = nb.rgb(base)
    if glass:
        P.inputs["Transmission Weight"].default_value = transmission
        P.inputs["IOR"].default_value = 1.52
        P.inputs["Roughness"].default_value = 0.0
    if emission is not None:
        P.inputs["Emission Color"].default_value = (*emission[0], 1.0)
        P.inputs["Emission Strength"].default_value = emission[1]
    if tex:
        d, stem, t0 = TEXLIB[tex]
        tile = tile or t0
        tx, ty = (tile, tile) if isinstance(tile, (int, float)) else tile
        uv = nb.new("ShaderNodeTexCoord")
        mp = nb.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (1.0 / tx, 1.0 / ty, 1.0)
        mp.inputs["Rotation"].default_value = (0.0, 0.0, uv_rot)
        nb.link(uv.outputs["UV"], mp.inputs["Vector"])
        pd = _find_tex(d, stem, "diff")
        if pd:
            ti = nb.new("ShaderNodeTexImage")
            ti.image = _img(pd)
            nb.link(mp.outputs["Vector"], ti.inputs["Vector"])
            col = ti.outputs["Color"]
            if tint is not None:
                col = nb.mix(1.0, col, tint, "MULTIPLY")
        pr = _find_tex(d, stem, "rough")
        if pr:
            tr = nb.new("ShaderNodeTexImage")
            tr.image = _img(pr, True)
            nb.link(mp.outputs["Vector"], tr.inputs["Vector"])
            nb.link(tr.outputs["Color"], P.inputs["Roughness"])
        pn = _find_tex(d, stem, "nor")
        if pn:
            tn = nb.new("ShaderNodeTexImage")
            tn.image = _img(pn, True)
            nb.link(mp.outputs["Vector"], tn.inputs["Vector"])
            nm = nb.new("ShaderNodeNormalMap")
            nm.inputs["Strength"].default_value = nstr
            nb.link(tn.outputs["Color"], nm.inputs["Color"])
            nb.link(nm.outputs["Normal"], P.inputs["Normal"])
    oc = nb.obj_coord()
    if sat != 1.0:
        hsv = nb.new("ShaderNodeHueSaturation")
        hsv.inputs["Saturation"].default_value = sat
        nb.link(col, hsv.inputs["Color"])
        col = hsv.outputs["Color"]
    if cavity > 0 and tex:
        d, stem, t0 = TEXLIB[tex]
        pc = _find_tex(d, stem, "cav")
        if pc:
            # dirt held in joints and pits (paint over block or brick): darker, slightly browner
            tc = nb.new("ShaderNodeTexImage")
            tc.image = _img(pc, True)
            nb.link(mp.outputs["Vector"], tc.inputs["Vector"])
            col = nb.mix(nb.math("MULTIPLY", tc.outputs["Color"], cavity), col, (0.12, 0.11, 0.09))
    if patches > 0:
        # repaint and touch-up patches: large soft blotches of a slightly different, fresher tone
        n = nb.noise(oc, 0.45, 2.0, 0.5)
        f = nb.new("ShaderNodeMapRange")
        nb.link(n, f.inputs["Value"])
        f.inputs["From Min"].default_value = 0.56
        f.inputs["From Max"].default_value = 0.66
        f.inputs["To Max"].default_value = patches
        fresh = _scale(nb, col, nb.math("ADD", 0.0, 1.06))
        col = nb.mix(f.outputs[0], col, fresh)
    if chalk > 0:
        # chalking: fine and broad weathering of the paint film toward a flat pale grey
        n1 = nb.noise(oc, 2.2, 6.0, 0.65)
        n2 = nb.noise(oc, 0.3, 2.0, 0.5)
        f = nb.new("ShaderNodeMapRange")
        nb.link(nb.math("MULTIPLY", n1, n2), f.inputs["Value"])
        f.inputs["From Min"].default_value = 0.15
        f.inputs["From Max"].default_value = 0.45
        f.inputs["To Max"].default_value = chalk
        col = nb.mix(f.outputs[0], col, (0.55, 0.55, 0.53))
    if vary > 0:
        n = nb.noise(oc, vary_scale, 3.0, 0.5)
        f = nb.math("MULTIPLY_ADD", n, 2 * vary)
        f.node.inputs[2].default_value = 1.0 - vary
        col = nb.mix(1.0, col, f, "MULTIPLY") if False else _scale(nb, col, f)
    if streaks > 0:
        n = nb.noise(oc, 1.0, 2.0, 0.6, scale_vec=(22.0, 22.0, 0.6))
        f = nb.new("ShaderNodeMapRange")
        nb.link(n, f.inputs["Value"])
        f.inputs["From Min"].default_value = 0.45
        f.inputs["From Max"].default_value = 0.75
        f.inputs["To Min"].default_value = 1.0
        f.inputs["To Max"].default_value = 1.0 - streaks
        col = _scale(nb, col, f.outputs[0])
    if ao_grime > 0:
        ao = nb.new("ShaderNodeAmbientOcclusion")
        ao.inputs["Distance"].default_value = 0.35
        mr = nb.new("ShaderNodeMapRange")
        nb.link(ao.outputs["AO"], mr.inputs["Value"])
        mr.inputs["To Min"].default_value = 1.0 - ao_grime
        mr.inputs["To Max"].default_value = 1.0
        col = _scale(nb, col, mr.outputs[0])
    if base_grime > 0:
        z = nb.geo_z()
        mr = nb.new("ShaderNodeMapRange")
        nb.link(z, mr.inputs["Value"])
        mr.inputs["From Min"].default_value = 0.0
        mr.inputs["From Max"].default_value = grime_h
        mr.inputs["To Min"].default_value = base_grime
        mr.inputs["To Max"].default_value = 0.0
        n = nb.noise(oc, 3.0, 3.0, 0.6, scale_vec=(1.0, 1.0, 2.5))
        fac = nb.math("MULTIPLY", mr.outputs[0], nb.math("ADD", n, 0.5))
        col = nb.mix(fac, col, dirt_rgb)
    nb.link(col, P.inputs["Base Color"])
    if alpha_tex:
        uv = nb.new("ShaderNodeTexCoord")
        ta = nb.new("ShaderNodeTexImage")
        ta.image = _img(alpha_tex, True)
        nb.link(uv.outputs["UV"], ta.inputs["Vector"])
        if alpha is not None:
            nb.link(nb.math("MULTIPLY", ta.outputs["Color"], alpha), P.inputs["Alpha"])
        else:
            nb.link(ta.outputs["Color"], P.inputs["Alpha"])
    elif alpha is not None:
        P.inputs["Alpha"].default_value = alpha
    _MATS[name] = m
    return m


def _scale(nb, col, f):
    n = nb.new("ShaderNodeVectorMath", operation="SCALE")
    nb.link(col, n.inputs[0])
    nb.link(f, n.inputs["Scale"])
    return n.outputs["Vector"]


def roof_material(name, rgb_lin, fade=0.15, lichen=0.35, rough=0.5, rust=0.0):
    """Pre-painted steel (Colorsteel): colour with chalky fade (stronger on upper, sunward areas), lichen spots
    (grey-green and orange) from the tiling mask, faint streaks down the slope."""
    if name in _MATS:
        return _MATS[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nb = NB(m)
    P = nb.P
    P.inputs["Roughness"].default_value = rough
    P.inputs["Metallic"].default_value = 0.15
    try:
        P.inputs["Specular IOR Level"].default_value = 0.5
    except KeyError:
        pass
    oc = nb.obj_coord()
    col = nb.rgb(rgb_lin)
    # chalking: mix towards a pale grey of the same hue
    pale = tuple(min(1.0, c * 0.6 + 0.22) for c in rgb_lin)
    n = nb.noise(oc, 0.35, 3.0, 0.55)
    f = nb.new("ShaderNodeMapRange")
    nb.link(n, f.inputs["Value"])
    f.inputs["From Min"].default_value = 0.3
    f.inputs["From Max"].default_value = 0.75
    f.inputs["To Min"].default_value = fade * 0.4
    f.inputs["To Max"].default_value = fade
    col = nb.mix(f.outputs[0], col, pale)
    # streaks down the slope: noise stretched along the fall line (object y/x both stretched by small scale)
    ns = nb.noise(oc, 1.0, 2.0, 0.6, scale_vec=(9.0, 9.0, 0.4))
    fs = nb.new("ShaderNodeMapRange")
    nb.link(ns, fs.inputs["Value"])
    fs.inputs["From Min"].default_value = 0.5
    fs.inputs["From Max"].default_value = 0.8
    fs.inputs["To Min"].default_value = 1.0
    fs.inputs["To Max"].default_value = 0.85
    col = _scale(nb, col, fs.outputs[0])
    if lichen > 0:
        mp = nb.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (0.25, 0.25, 0.25)
        nb.link(oc, mp.inputs["Vector"])
        sp = nb.new("ShaderNodeSeparateXYZ")
        nb.link(mp.outputs["Vector"], sp.inputs[0])
        cxy = nb.new("ShaderNodeCombineXYZ")
        nb.link(sp.outputs["X"], cxy.inputs["X"])
        nb.link(sp.outputs["Y"], cxy.inputs["Y"])
        ti = nb.new("ShaderNodeTexImage")
        ti.image = _img(os.path.join(ATEX, "lichen_mask.png"), True)
        nb.link(cxy.outputs[0], ti.inputs["Vector"])
        amt = nb.math("MULTIPLY", ti.outputs["Color"], lichen)
        nh = nb.noise(oc, 2.0, 2.0, 0.5)
        lc = nb.mix(nb.math("GREATER_THAN", nh, 0.55), srgb((150, 150, 120)), srgb((190, 140, 60)))
        col = nb.mix(amt, col, lc)
        rr = nb.math("MULTIPLY_ADD", amt, 0.45)
        rr.node.inputs[2].default_value = rough
        nb.link(rr, P.inputs["Roughness"])
    if rust > 0:
        z = nb.geo_z()
        n2 = nb.noise(oc, 6.0, 4.0, 0.7)
        fr = nb.math("MULTIPLY", nb.math("GREATER_THAN", n2, 0.62), rust)
        col = nb.mix(fr, col, srgb((96, 52, 30)))
    nb.link(col, P.inputs["Base Color"])
    _MATS[name] = m
    return m


def curtain_material(name, rgb_lin, alpha=1.0, sheer=False):
    if name in _MATS:
        return _MATS[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nb = NB(m)
    P = nb.P
    oc = nb.obj_coord()
    # folds: vertical sine bands
    w = nb.new("ShaderNodeTexWave", wave_type="BANDS", bands_direction="X")
    w.inputs["Scale"].default_value = 9.0
    w.inputs["Distortion"].default_value = 1.5
    nb.link(oc, w.inputs["Vector"])
    f = nb.math("MULTIPLY_ADD", w.outputs["Fac"], 0.35)
    f.node.inputs[2].default_value = 0.65
    col = _scale(nb, nb.rgb(rgb_lin), f)
    nb.link(col, P.inputs["Base Color"])
    P.inputs["Roughness"].default_value = 0.9
    if sheer:
        P.inputs["Transmission Weight"].default_value = 0.0
        P.inputs["Alpha"].default_value = alpha
    _MATS[name] = m
    return m


def std_materials(cfg):
    """Shared materials for a house render. cfg: dict of colours (linear) and options."""
    # Principled transmission is tinted by Base Color, so clear float glass needs a near-white base
    material("glass", base=(0.88, 0.92, 0.9), glass=True, transmission=0.96, spec=0.5)
    material("interior", base=srgb((120, 112, 100)), rough=0.9)
    material("interior_dark", base=srgb((60, 56, 52)), rough=0.9)
    material("interior_ceiling", base=srgb((150, 148, 142)), rough=0.9)
    material("concrete", base=srgb((160, 158, 150)), rough=0.85, vary=0.12, vary_scale=0.5, ao_grime=0.25)
    material("conc_block", tex="conc_block", rough=0.9, base_grime=0.25, grime_h=0.5, ao_grime=0.2)
    material("lawn", base=(0.3, 0.33, 0.18), tex="grass", tint=(0.85, 0.95, 0.75), rough=0.95)
    material("asphalt", tex="asphalt", rough=0.85, tint=(0.85, 0.85, 0.85))
    material("rubber", base=(0.02, 0.02, 0.02), rough=0.7)
    material("black", base=(0.015, 0.015, 0.015), rough=0.6)
    material("steel_galv", base=(0.55, 0.56, 0.56), metal=0.8, rough=0.45)
    material("lintel", base=(0.06, 0.06, 0.06), metal=0.4, rough=0.55)
    material("flue", base=(0.6, 0.6, 0.6), metal=1.0, rough=0.3)
    material("decal_streak", base=(0.04, 0.035, 0.03), rough=0.9,
             alpha_tex=os.path.join(ATEX, "streak_alpha.png"), alpha=cfg.get("streak_alpha", 0.55))
    material("decal_rust", base=srgb((90, 48, 28)), rough=0.9,
             alpha_tex=os.path.join(ATEX, "streak_alpha.png"), alpha=0.5)


# ----------------------------------------------------------------------------------------------- mesh builder
class MB:
    """Accumulates polygons per material; UVs in surface metres unless given."""

    def __init__(self):
        self.parts = {}   # mat -> [verts, faces, {face_index: [uv...]}]

    def _p(self, mat):
        if mat not in self.parts:
            self.parts[mat] = ([], [], {})
        return self.parts[mat]

    def poly(self, pts, mat, uv=None):
        V, F, U = self._p(mat)
        i0 = len(V)
        V.extend([tuple(p) for p in pts])
        F.append(list(range(i0, i0 + len(pts))))
        if uv is not None:
            U[len(F) - 1] = uv

    def quad(self, a, b, c, d, mat, uv=None):
        self.poly([a, b, c, d], mat, uv)

    def mesh(self, verts, faces, mat):
        V, F, U = self._p(mat)
        i0 = len(V)
        V.extend([tuple(v) for v in verts])
        F.extend([[i0 + i for i in f] for f in faces])

    def box(self, c, s, mat, rz=0.0):
        hx, hy, hz = s[0] / 2, s[1] / 2, s[2] / 2
        co, si = math.cos(rz), math.sin(rz)
        P = []
        for z in (-hz, hz):
            for x, y in ((-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)):
                P.append((c[0] + x * co - y * si, c[1] + x * si + y * co, c[2] + z))
        F = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
        self.mesh(P, F, mat)

    def prism(self, poly, z0, z1, mat, top=True, bottom=False):
        n = len(poly)
        for i in range(n):
            a, b = poly[i], poly[(i + 1) % n]
            self.quad((a[0], a[1], z0), (b[0], b[1], z0), (b[0], b[1], z1), (a[0], a[1], z1), mat)
        if top:
            self.poly([(p[0], p[1], z1) for p in poly], mat)
        if bottom:
            self.poly([(p[0], p[1], z0) for p in reversed(poly)], mat)

    def tube(self, path, r, mat, seg=10, caps=True):
        """Round pipe along a 3D polyline."""
        V, F = [], []
        n = len(path)
        rings = []
        for i in range(n):
            p = Vector(path[i])
            if i == 0:
                d = Vector(path[1]) - p
            elif i == n - 1:
                d = p - Vector(path[i - 1])
            else:
                d = (Vector(path[i + 1]) - p).normalized() + (p - Vector(path[i - 1])).normalized()
            d.normalize()
            a = Vector((0, 0, 1)) if abs(d.z) < 0.9 else Vector((1, 0, 0))
            u = d.cross(a).normalized()
            v = d.cross(u).normalized()
            ring = []
            for k in range(seg):
                t = 2 * math.pi * k / seg
                q = p + (u * math.cos(t) + v * math.sin(t)) * r
                ring.append(len(V))
                V.append(tuple(q))
            rings.append(ring)
        for i in range(n - 1):
            A, B = rings[i], rings[i + 1]
            for k in range(seg):
                k2 = (k + 1) % seg
                F.append([A[k], A[k2], B[k2], B[k]])
        if caps:
            F.append(list(reversed(rings[0])))
            F.append(list(rings[-1]))
        self.mesh(V, F, mat)

    def sweep(self, path, prof, mat, closed=False, caps=True, up=None):
        """Extrude profile [(o, z)] (o = offset to the right of the path, z relative to the path point z)
        along a 3D path (x, y, z) with mitred corners in plan."""
        n = len(path)
        if n < 2:
            return
        segs = n if closed else n - 1
        normals = []
        for i in range(segs):
            a, b = path[i], path[(i + 1) % n]
            dx, dy = b[0] - a[0], b[1] - a[1]
            L = math.hypot(dx, dy) or 1e-9
            normals.append((dy / L, -dx / L))
        miters = []
        for i in range(n):
            if closed:
                n0, n1 = normals[i - 1], normals[i % segs]
            else:
                n0 = normals[max(i - 1, 0)]
                n1 = normals[min(i, segs - 1)]
            mx, my = n0[0] + n1[0], n0[1] + n1[1]
            ml = math.hypot(mx, my)
            if ml < 1e-6:
                mx, my, ml = n1[0], n1[1], 1.0
            mx, my = mx / ml, my / ml
            cosv = max(0.25, mx * n1[0] + my * n1[1])
            miters.append((mx / cosv, my / cosv))
        V, F = [], []
        m = len(prof)
        for i in range(n):
            pz = path[i][2] if len(path[i]) > 2 else 0.0
            for o, z in prof:
                V.append((path[i][0] + miters[i][0] * o, path[i][1] + miters[i][1] * o, pz + z))
        rng = n if closed else n - 1
        for i in range(rng):
            i2 = (i + 1) % n
            for j in range(m - 1):
                a, b = i * m + j, i * m + j + 1
                c, d = i2 * m + j + 1, i2 * m + j
                F.append([a, d, c, b])
        if not closed and caps:
            F.append(list(range(0, m)))
            F.append(list(reversed(range((n - 1) * m, n * m))))
        self.mesh(V, F, mat)

    def merge(self, other):
        for mat, (V, F, U) in other.parts.items():
            V0, F0, U0 = self._p(mat)
            i0 = len(V0)
            f0 = len(F0)
            V0.extend(V)
            F0.extend([[i0 + i for i in f] for f in F])
            for k, v in U.items():
                U0[f0 + k] = v

    def to_objects(self, name, collection=None):
        objs = []
        col = collection or bpy.context.scene.collection
        for mat, (V, F, U) in self.parts.items():
            if not F:
                continue
            me = bpy.data.meshes.new(f"{name}_{mat}")
            me.from_pydata(V, [], F)
            me.update()
            _uv_metres(me, U)
            m = _MATS.get(mat) or material(mat)
            me.materials.append(m)
            ob = bpy.data.objects.new(f"{name}_{mat}", me)
            col.objects.link(ob)
            objs.append(ob)
        return objs


def _uv_metres(me, U):
    uvl = me.uv_layers.new(name="UVMap")
    up = Vector((0, 0, 1))
    verts = me.vertices
    for p in me.polygons:
        if p.index in U:
            uvs = U[p.index]
            for k, li in enumerate(p.loop_indices):
                uvl.data[li].uv = uvs[k]
            continue
        n = p.normal
        if abs(n.z) > 0.92:
            t, b = Vector((1, 0, 0)), Vector((0, 1, 0))
        else:
            t = up.cross(n)
            t.normalize()
            b = n.cross(t)
            b.normalize()
        for li in p.loop_indices:
            co = verts[me.loops[li].vertex_index].co
            uvl.data[li].uv = (co.dot(t), co.dot(b))


# ----------------------------------------------------------------------------------------------- facade frame
class Edge:
    """A footprint edge as a facade frame: P(u, z, o) = p0 + t*u + n*o (o > 0 outward)."""

    def __init__(self, p0, p1):
        self.p0 = (p0[0], p0[1])
        self.p1 = (p1[0], p1[1])
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        self.L = math.hypot(dx, dy)
        self.t = (dx / self.L, dy / self.L)
        self.n = (self.t[1], -self.t[0])

    def P(self, u, z, o=0.0):
        return (self.p0[0] + self.t[0] * u + self.n[0] * o, self.p0[1] + self.t[1] * u + self.n[1] * o, z)

    def xy(self, u, o=0.0):
        return (self.p0[0] + self.t[0] * u + self.n[0] * o, self.p0[1] + self.t[1] * u + self.n[1] * o)

    def box(self, mb, u0, u1, z0, z1, o0, o1, mat):
        P = self.P
        pts = [P(u0, z0, o0), P(u1, z0, o0), P(u1, z0, o1), P(u0, z0, o1),
               P(u0, z1, o0), P(u1, z1, o0), P(u1, z1, o1), P(u0, z1, o1)]
        F = [[1, 2, 3, 0], [7, 6, 5, 4], [4, 5, 1, 0], [2, 6, 7, 3], [3, 7, 4, 0], [5, 6, 2, 1]]
        mb.mesh(pts, F, mat)

    def quad(self, mb, u0, u1, z0, z1, o, mat, flip=False, uv=None):
        a, b, c, d = self.P(u0, z0, o), self.P(u1, z0, o), self.P(u1, z1, o), self.P(u0, z1, o)
        if flip:
            mb.quad(d, c, b, a, mat, uv)
        else:
            mb.quad(a, b, c, d, mat, uv)


def wall_planar(mb, e, zb, zt, openings, mat, reveal=0.1, reveal_mat=None, u0=0.0, u1=None):
    """Planar wall [u0, u1] x [zb, zt] with rectangular openings (u0, u1, z0, z1) cut as recesses."""
    u1 = e.L if u1 is None else u1
    rm = reveal_mat or mat
    us = {u0, u1}
    zs = {zb, zt}
    ops = [o for o in openings if o[1] > u0 and o[0] < u1]
    for (a, b, z0, z1) in ops:
        us.update((min(max(u0, a), u1), min(max(u0, b), u1)))
        zs.update(z for z in (z0, z1) if zb < z < zt)
    us = sorted(us)
    zs = sorted(zs)
    for i in range(len(us) - 1):
        ua, ub = us[i], us[i + 1]
        if ub - ua < 1e-5:
            continue
        um = 0.5 * (ua + ub)
        for j in range(len(zs) - 1):
            za, zz = zs[j], zs[j + 1]
            if zz - za < 1e-5:
                continue
            zm = 0.5 * (za + zz)
            if any(a <= um <= b and z0 <= zm <= z1 for (a, b, z0, z1) in ops):
                continue
            e.quad(mb, ua, ub, za, zz, 0.0, mat)
    for (a, b, z0, z1) in ops:
        d = -reveal
        mb.quad(e.P(a, z0, d), e.P(a, z1, d), e.P(a, z1, 0), e.P(a, z0, 0), rm)
        mb.quad(e.P(b, z1, 0), e.P(b, z1, d), e.P(b, z0, d), e.P(b, z0, 0), rm)
        mb.quad(e.P(a, z1, d), e.P(b, z1, d), e.P(b, z1, 0), e.P(a, z1, 0), rm)
        mb.quad(e.P(b, z0, 0), e.P(b, z0, d), e.P(a, z0, d), e.P(a, z0, 0), rm)


def wall_gable_planar(mb, e, z_base, prof, mat, o=0.0):
    """Wall piece under a sloping top: prof [(u, z_top)] (piecewise linear, u increasing), bottom at z_base."""
    for (ua, za), (ub, zb) in zip(prof[:-1], prof[1:]):
        if ub - ua < 1e-5:
            continue
        mb.poly([e.P(ua, z_base, o), e.P(ub, z_base, o), e.P(ub, zb, o), e.P(ua, za, o)], mat)


def weatherboards(mb, e, zb, zt, openings, mat, cover=0.15, butt=0.022, top_o=0.006, u0=0.0, u1=None,
                  zt_fn=None):
    """Bevel-back weatherboards on an edge from zb to zt (or under a sloping top zt_fn(u)), boards lapped so each
    board's butt stands `butt` proud at its bottom and `top_o` at its top. Openings (u0, u1, z0, z1) interrupt
    the boards. Returns the outer face offset at a board bottom (for facings)."""
    u1 = e.L if u1 is None else u1
    nb = int(math.ceil((zt - zb) / cover)) if zt_fn is None else int(math.ceil((max(zt_fn(u0), zt_fn(u1), zt) - zb) / cover))
    for k in range(nb):
        z0 = zb + k * cover
        z1 = z0 + cover
        # spans of u free of openings at this board band
        cuts = [(a, b) for (a, b, oz0, oz1) in openings if oz0 < z1 - 0.01 and oz1 > z0 + 0.01 and b > u0 and a < u1]
        spans = []
        s = u0
        for a, b in sorted(cuts):
            if a > s:
                spans.append((s, min(a, u1)))
            s = max(s, b)
        if s < u1:
            spans.append((s, u1))
        for (a, b) in spans:
            if b - a < 0.01:
                continue
            if zt_fn is None:
                zz1 = min(z1, zt)
                if zz1 <= z0:
                    continue
                f = (zz1 - z0) / cover
                ob = butt
                ot = butt + (top_o - butt) * f
                mb.quad(e.P(a, z0, ob), e.P(b, z0, ob), e.P(b, zz1, ot), e.P(a, zz1, ot), mat)
                mb.quad(e.P(b, z0, 0), e.P(b, z0, ob), e.P(a, z0, ob), e.P(a, z0, 0), mat)   # butt underside
            else:
                # sloping top: clip each board quad against z <= zt_fn(u) by sampling
                ua_list = [a + (b - a) * i / 8 for i in range(9)]
                for ua, ub in zip(ua_list[:-1], ua_list[1:]):
                    ta, tb = zt_fn(ua), zt_fn(ub)
                    if ta <= z0 and tb <= z0:
                        continue
                    za1, zb1 = min(z1, ta), min(z1, tb)
                    fa, fb = (za1 - z0) / cover, (zb1 - z0) / cover
                    mb.quad(e.P(ua, z0, butt), e.P(ub, z0, butt), e.P(ub, max(zb1, z0), butt + (top_o - butt) * max(fb, 0)),
                            e.P(ua, max(za1, z0), butt + (top_o - butt) * max(fa, 0)), mat)
                    mb.quad(e.P(ub, z0, 0), e.P(ub, z0, butt), e.P(ua, z0, butt), e.P(ua, z0, 0), mat)


# ----------------------------------------------------------------------------------------------- joinery
def alu_window(mb, e, u0, u1, z0, z1, layout, o_face, frame_mat="alu", glass_mat="glass", fw=0.045, mw=0.035,
               depth=0.10, interior=True, curtain=None, int_mat="interior"):
    """Aluminium window in the opening [u0,u1]x[z0,z1]; the frame's outer face at offset o_face (negative = set
    back into the wall). layout: list of columns [(width_frac, [(height_frac, kind), ...]), ...] from left to right
    and bottom to top; kind 'fixed' | 'awning' | 'slide'.
    curtain: None | dict(kind='nets'|'drapes'|'blind', ...)."""
    fo1 = o_face
    fo0 = o_face - depth
    # outer frame
    e.box(mb, u0, u1, z0, z0 + fw + 0.01, fo0, fo1 + 0.01, frame_mat)          # sill section (deeper)
    e.box(mb, u0, u1, z1 - fw, z1, fo0, fo1, frame_mat)
    e.box(mb, u0, u0 + fw, z0, z1, fo0, fo1, frame_mat)
    e.box(mb, u1 - fw, u1, z0, z1, fo0, fo1, frame_mat)
    iu0, iu1, iz0, iz1 = u0 + fw, u1 - fw, z0 + fw + 0.01, z1 - fw
    W = iu1 - iu0
    cu = iu0
    tot = sum(c[0] for c in layout)
    for ci, (wf, rows) in enumerate(layout):
        cw = W * wf / tot
        a, b = cu, cu + cw
        if ci > 0:
            e.box(mb, a - mw / 2, a + mw / 2, iz0, iz1, fo0 + 0.01, fo1 - 0.005, frame_mat)
        zc = iz0
        H = iz1 - iz0
        rt = sum(r[0] for r in rows)
        for ri, (hf, kind) in enumerate(rows):
            rh = H * hf / rt
            za, zb_ = zc, zc + rh
            if ri > 0:
                e.box(mb, a, b, za - mw / 2, za + mw / 2, fo0 + 0.01, fo1 - 0.005, frame_mat)
            pa = a + (mw / 2 if ci > 0 else 0)
            pb = b - (mw / 2 if ci < len(layout) - 1 else 0)
            pz0 = za + (mw / 2 if ri > 0 else 0)
            pz1 = zb_ - (mw / 2 if ri < len(rows) - 1 else 0)
            go = fo1 - 0.035
            if kind == "awning":
                # opening sash: its own 30 mm frame standing 8 mm proud of the main frame line
                sw = 0.03
                so1 = fo1 + 0.008
                e.box(mb, pa, pb, pz0, pz0 + sw, so1 - 0.045, so1, frame_mat)
                e.box(mb, pa, pb, pz1 - sw, pz1, so1 - 0.045, so1, frame_mat)
                e.box(mb, pa, pa + sw, pz0, pz1, so1 - 0.045, so1, frame_mat)
                e.box(mb, pb - sw, pb, pz0, pz1, so1 - 0.045, so1, frame_mat)
                e.quad(mb, pa + sw, pb - sw, pz0 + sw, pz1 - sw, so1 - 0.025, glass_mat)
                # stay arm shadow line / handle
                e.box(mb, (pa + pb) / 2 - 0.05, (pa + pb) / 2 + 0.05, pz0 + 0.005, pz0 + 0.025, so1, so1 + 0.012, frame_mat)
            else:
                # fixed pane: glazing bead 15 mm
                bw = 0.015
                e.box(mb, pa, pb, pz0, pz0 + bw, go - 0.01, go + 0.012, frame_mat)
                e.box(mb, pa, pb, pz1 - bw, pz1, go - 0.01, go + 0.012, frame_mat)
                e.box(mb, pa, pa + bw, pz0, pz1, go - 0.01, go + 0.012, frame_mat)
                e.box(mb, pb - bw, pb, pz0, pz1, go - 0.01, go + 0.012, frame_mat)
                e.quad(mb, pa + bw, pb - bw, pz0 + bw, pz1 - bw, go, glass_mat)
            zc = zb_
        cu = b
    if interior:
        room(mb, e, iu0, iu1, iz0, iz1, fo0 - 0.01, int_mat)
    if curtain:
        curtains(mb, e, iu0, iu1, iz0, iz1, fo0 - 0.06, curtain)


def room(mb, e, a0, a1, zl, zh, o, mat="interior", dep=3.2):
    """Dim room box behind a glazed opening: back wall, sides, ceiling and floor."""
    b = o - dep
    A0, A1 = a0 - 1.0, a1 + 1.0
    floor_z = zl - 0.9 if zl > 0.95 else zl - 0.02
    ZH = max(zh + 0.25, floor_z + 2.4)
    e.quad(mb, A0, A1, floor_z, ZH, b, mat)
    mb.quad(e.P(A0, ZH, b), e.P(A1, ZH, b), e.P(A1, ZH, o), e.P(A0, ZH, o), "interior_ceiling")
    mb.quad(e.P(A1, floor_z, o), e.P(A1, floor_z, b), e.P(A0, floor_z, b), e.P(A0, floor_z, o), "interior_dark")
    mb.quad(e.P(A0, floor_z, b), e.P(A0, ZH, b), e.P(A0, ZH, o), e.P(A0, floor_z, o), mat)
    mb.quad(e.P(A1, ZH, o), e.P(A1, ZH, b), e.P(A1, floor_z, b), e.P(A1, floor_z, o), mat)
    # a dark piece of furniture silhouette against the back wall
    W = a1 - a0
    e.box(mb, a0 + 0.2 * W, a0 + 0.2 * W + min(1.6, 0.5 * W), floor_z, floor_z + 0.8, b + 0.05, b + 0.6, "interior_dark")


def curtains(mb, e, a0, a1, zl, zh, o, c):
    kind = c.get("kind", "nets")
    if kind in ("nets", "drapes_nets"):
        # sheer nets across the whole window, hung just behind the glass
        e.quad(mb, a0, a1, zl + 0.01, zh - 0.02, o, c.get("net_mat", "nets"))
    if kind in ("drapes", "drapes_nets"):
        w = (a1 - a0) * c.get("open_frac", 0.18)
        e.quad(mb, a0 - 0.1, a0 + w, zl - 0.15, zh + 0.1, o - 0.04, c.get("mat", "drape"))
        e.quad(mb, a1 - w, a1 + 0.1, zl - 0.15, zh + 0.1, o - 0.04, c.get("mat", "drape"))
    if kind == "blind":
        hb = (zh - zl) * c.get("down_frac", 0.4)
        e.quad(mb, a0, a1, zh - hb, zh, o, c.get("mat", "blind"))
        e.box(mb, a0, a1, zh - hb - 0.03, zh - hb, o - 0.01, o + 0.005, c.get("mat", "blind"))


def ranch_slider(mb, e, u0, u1, z0, z1, o_face, frame_mat="alu", glass_mat="glass", panels=2, slide_side="right",
                 interior=True, curtain=None):
    """Aluminium sliding door ('ranch slider'): outer frame with a low track sill, `panels` leaves; the sliding
    leaf runs on the outer track, 25 mm proud of the fixed leaf, with a vertical D-handle."""
    fw = 0.05
    fo1, fo0 = o_face, o_face - 0.11
    e.box(mb, u0 - 0.01, u1 + 0.01, z0 - 0.01, z0 + 0.03, fo0, fo1 + 0.025, frame_mat)
    e.box(mb, u0, u1, z1 - fw, z1, fo0, fo1, frame_mat)
    e.box(mb, u0, u0 + fw, z0, z1, fo0, fo1, frame_mat)
    e.box(mb, u1 - fw, u1, z0, z1, fo0, fo1, frame_mat)
    iu0, iu1 = u0 + fw, u1 - fw
    pw = (iu1 - iu0) / panels
    sw, rail_b, rail_t = 0.055, 0.09, 0.06
    for k in range(panels):
        a = iu0 + k * pw - (0.02 if k > 0 else 0.0)
        b = iu0 + (k + 1) * pw + (0.02 if k < panels - 1 else 0.0)
        sliding = (k == panels - 1) if slide_side == "right" else (k == 0)
        oo = fo1 - 0.01 if sliding else fo1 - 0.045
        za, zb = z0 + 0.03, z1 - fw
        e.box(mb, a, b, za, za + rail_b, oo - 0.035, oo, frame_mat)
        e.box(mb, a, b, zb - rail_t, zb, oo - 0.035, oo, frame_mat)
        e.box(mb, a, a + sw, za, zb, oo - 0.035, oo, frame_mat)
        e.box(mb, b - sw, b, za, zb, oo - 0.035, oo, frame_mat)
        e.quad(mb, a + sw, b - sw, za + rail_b, zb - rail_t, oo - 0.02, glass_mat)
        if sliding:
            hu = a + sw + 0.03 if slide_side == "right" else b - sw - 0.05
            e.box(mb, hu, hu + 0.022, (za + zb) / 2 - 0.22, (za + zb) / 2 + 0.22, oo, oo + 0.04, frame_mat)
    if interior:
        room(mb, e, iu0, iu1, z0 + 0.05, z1 - fw, fo0 - 0.01)
    if curtain:
        curtains(mb, e, iu0, iu1, z0 + 0.05, z1 - fw, fo0 - 0.06, curtain)


def entry_door(mb, e, u0, u1, z0, z1, o_face, leaf_mat="door", frame_mat="door_frame", glass_mat="glass_obscure",
               style="lites", sidelight=0.0, hw_mat="steel_galv"):
    """Timber entry door in a timber frame; style 'lites' = 1970s door with a vertical strip of small glazed
    lites, 'panel' = flush with grooves. sidelight: width of an obscure-glazed sidelight on the hinge side."""
    fw = 0.06
    e.box(mb, u0, u1, z1 - fw, z1, o_face - 0.12, o_face, frame_mat)
    e.box(mb, u0, u0 + fw, z0, z1, o_face - 0.12, o_face, frame_mat)
    e.box(mb, u1 - fw, u1, z0, z1, o_face - 0.12, o_face, frame_mat)
    e.box(mb, u0, u1, z0 - 0.02, z0 + 0.015, o_face - 0.12, o_face + 0.02, "steel_galv")
    a, b = u0 + fw, u1 - fw
    if sidelight > 0:
        s1 = a + sidelight
        e.box(mb, s1, s1 + fw, z0, z1, o_face - 0.12, o_face, frame_mat)
        e.box(mb, a, s1, z0, z0 + 0.25, o_face - 0.08, o_face - 0.03, frame_mat)
        e.quad(mb, a, s1, z0 + 0.25, z1 - fw, o_face - 0.06, glass_mat)
        a = s1 + fw
    lo = o_face - 0.07
    e.box(mb, a + 0.003, b - 0.003, z0, z1 - fw - 0.003, lo - 0.045, lo, leaf_mat)
    if style == "lites":
        # four small lites in a column offset to the latch side
        cw = 0.16
        cu = a + (b - a) * 0.3
        for k in range(4):
            zz = z0 + 0.9 + k * 0.27
            e.quad(mb, cu, cu + cw, zz, zz + 0.2, lo + 0.001, glass_mat)
            e.box(mb, cu - 0.02, cu + cw + 0.02, zz - 0.02, zz, lo, lo + 0.012, leaf_mat)
    else:
        for k in range(5):
            zz = z0 + 0.3 + k * 0.33
            e.box(mb, a + 0.1, b - 0.1, zz, zz + 0.012, lo - 0.004, lo + 0.002, "black")
    hu = b - 0.09
    e.box(mb, hu - 0.015, hu + 0.015, z0 + 0.95, z0 + 1.1, lo, lo + 0.05, hw_mat)


def garage_door_tilt(mb, e, u0, u1, z0, z1, o_face, mat="garage_door", frame_mat="door_frame", ribs="horizontal"):
    """Pressed-steel tilt door (Garador type) in a timber frame: shallow ribs and a centre handle."""
    fw = 0.07
    e.box(mb, u0 - fw, u1 + fw, z1, z1 + fw, o_face - 0.1, o_face + 0.005, frame_mat)
    e.box(mb, u0 - fw, u0, z0, z1, o_face - 0.1, o_face + 0.005, frame_mat)
    e.box(mb, u1, u1 + fw, z0, z1, o_face - 0.1, o_face + 0.005, frame_mat)
    lo = o_face - 0.05
    e.box(mb, u0 + 0.005, u1 - 0.005, z0 + 0.01, z1 - 0.005, lo - 0.03, lo, mat)
    if ribs == "horizontal":
        n = int((z1 - z0) / 0.12)
        for k in range(1, n):
            zz = z0 + k * (z1 - z0) / n
            e.box(mb, u0 + 0.04, u1 - 0.04, zz - 0.012, zz + 0.012, lo, lo + 0.008, mat)
    elif ribs == "vertical":
        n = int((u1 - u0) / 0.15)
        for k in range(1, n):
            uu = u0 + k * (u1 - u0) / n
            e.box(mb, uu - 0.01, uu + 0.01, z0 + 0.05, z1 - 0.05, lo, lo + 0.008, mat)
    um = (u0 + u1) / 2
    e.box(mb, um - 0.09, um + 0.09, z0 + 0.95, z0 + 1.0, lo, lo + 0.04, "steel_galv")
    # ground runner wear stain on the drive below is left to the lot


# ----------------------------------------------------------------------------------------------- roof
def corrugated_face(mb, face, mat, pitch=0.0762, depth=0.017, samples=6, lift=0.0):
    """Corrugated sheet over one planar roof face (dict pts/plane/base from nzbld.roof). Corrugations run
    down the fall line; the sheet follows the face outline (cut along hips/valleys at sample resolution)."""
    pts = face["pts"]
    a, b, c = face["plane"]
    d = Vector((face["base"][0], face["base"][1], 0.0))
    g = Vector((a, b, 0.0))
    if g.length < 1e-6:
        g = Vector((-d.y, d.x, 0.0))
    g.normalize()
    if d.dot(Vector((-g.y, g.x, 0))) < 0:
        d = -d
    nrm = Vector((-a, -b, 1.0)).normalized()
    P2 = [(p[0], p[1]) for p in pts]
    us = [Vector((x, y, 0)).dot(d) for x, y in P2]
    umin, umax = min(us), max(us)
    o = Vector((0, 0, 0))
    step = pitch / samples
    cols = []
    k0 = math.floor(umin / step)
    k1 = math.ceil(umax / step)
    for k in range(k0, k1 + 1):
        u = min(max(k * step, umin + 1e-4), umax - 1e-4)
        iv = _line_poly_intervals(P2, d, g, u)
        h = depth * 0.5 * (1 - math.cos(2 * math.pi * (k * step) / pitch)) + lift
        cols.append((u, iv, h))
    V, F = [], []
    prev = None
    for u, iv, h in cols:
        cur = []
        for s0, s1 in iv:
            p0 = d * u + g * s0
            p1 = d * u + g * s1
            z0 = a * p0.x + b * p0.y + c
            z1 = a * p1.x + b * p1.y + c
            A = Vector((p0.x, p0.y, z0)) + nrm * h
            B = Vector((p1.x, p1.y, z1)) + nrm * h
            cur.append((len(V), len(V) + 1))
            V.append(tuple(A))
            V.append(tuple(B))
        if prev is not None and len(prev) == len(cur):
            for (pa, pb), (ca, cb) in zip(prev, cur):
                F.append([pa, ca, cb, pb])
        prev = cur
    # orient faces upward
    out = []
    for f in F:
        A, B, C = Vector(V[f[0]]), Vector(V[f[1]]), Vector(V[f[2]])
        nn = (B - A).cross(C - A)
        out.append(f if nn.z >= 0 else list(reversed(f)))
    mb.mesh(V, out, mat)
    return d, g


def _line_poly_intervals(P2, d, g, u):
    """Intervals of s along the line {d*u + g*s} inside the polygon P2."""
    ss = []
    n = len(P2)
    for i in range(n):
        ax, ay = P2[i]
        bx, by = P2[(i + 1) % n]
        ua = ax * d.x + ay * d.y
        ub = bx * d.x + by * d.y
        if (ua - u) * (ub - u) > 0 or abs(ub - ua) < 1e-12:
            continue
        t = (u - ua) / (ub - ua)
        if t < 0 or t > 1:
            continue
        x, y = ax + (bx - ax) * t, ay + (by - ay) * t
        ss.append(x * g.x + y * g.y)
    ss.sort()
    return [(ss[i], ss[i + 1]) for i in range(0, len(ss) - 1, 2)]


def roof_underside(mb, roof, thick, mat):
    """Thin underside of each roof face (so eave/rake edges have thickness)."""
    for f in roof.faces:
        pts = [(p[0], p[1], p[2] - thick) for p in f["pts"]]
        mb.poly(list(reversed(pts)), mat)


def capping(mb, a, b, mat, w=0.15, h=0.04, z_lift=0.02, roof=None):
    """Bent ridge/hip capping along a->b: an inverted V lying on both faces."""
    A, B = Vector(a), Vector(b)
    t = (B - A)
    L = t.length
    if L < 0.05:
        return
    t.normalize()
    side = Vector((-t.y, t.x, 0.0))
    if side.length < 1e-6:
        side = Vector((1, 0, 0))
    side.normalize()
    up = t.cross(side).normalized()
    if up.z < 0:
        up = -up
    prof = []
    for s in (-1, 1):
        q = A + side * (s * w)
        zr = roof.z_top(q.x, q.y) if roof else A.z - 0.05
        prof.append((s * w, (zr - A.z) if zr is not None else -0.05))
    P = []
    for base in (A, B):
        for (o, dz) in ((prof[0][0], prof[0][1]), (0.0, 0.0), (prof[1][0], prof[1][1])):
            q = base + side * o
            P.append((q.x, q.y, base.z + dz + z_lift + (0.012 if o == 0 else 0.004)))
    mb.mesh(P, [[0, 1, 4, 3], [1, 2, 5, 4]], mat)
    mb.mesh(P, [[3, 4, 1, 0], [4, 5, 2, 1]], mat)


def gutter_profile(w=0.125, h=0.115):
    """Quad (D) spouting cross-section, o outward from the fascia face, z relative to the gutter top."""
    return [(0.0, -0.01), (0.0, -h), (w * 0.55, -h), (w * 0.8, -h + 0.02), (w * 0.95, -h * 0.55), (w, -0.02),
            (w + 0.012, 0.0), (w + 0.012, 0.012), (w - 0.008, 0.008)]


def fascia_and_gutter(mb, roof, eave_z=None, fascia_h=0.20, fascia_t=0.025, gutter=True, fascia_mat="fascia",
                      gutter_mat="gutter", **_):
    """Fascia board under every eave edge of the roof outline (at that edge's own height), quad gutter in front.
    Eave edges come from roof.eaves (horizontal outline edges, CCW so e.n points outward)."""
    out = []
    for a, b in roof.eaves:
        A, B = Vector(a), Vector(b)
        e = Edge((A.x, A.y), (B.x, B.y))
        zt = 0.5 * (A.z + B.z) - 0.005
        zf = zt - fascia_h
        e.box(mb, 0.0, e.L, zf, zt, -fascia_t, 0.0, fascia_mat)
        if gutter:
            prof = gutter_profile()
            path = [(*e.P(-0.01, zt - 0.03, 0.0)[:2], zt - 0.03), (*e.P(e.L + 0.01, zt - 0.03, 0.0)[:2], zt - 0.03)]
            mb.sweep(path, prof, gutter_mat, caps=True)
            k = int(e.L / 0.9)
            for i in range(1, k + 1):
                u = i * e.L / (k + 1)
                e.box(mb, u - 0.012, u + 0.012, zt - 0.03 - 0.118, zt - 0.03 + 0.01, 0.0, 0.13, gutter_mat)
        out.append((e, zf, zt))
    return out


def soffits(mb, roof, wall_poly, z_soffit, fascia_t=0.025, mat="soffit"):
    """Horizontal soffit between the wall polygon and the roof outline (minus fascia), as one ring polygon
    split into quads per wall edge (outline and wall polygon are offsets of each other, same vertex count)."""
    O = roof.outline
    W = wall_poly
    if len(O) != len(W):
        return
    from_roof = _offset(O, -fascia_t)
    n = len(W)
    for i in range(n):
        a, b = W[i], W[(i + 1) % n]
        c, d = from_roof[(i + 1) % n], from_roof[i]
        mb.poly([(a[0], a[1], z_soffit), (d[0], d[1], z_soffit), (c[0], c[1], z_soffit), (b[0], b[1], z_soffit)], mat)


def _offset(poly, dd):
    n = len(poly)
    out = []
    for i in range(n):
        p0, p1, p2 = poly[i - 1], poly[i], poly[(i + 1) % n]
        e0 = Vector((p1[0] - p0[0], p1[1] - p0[1])).normalized()
        e1 = Vector((p2[0] - p1[0], p2[1] - p1[1])).normalized()
        n0 = Vector((e0.y, -e0.x))
        n1 = Vector((e1.y, -e1.x))
        m = (n0 + n1)
        if m.length < 1e-6:
            m = n1
        m.normalize()
        cs = max(0.3, m.dot(n1))
        out.append((p1[0] + m.x * dd / cs, p1[1] + m.y * dd / cs))
    return out


def downpipe(mb, x, y, z_top, z_bot, wall_n, mat="gutter", r=0.04, off_wall=0.06, eave_out=0.5):
    """Round downpipe: outlet under the gutter, swan neck back to the wall under the soffit, down the wall."""
    nx, ny = wall_n
    gx, gy = x + nx * eave_out, y + ny * eave_out
    wx, wy = x + nx * off_wall, y + ny * off_wall
    path = [(gx, gy, z_top), (gx, gy, z_top - 0.12), (wx, wy, z_top - 0.38), (wx, wy, z_bot + 0.12), (wx + nx * 0.12, wy + ny * 0.12, z_bot + 0.02)]
    mb.tube(path, r, mat, seg=10)
    zz = z_top - 0.6
    while zz > z_bot + 0.5:
        mb.box((wx - nx * 0.02, wy - ny * 0.02, zz), (0.1 if abs(ny) > 0.5 else 0.03, 0.03 if abs(ny) > 0.5 else 0.1, 0.03), mat)
        zz -= 1.6


def chimney_brick(mb, x, y, w, d, z0, z1, mat="brick_chimney", cap_mat="concrete", rz=0.0, pots=1):
    """Brick chimney stack with a corbelled course near the top, a concrete cap and a flue pot."""
    mb.box((x, y, (z0 + z1) / 2), (w, d, z1 - z0), mat, rz)
    mb.box((x, y, z1 - 0.2), (w + 0.06, d + 0.06, 0.09), mat, rz)
    mb.box((x, y, z1 + 0.04), (w + 0.1, d + 0.1, 0.08), cap_mat, rz)
    for k in range(pots):
        ox = (k - (pots - 1) / 2) * 0.3
        co, si = math.cos(rz), math.sin(rz)
        px, py = x + ox * co, y + ox * si
        mb.tube([(px, py, z1 + 0.08), (px, py, z1 + 0.32)], 0.1, "terracotta", seg=12)


def flue(mb, x, y, z0, z1, r=0.1, mat="flue"):
    """Stainless woodburner flue with a cowl (very common in Queenstown)."""
    mb.tube([(x, y, z0), (x, y, z1)], r, mat, seg=14)
    mb.tube([(x, y, z1), (x, y, z1 + 0.06)], r * 1.9, mat, seg=14)
    mb.tube([(x, y, z1 + 0.18), (x, y, z1 + 0.24)], r * 2.1, mat, seg=14)
    mb.box((x, y, z0 + 0.03), (0.6, 0.6, 0.05), "flashing")


def tv_aerial(mb, x, y, z0, h=2.2, yaw=0.0, mat="steel_galv"):
    """Yagi UHF aerial on a galvanised mast (seen on most older NZ houses)."""
    zt = z0 + h
    mb.tube([(x, y, z0), (x, y, zt)], 0.019, mat, seg=8)
    L = 1.6
    co, si = math.cos(yaw), math.sin(yaw)
    a = (x - co * L * 0.3, y - si * L * 0.3, zt - 0.1)
    b = (x + co * L * 0.7, y + si * L * 0.7, zt - 0.1)
    mb.tube([a, b], 0.008, mat, seg=6)
    for k in range(9):
        t = k / 8
        cx, cy = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
        w = 0.16 if k > 1 else 0.26
        mb.tube([(cx - si * w, cy + co * w, zt - 0.1), (cx + si * w, cy - co * w, zt - 0.1)], 0.004, mat, seg=4)


# ----------------------------------------------------------------------------------------------- render
HDRI = os.path.join(REPO, "data", "assets", "hdri")


def sky_hdri(name, rot_deg=0.0, strength=1.0, sun=None, sun_strength=4.5, sun_lamp=False, overcast_bg=False,
             cam_strength=0.3):
    """Environment from a Poly Haven HDRI (reflections in glass and paint, sky light); optional sun lamp
    sun=(elev, azim) for a clear-sky key when the HDRI is overcast or its own sun is not wanted."""
    sc = bpy.context.scene
    w = bpy.data.worlds.new("World")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    bg = nt.nodes.get("Background")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(rot_deg))
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(os.path.join(HDRI, name + ".hdr"), check_existing=True)
    nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], env.inputs["Vector"])
    # the HDRI lights the scene and is what glass and paint reflect; the camera itself sees a plain sky
    # (the HDRI's own buildings and trees are not New Zealand and would sit at the wrong scale)
    lp = nt.nodes.new("ShaderNodeLightPath")
    cam_bg = nt.nodes.new("ShaderNodeBackground")
    if overcast_bg:
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(tc.outputs["Generated"], sep.inputs[0])
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = (0.62, 0.64, 0.67, 1)
        ramp.color_ramp.elements[1].position = 0.6
        ramp.color_ramp.elements[1].color = (0.9, 0.91, 0.93, 1)
        nt.links.new(sep.outputs["Z"], ramp.inputs[0])
        nt.links.new(ramp.outputs["Color"], cam_bg.inputs["Color"])
    else:
        st = nt.nodes.new("ShaderNodeTexSky")
        st.sky_type = "NISHITA"
        st.sun_elevation = math.radians(sun[0] if sun else 45.0)
        st.sun_rotation = math.radians(90.0) - math.radians(sun[1] if sun else 330.0) + math.pi / 2
        st.sun_disc = False
        st.dust_density = 0.3
        nt.links.new(st.outputs["Color"], cam_bg.inputs["Color"])
    cam_bg.inputs["Strength"].default_value = cam_strength
    nt.links.new(env.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = strength
    mix = nt.nodes.new("ShaderNodeMixShader")
    out = nt.nodes.get("World Output")
    nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs[0])
    nt.links.new(bg.outputs["Background"], mix.inputs[1])
    nt.links.new(cam_bg.outputs["Background"], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    if sun and sun_lamp:
        ld = bpy.data.lights.new("Sun", "SUN")
        ld.energy = sun_strength
        ld.angle = math.radians(0.6)
        ld.color = (1.0, 0.96, 0.9)
        ob = bpy.data.objects.new("Sun", ld)
        sc.collection.objects.link(ob)
        el, az = math.radians(sun[0]), math.radians(sun[1])
        d = Vector((math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el)))
        ob.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()


def sky(sun_elev_deg=40.0, sun_azim_deg=330.0, strength=1.0, sun_strength=4.5, overcast=False):
    sc = bpy.context.scene
    if overcast:
        # bright uniform cloud: grey sky dome, brighter towards the zenith, no sun disc
        w = bpy.data.worlds.new("World")
        sc.world = w
        w.use_nodes = True
        nt = w.node_tree
        bg = nt.nodes.get("Background")
        tc = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(tc.outputs["Generated"], sep.inputs[0])
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.5
        ramp.color_ramp.elements[0].color = (0.55, 0.57, 0.6, 1)
        ramp.color_ramp.elements[1].position = 1.0
        ramp.color_ramp.elements[1].color = (0.95, 0.96, 0.98, 1)
        nt.links.new(sep.outputs["Z"], ramp.inputs[0])
        nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
        bg.inputs["Strength"].default_value = 1.6 * strength
        return None
    w = bpy.data.worlds.new("World")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    bg = nt.nodes.get("Background")
    el = math.radians(sun_elev_deg)
    az = math.radians(sun_azim_deg)
    st = nt.nodes.new("ShaderNodeTexSky")
    st.sky_type = "NISHITA"
    st.sun_elevation = el
    st.sun_rotation = math.radians(90.0) - az + math.pi / 2
    st.sun_disc = False
    st.air_density = 1.0
    st.dust_density = 0.2
    nt.links.new(st.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.28 * strength
    ld = bpy.data.lights.new("Sun", "SUN")
    ld.energy = sun_strength
    ld.angle = math.radians(0.6)
    ld.color = (1.0, 0.96, 0.9)
    ob = bpy.data.objects.new("Sun", ld)
    sc.collection.objects.link(ob)
    d = Vector((math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el)))
    ob.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    return ob


def setup_render(w=1280, h=853, samples=64, exposure=-0.2, look="AgX - Medium High Contrast"):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    sc.cycles.use_denoising = True
    try:
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:  # noqa
        pass
    sc.cycles.max_bounces = 6
    sc.cycles.transmission_bounces = 4
    sc.cycles.transparent_max_bounces = 8
    sc.render.resolution_x = w
    sc.render.resolution_y = h
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    try:
        sc.view_settings.view_transform = "AgX"
        sc.view_settings.look = look
    except Exception:  # noqa
        sc.view_settings.view_transform = "Standard"
    sc.view_settings.exposure = exposure
    sc.render.threads_mode = "FIXED"
    sc.render.threads = 10


def camera(pos, look, lens_mm=28.0, sensor=36.0, name="Cam", shift=(0.0, 0.0)):
    sc = bpy.context.scene
    cd = bpy.data.cameras.new(name)
    cd.lens = lens_mm
    cd.sensor_width = sensor
    cd.sensor_fit = "HORIZONTAL"
    cd.clip_start = 0.1
    cd.clip_end = 3000
    cd.shift_x, cd.shift_y = shift
    ob = bpy.data.objects.new(name, cd)
    sc.collection.objects.link(ob)
    p, l = Vector(pos), Vector(look)
    ob.location = p
    ob.rotation_euler = (l - p).to_track_quat("-Z", "Y").to_euler()
    sc.camera = ob
    return ob


def camera_matrix(R_cw, C, f_px, w, h, sensor=36.0, name="Cam", cx=None, cy=None):
    """Camera from an OpenCV solve: world->camera rotation R, centre C, focal px; principal point offset via
    shift when cx/cy are given."""
    sc = bpy.context.scene
    cd = bpy.data.cameras.new(name)
    cd.sensor_width = sensor
    cd.sensor_fit = "HORIZONTAL"
    cd.lens = f_px / w * sensor
    cd.clip_start = 0.1
    cd.clip_end = 3000
    if cx is not None:
        cd.shift_x = (w / 2 - cx) / w * -1.0
        cd.shift_y = (cy - h / 2) / w
    ob = bpy.data.objects.new(name, cd)
    sc.collection.objects.link(ob)
    R = Matrix(R_cw)
    Rbc = R.transposed() @ Matrix(((1, 0, 0), (0, -1, 0), (0, 0, -1)))
    M = Rbc.to_4x4()
    M.translation = Vector(C)
    ob.matrix_world = M
    sc.camera = ob
    return ob


def render(path):
    bpy.context.scene.render.filepath = path
    bpy.ops.render.render(write_still=True)


# ----------------------------------------------------------------------------------------------- general walls
def clip_below(poly, m, c):
    """Clip a polygon [(u, z)] to z <= m*u + c."""
    out = []
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        fa = a[1] - (m * a[0] + c)
        fb = b[1] - (m * b[0] + c)
        if fa <= 1e-9:
            out.append(a)
        if (fa < -1e-9 and fb > 1e-9) or (fa > 1e-9 and fb < -1e-9):
            t = fa / (fa - fb)
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


def wall_bands(mb, e, top, openings, bands, reveal=0.1, reveal_mat=None, o=0.0, u0=0.0, u1=None):
    """Wall on an edge under a piecewise-linear top line top=[(u, z), ...] (u increasing), made of horizontal
    bands [(z0, z1, mat), ...]; rectangular openings (u0, u1, z0, z1) are cut through as recesses `reveal` deep.
    Band boundaries above the top line are clipped to it, so gable triangles get the band material they sit in."""
    u1 = e.L if u1 is None else u1
    us = {u0, u1}
    for (u, z) in top:
        if u0 < u < u1:
            us.add(u)
    ops = [op for op in openings if op[1] > u0 and op[0] < u1]
    for (a, b, z0, z1) in ops:
        us.update((min(max(u0, a), u1), min(max(u0, b), u1)))
    us = sorted(us)

    def top_at(u):
        for (ua, za), (ub, zb) in zip(top[:-1], top[1:]):
            if ua - 1e-6 <= u <= ub + 1e-6:
                return za + (zb - za) * (u - ua) / max(ub - ua, 1e-9)
        return top[-1][1] if u > top[-1][0] else top[0][1]
    for z0b, z1b, mat in bands:
        zs = {z0b, z1b}
        for (a, b, oz0, oz1) in ops:
            zs.update(z for z in (oz0, oz1) if z0b < z < z1b)
        zs = sorted(zs)
        for i in range(len(us) - 1):
            ua, ub = us[i], us[i + 1]
            if ub - ua < 1e-5:
                continue
            ta, tb = top_at(ua), top_at(ub)
            m = (tb - ta) / (ub - ua)
            c = ta - m * ua
            um = 0.5 * (ua + ub)
            for j in range(len(zs) - 1):
                za, zb = zs[j], zs[j + 1]
                if za >= max(ta, tb) - 1e-6:
                    continue
                zm = 0.5 * (za + min(zb, 0.5 * (ta + tb)))
                if any(a <= um <= b and oz0 <= zm <= oz1 for (a, b, oz0, oz1) in ops):
                    continue
                poly = clip_below([(ua, za), (ub, za), (ub, zb), (ua, zb)], m, c)
                if len(poly) >= 3:
                    mb.poly([e.P(u, z, o) for u, z in poly], mat)
    rm = reveal_mat or bands[0][2]
    for (a, b, z0, z1) in ops:
        d = -reveal
        mb.quad(e.P(a, z0, d), e.P(a, z1, d), e.P(a, z1, o), e.P(a, z0, o), rm)
        mb.quad(e.P(b, z1, o), e.P(b, z1, d), e.P(b, z0, d), e.P(b, z0, o), rm)
        mb.quad(e.P(a, z1, d), e.P(b, z1, d), e.P(b, z1, o), e.P(a, z1, o), rm)
        mb.quad(e.P(b, z0, o), e.P(b, z0, d), e.P(a, z0, d), e.P(a, z0, o), rm)
    return top_at


def roller_door(mb, e, u0, u1, z0, z1, o_face, mat="garage_door", frame_mat="door_frame", pitch=0.075):
    """Steel roller door (curtain of shallow horizontal corrugations) in a timber frame, bottom rail and handle."""
    fw = 0.07
    e.box(mb, u0 - fw, u1 + fw, z1, z1 + fw, o_face - 0.1, o_face + 0.005, frame_mat)
    e.box(mb, u0 - fw, u0, z0, z1, o_face - 0.1, o_face + 0.005, frame_mat)
    e.box(mb, u1, u1 + fw, z0, z1, o_face - 0.1, o_face + 0.005, frame_mat)
    lo = o_face - 0.06
    n = max(2, int((z1 - z0) / pitch))
    V, F = [], []
    rows = []
    for k in range(n * 4 + 1):
        z = z0 + (z1 - z0) * k / (n * 4)
        dd = 0.008 * (0.5 - 0.5 * math.cos(2 * math.pi * k / 4))
        rows.append(len(V))
        V.append(e.P(u0, z, lo + dd))
        V.append(e.P(u1, z, lo + dd))
    for k in range(len(rows) - 1):
        a, b = rows[k], rows[k + 1]
        F.append([a, a + 1, b + 1, b])
    mb.mesh(V, F, mat)
    e.box(mb, u0, u1, z0, z0 + 0.05, lo - 0.01, lo + 0.03, mat)
    um = (u0 + u1) / 2
    e.box(mb, um - 0.07, um + 0.07, z0 + 0.1, z0 + 0.14, lo + 0.02, lo + 0.05, "steel_galv")


def alu_door(mb, e, u0, u1, z0, z1, o_face, frame_mat="alu", glass_mat="glass", rail_z=None, interior=True):
    """Aluminium glazed door (frame 50 mm, stiles 90 mm, bottom rail 150 mm, optional mid rail, lever handle)."""
    fw = 0.05
    fo1, fo0 = o_face, o_face - 0.1
    e.box(mb, u0, u1, z1 - fw, z1, fo0, fo1, frame_mat)
    e.box(mb, u0, u0 + fw, z0, z1, fo0, fo1, frame_mat)
    e.box(mb, u1 - fw, u1, z0, z1, fo0, fo1, frame_mat)
    e.box(mb, u0, u1, z0 - 0.01, z0 + 0.02, fo0, fo1 + 0.02, frame_mat)
    a, b, za, zb = u0 + fw, u1 - fw, z0 + 0.02, z1 - fw
    lo = fo1 - 0.02
    st = 0.09
    e.box(mb, a, a + st, za, zb, lo - 0.04, lo, frame_mat)
    e.box(mb, b - st, b, za, zb, lo - 0.04, lo, frame_mat)
    e.box(mb, a + st, b - st, za, za + 0.15, lo - 0.038, lo - 0.002, frame_mat)
    e.box(mb, a + st, b - st, zb - 0.09, zb, lo - 0.038, lo - 0.002, frame_mat)
    if rail_z:
        e.box(mb, a + st, b - st, rail_z - 0.05, rail_z + 0.05, lo - 0.038, lo - 0.002, frame_mat)
    e.quad(mb, a + st, b - st, za + 0.15, zb - 0.09, lo - 0.02, glass_mat)
    e.box(mb, b - st + 0.02, b - st + 0.05, z0 + 0.95, z0 + 1.05, lo, lo + 0.06, "steel_galv")
    e.box(mb, b - st - 0.1, b - st + 0.05, z0 + 1.0, z0 + 1.02, lo + 0.045, lo + 0.06, "steel_galv")
    if interior:
        room(mb, e, a, b, za, zb, fo0 - 0.01, "interior_dark", dep=2.0)


def vertical_blinds(mb, e, a0, a1, zl, zh, o, mat="blind", w=0.089, open_frac=0.55, seed=0):
    """Vertical blind louvres hanging behind the glass, turned to admit light (seen as stripes)."""
    import random
    rnd = random.Random(seed)
    n = int((a1 - a0) / w)
    ang = math.radians(90 * open_frac)
    for k in range(n):
        uc = a0 + (k + 0.5) * (a1 - a0) / n
        du = 0.5 * w * math.cos(ang)
        do = 0.5 * w * math.sin(ang)
        z1 = zh - 0.02
        z0 = zl + 0.02 + rnd.uniform(0, 0.03)
        mb.quad(e.P(uc - du, z0, o - do), e.P(uc + du, z0, o + do), e.P(uc + du, z1, o + do), e.P(uc - du, z1, o - do), mat)
    e.box(mb, a0, a1, zh - 0.06, zh, o - 0.06, o + 0.03, mat)


def splayed_bay(mb, e, u0, u1, z0, z1, proj, side=0.42, frame_mat="alu", glass_mat="glass", sill_mat="sill_paint",
                cap_mat="flashing_bay", blinds=True, interior=True):
    """Box bay window with splayed (45 deg) sides projecting `proj` from the wall: aluminium frames, fixed centre
    light, narrow side lights, timber sill board below, flashed cap on top, vertical blinds behind."""
    # plan points of the bay outline in (u, o)
    P = [(u0, 0.0), (u0 + proj, proj), (u1 - proj, proj), (u1, 0.0)]
    fw = 0.045
    for (ua, oa), (ub, ob) in zip(P[:-1], P[1:]):
        L = math.hypot(ub - ua, ob - oa)
        t = ((ub - ua) / L, (ob - oa) / L)

        def Q(s, z, d=0.0, ua=ua, oa=oa, t=t):
            # point along the bay face at s from its start, inset d towards the inside
            n = (t[1], -t[0])   # outward of the bay face in (u, o): rotate
            return e.P(ua + t[0] * s - n[0] * d, z, oa + t[1] * s - n[1] * d)
        # frame: head, sill rail, jambs
        for (s0, s1, za, zb) in ((0, L, z1 - fw, z1), (0, L, z0, z0 + fw + 0.01), (0, fw, z0, z1), (L - fw, L, z0, z1)):
            pts = [Q(s0, za, 0.0), Q(s1, za, 0.0), Q(s1, zb, 0.0), Q(s0, zb, 0.0),
                   Q(s0, za, 0.08), Q(s1, za, 0.08), Q(s1, zb, 0.08), Q(s0, zb, 0.08)]
            F = [[0, 1, 2, 3], [5, 4, 7, 6], [4, 5, 1, 0], [3, 2, 6, 7], [4, 0, 3, 7], [1, 5, 6, 2]]
            mb.mesh(pts, F, frame_mat)
        mb.quad(Q(fw, z0 + fw + 0.01, 0.03), Q(L - fw, z0 + fw + 0.01, 0.03), Q(L - fw, z1 - fw, 0.03),
                Q(fw, z1 - fw, 0.03), glass_mat)
        if blinds:
            # vertical blind louvres 50 mm inside the glass of this face, turned half open
            nsl = max(2, int((L - 2 * fw) / 0.089))
            for k in range(nsl):
                sc = fw + (k + 0.5) * (L - 2 * fw) / nsl
                a0 = Q(sc - 0.03, z0 + fw + 0.04, -0.05)
                a1 = Q(sc + 0.03, z0 + fw + 0.04, -0.09)
                b1 = Q(sc + 0.03, z1 - fw - 0.03, -0.09)
                b0 = Q(sc - 0.03, z1 - fw - 0.03, -0.05)
                mb.quad(a0, a1, b1, b0, "blind")
    # sill board and cap: polygons following the bay outline, extended 50 mm
    out = [(u0 - 0.06, 0.0), (u0 + proj - 0.02, proj + 0.06), (u1 - proj + 0.02, proj + 0.06), (u1 + 0.06, 0.0)]
    for (zb, zt, mat) in ((z0 - 0.05, z0, sill_mat), (z1, z1 + 0.03, cap_mat)):
        top = [e.P(u, zt, o) for u, o in out]
        bot = [e.P(u, zb, o) for u, o in out]
        mb.poly(list(reversed(top)), mat) if False else mb.poly(top[::-1], mat)
        mb.poly(bot, mat)
        for i in range(len(out) - 1):
            mb.quad(bot[i], bot[i + 1], top[i + 1], top[i], mat)
    # cap slopes back up to the wall
    mb.quad(e.P(u0 - 0.06, z1 + 0.03, 0.002), e.P(u1 + 0.06, z1 + 0.03, 0.002), e.P(u1 + 0.06, z1 + 0.12, 0.002),
            e.P(u0 - 0.06, z1 + 0.12, 0.002), cap_mat)
    if interior:
        room(mb, e, u0, u1, z0, z1, -0.12)
