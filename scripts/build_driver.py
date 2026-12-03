#!/usr/bin/env python3
"""
Seated driver for the garage cars, built from CC0 MakeHuman system assets with MPFB 2 in a portable Blender.

    .venv/bin/python3 scripts/build_driver.py data/assets/drivers/driver_male_01.json [--preview]

1. Runs Blender headless (scripts/blender_build_driver.py) -> data/assets/vehicles_build/<id>/<id>.glb
   (portable Blender + MPFB live in data/tools/: blender-4.5.9-linux-x64/,
   blender_user/ (MPFB extension), mh_assets/ (makehuman_system_assets_cc0.zip unpacked)).
2. Converts it into the same OBJ + manifest format the car importer writes, so nz_vehicle_import.py builds
   /Game/Vehicles/Drivers/<Id>/SM_<Id> with the shared role materials (skin, eye, hair, cloth).
3. Records the eye position relative to the H-point; import_vehicle.py uses it to seat the driver so his eyes
   are at each car's cockpit_eye_cm.
"""
import argparse
import json
import os
import re
import subprocess
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import import_vehicle as iv  # noqa: E402

ROOT = iv.ROOT
TOOLS = os.path.join(ROOT, "data/tools")
BLENDER = os.path.join(TOOLS, "blender-4.5.9-linux-x64/blender")


def build(cfg_path, preview=False, car=None):
    cfg = json.load(open(cfg_path))
    did = cfg["id"] if not car else f"driver_{car}"
    fit_path = os.path.join(iv.BUILD_ROOT, car, "driver_fit.json") if car else ""
    fit = json.load(open(fit_path)) if fit_path else None
    Id = "".join(w.capitalize() for w in re.split(r"[^A-Za-z0-9]+", did) if w)
    out_dir = os.path.join(iv.BUILD_ROOT, did)
    os.makedirs(os.path.join(out_dir, "textures"), exist_ok=True)
    glb = os.path.join(out_dir, f"{did}.glb")
    env = dict(os.environ, BLENDER_USER_RESOURCES=os.path.join(TOOLS, "blender_user"))
    if preview:
        env["NZ_DRIVER_PREVIEW"] = "1"
    r = subprocess.run([BLENDER, "-b", "--python", os.path.join(ROOT, "scripts/blender_build_driver.py"), "--",
                        glb, os.path.join(TOOLS, "mh_assets"), os.path.abspath(cfg_path), fit_path], env=env, capture_output=True, text=True)
    for line in r.stdout.splitlines():
        if "[blender_build_driver]" in line or "Traceback" in line or "Error" in line:
            print(line)
    if not os.path.exists(glb):
        raise SystemExit(r.stdout[-3000:] + r.stderr[-3000:])

    j, buffers, base = iv.load_gltf(glb)
    prims = iv.gather_prims(j, buffers)
    mats = j.get("materials", [])
    # glTF (Blender +Y-up export): character faces +Z, his right is -X, up +Y  ->  car space X fwd, Y right, Z up
    B = np.array([[0, 0, 1], [-1, 0, 0], [0, 1, 0]], float)
    slots = {}
    slot_info = {}
    eye_pts = []
    for p in prims:
        V = (p["V"] @ B.T) * 100.0
        N = p["N"] @ B.T
        N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
        T = p["T"]
        if np.linalg.det(B) < 0:
            T = T[:, [0, 2, 1]]
        name = p["mat"].split(".")[-1].lower()
        if "body" in name:
            role = "skin"
        elif "high-poly" in name or "low-poly" in name or name.startswith("eye") and "brow" not in name and "lash" not in name:
            role = "eye"
            eye_pts.append(V[np.unique(T)])
        elif any(k in name for k in ("brow", "lash", "short", "long", "bob", "afro", "braid", "ponytail", "hair")):
            role = "hair"
        else:
            role = "cloth"
        md = mats[p["mat_idx"]] if 0 <= p["mat_idx"] < len(mats) else {}
        pbr = md.get("pbrMetallicRoughness", {})
        stem = re.sub("[^A-Za-z0-9]", "", name)
        textures = {}
        for key, info, suf in (("base", pbr.get("baseColorTexture"), "D"), ("normal", md.get("normalTexture"), "N")):
            if info is None:
                continue
            src = j["textures"][info["index"]].get("source")
            if src is None:
                continue
            fp = os.path.join(out_dir, "textures", f"T_{Id}_{stem}_{suf}.png")
            from PIL import Image
            import io
            Image.open(io.BytesIO(iv.image_bytes(j, buffers, base, src))).convert("RGBA" if suf == "D" else "RGB").save(fp)
            textures[key] = os.path.relpath(fp, ROOT)
        slot = f"{role}__{stem}"
        slots.setdefault(slot, []).append((V, N, p["UV"], T))
        slot_info[slot] = {"role": role, "params": {}, "textures": textures,
                           "source_factors": {"base_color": pbr.get("baseColorFactor", [1, 1, 1, 1])}}
    merged = []
    for s, parts in slots.items():
        Vs, Ns, UVs, Ts, off = [], [], [], [], 0
        for V, N, UV, T in parts:
            Vs.append(V); Ns.append(N); UVs.append(UV if UV is not None else np.zeros((len(V), 2))); Ts.append(T + off); off += len(V)
        merged.append((s, np.vstack(Vs), np.vstack(Ns), np.vstack(UVs), np.vstack(Ts)))
    mesh = f"SM_{Id}"
    ntri = iv.write_obj(os.path.join(out_dir, f"{mesh}.obj"), merged)
    eye = np.vstack(eye_pts).mean(axis=0) if eye_pts else np.array([5.0, 0.0, 68.0])
    # first-person body: no head, hair or eyes (the camera sits at the eyes); hands, arms and torso stay
    fp = []
    for sname, V, N, UV, T in merged:
        role = slot_info[sname]["role"]
        if role in ("hair", "eye"):
            continue
        cz = V[T].mean(axis=1)[:, 2]
        keep = cz < eye[2] - 13.0
        if keep.any():
            fp.append((sname, V, N, UV, T[keep]))
    fp_mesh = f"SM_{Id}_FP"
    iv.write_obj(os.path.join(out_dir, f"{fp_mesh}.obj"), fp)
    man = {"id": did, "Id": Id, "kind": "driver", "asset_dir": f"/Game/Vehicles/Drivers/{Id}", "meshes": {"driver": mesh, "driver_fp": fp_mesh},
           "fp_mesh_path": f"/Game/Vehicles/Drivers/{Id}/{fp_mesh}.{fp_mesh}", "hip_cm": fit["hip_cm"] if fit else [0.0, 0.0, 0.0],
           "slots": slot_info, "role_params": {}, "eye_offset_cm": [round(float(v), 2) for v in eye],
           "mesh_path": f"/Game/Vehicles/Drivers/{Id}/{mesh}.{mesh}", "licence": cfg.get("licence", "")}
    json.dump(man, open(os.path.join(out_dir, "manifest.json"), "w"), indent=1)
    print(f"[build_driver] {did}: {ntri:,} tris, eye offset from H-point {man['eye_offset_cm']} cm, slots {sorted(slot_info)}")
    return man


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--car", default=None, help="car id: fit the pose to vehicles_build/<car>/driver_fit.json")
    a = ap.parse_args()
    build(a.config, a.preview, a.car)
