"""Blender (4.5) step of the lots pipeline. Run ONLY under the heavy-job lock:

  NZ_MIN_AVAIL_GB=6 scripts/ue_lock.sh data/tools/blender-4.5.9-linux-x64/blender -b --factory-startup \
      -P scripts/lots/blender_lots.py -- [cars] [assets] [people]

cars   : every parked-car GLB in data/assets/models/parked/incoming/*/model.glb -> normalised GLB
         data/assets/lots/cars/<name>.glb (length along +X, real length, wheels on z = 0, centred, <= 90k tris,
         see-through glass made opaque dark, body paint material renamed 'Paint') + preview render + manifest
assets : the lot meshes (data/assets/lots/meshes/*.obj) laid out and rendered to data/work/lots/preview/assets_*.png
people : people GLBs normalised to standing height on z = 0 (static pose), previews (not shipped unless approved)
"""
import json
import math
import os
import sys

import bpy
import mathutils

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../.."))
INC = os.path.join(REPO, "data/assets/models/parked/incoming")
PINC = os.path.join(REPO, "data/assets/models/people/incoming")
OUTC = os.path.join(REPO, "data/assets/lots/cars")
OUTP = os.path.join(REPO, "data/assets/lots/people")
PREV = os.path.join(REPO, "data/work/lots/preview")
MESHES = os.path.join(REPO, "data/assets/lots/meshes")

# name prefix -> (class, real length m)
CARS = {
    "swift": ("hatch", 3.85), "micra_k11": ("hatch", 3.72), "mazda3_hatch": ("hatch", 4.46), "prius": ("hatch", 4.48),
    "mazda3_sedan": ("sedan", 4.58), "legacy": ("sedan", 4.73), "corolla_wagon95": ("sedan", 4.27),
    "hilux_lp": ("ute", 5.26), "l200": ("ute", 5.18), "ranger_raptor": ("ute", 5.40),
    "tucson": ("suv", 4.48), "cx5": ("suv", 4.54),
    "sprinter06": ("van", 5.93), "sprinter_pass": ("van", 5.91), "rv_scan": ("camper", 7.40),
}
MAX_TRIS = 90000


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def meshes():
    return [o for o in bpy.context.scene.objects if o.type == "MESH"]


def join_all():
    ms = meshes()
    for o in bpy.context.scene.objects:
        o.select_set(False)
    for o in ms:
        o.select_set(True)
        # bake parent transforms
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = mw
    bpy.context.view_layer.objects.active = ms[0]
    for o in [o for o in bpy.context.scene.objects if o.type != "MESH"]:
        bpy.data.objects.remove(o, do_unlink=True)
    bpy.ops.object.select_all(action="SELECT")
    bpy.context.view_layer.objects.active = ms[0]
    # make single-user so transforms can be applied to instanced meshes
    bpy.ops.object.make_single_user(object=True, obdata=True)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    if len(ms) > 1:
        bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    return ob


def bbox(ob):
    bpy.context.view_layer.update()      # matrix_world is stale right after transform_apply without this
    vs = [ob.matrix_world @ v.co for v in ob.data.vertices]
    mn = mathutils.Vector((min(v.x for v in vs), min(v.y for v in vs), min(v.z for v in vs)))
    mx = mathutils.Vector((max(v.x for v in vs), max(v.y for v in vs), max(v.z for v in vs)))
    return mn, mx


def ntris(ob):
    return sum(len(p.vertices) - 2 for p in ob.data.polygons)


