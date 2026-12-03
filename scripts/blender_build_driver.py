"""
Blender (headless) half of the driver builder. Run by scripts/build_driver.py:
  blender -b --factory-startup --python scripts/blender_build_driver.py -- <out.glb> <mh_assets_dir> <config.json>

Builds a seated driver from the CC0 MakeHuman system assets with MPFB 2 (GPL add-on, CC0 output):
human (macro sliders from config) + skin + eyes + eyebrows + eyelashes + hair + clothes + shoes, game_engine rig,
posed seated with hands on the wheel at 9-and-3, armature applied, joined into one mesh, origin at the H-point
(pelvis), exported as glTF binary. Blender space: character faces -Y, +Z up.
"""
import json
import math
import os
import sys

import bpy
from mathutils import Matrix, Vector

argv = sys.argv[sys.argv.index("--") + 1:]
OUT, ASSETS, CFG = argv[0], argv[1], argv[2]
cfg = json.load(open(CFG))
FIT = json.load(open(argv[3])) if len(argv) > 3 and argv[3] else None  # per-car fit (vehicles_build/<car>/driver_fit.json)
if FIT:
    cfg.setdefault("pose", {})["recline_deg"] = FIT.get("recline_deg", 24.0)


def log(*a):
    print("[blender_build_driver]", *a, flush=True)


mpfb = None
for mod_name in ("bl_ext.user_default.mpfb", "bl_ext.blender_org.mpfb", "mpfb"):
    try:
        mpfb = __import__(mod_name, fromlist=["services"])
        break
    except ImportError:
        continue
if mpfb is None:
    raise SystemExit("MPFB extension not installed")
from importlib import import_module
pkg = mpfb.__name__
HumanService = import_module(pkg + ".services.humanservice").HumanService

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)

TargetService = import_module(pkg + ".services.targetservice").TargetService
macro = TargetService.get_default_macro_info_dict()
for k, v in cfg.get("macro", {}).items():
    macro[k] = v
basemesh = HumanService.create_human(macro_detail_dict=macro)

A = lambda *p: os.path.join(ASSETS, *p)
HumanService.set_character_skin(A("skins", cfg["skin"], cfg["skin"] + ".mhmat"), basemesh, skin_type="GAMEENGINE")
HumanService.add_builtin_rig(basemesh, "game_engine")
# proxies are added after the rig so MPFB binds them to it (else they stay in the rest pose)
for kind, rel in (("Eyes", cfg.get("eyes")), ("Eyebrows", cfg.get("eyebrows")), ("Eyelashes", cfg.get("eyelashes")),
                  ("Hair", cfg.get("hair"))):
    if rel:
        HumanService.add_mhclo_asset(A(*rel.split("/")), basemesh, asset_type=kind, subdiv_levels=0, material_type="MAKESKIN")
for rel in cfg.get("clothes", []):
    HumanService.add_mhclo_asset(A(*rel.split("/")), basemesh, asset_type="Clothes", subdiv_levels=0, material_type="MAKESKIN")

rig = basemesh.parent if basemesh.parent and basemesh.parent.type == "ARMATURE" else next(o for o in bpy.data.objects if o.type == "ARMATURE")
log("rig", rig.name, "scale", tuple(rig.scale), "children", [c.name for c in rig.children])

# ------------------------------------------------------------------ seated driving pose (armature space aiming)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="POSE")
pb = rig.pose.bones
for b in pb:
    b.rotation_mode = "QUATERNION"
    b.rotation_quaternion = (1, 0, 0, 0)
bpy.context.view_layer.update()

F = Vector((0, -1, 0))   # forward
U = Vector((0, 0, 1))    # up
Lft = Vector((1, 0, 0))  # character's left


def d(fwd, up, left):
    v = F * fwd + U * up + Lft * left
    return v.normalized()


