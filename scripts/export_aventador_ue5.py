#!/usr/bin/env python3
"""
Export high-detail 2012 Lamborghini Aventador LP700-4 GLB -> clean UE5-scale StaticMeshes:
  - SM_Aventador_Body.obj  (exterior + full interior + digital gauges + carbon rear wing/diffuser, +X forward, +Y right, +Z up, ground Z=0)
  - SM_Aventador_Wheel.obj (single right-side wheel+tire+caliper centered at origin, outer rim face = +Y, radius ~36cm)
  - Extracts embedded Aventador atlas & detail textures to data/assets/aaa_generated/vehicles/aventador/
"""
import json
import math
import os
import struct
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLB_PATH = os.path.join(ROOT, "data/assets/models/aventador.glb")
OUT_DIR = os.path.join(ROOT, "data/assets/aaa_generated/vehicles")
TEX_DIR = os.path.join(OUT_DIR, "aventador_tex")
os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(TEX_DIR, exist_ok=True)

COMP_DTYPE = {
    5120: np.int8,
    5121: np.uint8,
    5122: np.int16,
    5123: np.uint16,
    5125: np.uint32,
    5126: np.float32,
}
TYPE_CNT = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def quat_to_mat4(q):
    x, y, z, w = q
    return np.array([
        [1 - 2*(y*y + z*z), 2*(x*y - z*w),     2*(x*z + y*w),     0.0],
        [2*(x*y + z*w),     1 - 2*(x*x + z*z), 2*(y*z - x*w),     0.0],
        [2*(x*z - y*w),     2*(y*z + x*w),     1 - 2*(x*x + y*y), 0.0],
        [0.0,               0.0,               0.0,               1.0],
    ], dtype=np.float64)


def node_local_mat(n):
    if "matrix" in n:
        return np.array(n["matrix"], dtype=np.float64).reshape(4, 4).T
    M = np.eye(4, dtype=np.float64)
    if "translation" in n:
        M[:3, 3] = n["translation"]
    if "rotation" in n:
        M = M @ quat_to_mat4(n["rotation"])
    if "scale" in n:
        S = np.eye(4, dtype=np.float64)
        S[0, 0], S[1, 1], S[2, 2] = n["scale"]
        M = M @ S
    return M


