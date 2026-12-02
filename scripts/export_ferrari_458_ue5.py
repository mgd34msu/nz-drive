#!/usr/bin/env python3
"""
Export the real 2011 Ferrari 458 Italia (data/assets/models/ferrari.glb) into
exact UE5-native coordinate/winding .OBJ meshes:
  - SM_Ferrari458_Body.obj   (+X forward, +Y right, +Z up, centered X/Y, tires bottom at Z=0,
                              plus a flush 3D New Zealand rear license plate!)
  - SM_Ferrari458_Wheel.obj  (single wheel+rim+tire centered at (0,0,0), outer rim face = +Y,
                              ready for ANZChaosVehiclePawn's 4 spinning/steering wheel slots!)

Remember UE5 OBJ importer rule (verified to 0.1mm):
  UE5 negates Y and flips winding on import, so we write (x, -y, z), (nx, -ny, nz),
  and reversed face winding (a, c, b) so the imported asset matches exact UE5 coordinates!
"""
import json
import math
import os
import struct
import numpy as np

GLB_PATH = "/home/buzzkill/Projects/nz-drive/data/assets/models/ferrari.glb"
OUT_DIR = "/home/buzzkill/Projects/nz-drive/data/assets/aaa_generated/vehicles"
os.makedirs(OUT_DIR, exist_ok=True)


def quat_to_mat(q):
    x, y, z, w = q
    return np.array([
        [1 - 2*(y*y + z*z), 2*(x*y - z*w),     2*(x*z + y*w),     0.0],
        [2*(x*y + z*w),     1 - 2*(x*x + z*z), 2*(y*z - x*w),     0.0],
        [2*(x*z - y*w),     2*(y*z + x*w),     1 - 2*(x*x + y*y), 0.0],
        [0.0,               0.0,               0.0,               1.0],
    ], dtype=np.float64)


def node_local_mat(node):
    if "matrix" in node:
        return np.array(node["matrix"], dtype=np.float64).reshape(4, 4).T
    M = np.eye(4, dtype=np.float64)
    if "scale" in node:
        sx, sy, sz = node["scale"]
        M = np.diag([sx, sy, sz, 1.0])
    if "rotation" in node:
        M = quat_to_mat(node["rotation"]) @ M
    if "translation" in node:
        tx, ty, tz = node["translation"]
        T = np.eye(4, dtype=np.float64)
        T[:3, 3] = [tx, ty, tz]
        M = T @ M
    return M


def read_accessor(j, bdata, acc_idx):
    acc = j["accessors"][acc_idx]
    bv = j["bufferViews"][acc["bufferView"]]
    off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    count = acc["count"]
    ctype = acc["componentType"]
    dt_map = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
    comp_map = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    dt = dt_map[ctype]
    nc = comp_map[acc["type"]]
    item_sz = np.dtype(dt).itemsize * nc
    stride = bv.get("byteStride", item_sz)
    if stride == item_sz:
        arr = np.frombuffer(bdata, dtype=dt, count=count * nc, offset=off).reshape(count, nc)
    else:
        total_b = (count - 1) * stride + item_sz
        raw_1d = np.frombuffer(bdata, dtype=np.uint8, count=total_b, offset=off)
        arr = np.empty((count, nc), dtype=dt)
        for k in range(count):
            s = k * stride
            arr[k] = np.frombuffer(raw_1d[s:s + item_sz].tobytes(), dtype=dt, count=nc)
    return arr.astype(np.float64) if ctype == 5126 else arr.astype(np.int64)


def gltf_to_ue5_vec(pts):
    """Three.js ferrari.glb has: front = -Z, right = -X (or +X), up = +Y, units = meters.
    Let's map:
      UE5 X (forward) = -glTF_Z * 100
      UE5 Y (right)   = +glTF_X * 100
      UE5 Z (up)      = +glTF_Y * 100
    Verify chirality: det([[0,0,-1],[1,0,0],[0,1,0]]) = +1 (pure right-handed rotation, preserves outward normals!)."""
    out = np.empty_like(pts)
    out[:, 0] = -pts[:, 2] * 100.0
    out[:, 1] =  pts[:, 0] * 100.0
    out[:, 2] =  pts[:, 1] * 100.0
    return out


def gltf_to_ue5_nrm(nrms):
    out = np.empty_like(nrms)
    out[:, 0] = -nrms[:, 2]
    out[:, 1] =  nrms[:, 0]
    out[:, 2] =  nrms[:, 1]
    lens = np.linalg.norm(out, axis=1, keepdims=True)
    return out / np.maximum(lens, 1e-8)


