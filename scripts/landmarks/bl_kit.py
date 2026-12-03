"""Blender modelling kit for NZ-Drive landmarks (runs inside Blender 4.5, scripted, under scripts/ue_lock.sh).

Geometry is accumulated in pure-Python mesh builders (one per material) and turned into Blender objects at the
end, so a landmark is a handful of objects rather than thousands. Every face gets UVs in surface metres
(walls: u along the wall, v up; roofs: u along the eave, v up the slope; horizontal faces: x, y), the same
contract as the procedural buildings (scripts/nzbld/mesh.py UV0), so textures keep their real scale.

Local frame: metres, x east, y north, z up, z = 0 at the site's z0 (lowest game-terrain height under the
footprint; see lmgeo.py). Footprints are CCW from above; an edge's outward normal is (dy, -dx).
"""
import json
import math
import os

import bpy
from mathutils import Matrix, Vector

REPO = "/home/buzzkill/Projects/nz-drive"
TEXD = os.path.join(REPO, "data", "assets")
LMTEX = os.path.join(REPO, "data", "work", "landmarks", "tex")
FONTS = {
    "serif_bold": "/usr/share/fonts/gsfonts/NimbusRoman-Bold.otf",
    "serif_heavy": "/usr/share/fonts/gsfonts/C059-Bold.otf",
    "serif": "/usr/share/fonts/gsfonts/NimbusRoman-Regular.otf",
    "sans_bold": "/usr/share/fonts/gsfonts/NimbusSans-Bold.otf",
    "sans": "/usr/share/fonts/gsfonts/NimbusSans-Regular.otf",
    "sans_narrow_bold": "/usr/share/fonts/gsfonts/NimbusSansNarrow-Bold.otf",
}


# ----------------------------------------------------------------------------------------------- scene
def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for c in (bpy.data.objects, bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.curves,
              bpy.data.cameras, bpy.data.lights, bpy.data.worlds):
        for x in list(c):
            c.remove(x)
    _MATS.clear()


def std_materials(ground="concrete"):
    if ground == "asphalt":
        material("ground", base=(0.36, 0.36, 0.37), tex="asphalt", tile=4.0, rough=0.85)
    else:
        material("ground", base=(0.42, 0.42, 0.41), tex="concrete", tile=4.0, rough=0.85)
    material("road", base=(0.30, 0.30, 0.31), tex="asphalt", rough=0.8)
    material("context", base=(0.62, 0.62, 0.60), rough=0.9)


# ----------------------------------------------------------------------------------------------- materials
_MATS = {}

# name -> texture stem (dir, stem) and real tile size (m)
TEXLIB = {
    "plaster": (os.path.join(TEXD, "textures_arch_1k"), "painted_plaster_wall_1k", 3.0),
    "stone": (os.path.join(TEXD, "textures_arch_1k"), "stacked_stone_wall_1k", 2.4),
    "concrete": (os.path.join(TEXD, "textures_arch_1k"), "precast_concrete_wall_1k", 3.0),
    "brick": (os.path.join(TEXD, "textures_arch_1k"), "red_brick_03_1k", 2.0),
    "planks": (os.path.join(TEXD, "textures_arch_1k"), "weathered_plank_siding_1k", 2.0),
    "black_planks": (os.path.join(TEXD, "textures_arch_1k"), "black_painted_planks_1k", 2.0),
    "oak": (os.path.join(TEXD, "textures_arch_1k"), "oak_wood_planks_1k", 2.0),
    "slate": (os.path.join(TEXD, "textures_arch_1k"), "castle_wall_slates_1k", 2.0),
    "roofgrey": (os.path.join(TEXD, "textures_arch_1k"), "grey_roof_01_1k", 3.0),
    "corrugated": (os.path.join(TEXD, "textures_2k"), "corrugated_iron_02_2k", 1.5),
    "asphalt": (os.path.join(TEXD, "textures_2k"), "asphalt_04_2k", 4.0),
    "gravel": (os.path.join(TEXD, "textures_2k"), "gravel_road_2k", 3.0),
    "grass": (os.path.join(TEXD, "textures_2k"), "leafy_grass_2k", 3.0),
    "ashlar": (LMTEX, "ashlar", 2.4),
    "ribbed": (LMTEX, "ribbed", 1.9),
}


