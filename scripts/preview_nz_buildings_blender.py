"""Blender (4.5) offline preview of generated buildings at driver eye height, 5 m and 20 m from the frontage.

Run ONLY under the lock:
  NZ_MIN_AVAIL_GB=6 scripts/ue_lock.sh data/tools/blender-4.5.9-linux-x64/blender -b -noaudio \
      --python scripts/preview_nz_buildings_blender.py -- [--ids a,b,c] [--samples 24] [--res 1280x720]

Reads data/work/buildings/preview/preview_set.json (written by generate_nz_buildings.py --preview) and writes
data/work/buildings/preview/render/bld_<id>_<5m|20m>.png.  Materials are procedural approximations of the
Unreal materials (same slot names, same UV conventions) so proportions, scale of cladding/roof ribs,
openings, roofs and ground contact can be judged before any Unreal run.
"""
import json
import math
import os
import sys

import bpy

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PREV = os.path.join(REPO, "data", "work", "buildings", "preview")
OUT = os.path.join(PREV, "render")
TEX = os.path.join(REPO, "data", "assets", "textures_arch_1k")
NZTEX = os.path.join(REPO, "data", "assets", "buildings_tex")

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
opts = {"ids": None, "samples": 24, "res": "1280x720"}
for i in range(0, len(argv) - 1, 2):
    opts[argv[i].lstrip("-")] = argv[i + 1]
RES = [int(v) for v in opts["res"].split("x")]


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = int(opts["samples"])
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 4
    sc.render.resolution_x, sc.render.resolution_y = RES
    sc.render.film_transparent = False
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"
    sc.view_settings.exposure = -0.6
    w = bpy.data.worlds.new("sky")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    sky = nt.nodes.new("ShaderNodeTexSky")
    sky.sky_type = "NISHITA"
    sky.sun_elevation = math.radians(32)
    sky.sun_rotation = math.radians(330)
    sky.altitude = 400
    sky.air_density = 1.0
    sky.dust_density = 0.6
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 0.22
    out = nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(sky.outputs[0], bg.inputs[0])
    nt.links.new(bg.outputs[0], out.inputs[0])
    sun = bpy.data.lights.new("sun", "SUN")
    sun.energy = 2.6
    sun.angle = math.radians(0.6)
    sun.color = (1.0, 0.96, 0.90)
    so = bpy.data.objects.new("sun", sun)
    so.rotation_euler = (math.radians(58), 0, math.radians(150))
    sc.collection.objects.link(so)


# ------------------------------------------------------------------ material helpers
def mk(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bs = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bs.outputs[0], out.inputs[0])
    return m, nt, bs


def node(nt, typ, **kw):
    n = nt.nodes.new(typ)
    for k, v in kw.items():
        if k.startswith("in_"):
            n.inputs[k[3:].replace("_", " ")].default_value = v
        else:
            setattr(n, k, v)
    return n


def uv(nt, idx):
    n = nt.nodes.new("ShaderNodeUVMap")
    n.uv_map = ["UVMap", "UVMap.001", "UVMap.002"][idx]
    return n


def vcol(nt):
    n = nt.nodes.new("ShaderNodeVertexColor")
    n.layer_name = "Color"
    return n


def sep(nt, src, out=0):
    s = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(src.outputs[out], s.inputs[0])
    return s


def math_n(nt, op, a, b=None, v=None):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    if isinstance(a, (int, float)):
        n.inputs[0].default_value = a
    else:
        nt.links.new(a, n.inputs[0])
    if b is not None:
        if isinstance(b, (int, float)):
            n.inputs[1].default_value = b
        else:
            nt.links.new(b, n.inputs[1])
    return n.outputs[0]


def bump(nt, bs, height, strength=0.6, dist=0.01):
    b = nt.nodes.new("ShaderNodeBump")
    b.inputs["Strength"].default_value = strength
    b.inputs["Distance"].default_value = dist
    nt.links.new(height, b.inputs["Height"])
    nt.links.new(b.outputs[0], bs.inputs["Normal"])
    return b