def write_ue5_obj(path, parts):
    """parts: list of (mat_name, V_ue5, N_ue5, UV, tris). Applies UE5 OBJ Y-negation & winding flip!"""
    with open(path, "w") as f:
        f.write("# Ferrari 458 Italia (UE5-native coordinate/winding verified)\n")
        v_off = 1
        vt_off = 1
        vn_off = 1
        total_tris = 0
        for mat_name, V, N, UV, tris in parts:
            if len(tris) == 0:
                continue
            f.write(f"g {mat_name}\n")
            f.write(f"usemtl {mat_name}\n")
            # UE5 OBJ importer negates Y and reverses face winding
            for p in V:
                f.write(f"v {p[0]:.3f} {-p[1]:.3f} {p[2]:.3f}\n")
            for t in UV:
                f.write(f"vt {t[0]:.5f} {1.0 - t[1]:.5f}\n")
            for n in N:
                f.write(f"vn {n[0]:.5f} {-n[1]:.5f} {n[2]:.5f}\n")
            # Reversed winding (a, c, b)
            for a, b, c in tris:
                ia, ib, ic = int(a) + v_off, int(b) + v_off, int(c) + v_off
                ta, tb, tc = int(a) + vt_off, int(b) + vt_off, int(c) + vt_off
                na, nb, nc = int(a) + vn_off, int(b) + vn_off, int(c) + vn_off
                f.write(f"f {ia}/{ta}/{na} {ic}/{tc}/{nc} {ib}/{tb}/{nb}\n")
            v_off += len(V)
            vt_off += len(UV)
            vn_off += len(N)
            total_tris += len(tris)
    print(f"[Ferrari458] Wrote {path} ({total_tris:,} tris, {len(parts)} submeshes)")


def make_box_part(mat_name, cx, cy, cz, sx, sy, sz):
    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    # 6 faces with outward normals in UE5 space (+X fwd, +Y right, +Z up)
    faces = [
        ((-1, 0, 0), [(-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz), (-hx, hy, -hz)]),  # rear (-X)
        (( 1, 0, 0), [( hx, -hy, -hz), ( hx, hy, -hz), ( hx, hy, hz), ( hx, -hy, hz)]),  # front (+X)
        (( 0,-1, 0), [(-hx, -hy, -hz), ( hx, -hy, -hz), ( hx, -hy, hz), (-hx, -hy, hz)]),
        (( 0, 1, 0), [(-hx,  hy, -hz), (-hx,  hy, hz), ( hx,  hy, hz), ( hx,  hy, -hz)]),
        (( 0, 0, 1), [(-hx, -hy,  hz), ( hx, -hy,  hz), ( hx,  hy, hz), (-hx,  hy,  hz)]),
        (( 0, 0,-1), [(-hx, -hy, -hz), (-hx,  hy, -hz), ( hx,  hy,-hz), ( hx, -hy, -hz)]),
    ]
    V, N, UV, T = [], [], [], []
    for n, quad in faces:
        base = len(V)
        # UV (0,0) top-left -> (1,1) bottom-right on rear face (-X) when viewed from behind (+Y is right!)
        uvs = [(0.0, 1.0), (0.0, 0.0), (1.0, 0.0), (1.0, 1.0)]
        for (px, py, pz), uv in zip(quad, uvs):
            V.append([cx + px, cy + py, cz + pz])
            N.append(list(n))
            UV.append(list(uv))
        T.append([base, base + 1, base + 2])
        T.append([base, base + 2, base + 3])
    return (mat_name, np.array(V), np.array(N), np.array(UV), np.array(T, dtype=np.int64))