def mat_info(ob):
    """area share, base colour, alpha per material slot."""
    me = ob.data
    area = {}
    for p in me.polygons:
        area[p.material_index] = area.get(p.material_index, 0.0) + p.area
    tot = sum(area.values()) or 1.0
    out = []
    for i, slot in enumerate(ob.material_slots):
        m = slot.material
        if m is None:
            continue
        bc, alpha, tex = (0.8, 0.8, 0.8), 1.0, False
        if m.use_nodes:
            for n in m.node_tree.nodes:
                if n.type == "BSDF_PRINCIPLED":
                    v = n.inputs["Base Color"].default_value
                    bc = (v[0], v[1], v[2])
                    alpha = n.inputs["Alpha"].default_value
                    tex = n.inputs["Base Color"].is_linked
                    if n.inputs["Alpha"].is_linked:
                        alpha = min(alpha, 0.5)
                    tr = n.inputs.get("Transmission Weight")
                    if tr is not None and tr.default_value > 0.3:
                        alpha = min(alpha, 0.3)
        out.append({"slot": i, "name": m.name, "share": area.get(i, 0.0) / tot, "bc": bc, "alpha": alpha, "tex": tex,
                    "blend": getattr(m, "surface_render_method", "") or getattr(m, "blend_method", "")})
    return out


def make_opaque_glass(m):
    m.use_nodes = True
    nt = m.node_tree
    for n in nt.nodes:
        if n.type == "BSDF_PRINCIPLED":
            for k in ("Alpha",):
                for l in list(n.inputs[k].links):
                    nt.links.remove(l)
                n.inputs[k].default_value = 1.0
            for l in list(n.inputs["Base Color"].links):
                nt.links.remove(l)
            n.inputs["Base Color"].default_value = (0.018, 0.022, 0.026, 1.0)
            n.inputs["Roughness"].default_value = 0.06
            n.inputs["Metallic"].default_value = 0.0
            t = n.inputs.get("Transmission Weight")
            if t is not None:
                t.default_value = 0.0
    try:
        m.surface_render_method = "DITHERED"
    except Exception:
        pass
    m.blend_method = "OPAQUE" if hasattr(m, "blend_method") else None
    m.name = "Glass"


def is_glassy(mi):
    n = mi["name"].lower()
    return mi["alpha"] < 0.92 or any(k in n for k in ("glass", "window", "vidro", "windshield", "windscreen", "cristal"))


def pick_paint(infos):
    names = ("paint", "body", "carpaint", "car_paint", "exterior", "karosserie", "lak")
    cands = [mi for mi in infos if not is_glassy(mi)]
    for mi in sorted(cands, key=lambda m: -m["share"]):
        if any(k in mi["name"].lower() for k in names) and mi["share"] > 0.05:
            return mi
    def score(mi):
        r, g, b = mi["bc"]
        lum = 0.3 * r + 0.6 * g + 0.1 * b
        if lum < 0.03 and not mi["tex"]:
            return -1
        return mi["share"]
    best = max(cands, key=score) if cands else None
    return best


def setup_render(res=(960, 540)):
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.display.shading.light = "STUDIO"
    sc.display.shading.color_type = "TEXTURE"
    sc.display.shading.show_shadows = True
    sc.display.shading.show_cavity = True
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.image_settings.file_format = "PNG"
    w = bpy.data.worlds.new("w") if not bpy.data.worlds else bpy.data.worlds[0]
    sc.world = w


def add_camera(loc, target, lens=50):
    cam = bpy.data.cameras.new("cam")
    cam.lens = lens
    co = bpy.data.objects.new("cam", cam)
    bpy.context.scene.collection.objects.link(co)
    co.location = loc
    d = mathutils.Vector(target) - mathutils.Vector(loc)
    co.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.camera = co
    return co


def ground(size=30):
    bpy.ops.mesh.primitive_plane_add(size=size, location=(0, 0, 0))
    g = bpy.context.active_object
    m = bpy.data.materials.new("ground")
    m.diffuse_color = (0.35, 0.40, 0.30, 1)
    g.data.materials.append(m)
    return g


def arrow():
    bpy.ops.mesh.primitive_cone_add(radius1=0.25, depth=0.6, location=(0, 0, 0.05), rotation=(0, math.pi / 2, 0))
    a = bpy.context.active_object
    m = bpy.data.materials.new("arrow")
    m.diffuse_color = (1, 0, 0, 1)
    a.data.materials.append(m)
    return a