def lace_material(name, base):
    """Cast-iron lace: alpha-clipped panel, 1 UV unit = 1 m (lace_alpha.png covers 1 m)."""
    if name in _MATS:
        return _MATS[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    N, L = m.node_tree.nodes, m.node_tree.links
    P = N.get("Principled BSDF")
    P.inputs["Base Color"].default_value = (*base, 1.0)
    P.inputs["Roughness"].default_value = 0.5
    P.inputs["Metallic"].default_value = 0.4
    uv = N.new("ShaderNodeTexCoord")
    ta = N.new("ShaderNodeTexImage")
    ta.image = _img(os.path.join(LMTEX, "lace_rgba.png"))
    L.new(uv.outputs["UV"], ta.inputs["Vector"])
    L.new(ta.outputs["Color"], P.inputs["Base Color"])
    # a hard threshold makes the glTF exporter write alphaMode MASK (Nanite draws masked, not translucent)
    gt = N.new("ShaderNodeMath")
    gt.operation = "GREATER_THAN"
    gt.inputs[1].default_value = 0.5
    L.new(ta.outputs["Alpha"], gt.inputs[0])
    L.new(gt.outputs["Value"], P.inputs["Alpha"])
    try:
        m.blend_method = "CLIP"
    except Exception:  # noqa
        pass
    _MATS[name] = m
    return m


def _img(path, noncolor=False):
    if not os.path.exists(path):
        return None
    im = bpy.data.images.load(path, check_existing=True)
    if noncolor:
        im.colorspace_settings.name = "Non-Color"
    return im


def _tinted(path, name, k):
    """Copy of an albedo texture multiplied by k (per channel), saved under data/work/landmarks/tex/tinted/."""
    import numpy as np
    os.makedirs(os.path.join(LMTEX, "tinted"), exist_ok=True)
    out = os.path.join(LMTEX, "tinted", f"{name}_diff.png")
    key = f"{os.path.basename(path)}|{k[0]:.4f},{k[1]:.4f},{k[2]:.4f}"
    tag = out + ".src"
    if not (os.path.exists(out) and os.path.exists(tag) and open(tag).read() == key):
        src = _img(path)
        w, h = src.size
        a = np.empty(w * h * 4, np.float32)
        src.pixels.foreach_get(a)
        a = a.reshape(-1, 4)
        # 8-bit sRGB pixels come back sRGB-encoded: scale in linear light (as the shader multiply did)
        lin = np.power(np.clip(a[:, :3], 0, 1), 2.2) * np.array(k, np.float32)
        a[:, :3] = np.power(np.clip(lin, 0.0, 1.0), 1 / 2.2)
        im = bpy.data.images.new(f"T_{name}", w, h, alpha=False, float_buffer=False)
        im.colorspace_settings.name = "sRGB"
        im.pixels.foreach_set(a.ravel())
        im.filepath_raw = out
        im.file_format = "PNG"
        im.save()
        bpy.data.images.remove(im)
        with open(tag, "w") as f:
            f.write(key)
    return bpy.data.images.load(out, check_existing=True)


def _find_tex(d, stem, suf):
    for ext in (".jpg", ".png"):
        p = os.path.join(d, f"{stem}_{suf}{ext}")
        if os.path.exists(p):
            return p
    return None


def material(name, base=(0.8, 0.8, 0.8), tex=None, tile=None, rough=0.6, metal=0.0, nstr=1.0, tint_tex=True,
             emission=None, glass=False, alpha_tex=None, spec=0.5, coat=0.0, rough_scale=1.0, grime=0.0,
             base_grime=0.0, transmission=0.92, use_diff=True):
    """Principled material on UV0 (metres). tex: key of TEXLIB (diffuse multiplied by `base` when tint_tex)."""
    if name in _MATS:
        return _MATS[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes, nt.links
    P = N.get("Principled BSDF")
    P.inputs["Roughness"].default_value = rough
    P.inputs["Metallic"].default_value = metal
    try:
        P.inputs["Specular IOR Level"].default_value = spec
    except KeyError:
        pass
    if coat:
        try:
            P.inputs["Coat Weight"].default_value = coat
        except KeyError:
            pass
    P.inputs["Base Color"].default_value = (*base, 1.0)
    if glass:
        try:
            P.inputs["Transmission Weight"].default_value = transmission
        except KeyError:
            P.inputs["Transmission"].default_value = transmission
        P.inputs["IOR"].default_value = 1.5
        P.inputs["Roughness"].default_value = 0.02
    if emission is not None:
        try:
            P.inputs["Emission Color"].default_value = (*emission[0], 1.0)
        except KeyError:
            P.inputs["Emission"].default_value = (*emission[0], 1.0)
        P.inputs["Emission Strength"].default_value = emission[1]
    if tex:
        d, stem, t0 = TEXLIB[tex]
        tile = tile or t0
        uv = N.new("ShaderNodeTexCoord")
        mp = N.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (1.0 / tile, 1.0 / tile, 1.0 / tile)
        L.new(uv.outputs["UV"], mp.inputs["Vector"])
        pd = _find_tex(d, stem, "diff") if use_diff else None
        if pd:
            ti = N.new("ShaderNodeTexImage")
            ti.name = "base_tex"
            # the tint is baked into a per-material copy of the texture, so Blender and the glTF export
            # (Unreal) see the same albedo with no shader maths
            ti.image = _tinted(pd, name, tuple(c * 1.6 for c in base)) if tint_tex else _img(pd)
            L.new(mp.outputs["Vector"], ti.inputs["Vector"])
            L.new(ti.outputs["Color"], P.inputs["Base Color"])
        pr = _find_tex(d, stem, "rough")
        if pr:
            tr = N.new("ShaderNodeTexImage")
            tr.image = _img(pr, True)
            L.new(mp.outputs["Vector"], tr.inputs["Vector"])
            if rough_scale != 1.0:
                ms = N.new("ShaderNodeMath")
                ms.operation = "MULTIPLY"
                ms.inputs[1].default_value = rough_scale
                L.new(tr.outputs["Color"], ms.inputs[0])
                L.new(ms.outputs["Value"], P.inputs["Roughness"])
            else:
                L.new(tr.outputs["Color"], P.inputs["Roughness"])
        pn = _find_tex(d, stem, "nor")
        if pn:
            tn = N.new("ShaderNodeTexImage")
            tn.image = _img(pn, True)
            L.new(mp.outputs["Vector"], tn.inputs["Vector"])
            nm = N.new("ShaderNodeNormalMap")
            nm.inputs["Strength"].default_value = nstr
            L.new(tn.outputs["Color"], nm.inputs["Color"])
            L.new(nm.outputs["Normal"], P.inputs["Normal"])
    if glass:
        m["is_glass"] = True
    if grime > 0 or base_grime > 0:
        # weathering: darken crevices and the undersides of ledges (AO) and the bottom metre (splash/grime).
        # Render only: the export bypasses this chain (export_glb), glTF cannot carry it.
        src = P.inputs["Base Color"].links[0].from_socket if P.inputs["Base Color"].is_linked else None
        m["grime"] = True
        cur = src
        if cur is None:
            rgb = N.new("ShaderNodeRGB")
            rgb.outputs[0].default_value = (*base, 1.0)
            cur = rgb.outputs[0]
        if grime > 0:
            ao = N.new("ShaderNodeAmbientOcclusion")
            ao.inputs["Distance"].default_value = 0.6
            mr = N.new("ShaderNodeMapRange")
            mr.inputs["To Min"].default_value = 1.0 - grime
            mr.inputs["To Max"].default_value = 1.0
            L.new(ao.outputs["AO"], mr.inputs["Value"])
            m1 = N.new("ShaderNodeVectorMath")
            m1.operation = "SCALE"
            L.new(cur, m1.inputs[0])
            L.new(mr.outputs["Result"], m1.inputs["Scale"])
            cur = m1.outputs["Vector"]
        if base_grime > 0:
            geo = N.new("ShaderNodeNewGeometry")
            sep = N.new("ShaderNodeSeparateXYZ")
            L.new(geo.outputs["Position"], sep.inputs[0])
            mr2 = N.new("ShaderNodeMapRange")
            mr2.inputs["From Min"].default_value = -0.2
            mr2.inputs["From Max"].default_value = 1.4
            mr2.inputs["To Min"].default_value = 1.0 - base_grime
            mr2.inputs["To Max"].default_value = 1.0
            L.new(sep.outputs["Z"], mr2.inputs["Value"])
            m2 = N.new("ShaderNodeVectorMath")
            m2.operation = "SCALE"
            L.new(cur, m2.inputs[0])
            L.new(mr2.outputs["Result"], m2.inputs["Scale"])
            cur = m2.outputs["Vector"]
        cur.node.name = "grime_out"
        L.new(cur, P.inputs["Base Color"])
    if alpha_tex:
        uv = N.new("ShaderNodeTexCoord")
        ta = N.new("ShaderNodeTexImage")
        ta.image = _img(alpha_tex, True)
        L.new(uv.outputs["UV"], ta.inputs["Vector"])
        L.new(ta.outputs["Color"], P.inputs["Alpha"])
        try:
            m.blend_method = "CLIP"
        except Exception:  # noqa
            pass
    _MATS[name] = m
    return m


# ----------------------------------------------------------------------------------------------- mesh builder
class MB:
    """Accumulates polygons per material; uv computed per face from its plane (metres)."""

    def __init__(self):
        self.parts = {}   # mat -> (verts, faces)

    def _p(self, mat):
        if mat not in self.parts:
            self.parts[mat] = ([], [])
        return self.parts[mat]

    def poly(self, pts, mat):
        V, F = self._p(mat)
        i0 = len(V)
        V.extend([tuple(p) for p in pts])
        F.append(list(range(i0, i0 + len(pts))))

    def quad(self, a, b, c, d, mat):
        self.poly([a, b, c, d], mat)

    def mesh(self, verts, faces, mat):
        V, F = self._p(mat)
        i0 = len(V)
        V.extend([tuple(v) for v in verts])
        F.extend([[i0 + i for i in f] for f in faces])

    def box(self, c, s, mat, rz=0.0):
        """Axis box centred c with size s, rotated rz radians about z."""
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

    def lathe(self, prof, c, mat, seg=12, rz=0.0, square=False):
        """Revolve profile [(r, z)] about the vertical axis through c (x, y, z0). square=True: 4-sided (pier)."""
        if square:
            seg = 4
        rings = []
        V, F = [], []
        for r, z in prof:
            ring = []
            for k in range(seg):
                a = rz + (k + 0.5) * 2 * math.pi / seg if square else rz + k * 2 * math.pi / seg
                rr = r * (math.sqrt(2) if square else 1.0)
                ring.append(len(V))
                V.append((c[0] + rr * math.cos(a), c[1] + rr * math.sin(a), c[2] + z))
            rings.append(ring)
        for j in range(len(rings) - 1):
            A, B = rings[j], rings[j + 1]
            for k in range(seg):
                k2 = (k + 1) % seg
                F.append([A[k], A[k2], B[k2], B[k]])
        if prof[0][0] > 1e-4:
            F.append(list(reversed(rings[0])))
        if prof[-1][0] > 1e-4:
            F.append(list(rings[-1]))
        self.mesh(V, F, mat)

    def sweep(self, path, prof, mat, closed=True, caps=True):
        """Extrude profile [(o, z)] (o = outward offset from the path, z absolute) along a 2D path with mitred
        corners. Outward = right of the path direction (CCW footprint -> outside)."""
        n = len(path)
        if n < 2:
            return
        normals = []
        segs = n if closed else n - 1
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
            for o, z in prof:
                V.append((path[i][0] + miters[i][0] * o, path[i][1] + miters[i][1] * o, z))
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
        for mat, (V, F) in other.parts.items():
            self.mesh(V, F, mat)

    def to_objects(self, name, collection=None):
        """One object per material. Returns list of objects."""
        objs = []
        col = collection or bpy.context.scene.collection
        for mat, (V, F) in self.parts.items():
            if not F:
                continue
            me = bpy.data.meshes.new(f"{name}_{mat}")
            me.from_pydata(V, [], F)
            me.validate(clean_customdata=False)
            me.update()
            _uv_metres(me)
            m = _MATS.get(mat) or material(mat)
            me.materials.append(m)
            ob = bpy.data.objects.new(f"{name}_{mat}", me)
            col.objects.link(ob)
            objs.append(ob)
        return objs


def _uv_metres(me):
    uvl = me.uv_layers.new(name="UVMap")
    up = Vector((0, 0, 1))
    verts = me.vertices
    for p in me.polygons:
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
    """A footprint edge as a facade frame: point(u, z, o) = p0 + t*u + n*o (o > 0 outward)."""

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

    def yaw(self):
        return math.atan2(self.t[1], self.t[0])

    def box(self, mb, u0, u1, z0, z1, o0, o1, mat):
        """Box in the edge frame (u along, z up, o outward)."""
        P = self.P
        pts = [P(u0, z0, o0), P(u1, z0, o0), P(u1, z0, o1), P(u0, z0, o1),
               P(u0, z1, o0), P(u1, z1, o0), P(u1, z1, o1), P(u0, z1, o1)]
        # the (t, n, z) frame is left-handed, so these loops are listed reversed: bottom, top, back(o0),
        # front(o1), left(u0), right(u1), each facing outward
        F = [[1, 2, 3, 0], [7, 6, 5, 4], [4, 5, 1, 0], [2, 6, 7, 3], [3, 7, 4, 0], [5, 6, 2, 1]]
        mb.mesh(pts, F, mat)

    def quad(self, mb, u0, u1, z0, z1, o, mat, flip=False):
        a, b, c, d = self.P(u0, z0, o), self.P(u1, z0, o), self.P(u1, z1, o), self.P(u0, z1, o)
        mb.quad(*(reversed([a, b, c, d]) if flip else (a, b, c, d)), mat)


def wall(mb, e, zb, zt, openings, mat, reveal=0.25, reveal_mat=None):
    """Planar wall over the whole edge from zb to zt (zt may be a function of u) with rectangular openings
    [(u0, u1, z0, z1)] cut through as recesses `reveal` deep (jambs, head, sill faces). The back of each
    recess is left open for a window insert."""
    rm = reveal_mat or mat
    ua0, ua1 = 0.0, e.L
    us = {ua0, ua1}
    zs = {zb, zt}
    for (u0, u1, z0, z1) in openings:
        us.update((min(max(ua0, u0), ua1), min(max(ua0, u1), ua1)))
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
            if any(u0 <= um <= u1 and z0 <= zm <= z1 for (u0, u1, z0, z1) in openings):
                continue
            e.quad(mb, ua, ub, za, zz, 0.0, mat)
    for (u0, u1, z0, z1) in openings:
        d = -reveal
        mb.quad(e.P(u0, z0, d), e.P(u0, z1, d), e.P(u0, z1, 0), e.P(u0, z0, 0), rm)      # left jamb (faces +t)
        mb.quad(e.P(u1, z1, 0), e.P(u1, z1, d), e.P(u1, z0, d), e.P(u1, z0, 0), rm)      # right jamb (faces -t)
        mb.quad(e.P(u0, z1, d), e.P(u1, z1, d), e.P(u1, z1, 0), e.P(u0, z1, 0), rm)      # head soffit (faces down)
        mb.quad(e.P(u1, z0, 0), e.P(u1, z0, d), e.P(u0, z0, d), e.P(u0, z0, 0), rm)      # sill (faces up)


def gable(mb, e, z_eave, z_apex, mat, u_apex=None):
    """Triangular gable wall on an edge (apex at mid-length unless u_apex)."""
    ua = e.L / 2 if u_apex is None else u_apex
    mb.poly([e.P(0, z_eave), e.P(e.L, z_eave), e.P(ua, z_apex)], mat)


def window(mb, e, u0, u1, z0, z1, reveal=0.25, cols=2, rows=2, frame=0.07, bar=0.03, frame_mat="joinery",
           glass_mat="glass", meeting_rail=True, sash_split=0.5, interior=True, interior_mat="interior"):
    """Window insert at the back of a recess: outer frame, sash bars, glass, and a dim room box behind."""
    o = -reveal
    fo0, fo1 = o - 0.05, o + 0.02
    e.box(mb, u0, u1, z0, z0 + frame, fo0, fo1, frame_mat)
    e.box(mb, u0, u1, z1 - frame, z1, fo0, fo1, frame_mat)
    e.box(mb, u0, u0 + frame, z0, z1, fo0, fo1, frame_mat)
    e.box(mb, u1 - frame, u1, z0, z1, fo0, fo1, frame_mat)
    iu0, iu1, iz0, iz1 = u0 + frame, u1 - frame, z0 + frame, z1 - frame
    if meeting_rail and rows >= 2:
        zm = iz0 + (iz1 - iz0) * sash_split
        e.box(mb, iu0, iu1, zm - 0.035, zm + 0.035, fo0, fo1 + 0.01, frame_mat)
    for c in range(1, cols):
        uc = iu0 + (iu1 - iu0) * c / cols
        e.box(mb, uc - bar / 2, uc + bar / 2, iz0, iz1, o - 0.03, o + 0.01, frame_mat)
    rr = rows if not meeting_rail else rows
    for r in range(1, rr):
        if meeting_rail and abs(r / rr - sash_split) < 1e-3:
            continue
        zc = iz0 + (iz1 - iz0) * r / rr
        e.box(mb, iu0, iu1, zc - bar / 2, zc + bar / 2, o - 0.03, o + 0.01, frame_mat)
    e.quad(mb, iu0, iu1, iz0, iz1, o - 0.01, glass_mat)
    if interior:
        # room box behind the glass: back wall 2.5 m in, side walls, ceiling and floor
        dep = 2.5
        b = o - dep
        a0, a1, zl, zh, f = iu0 - 0.6, iu1 + 0.6, iz0 - 0.9, iz1 + 0.4, o - 0.02
        e.quad(mb, a0, a1, zl, zh, b, interior_mat)                                                  # back, faces out
        mb.quad(e.P(a0, zh, b), e.P(a1, zh, b), e.P(a1, zh, f), e.P(a0, zh, f), interior_mat + "_ceiling")  # faces down
        mb.quad(e.P(a1, zl, f), e.P(a1, zl, b), e.P(a0, zl, b), e.P(a0, zl, f), interior_mat)          # floor, faces up
        mb.quad(e.P(a0, zl, b), e.P(a0, zh, b), e.P(a0, zh, f), e.P(a0, zl, f), interior_mat)          # faces +t
        mb.quad(e.P(a1, zh, f), e.P(a1, zh, b), e.P(a1, zl, b), e.P(a1, zl, f), interior_mat)          # faces -t


def door(mb, e, u0, u1, z0, z1, reveal=0.25, leaves=1, panel_mat="door", frame_mat="joinery", glass_top=0.35,
         glass_mat="glass", transom=0.0):
    o = -reveal
    e.box(mb, u0, u1, z1 - 0.07, z1, o - 0.05, o + 0.02, frame_mat)
    e.box(mb, u0, u0 + 0.07, z0, z1, o - 0.05, o + 0.02, frame_mat)
    e.box(mb, u1 - 0.07, u1, z0, z1, o - 0.05, o + 0.02, frame_mat)
    zt = z1 - 0.07
    if transom > 0:
        e.box(mb, u0, u1, zt - transom - 0.06, zt - transom, o - 0.05, o + 0.02, frame_mat)
        e.quad(mb, u0 + 0.07, u1 - 0.07, zt - transom, zt, o - 0.02, glass_mat)
        zt -= transom + 0.06
    w = (u1 - u0 - 0.14) / leaves
    for k in range(leaves):
        a = u0 + 0.07 + k * w
        b = a + w
        e.box(mb, a, b, z0, zt, o - 0.06, o - 0.02, panel_mat)
        if glass_top > 0:
            gz0 = zt - (zt - z0) * glass_top
            e.quad(mb, a + 0.1, b - 0.1, gz0, zt - 0.1, o - 0.015, glass_mat)
        # panel mouldings
        e.box(mb, a + 0.1, b - 0.1, z0 + 0.15, z0 + 0.18, o - 0.02, o - 0.005, panel_mat)


def surround(mb, e, u0, u1, z0, z1, w=0.14, d=0.05, mat="trim", sill=True, sill_d=0.10, hood=None):
    """Architrave around an opening on the facade plane, with sill and optional hood (cornice/pediment)."""
    e.box(mb, u0 - w, u0, z0, z1 + w, 0.0, d, mat)
    e.box(mb, u1, u1 + w, z0, z1 + w, 0.0, d, mat)
    e.box(mb, u0 - w, u1 + w, z1, z1 + w, 0.0, d, mat)
    if sill:
        e.box(mb, u0 - w - 0.05, u1 + w + 0.05, z0 - 0.09, z0, -0.05, sill_d + d, mat)
    if hood == "cornice":
        e.box(mb, u0 - w - 0.08, u1 + w + 0.08, z1 + w, z1 + w + 0.1, 0.0, d + 0.12, mat)
        e.box(mb, u0 - w - 0.12, u1 + w + 0.12, z1 + w + 0.1, z1 + w + 0.16, 0.0, d + 0.18, mat)
    elif hood == "pediment":
        e.box(mb, u0 - w - 0.08, u1 + w + 0.08, z1 + w, z1 + w + 0.1, 0.0, d + 0.12, mat)
        a, b = u0 - w - 0.12, u1 + w + 0.12
        zb = z1 + w + 0.1
        zp = zb + (b - a) * 0.22
        for oo in (0.0, d + 0.16):
            pass
        # triangular pediment as a prism
        P = e.P
        pts_f = [P(a, zb, d + 0.16), P(b, zb, d + 0.16), P((a + b) / 2, zp, d + 0.16)]
        pts_b = [P(a, zb, 0.0), P(b, zb, 0.0), P((a + b) / 2, zp, 0.0)]
        mb.poly(pts_f, mat)
        mb.poly(list(reversed(pts_b)), mat)
        mb.quad(pts_b[1], pts_b[2], pts_f[2], pts_f[1], mat)
        mb.quad(pts_b[2], pts_b[0], pts_f[0], pts_f[2], mat)


def baluster_profile(h):
    """Vase baluster (r, z) for height h."""
    s = h / 0.62
    return [(0.055 * s, 0.0), (0.055 * s, 0.05 * s), (0.035 * s, 0.07 * s), (0.04 * s, 0.11 * s), (0.065 * s, 0.22 * s),
            (0.068 * s, 0.30 * s), (0.05 * s, 0.40 * s), (0.028 * s, 0.50 * s), (0.032 * s, 0.53 * s), (0.045 * s, 0.56 * s),
            (0.05 * s, 0.58 * s), (0.05 * s, 0.62 * s)]


def balustrade(mb, e, u0, u1, zb, h, o=0.0, mat="trim", spacing=0.26, rail_w=0.24, plinth_h=0.12, base_w=0.22):
    """Classical balustrade along an edge segment at outward offset o: plinth, vase balusters, top rail."""
    e.box(mb, u0, u1, zb, zb + plinth_h, o - base_w / 2, o + base_w / 2, mat)
    zr = zb + h - 0.12
    e.box(mb, u0, u1, zr, zb + h, o - rail_w / 2, o + rail_w / 2, mat)
    bh = zr - (zb + plinth_h)
    n = max(1, int((u1 - u0) / spacing))
    prof = baluster_profile(bh)
    for k in range(n):
        u = u0 + (k + 0.5) * (u1 - u0) / n
        x, y = e.xy(u, o)
        mb.lathe(prof, (x, y, zb + plinth_h), mat, seg=8)


def finial(mb, x, y, z, h, mat="trim"):
    s = h / 0.9
    prof = [(0.16 * s, 0.0), (0.16 * s, 0.08 * s), (0.10 * s, 0.10 * s), (0.08 * s, 0.18 * s), (0.17 * s, 0.34 * s),
            (0.17 * s, 0.42 * s), (0.10 * s, 0.55 * s), (0.05 * s, 0.62 * s), (0.08 * s, 0.70 * s), (0.04 * s, 0.82 * s),
            (0.0, 0.9 * s)]
    mb.lathe(prof, (x, y, z), mat, seg=12)


def column(mb, x, y, z0, h, r, mat="trim", base=True, cap=True, seg=16):
    prof = []
    if base:
        prof += [(r * 1.45, 0.0), (r * 1.45, 0.08), (r * 1.25, 0.12), (r * 1.15, 0.18)]
    else:
        prof += [(r, 0.0)]
    prof += [(r, 0.25), (r * 0.98, h * 0.5), (r * 0.86, h - 0.3)]
    if cap:
        prof += [(r * 0.95, h - 0.22), (r * 0.95, h - 0.18), (r * 1.3, h - 0.08), (r * 1.4, h - 0.08), (r * 1.4, h)]
    else:
        prof += [(r * 0.86, h)]
    mb.lathe(prof, (x, y, z0), mat, seg=seg)


def text(body, font, size, mat, extrude=0.02, align="CENTER", spacing=1.0):
    """Text as a mesh: returns (verts, faces) in a local frame: x along the text, y up, z out of the wall."""
    cu = bpy.data.curves.new("txt", "FONT")
    cu.body = body
    cu.font = bpy.data.fonts.load(FONTS.get(font, font), check_existing=True)
    cu.size = size
    cu.extrude = extrude
    cu.align_x = align
    cu.align_y = "BOTTOM_BASELINE"
    cu.resolution_u = 3
    cu.space_character = spacing
    ob = bpy.data.objects.new("txt", cu)
    bpy.context.scene.collection.objects.link(ob)
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    V = [tuple(v.co) for v in me.vertices]
    F = [list(p.vertices) for p in me.polygons]
    bpy.data.objects.remove(ob)
    bpy.data.meshes.remove(me)
    bpy.data.curves.remove(cu)
    return V, F


def text_on(mb, e, body, u, z, size, mat, font="serif_bold", o=0.0, extrude=0.03, align="CENTER", width=None, spacing=1.0):
    """Place text on an edge's facade: baseline at height z, centred at u, standing proud at offset o."""
    V, F = text(body, font, size, mat, extrude, align, spacing)
    if not V:
        return
    if width:
        xs = [v[0] for v in V]
        w = max(xs) - min(xs)
        if w > width:
            k = width / w
            V = [(v[0] * k, v[1] * k, v[2]) for v in V]
    out = []
    for x, y, zz in V:
        # text z (extrusion) is symmetric about 0 when extruded; push it out so its back sits on the wall
        out.append(e.P(u + x, z + y, o + zz + extrude))
    mb.mesh(out, F, mat)


def mat_lace(name, path):
    return material(name, base=(0.08, 0.10, 0.09), rough=0.45, metal=0.5, alpha_tex=path)


# ----------------------------------------------------------------------------------------------- site / context
def load_site(key):
    with open(os.path.join(REPO, "data", "work", "landmarks", "site", key, "site.json")) as f:
        return json.load(f)


def terrain_mesh(key, mat="ground", radius=None):
    import numpy as np
    d = np.load(os.path.join(REPO, "data", "work", "landmarks", "site", key, "terrain.npz"))
    Z, xs, ys = d["z"], d["x"], d["y"]
    mb = MB()
    V = []
    F = []
    H, W = Z.shape
    for j in range(H):
        for i in range(W):
            V.append((float(xs[i]), float(ys[j]), float(Z[j, i])))
    for j in range(H - 1):
        for i in range(W - 1):
            a = j * W + i
            # rows run south (ys decreasing); keep faces pointing up
            F.append([a, a + W, a + W + 1, a + 1] if ys[1] < ys[0] else [a, a + 1, a + W + 1, a + W])
    mb.mesh(V, F, mat)
    return mb


def ground_z(key):
    import numpy as np
    d = np.load(os.path.join(REPO, "data", "work", "landmarks", "site", key, "terrain.npz"))
    Z, xs, ys = d["z"], d["x"], d["y"]

    def f(x, y):
        fx = (x - xs[0]) / (xs[1] - xs[0])
        fy = (y - ys[0]) / (ys[1] - ys[0])
        i = min(max(int(math.floor(fx)), 0), len(xs) - 2)
        j = min(max(int(math.floor(fy)), 0), len(ys) - 2)
        tx, ty = min(max(fx - i, 0), 1), min(max(fy - j, 0), 1)
        z00, z10, z01, z11 = Z[j, i], Z[j, i + 1], Z[j + 1, i], Z[j + 1, i + 1]
        return float((z00 * (1 - tx) + z10 * tx) * (1 - ty) + (z01 * (1 - tx) + z11 * tx) * ty)
    return f


def context_blocks(site, mb, mat="context", skip=()):
    gz = ground_z(site["key"])
    for nb in site["neighbours"]:
        if nb["id"] in skip:
            continue
        poly = nb["poly"]
        if _area(poly) < 0:
            poly = list(reversed(poly))
        z0 = nb["zmin"] - 0.5
        h = nb["h"] + nb["zmin"]
        mb.prism(poly, z0, h, mat)


def roads_mesh(site, mb, mat="road"):
    gz = ground_z(site["key"])
    for r in site["roads"]:
        if r["src"] != "street" and any(rr["src"] == "street" and rr["name"] == r["name"] for rr in site["roads"]):
            continue
        pts = r["pts"]
        w = r["width"] / 2
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            dx, dy = b[0] - a[0], b[1] - a[1]
            L = math.hypot(dx, dy)
            if L < 0.1:
                continue
            nx, ny = dy / L * w, -dx / L * w
            # subdivide so the strip follows the terrain
            k = max(1, int(L / 4))
            for s in range(k):
                t0, t1 = s / k, (s + 1) / k
                p0 = (a[0] + dx * t0, a[1] + dy * t0)
                p1 = (a[0] + dx * t1, a[1] + dy * t1)
                q = [(p0[0] - nx, p0[1] - ny), (p1[0] - nx, p1[1] - ny), (p1[0] + nx, p1[1] + ny), (p0[0] + nx, p0[1] + ny)]
                mb.poly([(x, y, gz(x, y) + 0.04) for x, y in q], mat)


def _area(poly):
    a = 0.0
    for i in range(len(poly)):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % len(poly)]
        a += x0 * y1 - x1 * y0
    return a / 2


def ccw(poly):
    return poly if _area(poly) > 0 else list(reversed(poly))


# ----------------------------------------------------------------------------------------------- render
def setup_render(w=1280, h=853, samples=48):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    try:
        sc.cycles.use_denoising = True
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:  # noqa
        pass
    sc.cycles.max_bounces = 6
    sc.cycles.transmission_bounces = 4
    sc.render.resolution_x = w
    sc.render.resolution_y = h
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    # Standard keeps saturated brand colours (AgX desaturated the PAK'nSAVE yellow to beige)
    try:
        sc.view_settings.view_transform = "Standard"
        sc.view_settings.look = "None"
        sc.view_settings.exposure = -0.35
    except Exception:  # noqa
        pass
    sc.render.threads_mode = "FIXED"
    sc.render.threads = 10


def sky(sun_elev_deg=40.0, sun_azim_deg=330.0, strength=1.0, sun_strength=4.0):
    """Nishita sky + sun lamp. Azimuth: compass bearing the sun is IN (0 = north, 90 = east)."""
    sc = bpy.context.scene
    w = bpy.data.worlds.new("World")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    bg = nt.nodes.get("Background")
    el = math.radians(sun_elev_deg)
    az = math.radians(sun_azim_deg)
    try:
        st = nt.nodes.new("ShaderNodeTexSky")
        st.sky_type = "NISHITA"
        st.sun_elevation = el
        # Blender sky rotation: 0 = sun towards +Y? use: direction (sin az, cos az)
        st.sun_rotation = math.radians(90.0) - az + math.pi / 2
        st.sun_disc = False
        st.air_density = 1.0
        st.dust_density = 0.15
        nt.links.new(st.outputs["Color"], bg.inputs["Color"])
        bg.inputs["Strength"].default_value = 0.25 * strength
    except Exception:  # noqa
        bg.inputs["Color"].default_value = (0.45, 0.6, 0.85, 1)
        bg.inputs["Strength"].default_value = 1.0 * strength
    ld = bpy.data.lights.new("Sun", "SUN")
    ld.energy = sun_strength
    ld.angle = math.radians(0.6)
    ld.color = (1.0, 0.97, 0.92)
    ob = bpy.data.objects.new("Sun", ld)
    sc.collection.objects.link(ob)
    # sun light travels from the sun towards the ground
    d = Vector((math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el)))
    ob.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    return ob