def tex_img(nt, path, uvsrc, scale, colorspace="sRGB"):
    if not os.path.exists(path):
        return None
    img = bpy.data.images.load(path, check_existing=True)
    img.colorspace_settings.name = colorspace
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (scale, scale, scale)
    nt.links.new(uvsrc, mp.inputs[0])
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = img
    nt.links.new(mp.outputs[0], t.inputs[0])
    return t


def mix_col(nt, a, b, fac, blend="MULTIPLY"):
    n = nt.nodes.new("ShaderNodeMix")
    n.data_type = "RGBA"
    n.blend_type = blend
    n.inputs[0].default_value = fac
    nt.links.new(a, n.inputs[6])
    nt.links.new(b, n.inputs[7])
    return n.outputs[2]


def lap_profile(nt, coord, period, invert=False):
    """sawtooth 0..1 over each board + a dark groove at the lap; returns (height, ao)"""
    f = math_n(nt, "DIVIDE", coord, period)
    fr = math_n(nt, "FRACT", f)
    if invert:
        fr = math_n(nt, "SUBTRACT", 1.0, fr)
    groove = math_n(nt, "SMOOTH_MIN", fr, 0.06)  # small near lap
    ao = math_n(nt, "MULTIPLY", math_n(nt, "MINIMUM", math_n(nt, "MULTIPLY", fr, 12.0), 1.0), 1.0)
    return fr, ao