def do_cars():
    os.makedirs(OUTC, exist_ok=True)
    os.makedirs(PREV, exist_ok=True)
    man = {}
    for d in sorted(os.listdir(INC)):
        key = next((k for k in CARS if d.startswith(k)), None)
        if key is None:
            continue
        cls, length = CARS[key]
        reset()
        bpy.ops.import_scene.gltf(filepath=os.path.join(INC, d, "model.glb"))
        ob = join_all()
        # bake any remaining object transform into the mesh, then work on mesh data directly (no operator context)
        ob.data.transform(ob.matrix_world)
        ob.matrix_world = mathutils.Matrix.Identity(4)
        mn, mx = bbox(ob)
        size = mx - mn
        if size.y > size.x:                      # length along +X
            ob.data.transform(mathutils.Matrix.Rotation(math.pi / 2, 4, "Z"))
            mn, mx = bbox(ob)
            size = mx - mn
        s = length / size.x
        ob.data.transform(mathutils.Matrix.Scale(s, 4))
        mn, mx = bbox(ob)
        ob.data.transform(mathutils.Matrix.Translation((-(mn.x + mx.x) / 2, -(mn.y + mx.y) / 2, -mn.z)))
        ob.data.update()
        t0 = ntris(ob)
        if t0 > MAX_TRIS:
            mod = ob.modifiers.new("dec", "DECIMATE")
            mod.ratio = MAX_TRIS / t0
            mod.use_collapse_triangulate = True
            bpy.ops.object.modifier_apply(modifier=mod.name)
        infos = mat_info(ob)
        glass = [mi["name"] for mi in infos if is_glassy(mi)]
        for mi in infos:
            if is_glassy(mi):
                make_opaque_glass(ob.material_slots[mi["slot"]].material)
        paint = pick_paint(mat_info(ob))
        if paint:
            ob.material_slots[paint["slot"]].material.name = "Paint"
        mn, mx = bbox(ob)
        name = "SM_Car_" + key
        out = os.path.join(OUTC, name + ".glb")
        bpy.ops.object.select_all(action="SELECT")
        bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", use_selection=False, export_apply=True,
                                  export_yup=True, export_image_format="AUTO")
        # preview: 3/4 from +X (the assumed front) and the side
        ground()
        arrow().location = (mx.x + 0.6, 0, 0.05)
        setup_render()
        L = mx.x - mn.x
        for tag, loc in (("front34", (L * 1.1, -L * 0.9, 1.6)), ("side", (0.0, -L * 1.6, 1.0))):
            cam = add_camera(loc, (0, 0, 0.7), lens=40)
            bpy.context.scene.render.filepath = os.path.join(PREV, f"car_{key}_{tag}.png")
            bpy.ops.render.render(write_still=True)
            bpy.data.objects.remove(cam, do_unlink=True)
        man[name] = {"class": cls, "src_dir": d, "length_m": round(mx.x - mn.x, 3), "width_m": round(mx.y - mn.y, 3),
                     "height_m": round(mx.z - mn.z, 3), "tris_in": t0, "tris": ntris(ob), "paint_slot": paint["name"] if paint else None,
                     "glass_made_opaque": glass, "materials": [m.name for m in ob.data.materials if m]}
        print("[lots] car", name, man[name])
    json.dump(man, open(os.path.join(OUTC, "cars_manifest.json"), "w"), indent=1)