def camera(pos, look, lens_mm=28.0, sensor=36.0, name="Cam", shift=(0.0, 0.0)):
    sc = bpy.context.scene
    cd = bpy.data.cameras.new(name)
    cd.lens = lens_mm
    cd.sensor_width = sensor
    cd.sensor_fit = "HORIZONTAL"
    cd.clip_start = 0.2
    cd.clip_end = 5000
    cd.shift_x, cd.shift_y = shift
    ob = bpy.data.objects.new(name, cd)
    sc.collection.objects.link(ob)
    p, l = Vector(pos), Vector(look)
    ob.location = p
    ob.rotation_euler = (l - p).to_track_quat("-Z", "Y").to_euler()
    sc.camera = ob
    return ob


def camera_matrix(R_cw, C, f_px, w, h, sensor=36.0, name="Cam"):
    """Camera from an OpenCV solve: R_cw world->camera rotation (3x3 list), C camera centre (world), focal px."""
    sc = bpy.context.scene
    cd = bpy.data.cameras.new(name)
    cd.sensor_width = sensor
    cd.sensor_fit = "HORIZONTAL"
    cd.lens = f_px / w * sensor
    cd.clip_start = 0.2
    cd.clip_end = 5000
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


def export_glb(path, objs, name="landmark"):
    """Join the landmark's objects (one per material) into a single mesh and export it as GLB with its
    textures (JPEG) so Unreal's Interchange builds the PBR materials; one Nanite mesh per landmark."""
    bpy.ops.object.select_all(action="DESELECT")
    dup = []
    for o in objs:
        c = o.copy()
        c.data = o.data.copy()
        bpy.context.scene.collection.objects.link(c)
        dup.append(c)
    for c in dup:
        c.select_set(True)
    bpy.context.view_layer.objects.active = dup[0]
    bpy.ops.object.join()
    j = bpy.context.view_layer.objects.active
    j.name = name
    j.data.name = name          # Unreal names the static mesh after the glTF mesh; must differ from the file name
    bpy.ops.object.select_all(action="DESELECT")
    j.select_set(True)
    # game versions of the materials: no render-only grime chain, glass opaque and reflective (Nanite)
    saved = []
    for m in {s.material for s in j.material_slots if s.material}:
        nt = m.node_tree
        P = nt.nodes.get("Principled BSDF")
        if m.get("grime") and P is not None:
            go = nt.nodes.get("grime_out")
            bt = nt.nodes.get("base_tex")
            if go is not None:
                src = bt.outputs["Color"] if bt is not None else None
                saved.append(("grime", m, go))
                for l in list(P.inputs["Base Color"].links):
                    nt.links.remove(l)
                if src is not None:
                    nt.links.new(src, P.inputs["Base Color"])
        if P is not None and "Specular IOR Level" in P.inputs and abs(P.inputs["Specular IOR Level"].default_value - 0.5) > 1e-4:
            # Unreal's glTF import drops KHR_materials_specular (SpecularColorFactor error): export the default
            saved.append(("spec", m, P.inputs["Specular IOR Level"].default_value))
            P.inputs["Specular IOR Level"].default_value = 0.5
        if m.get("is_glass") and P is not None:
            tw = "Transmission Weight" if "Transmission Weight" in P.inputs else "Transmission"
            saved.append(("glass", m, (P.inputs[tw].default_value, tuple(P.inputs["Base Color"].default_value),
                                       P.inputs["Roughness"].default_value)))
            P.inputs[tw].default_value = 0.0
            P.inputs["Base Color"].default_value = (0.035, 0.045, 0.05, 1.0)
            P.inputs["Roughness"].default_value = 0.04
    bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=True, export_apply=True,
                              export_yup=True, export_texcoords=True, export_normals=True, export_materials="EXPORT",
                              export_image_format="JPEG")
    for kind, m, val in saved:
        nt = m.node_tree
        P = nt.nodes.get("Principled BSDF")
        if kind == "spec":
            P.inputs["Specular IOR Level"].default_value = val
            continue
        if kind == "grime":
            for l in list(P.inputs["Base Color"].links):
                nt.links.remove(l)
            nt.links.new(val.outputs[0], P.inputs["Base Color"])
        else:
            tw = "Transmission Weight" if "Transmission Weight" in P.inputs else "Transmission"
            P.inputs[tw].default_value = val[0]
            P.inputs["Base Color"].default_value = val[1]
            P.inputs["Roughness"].default_value = val[2]
    nf = len(j.data.polygons)
    bpy.data.objects.remove(j)
    return nf
