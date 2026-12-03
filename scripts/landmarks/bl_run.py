"""Blender entry point: build landmarks, export them, render the comparison views.

  blender -b --factory-startup -noaudio -P scripts/landmarks/bl_run.py -- <job.json>

job.json: {"landmarks": [{"key": "eichardts", "render": true, "export": false, "samples": 48, "width": 1280,
           "views": ["c11"]   (optional subset)}]}
Per landmark:
  models/<key>.py build(K, site) -> MB (geometry of the landmark itself, local metres)
  data/work/landmarks/views/<key>.json  views (photo, camera)
Outputs: data/work/landmarks/renders/<key>/<view>.png, data/work/landmarks/blend/<key>.blend,
         data/work/landmarks/export/<key>.glb (when export), stats in data/work/landmarks/renders/<key>/stats.json
"""
import importlib
import json
import math
import os
import sys
import time
import traceback

HERE = "/home/buzzkill/Projects/nz-drive/scripts/landmarks"
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "models"))
sys.path.insert(0, "/home/buzzkill/Projects/nz-drive/scripts")
import bpy  # noqa: E402
import bl_kit as K  # noqa: E402

W = "/home/buzzkill/Projects/nz-drive/data/work/landmarks"


def view_camera(v, gz):
    if "cam" in v:
        c = v["cam"]
        return K.camera_matrix(c["R"], c["C"], c["f"], c["w"], c["h"])
    x, y, h = v["pos"]
    z = gz(x, y) + h if v.get("pos_above_ground", True) else h
    if "yaw_deg" in v:
        a = math.radians(v["yaw_deg"])
        pitch = math.radians(v.get("pitch_deg", 0.0))
        look = (x + math.cos(a) * math.cos(pitch), y + math.sin(a) * math.cos(pitch), z + math.sin(pitch))
    else:
        look = v["look"]
    return K.camera((x, y, z), look, v.get("lens", 28.0), shift=(v.get("shift_x", 0.0), v.get("shift_y", 0.0)))


def run_one(item):
    key = item["key"]
    t0 = time.time()
    K.reset()
    K.std_materials(item.get("ground", "concrete"))
    S = K.load_site(key)
    mod = importlib.import_module(key)
    importlib.reload(mod)
    mb = mod.build(K, S)
    col = bpy.data.collections.new("landmark")
    bpy.context.scene.collection.children.link(col)
    objs = mb.to_objects(key, col)
    nfaces = sum(len(o.data.polygons) for o in objs)
    os.makedirs(os.path.join(W, "renders", key), exist_ok=True)
    os.makedirs(os.path.join(W, "blend"), exist_ok=True)
    stats = dict(key=key, objects=len(objs), faces=nfaces, build_s=round(time.time() - t0, 1))
    if item.get("export"):
        os.makedirs(os.path.join(W, "export"), exist_ok=True)
        stats["export_faces"] = K.export_glb(os.path.join(W, "export", f"{key}.glb"), objs, name=f"SM_Landmark_{key}")
    # context: terrain, roads, neighbours as grey blocks
    ctx = getattr(mod.build, "context", None) or K.MB()
    K.context_blocks(S, ctx, skip=set(item.get("skip_neighbours", [])))
    K.roads_mesh(S, ctx)
    ctx.merge(K.terrain_mesh(key))
    cc = bpy.data.collections.new("context")
    bpy.context.scene.collection.children.link(cc)
    ctx.to_objects("ctx", cc)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(W, "blend", f"{key}.blend"))
    if item.get("render", True):
        with open(os.path.join(W, "views", f"{key}.json")) as f:
            V = json.load(f)
        gz = K.ground_z(key)
        want = item.get("views")
        for v in V["views"]:
            if want and v["name"] not in want:
                continue
            for ob in list(bpy.data.objects):
                if ob.type in ("CAMERA", "LIGHT"):
                    bpy.data.objects.remove(ob)
            aspect = v.get("aspect", 1.5)
            w = item.get("width", 1280)
            K.setup_render(w, int(round(w / aspect)), item.get("samples", 48))
            sun = v.get("sun", [40.0, 320.0])
            K.sky(sun[0], sun[1])
            view_camera(v, gz)
            t1 = time.time()
            K.render(os.path.join(W, "renders", key, f"{v['name']}.png"))
            stats.setdefault("render_s", {})[v["name"]] = round(time.time() - t1, 1)
    stats["total_s"] = round(time.time() - t0, 1)
    with open(os.path.join(W, "renders", key, "stats.json"), "w") as f:
        json.dump(stats, f, indent=1)
    print("[landmarks]", json.dumps(stats), flush=True)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    with open(argv[0]) as f:
        job = json.load(f)
    for item in job["landmarks"]:
        try:
            run_one(item)
        except Exception:  # noqa
            print("[landmarks] FAILED", item.get("key"), flush=True)
            traceback.print_exc()
            sys.stdout.flush()


main()