def do_assets():
    reset()
    files = sorted(f for f in os.listdir(MESHES) if f.endswith(".obj"))
    cols = 8
    pal = {}
    for i, f in enumerate(files):
        bpy.ops.wm.obj_import(filepath=os.path.join(MESHES, f), forward_axis="Y", up_axis="Z")
        obs = bpy.context.selected_objects
        for ob in obs:
            ob.scale = (0.01, 0.01, 0.01)
            r, c = divmod(i, cols)
            ob.location = (c * 4.0, -r * 4.0, 0)
            for slot in ob.material_slots:
                m = slot.material
                if m is None:
                    continue
                n = m.name.lower()
                col = (0.6, 0.55, 0.5, 1)
                for k, v in (("white", (0.92, 0.92, 0.9, 1)), ("timber", (0.42, 0.33, 0.24, 1)), ("stain", (0.16, 0.11, 0.08, 1)),
                             ("blackalu", (0.03, 0.03, 0.03, 1)), ("silver", (0.55, 0.53, 0.48, 1)), ("wire", (0.6, 0.6, 0.6, 1)),
                             ("galv", (0.65, 0.66, 0.66, 1)), ("schist", (0.45, 0.43, 0.4, 1)), ("render", (0.85, 0.82, 0.75, 1)),
                             ("concrete", (0.7, 0.7, 0.68, 1)), ("lb_red", (0.6, 0.05, 0.04, 1)), ("lb_green", (0.05, 0.3, 0.1, 1)),
                             ("lb_black", (0.03, 0.03, 0.03, 1)), ("lb_white", (0.9, 0.9, 0.9, 1)), ("lb_yellow", (0.85, 0.7, 0.05, 1)),
                             ("lb_blue", (0.05, 0.15, 0.5, 1)), ("binbody", (0.08, 0.16, 0.1, 1)), ("lidred", (0.6, 0.05, 0.04, 1)),
                             ("lidyellow", (0.85, 0.7, 0.05, 1)), ("tank", (0.12, 0.22, 0.14, 1)), ("pine", (0.45, 0.42, 0.3, 1)),
                             ("dark", (0.02, 0.02, 0.02, 1)), ("charcoal", (0.08, 0.08, 0.09, 1)), ("chain", (0.6, 0.62, 0.63, 1)),
                             ("sleeper", (0.3, 0.24, 0.17, 1)), ("crib", (0.65, 0.64, 0.6, 1)), ("block", (0.75, 0.73, 0.68, 1))):
                    if k in n:
                        col = v
                        break
                m.diffuse_color = col
    ground(80).location = (14, -12, 0)
    setup_render((1600, 900))
    bpy.context.scene.display.shading.color_type = "MATERIAL"
    for tag, loc, tgt in (("overview", (14, -40, 18), (14, -12, 0)), ("near", (-3, -8, 2.2), (6, -2, 0.8))):
        cam = add_camera(loc, tgt, lens=35)
        bpy.context.scene.render.filepath = os.path.join(PREV, f"assets_{tag}.png")
        bpy.ops.render.render(write_still=True)
        bpy.data.objects.remove(cam, do_unlink=True)
    names = {i: f[:-4] for i, f in enumerate(files)}
    json.dump(names, open(os.path.join(PREV, "assets_grid_index.json"), "w"), indent=0)


def do_people():
    os.makedirs(OUTP, exist_ok=True)
    man = {}
    for d in sorted(os.listdir(PINC)):
        reset()
        try:
            bpy.ops.import_scene.gltf(filepath=os.path.join(PINC, d, "model.glb"))
        except Exception as ex:
            print("[lots] people import failed", d, ex)
            continue
        ms = meshes()
        if not ms:
            continue
        # evaluated (posed) bounds
        dg = bpy.context.evaluated_depsgraph_get()
        vs = []
        for o in ms:
            e = o.evaluated_get(dg)
            me = e.to_mesh()
            vs += [e.matrix_world @ v.co for v in me.vertices]
            e.to_mesh_clear()
        mn = mathutils.Vector((min(v.x for v in vs), min(v.y for v in vs), min(v.z for v in vs)))
        mx = mathutils.Vector((max(v.x for v in vs), max(v.y for v in vs), max(v.z for v in vs)))
        man[d] = {"bbox_m": [round(mx[i] - mn[i], 3) for i in range(3)]}
        ground(6)
        setup_render((540, 720))
        h = max(mx.z - mn.z, 0.1)
        cam = add_camera(((mn.x + mx.x) / 2 + h * 0.5, mn.y - h * 1.6, mn.z + h * 0.6), ((mn.x + mx.x) / 2, (mn.y + mx.y) / 2, mn.z + h * 0.5), lens=45)
        bpy.context.scene.render.filepath = os.path.join(PREV, f"person_{d}.png")
        bpy.ops.render.render(write_still=True)
    json.dump(man, open(os.path.join(OUTP, "people_preview.json"), "w"), indent=1)


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else ["cars", "assets"]
    if "assets" in args:
        do_assets()
    if "cars" in args:
        do_cars()
    if "people" in args:
        do_people()
    print("[lots] blender done")