pose = cfg.get("pose", {})
recline = math.radians(pose.get("recline_deg", 22.0))
aims = [
    ("pelvis", d(-math.sin(recline) * 0.5, math.cos(recline), 0)),
    ("spine_01", d(-math.sin(recline), math.cos(recline), 0)),
    ("spine_02", d(-math.sin(recline) * 0.9, math.cos(recline), 0)),
    ("spine_03", d(-math.sin(recline) * 0.6, math.cos(recline), 0)),
    ("neck_01", d(0.18, 0.98, 0)),
    ("head", d(0.05, 1.0, 0)),
    ("thigh_l", d(0.97, 0.18, 0.12)), ("thigh_r", d(0.97, 0.18, -0.12)),
    ("calf_l", d(0.78, -0.62, 0.0)), ("calf_r", d(0.78, -0.62, 0.0)),
    ("foot_l", d(0.85, -0.25, 0.05)), ("foot_r", d(0.85, -0.25, -0.05)),
    ("clavicle_l", d(0.1, 0.0, 1.0)), ("clavicle_r", d(0.1, 0.0, -1.0)),
    ("upperarm_l", d(0.42, -0.85, 0.18)), ("upperarm_r", d(0.42, -0.85, -0.18)),
    ("lowerarm_l", d(0.88, 0.45, -0.03)), ("lowerarm_r", d(0.88, 0.45, 0.03)),
    ("hand_l", d(0.75, 0.50, -0.30)), ("hand_r", d(0.75, 0.50, 0.30)),
]


def aim(name, want):
    if name not in pb:
        log("missing bone", name)
        return
    b = pb[name]
    M = b.matrix.copy()  # armature space
    cur = (M.to_3x3() @ Vector((0, 1, 0))).normalized()
    q = cur.rotation_difference(want)
    R = q.to_matrix().to_4x4()
    head = M.translation.copy()
    newM = Matrix.Translation(head) @ R @ Matrix.Translation(-head) @ M
    b.matrix = newM
    bpy.context.view_layer.update()


def car_to_arm(dcm):
    """car-space offset from the H-point (cm, +X fwd, +Y right, +Z up) -> armature space (m, faces -Y, left = +X)"""
    return Vector((-dcm[1] / 100.0, -dcm[0] / 100.0, dcm[2] / 100.0))


def two_bone(upper, lower, target, pole):
    S = pb[upper].head.copy()
    L1, L2 = pb[upper].length, pb[lower].length
    v = target - S
    c = min(v.length, 0.995 * (L1 + L2))
    u = v.normalized()
    w = (pole - u * pole.dot(u)).normalized()
    cosA = max(-1.0, min(1.0, (L1 * L1 + c * c - L2 * L2) / (2 * L1 * c)))
    sinA = math.sqrt(max(0.0, 1 - cosA * cosA))
    E = S + (u * cosA + w * sinA) * L1
    aim(upper, (E - S).normalized())
    aim(lower, ((S + u * c) - E).normalized())


fitted = bool(FIT)
for name, want in aims:
    if fitted and name.split("_")[0] in ("upperarm", "lowerarm", "hand", "thigh", "calf"):
        continue
    aim(name, want)

if fitted:
    H = rig.matrix_world.inverted() @ (rig.matrix_world @ pb["pelvis"].head)
    hip = FIT["hip_cm"]
    rel = lambda pcm: H + car_to_arm([pcm[0] - hip[0], pcm[1] - hip[1], pcm[2] - hip[2]])
    st = FIT.get("steering")
    if st:
        C = Vector(st["centre_cm"])
        n = Vector(st["normal"]).normalized()                     # car space, towards the driver
        lat = Vector((0, 1, 0)) - n * n.dot(Vector((0, 1, 0)))
        lat.normalize()
        R = st["radius_cm"] * 0.93
        for side, sgn in (("l", -1.0), ("r", 1.0)):               # 9 o'clock = left hand, 3 o'clock = right hand
            up_on_rim = (Vector((0, 0, 1)) - n * n.dot(Vector((0, 0, 1)))).normalized()
            a = math.radians(15.0)                                  # quarter past nine / quarter to three
            grip = C + (lat * (sgn * math.cos(a)) + up_on_rim * math.sin(a)) * R + n * 1.5
            wrist = grip + n * 6.0
            Tw = rel(list(wrist))
            out = Vector((1, 0, 0)) if side == "l" else Vector((-1, 0, 0))
            two_bone(f"upperarm_{side}", f"lowerarm_{side}", Tw, Vector((0, 0.3, -1.0)) + out * 0.7)
            aim(f"hand_{side}", (rel(list(grip)) - pb[f"hand_{side}"].head).normalized())
    ped = FIT.get("pedal_cm")
    if ped:
        for side, dy in (("l", -9.0), ("r", 9.0)):
            Ta = rel([ped[0], ped[1] + dy, ped[2] + 6.0])
            two_bone(f"thigh_{side}", f"calf_{side}", Ta, Vector((0, -0.4, 1.0)))
        for side in ("l", "r"):
            aim(f"foot_{side}", d(0.8, 0.45, 0))