def build_materials():
    M = {}
    noise_scale = 3.0

    def painted(name, rough=0.55, spec=0.4):
        m, nt, bs = mk(name)
        vc = vcol(nt)
        nt.links.new(vc.outputs[0], bs.inputs["Base Color"])
        bs.inputs["Roughness"].default_value = rough
        return m, nt, bs, vc

    # weatherboards: horizontal bevel-back boards, 150 mm cover
    m, nt, bs, vc = painted("wall_weatherboard", 0.6)
    s = sep(nt, uv(nt, 0))
    fr, ao = lap_profile(nt, s.outputs[1], 0.15, invert=False)
    bump(nt, bs, fr, 1.0, 0.02)
    aon = mix_col(nt, vc.outputs[0], vc.outputs[0], 1.0)
    shade = nt.nodes.new("ShaderNodeMapRange")
    nt.links.new(ao, shade.inputs[0])
    shade.inputs[3].default_value = 0.55
    shade.inputs[4].default_value = 1.0
    mul = nt.nodes.new("ShaderNodeMix")
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    mul.inputs[0].default_value = 1.0
    nt.links.new(vc.outputs[0], mul.inputs[6])
    cmb = nt.nodes.new("ShaderNodeCombineColor")
    for k in range(3):
        nt.links.new(shade.outputs[0], cmb.inputs[k])
    nt.links.new(cmb.outputs[0], mul.inputs[7])
    nt.links.new(mul.outputs[2], bs.inputs["Base Color"])
    M["wall_weatherboard"] = m

    # board & batten: vertical battens every 0.3 m
    m, nt, bs, vc = painted("wall_board_batten", 0.6)
    s = sep(nt, uv(nt, 0))
    f = math_n(nt, "FRACT", math_n(nt, "DIVIDE", s.outputs[0], 0.3))
    bat = math_n(nt, "LESS_THAN", f, 0.17)
    bump(nt, bs, bat, 0.8, 0.02)
    M["wall_board_batten"] = m

    # cedar: vertical shiplap 0.14 m, stained timber with streaks
    m, nt, bs, vc = painted("wall_cedar", 0.65)
    s = sep(nt, uv(nt, 0))
    f = math_n(nt, "FRACT", math_n(nt, "DIVIDE", s.outputs[0], 0.14))
    gr = math_n(nt, "LESS_THAN", f, 0.06)
    bump(nt, bs, math_n(nt, "SUBTRACT", 1.0, gr), 0.6, 0.01)
    wood = node(nt, "ShaderNodeTexNoise", in_Scale=1.0)
    mp = node(nt, "ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (40.0, 0.6, 1.0)
    nt.links.new(uv(nt, 0).outputs[0], mp.inputs[0])
    nt.links.new(mp.outputs[0], wood.inputs[0])
    base = (0.42, 0.27, 0.16, 1)
    rgb = node(nt, "ShaderNodeRGB")
    rgb.outputs[0].default_value = base
    mixw = nt.nodes.new("ShaderNodeMix")
    mixw.data_type = "RGBA"
    mixw.blend_type = "MULTIPLY"
    nt.links.new(wood.outputs[0], mixw.inputs[0])
    nt.links.new(rgb.outputs[0], mixw.inputs[6])
    nt.links.new(rgb.outputs[0], mixw.inputs[7])
    tinted = mix_col(nt, mixw.outputs[2], vc.outputs[0], 1.0)
    nt.links.new(tinted, bs.inputs["Base Color"])
    M["wall_cedar"] = m

    # plaster: fine noise bump
    m, nt, bs, vc = painted("wall_plaster", 0.85)
    nz = node(nt, "ShaderNodeTexNoise", in_Scale=60.0)
    nt.links.new(uv(nt, 0).outputs[0], nz.inputs[0])
    bump(nt, bs, nz.outputs[0], 0.15, 0.004)
    M["wall_plaster"] = m

    # brick: Poly Haven red_brick_03 (1 m tile) tinted by the building's brick colour
    m, nt, bs, vc = painted("wall_brick", 0.85)
    t = tex_img(nt, os.path.join(TEX, "red_brick_03_1k_diff.jpg"), uv(nt, 0).outputs[0], 1.0)
    if t:
        nt.links.new(mix_col(nt, t.outputs[0], vc.outputs[0], 1.0), bs.inputs["Base Color"])
        tn = tex_img(nt, os.path.join(TEX, "red_brick_03_1k_nor.jpg"), uv(nt, 0).outputs[0], 1.0, "Non-Color")
        if tn:
            nm = nt.nodes.new("ShaderNodeNormalMap")
            nt.links.new(tn.outputs[0], nm.inputs[1])
            nt.links.new(nm.outputs[0], bs.inputs["Normal"])
    M["wall_brick"] = m

    # schist: stacked stone photo texture (world-scale ~1.8 m per tile)
    m, nt, bs, vc = painted("wall_schist", 0.85)
    t = tex_img(nt, os.path.join(TEX, "castle_wall_slates_1k_diff.jpg"), uv(nt, 0).outputs[0], 1 / 2.5)
    if t:
        mp0 = t.inputs[0].links[0].from_node
        hsv = nt.nodes.new("ShaderNodeHueSaturation")
        hsv.inputs["Saturation"].default_value = 0.5
        hsv.inputs["Value"].default_value = 1.2
        nt.links.new(t.outputs[0], hsv.inputs["Color"])
        nt.links.new(mix_col(nt, hsv.outputs[0], vc.outputs[0], 1.0), bs.inputs["Base Color"])
        tn = tex_img(nt, os.path.join(TEX, "castle_wall_slates_1k_nor.jpg"), uv(nt, 0).outputs[0], 1 / 2.5, "Non-Color")
        if tn:
            nm = nt.nodes.new("ShaderNodeNormalMap")
            nt.links.new(tn.outputs[0], nm.inputs[1])
            nm.inputs[0].default_value = 1.0
            nt.links.new(nm.outputs[0], bs.inputs["Normal"])
    M["wall_schist"] = m

    # profiled metal wall: vertical trapezoid ribs every 0.2 m
    m, nt, bs, vc = painted("wall_metal", 0.4)
    bs.inputs["Metallic"].default_value = 0.5
    s = sep(nt, uv(nt, 0))
    f = math_n(nt, "FRACT", math_n(nt, "DIVIDE", s.outputs[0], 0.19))
    rib = math_n(nt, "LESS_THAN", f, 0.2)
    bump(nt, bs, rib, 0.7, 0.02)
    M["wall_metal"] = m

    m, nt, bs, vc = painted("wall_concrete", 0.9)
    nz = node(nt, "ShaderNodeTexNoise", in_Scale=6.0)
    nt.links.new(uv(nt, 0).outputs[0], nz.inputs[0])
    s = sep(nt, uv(nt, 0))
    j = math_n(nt, "LESS_THAN", math_n(nt, "FRACT", math_n(nt, "DIVIDE", s.outputs[0], 3.0)), 0.006)
    bump(nt, bs, math_n(nt, "SUBTRACT", nz.outputs[0], j), 0.3, 0.01)
    M["wall_concrete"] = m

    # roofs: ribs run down the slope -> pattern across u
    def roof(name, period, kind, metal=0.05, rough=0.4):
        m, nt, bs, vc = painted(name, rough)
        bs.inputs["Metallic"].default_value = metal
        s = sep(nt, uv(nt, 0))
        f = math_n(nt, "DIVIDE", s.outputs[0], period)
        if kind == "sin":
            h = math_n(nt, "SINE", math_n(nt, "MULTIPLY", f, 6.2832))
            bump(nt, bs, h, 1.0, 0.02)
        elif kind == "trap":
            fr = math_n(nt, "FRACT", f)
            rib = math_n(nt, "LESS_THAN", fr, 0.16)
            bump(nt, bs, rib, 1.0, 0.03)
        elif kind == "tile":
            fr = math_n(nt, "FRACT", math_n(nt, "DIVIDE", s.outputs[1], 0.33))
            fr2 = math_n(nt, "SINE", math_n(nt, "MULTIPLY", f, 6.2832))
            bump(nt, bs, math_n(nt, "ADD", math_n(nt, "MULTIPLY", fr, -1.0), math_n(nt, "MULTIPLY", fr2, 0.3)), 0.8, 0.02)
        return m
    M["roof_corrugate"] = roof("roof_corrugate", 0.0762, "sin")
    M["roof_trimdek"] = roof("roof_trimdek", 0.19, "trap")
    M["roof_tile"] = roof("roof_tile", 0.30, "tile", 0.0, 0.8)
    m, nt, bs, vc = painted("roof_membrane", 0.9)
    M["roof_membrane"] = m
    for name, r_, mt in (("trim_paint", 0.5, 0.0), ("roof_underside", 0.7, 0.0), ("frame_timber", 0.45, 0.0), ("appliance", 0.4, 0.0),
                         ("metal_trim", 0.35, 0.55), ("sign", 0.5, 0.0)):
        m, nt, bs, vc = painted(name, r_)
        bs.inputs["Metallic"].default_value = mt
        M[name] = m
    # foundation / ground (vertex colour)
    m, nt, bs, vc = painted("foundation", 0.9)
    nz = node(nt, "ShaderNodeTexNoise", in_Scale=4.0)
    nt.links.new(uv(nt, 0).outputs[0], nz.inputs[0])
    nt.links.new(mix_col(nt, vc.outputs[0], nz.outputs[0], 0.25, "OVERLAY"), bs.inputs["Base Color"])
    M["foundation"] = m
    # deck boards
    m, nt, bs, vc = painted("deck_timber", 0.7)
    s = sep(nt, uv(nt, 0))
    f = math_n(nt, "FRACT", math_n(nt, "DIVIDE", s.outputs[1], 0.14))
    bump(nt, bs, math_n(nt, "LESS_THAN", f, 0.93), 0.5, 0.008)
    M["deck_timber"] = m
    # garage door: horizontal panels on UV1
    m, nt, bs, vc = painted("door_garage", 0.45)
    s = sep(nt, uv(nt, 1))
    f = math_n(nt, "FRACT", math_n(nt, "MULTIPLY", s.outputs[1], 4.0))
    bump(nt, bs, math_n(nt, "GREATER_THAN", f, 0.03), 0.6, 0.01)
    M["door_garage"] = m
    m, nt, bs, vc = painted("door_entry", 0.45)
    M["door_entry"] = m
    # glass: dark reflective with a dim interior (vertex colour B = lights)
    m, nt, bs = mk("glass")
    bs.inputs["Base Color"].default_value = (0.02, 0.025, 0.03, 1)
    bs.inputs["Roughness"].default_value = 0.03
    bs.inputs["Specular IOR Level"].default_value = 1.0
    vc = vcol(nt)
    s = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(vc.outputs[0], s.inputs[0])
    em = math_n(nt, "MULTIPLY", s.outputs[2], 0.05)
    nt.links.new(em, bs.inputs["Emission Strength"])
    bs.inputs["Emission Color"].default_value = (0.9, 0.75, 0.55, 1)
    M["glass"] = m
    return M


def bind(M):
    for ob in bpy.context.scene.objects:
        if ob.type != "MESH":
            continue
        for slot in ob.material_slots:
            if slot.material is None:
                continue
            base = slot.material.name.split(".")[0]
            if base in M:
                slot.material = M[base]


KIT_DIR = os.path.join(REPO, "data", "assets", "buildings_kit")


def kit_material(M, key, rgb, metal=0.3, rough=0.35):
    name = f"kit_{key}_{'%.2f_%.2f_%.2f' % tuple(rgb)}"
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    m, nt, bs = mk(name)
    bs.inputs["Base Color"].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
    bs.inputs["Metallic"].default_value = metal
    bs.inputs["Roughness"].default_value = rough
    return m


def place_kit(kit, M):
    """Instance authored kit parts (data/assets/buildings_kit) at the generator's openings."""
    if not kit:
        return
    src = {}
    hidden = bpy.data.collections.new("kit_src")
    for k in kit:
        part = k["part"]
        if part not in src:
            path = os.path.join(KIT_DIR, part + ".glb")
            if not os.path.exists(path):
                src[part] = None
                continue
            before = set(bpy.data.objects)
            bpy.ops.import_scene.gltf(filepath=path)
            new = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
            src[part] = new[0] if new else None
            for o in new:
                for c in o.users_collection:
                    c.objects.unlink(o)
                hidden.objects.link(o)
        so = src[part]
        if so is None:
            continue
        ob = so.copy()
        ob.data = so.data.copy()
        bpy.context.scene.collection.objects.link(ob)
        from mathutils import Matrix
        base = so.matrix_world.copy()
        base.translation = (0.0, 0.0, 0.0)
        ob.matrix_world = Matrix.Translation(k["pos"]) @ Matrix.Rotation(math.radians(k["yaw_en"]), 4, "Z") @ base
        rgb = k.get("rgb", [0.8, 0.8, 0.8])
        for slot in ob.material_slots:
            base = slot.material.name.split(".")[0] if slot.material else ""
            if base == "glass":
                slot.material = M["glass"]
            elif base in ("frame", "sill"):
                slot.material = kit_material(M, "frame", rgb, 0.25 if not part.startswith("timber") else 0.0, 0.35)
            elif base == "flash":
                slot.material = kit_material(M, "flash", [min(1, c * 1.05) for c in rgb], 0.3, 0.4)
            elif base == "timber":
                slot.material = kit_material(M, "timber", [0.86, 0.85, 0.81], 0.0, 0.5)
            elif base == "door":
                slot.material = kit_material(M, "door", rgb if part.startswith("garage") else [0.16, 0.2, 0.24], 0.1, 0.45)
            elif base in ("metal",):
                slot.material = kit_material(M, "metal", [0.6, 0.6, 0.6], 0.9, 0.3)
            elif base in ("rubber", "grille"):
                slot.material = kit_material(M, "rubber", [0.03, 0.03, 0.03], 0.0, 0.7)
            elif base == "appliance":
                slot.material = kit_material(M, "appliance", [0.88, 0.88, 0.86], 0.0, 0.4)


def look_at(cam, target):
    from mathutils import Vector
    d = Vector(target) - cam.location
    cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def main():
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(PREV, "preview_set.json")) as f:
        items = json.load(f)
    ids = set(opts["ids"].split(",")) if opts["ids"] else None
    for it in items:
        if ids and it["id"] not in ids:
            continue
        reset()
        M = build_materials()
        bpy.ops.import_scene.gltf(filepath=it["glb"])
        bpy.ops.import_scene.gltf(filepath=it["ground"])
        bind(M)
        place_kit(it.get("kit", []), M)
        cam_d = bpy.data.cameras.new("cam")
        cam_d.lens = 20.0  # ~84 deg horizontal on 36 mm: close to a driving-game FOV
        cam_d.clip_start = 0.1
        cam_d.clip_end = 2000
        cam = bpy.data.objects.new("cam", cam_d)
        bpy.context.scene.collection.objects.link(cam)
        bpy.context.scene.camera = cam
        for tag, cdat in it["cams"].items():
            cam.location = cdat["pos"]
            look_at(cam, cdat["target"])
            bpy.context.scene.render.filepath = os.path.join(OUT, f"bld_{it['id']}_{tag}.png")
            bpy.ops.render.render(write_still=True)
            print("rendered", bpy.context.scene.render.filepath, flush=True)


main()