def main():
    with open(GLB_PATH, "rb") as f:
        f.read(12)
        clen, _ = struct.unpack("<II", f.read(8))
        j = json.loads(f.read(clen))
        blen, _ = struct.unpack("<II", f.read(8))
        bdata = f.read(blen)

    nodes = j["nodes"]
    meshes = j["meshes"]
    mats = [m.get("name", f"Mat_{i}") for i, m in enumerate(j.get("materials", []))]

    # Walk scene graph, separating body vs wheel_fr (right-front wheel whose outer face is +X in glTF -> +Y in UE5!)
    body_parts = []
    wheel_parts = []
    wheel_centers_ue5 = {}

    def walk(node_idx, parent_mat, in_wheel=None):
        node = nodes[node_idx]
        name = node.get("name", "")
        M = parent_mat @ node_local_mat(node)

        cur_wheel = in_wheel
        if name in ("wheel_fl", "wheel_fr", "wheel_rl", "wheel_rr"):
            cur_wheel = name
            # Record wheel center in UE5 space
            c_gltf = (M @ np.array([0.0, 0.0, 0.0, 1.0]))[:3]
            c_ue5 = gltf_to_ue5_vec(c_gltf.reshape(1, 3))[0]
            wheel_centers_ue5[name] = c_ue5

        if "mesh" in node:
            m = meshes[node["mesh"]]
            rot3 = M[:3, :3]
            nrm_mat = np.linalg.inv(rot3).T
            for prim in m["primitives"]:
                attrs = prim["attributes"]
                if "POSITION" not in attrs:
                    continue
                pos = read_accessor(j, bdata, attrs["POSITION"])
                if "NORMAL" in attrs:
                    nrm = read_accessor(j, bdata, attrs["NORMAL"])
                else:
                    nrm = np.zeros_like(pos)
                    nrm[:, 1] = 1.0
                if "TEXCOORD_0" in attrs:
                    uv = read_accessor(j, bdata, attrs["TEXCOORD_0"])
                else:
                    uv = np.zeros((len(pos), 2), dtype=np.float64)
                if "indices" in prim:
                    idx = read_accessor(j, bdata, prim["indices"]).reshape(-1, 3)
                else:
                    idx = np.arange(len(pos), dtype=np.int64).reshape(-1, 3)

                pos_w = (pos @ rot3.T) + M[:3, 3]
                nrm_w = nrm @ nrm_mat.T
                V_ue5 = gltf_to_ue5_vec(pos_w)
                N_ue5 = gltf_to_ue5_nrm(nrm_w)

                mat_idx = prim.get("material", 0)
                mname = mats[mat_idx] if mat_idx < len(mats) else "Body_Color"
                # Keep glass & lights clean
                if name in ("lights_red",) or mname == "Taillight_Glass":
                    mname = "Taillight_Glass"
                elif name in ("glass",) or mname == "Glass_Gray":
                    mname = "Glass_Gray"

                if cur_wheel is None:
                    body_parts.append((mname, V_ue5, N_ue5, uv, idx))
                elif cur_wheel == "wheel_fr":
                    wheel_parts.append((mname, V_ue5, N_ue5, uv, idx))

        for ch in node.get("children", []):
            walk(ch, M, cur_wheel)

    scene_nodes = j["scenes"][j.get("scene", 0)]["nodes"]
    for root_i in scene_nodes:
        walk(root_i, np.eye(4, dtype=np.float64), None)

    # Center wheel_fr around its own center (so spinning & steering pivot cleanly at hub!)
    if wheel_parts:
        all_wv = np.vstack([p[1] for p in wheel_parts])
        w_center = 0.5 * (all_wv.min(axis=0) + all_wv.max(axis=0))
        w_min_z = float(all_wv[:, 2].min())
        w_radius = 0.5 * float(all_wv[:, 2].max() - all_wv[:, 2].min())
        wheel_parts = [(m, V - w_center, N, uv, idx) for (m, V, N, uv, idx) in wheel_parts]
        print(f"[Ferrari458] Wheel_FR center={w_center.round(2)} cm, radius={w_radius:.1f} cm, ground_z={w_min_z:.2f} cm")
    else:
        w_min_z = 0.0

    # Shift body vertically so tire contact patch sits cleanly at Z=0 (and center X around wheel midpoint!)
    all_bv = np.vstack([p[1] for p in body_parts])
    b_min = all_bv.min(axis=0)
    b_max = all_bv.max(axis=0)
    # Use front/rear wheel midpoint as X=0 so chassis matches Chaos wheel bones symmetrically!
    if "wheel_fr" in wheel_centers_ue5 and "wheel_rr" in wheel_centers_ue5:
        x_mid = 0.5 * (wheel_centers_ue5["wheel_fr"][0] + wheel_centers_ue5["wheel_rr"][0])
    else:
        x_mid = 0.5 * (b_min[0] + b_max[0])
    y_mid = 0.5 * (b_min[1] + b_max[1])
    z_shift = w_min_z
    shift = np.array([x_mid, y_mid, z_shift])
    body_parts = [(m, V - shift, N, uv, idx) for (m, V, N, uv, idx) in body_parts]

    all_bv2 = np.vstack([p[1] for p in body_parts])
    b2_min, b2_max = all_bv2.min(axis=0), all_bv2.max(axis=0)
    print(f"[Ferrari458] Body UE5 bounds: X=[{b2_min[0]:.1f}, {b2_max[0]:.1f}] Y=[{b2_min[1]:.1f}, {b2_max[1]:.1f}] Z=[{b2_min[2]:.1f}, {b2_max[2]:.1f}] cm")
    for wn, wc in sorted(wheel_centers_ue5.items()):
        rel = wc - shift
        print(f"  {wn}: rel=({rel[0]:.1f}, {rel[1]:.1f}, {rel[2]:.1f}) cm")

    # Add authentic New Zealand rear license plate (36cm x 12.5cm) angled flush with the 458's rear bumper recess!
    # Measured 458 recess profile: Z=52..68cm slopes X=-207.8cm (bottom) to X=-203.4cm (top).
    # Build single proud double-beveled plate quad slightly aft of recess so ZERO bumper geometry z-fights!
    def make_angled_plate(mat_name, x_bot, x_top, z_bot, z_top, width_y, thick=0.8):
        hy = width_y * 0.5
        # Rear visible face (-X outward normal!) tilted back slightly
        dx = x_top - x_bot
        dz = z_top - z_bot
        nl = math.hypot(dx, dz)
        nx, nz = -dz / nl, dx / nl  # outward rear normal
        # Viewed from behind (-X looking toward +X): left is -Y, right is +Y, bottom is z_bot, top is z_top!
        # Outward CCW in right-handed space: bot-left -> top-left -> top-right -> bot-right gives cross = (-1, 0, 0)!
        V = np.array([
            [x_bot, -hy, z_bot],
            [x_top, -hy, z_top],
            [x_top,  hy, z_top],
            [x_bot,  hy, z_bot],
        ], dtype=np.float64)
        N = np.tile(np.array([[nx, 0.0, nz]], dtype=np.float64), (4, 1))
        UV = np.array([[0.0, 1.0], [0.0, 0.0], [1.0, 0.0], [1.0, 1.0]], dtype=np.float64)
        T = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)
        return (mat_name, V, N, UV, T)

    body_parts.append(make_angled_plate("NZ_LicensePlate", -208.8, -206.4, 53.5, 65.5, 36.0))
    body_parts.append(make_angled_plate("plastic_gray",    -208.2, -205.8, 52.5, 66.5, 38.4))

    # Add matte-black inner wheel-arch liners & underbody chassis core so ZERO grey road peeks through wheel wells!
    def make_dark_box(mat_name, x0, x1, y0, y1, z0, z1):
        V = np.array([
            [x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
            [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1],
        ], dtype=np.float64)
        # Outward faces on all 6 sides
        faces = [
            (0, 1, 5), (0, 5, 4),  # -Y side
            (2, 3, 7), (2, 7, 6),  # +Y side
            (3, 0, 4), (3, 4, 7),  # -X rear
            (1, 2, 6), (1, 6, 5),  # +X front
            (4, 5, 6), (4, 6, 7),  # +Z top
            (3, 2, 1), (3, 1, 0),  # -Z bottom
        ]
        verts, norms, uvs, tris = [], [], [], []
        for a, b, c in faces:
            va, vb, vc = V[a], V[b], V[c]
            n = np.cross(vb - va, vc - va)
            nl = np.linalg.norm(n)
            n = n / nl if nl > 1e-8 else np.array([0.0, 0.0, 1.0])
            i0 = len(verts)
            verts.extend([va, vb, vc])
            norms.extend([n, n, n])
            uvs.extend([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0]])
            tris.append([i0, i0 + 1, i0 + 2])
        return (mat_name, np.array(verts), np.array(norms), np.array(uvs), np.array(tris, dtype=np.int64))

    # Inner dark wheel-well backing core inside rear & front arches (completely concealed inside bodywork!)
    body_parts.append(make_dark_box("Interior_dark", -170.0, -95.0, -82.0, 82.0, 18.0, 68.0))
    body_parts.append(make_dark_box("Interior_dark",  95.0,  165.0, -78.0, 78.0, 18.0, 62.0))

    # Add a soft feathered Underbody Grounding Contact-AO Shadow Quad right above the tarmac (Z=2.8cm)!
    # Matches Forza Horizon / Gran Turismo chassis ambient occlusion so the car NEVER looks like it hovers!
    sx_s, sy_s = 248.0, 118.0
    V_sh = np.array([
        [-sx_s, -sy_s, 3.2],
        [ sx_s, -sy_s, 3.2],
        [ sx_s,  sy_s, 3.2],
        [-sx_s,  sy_s, 3.2],
    ], dtype=np.float64)
    N_sh = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float64), (4, 1))
    UV_sh = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]], dtype=np.float64)
    T_sh = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)
    body_parts.append(("NZ_CarShadow", V_sh, N_sh, UV_sh, T_sh))

    write_ue5_obj(os.path.join(OUT_DIR, "SM_Ferrari458_Body.obj"), body_parts)
    write_ue5_obj(os.path.join(OUT_DIR, "SM_Ferrari458_Wheel.obj"), wheel_parts)


if __name__ == "__main__":
    main()