def read_accessor(gltf, bin_data, idx):
    acc = gltf["accessors"][idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    offset = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    dtype = COMP_DTYPE[acc["componentType"]]
    cnt = TYPE_CNT[acc["type"]]
    n = acc["count"]
    stride = bv.get("byteStride", 0)
    elem_bytes = np.dtype(dtype).itemsize * cnt
    if stride and stride != elem_bytes:
        out = np.empty((n, cnt), dtype=dtype)
        for i in range(n):
            p = offset + i * stride
            out[i] = np.frombuffer(bin_data, dtype=dtype, count=cnt, offset=p)
        return out if cnt > 1 else out.reshape(-1)
    arr = np.frombuffer(bin_data, dtype=dtype, count=n * cnt, offset=offset)
    return arr.reshape((n, cnt)) if cnt > 1 else arr


def write_ue5_obj(path, parts):
    with open(path, "w") as f:
        f.write("# NZ-DRIVE Lamborghini Aventador LP700-4 StaticMesh (+X fwd, +Y right, +Z up, cm)\n")
        v_off = 1
        total_tris = 0
        for mat_name, V, N, UV, T in parts:
            if len(V) == 0 or len(T) == 0:
                continue
            f.write(f"g {mat_name}\nusemtl {mat_name}\n")
            for p in V:
                f.write(f"v {p[0]:.4f} {p[1]:.4f} {p[2]:.4f}\n")
            for uv in UV:
                f.write(f"vt {uv[0]:.5f} {1.0 - uv[1]:.5f}\n")
            for n in N:
                f.write(f"vn {n[0]:.5f} {n[1]:.5f} {n[2]:.5f}\n")
            for tri in T:
                a, b, c = int(tri[0]) + v_off, int(tri[1]) + v_off, int(tri[2]) + v_off
                f.write(f"f {a}/{a}/{a} {b}/{b}/{b} {c}/{c}/{c}\n")
            v_off += len(V)
            total_tris += len(T)
    print(f"[Aventador] Wrote {path} ({total_tris:,} tris, {len(parts)} submeshes)")


def main():
    with open(GLB_PATH, "rb") as f:
        f.read(12)
        clen, _ = struct.unpack("<I4s", f.read(8))
        gltf = json.loads(f.read(clen))
        blen, _ = struct.unpack("<I4s", f.read(8))
        bin_data = f.read(blen)

    # Extract embedded images
    for ii, img in enumerate(gltf.get("images", [])):
        bv_idx = img.get("bufferView")
        if bv_idx is None:
            continue
        bv = gltf["bufferViews"][bv_idx]
        off = bv.get("byteOffset", 0)
        ln = bv["byteLength"]
        ext = "png" if "png" in img.get("mimeType", "") else "jpg"
        out_img = os.path.join(TEX_DIR, f"aventador_img_{ii}.{ext}")
        with open(out_img, "wb") as outf:
            outf.write(bin_data[off:off + ln])

    nodes = gltf["nodes"]
    parents = {i: None for i in range(len(nodes))}
    for i, n in enumerate(nodes):
        for ch in n.get("children", []):
            parents[ch] = i

    world_mats = {}
    def get_world(i):
        if i in world_mats:
            return world_mats[i]
        M = node_local_mat(nodes[i])
        if parents[i] is not None:
            M = get_world(parents[i]) @ M
        world_mats[i] = M
        return M

    def has_ancestor_kw(i, kw):
        cur = i
        while cur is not None:
            if kw in nodes[cur].get("name", "").lower():
                return True
            cur = parents[cur]
        return False

    # First pass: inspect global GLB bounds to determine orientation & scale
    # In this GLB: WheelHub_FL is at x=-1.554, y=0.393, z=+0.979; WheelHub_RL is at x=+1.528, y=0.393, z=+0.947
    # So GLB -X = Forward (+X in UE5), GLB -Z = Right (+Y in UE5), GLB +Y = Up (+Z in UE5)!
    # Real Aventador LP700-4 length = 478cm, width = 203cm, wheelbase = 270cm -> let's measure wheelbase!
    hub_fl = get_world(64)[:3, 3]
    hub_fr = get_world(70)[:3, 3]
    hub_rl = get_world(76)[:3, 3]
    hub_rr = get_world(82)[:3, 3]
    glb_wb = abs(hub_rl[0] - hub_fl[0])
    # Real Aventador wheelbase = 270.0 cm -> exact uniform scale factor!
    scale_cm = 270.0 / max(glb_wb, 0.1)
    print(f"[Aventador] GLB wheelbase={glb_wb:.4f} -> scale={scale_cm:.2f} cm/unit")

    # Map GLB (gx, gy, gz) -> UE5 (+X fwd, +Y right, +Z up):
    # ux = -gx * scale_cm, uy = -gz * scale_cm, uz = gy * scale_cm
    # Wait: check handedness! det([[ -1, 0, 0], [0, 0, -1], [0, 1, 0]]) = (-1)*(0 - (-1)) = -1 (reflected -> flip winding!)
    # UE5 is left-handed, OBJ importer flips Y, wait: let's match export_ferrari_458_ue5.py!
    # In export_ferrari_458_ue5.py: +X fwd, +Y right, +Z up in OBJ with CCW outward normals!
    def glb_to_ue5_pts(pts):
        out = np.empty_like(pts, dtype=np.float64)
        out[:, 0] = -pts[:, 0] * scale_cm
        out[:, 1] =  pts[:, 2] * scale_cm  # note: UE5 OBJ importer negates Y, so +Z GLB (left) -> +Y OBJ -> -Y UE5 (left)!
        out[:, 2] =  pts[:, 1] * scale_cm
        return out

    def glb_to_ue5_nrm(nrm):
        out = np.empty_like(nrm, dtype=np.float64)
        out[:, 0] = -nrm[:, 0]
        out[:, 1] =  nrm[:, 2]
        out[:, 2] =  nrm[:, 1]
        l = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.maximum(l, 1e-8)

    # Check determinant of transform M_conv:
    # row0=(-1,0,0), row1=(0,0,1), row2=(0,1,0) -> det = (-1)*(0 - 1) = +1 (PRESERVES CCW WINDING!!)
    # Let's verify: FL in GLB has gz=+0.979 -> OBJ Y = +0.979*s -> UE5 Y = -0.979*s (LEFT side!).
    # FR in GLB has gz=-0.979 -> OBJ Y = -0.979*s -> UE5 Y = +0.979*s (RIGHT side!).
    # Front in GLB has gx=-1.554 -> OBJ X = +1.554*s -> UE5 X = +1.554*s (FRONT!).
    # Up in GLB has gy=+0.393 -> OBJ Z = +0.393*s -> UE5 Z = +0.393*s (UP!).
    # Determinant = +1 -> ZERO inverted faces!

    body_by_mat = {}
    wheel_fr_by_mat = {}
    all_wheel_pts = []

    def append_prim(bucket, mat_name, V, N, UV, T):
        if mat_name not in bucket:
            bucket[mat_name] = ([], [], [], [], 0)
        Vs, Ns, UVs, Ts, off = bucket[mat_name]
        Vs.append(V)
        Ns.append(N)
        UVs.append(UV)
        Ts.append(T + off)
        bucket[mat_name] = (Vs, Ns, UVs, Ts, off + len(V))

    mats = gltf.get("materials", [])
    for ni, n in enumerate(nodes):
        if "mesh" not in n:
            continue
        nname = n.get("name", "")
        if "shadow_plane" in nname.lower():
            continue
        is_wheel = has_ancestor_kw(ni, "wheelhub_")
        is_fr_wheel = has_ancestor_kw(ni, "wheelhub_fr")
        if is_wheel and not is_fr_wheel:
            continue

        W = get_world(ni)
        R3 = W[:3, :3]
        Nmat = np.linalg.inv(R3).T
        detW = np.linalg.det(R3)
        mesh = gltf["meshes"][n["mesh"]]
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            pos = read_accessor(gltf, bin_data, attrs["POSITION"]).astype(np.float64)
            pos_h = np.hstack([pos, np.ones((len(pos), 1))])
            wpos = (pos_h @ W.T)[:, :3]
            if "NORMAL" in attrs:
                nrm = read_accessor(gltf, bin_data, attrs["NORMAL"]).astype(np.float64)
                wnrm = nrm @ Nmat.T
            else:
                wnrm = np.tile(np.array([[0.0, 1.0, 0.0]]), (len(pos), 1))
            if "TEXCOORD_0" in attrs:
                uv = read_accessor(gltf, bin_data, attrs["TEXCOORD_0"]).astype(np.float64)
            else:
                uv = np.zeros((len(pos), 2), dtype=np.float64)

            if "indices" in prim:
                idx = read_accessor(gltf, bin_data, prim["indices"]).astype(np.int64)
            else:
                idx = np.arange(len(pos), dtype=np.int64)
            tris = idx.reshape(-1, 3)
            if detW < 0:
                tris = tris[:, [0, 2, 1]]

            m_idx = prim.get("material", 0)
            m_name = mats[m_idx].get("name", f"Mat_{m_idx}") if m_idx < len(mats) else "Default"
            m_name = m_name.replace(" ", "_")

            V_ue = glb_to_ue5_pts(wpos)
            N_ue = glb_to_ue5_nrm(wnrm)

            if is_fr_wheel:
                all_wheel_pts.append(V_ue)
                append_prim(wheel_fr_by_mat, m_name, V_ue, N_ue, uv, tris)
            else:
                append_prim(body_by_mat, m_name, V_ue, N_ue, uv, tris)

    # Center FR wheel at its own hub and ground the whole car so lowest wheel point = Z=0
    w_all = np.vstack(all_wheel_pts)
    w_min = w_all.min(axis=0)
    w_max = w_all.max(axis=0)
    w_center = 0.5 * (w_min + w_max)
    ground_z = w_min[2]
    wheel_radius = 0.5 * (w_max[2] - w_min[2])

    # Compute exact UE5 wheel hub coordinates (remember OBJ Y -> -UE5 Y!)
    def hub_ue5(h_glb):
        p = glb_to_ue5_pts(h_glb.reshape(1, 3))[0]
        return (p[0], -p[1], p[2] - ground_z)

    fl_ue = hub_ue5(hub_fl)
    fr_ue = hub_ue5(hub_fr)
    rl_ue = hub_ue5(hub_rl)
    rr_ue = hub_ue5(hub_rr)
    print(f"[Aventador] Wheel radius={wheel_radius:.2f}cm, ground_z={ground_z:.2f}cm")
    print(f"[Aventador] UE5 Hubs: FL={fl_ue}, FR={fr_ue}, RL={rl_ue}, RR={rr_ue}")

    body_parts = []
    for m_name, (Vs, Ns, UVs, Ts, _) in body_by_mat.items():
        V = np.vstack(Vs)
        V[:, 2] -= ground_z
        body_parts.append((m_name, V, np.vstack(Ns), np.vstack(UVs), np.vstack(Ts)))

    wheel_parts = []
    for m_name, (Vs, Ns, UVs, Ts, _) in wheel_fr_by_mat.items():
        V = np.vstack(Vs) - w_center
        wheel_parts.append((m_name, V, np.vstack(Ns), np.vstack(UVs), np.vstack(Ts)))

    write_ue5_obj(os.path.join(OUT_DIR, "SM_Aventador_Body.obj"), body_parts)
    write_ue5_obj(os.path.join(OUT_DIR, "SM_Aventador_Wheel.obj"), wheel_parts)

    meta = {
        "wheel_radius_cm": float(wheel_radius),
        "hubs_ue5": {"FL": fl_ue, "FR": fr_ue, "RL": rl_ue, "RR": rr_ue},
        "materials": sorted(set(list(body_by_mat.keys()) + list(wheel_fr_by_mat.keys()))),
    }
    with open(os.path.join(OUT_DIR, "aventador_meta.json"), "w") as f:
        json.dump(meta, f, indent=2)
    print("[Aventador] Export complete! Materials:", meta["materials"])


if __name__ == "__main__":
    main()