# curl fingers around the rim
for side in ("l", "r"):
    for f in ("index", "middle", "ring", "pinky"):
        for seg, ang in (("01", 55), ("02", 65), ("03", 45)):
            n = f"{f}_{seg}_{side}"
            if n in pb:
                pb[n].rotation_quaternion = Matrix.Rotation(math.radians(ang), 4, "X").to_quaternion()
    for seg, ang in (("02", 25), ("03", 20)):
        n = f"thumb_{seg}_{side}"
        if n in pb:
            pb[n].rotation_quaternion = Matrix.Rotation(math.radians(ang), 4, "X").to_quaternion()
bpy.context.view_layer.update()
bpy.ops.object.mode_set(mode="OBJECT")

# H-point = pelvis head in world space
hp = rig.matrix_world @ pb["pelvis"].head
log("H-point", tuple(hp))

# ------------------------------------------------------------------ bake pose into meshes, join, recentre
meshes = [o for o in bpy.data.objects if o.type == "MESH" and o.visible_get()]
bpy.ops.object.select_all(action="DESELECT")
for o in meshes:
    o.select_set(True)
bpy.context.view_layer.objects.active = basemesh
bpy.ops.object.convert(target="MESH")  # applies armature + other modifiers
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
for o in meshes:
    o.parent = None
bpy.data.objects.remove(rig, do_unlink=True)
bpy.ops.object.select_all(action="DESELECT")
for o in meshes:
    o.select_set(True)
bpy.context.view_layer.objects.active = basemesh
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
bpy.ops.object.join()
drv = bpy.context.view_layer.objects.active
drv.name = "NZ_Driver"
# move H-point to origin (in world space after apply)
for v in drv.data.vertices:
    v.co = v.co - hp
bpy.context.view_layer.update()
bb = [drv.matrix_world @ Vector(c) for c in drv.bound_box]
log("bounds", tuple(min(c[i] for c in bb) for i in range(3)), tuple(max(c[i] for c in bb) for i in range(3)))
log("materials", [m.name for m in drv.data.materials])

bpy.ops.export_scene.gltf(filepath=OUT, export_format="GLB", use_selection=False, export_apply=True,
                          export_yup=True, export_image_format="AUTO", export_materials="EXPORT")
log("wrote", OUT)

# ------------------------------------------------------------------ preview renders (side + front three-quarter)
if os.environ.get("NZ_DRIVER_PREVIEW"):
    scn = bpy.context.scene
    scn.render.engine = "BLENDER_WORKBENCH"
    scn.display.shading.light = "STUDIO"
    scn.display.shading.color_type = "TEXTURE"
    scn.render.resolution_x, scn.render.resolution_y = 900, 900
    cam_data = bpy.data.cameras.new("cam")
    cam = bpy.data.objects.new("cam", cam_data)
    scn.collection.objects.link(cam)
    scn.camera = cam
    for tag, loc in (("side", (3.2, -0.25, 0.0)), ("front34", (1.6, -2.6, 0.5))):
        cam.location = loc
        direction = Vector((0, -0.25, -0.05)) - Vector(loc)
        cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        cam_data.lens = 45
        scn.render.filepath = OUT.replace(".glb", f"_{tag}.png")
        bpy.ops.render.render(write_still=True)
        log("preview", scn.render.filepath)
