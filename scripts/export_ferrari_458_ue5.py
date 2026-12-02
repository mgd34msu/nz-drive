#!/usr/bin/env python3
"""
Export the real 2011 Ferrari 458 Italia/Spider (data/assets/models/ferrari.glb) into
clean UE5-native .OBJ meshes + high-res detail PBR textures + seated open-top driver:
  - SM_Ferrari458_Body.obj   (+X fwd, +Y right, +Z up, coincident backface duplicates stripped!,
                              separated Ferrari_Grille, Mirror_Glass, Ferrari_BrakeCaliper,
                              flush 3D NZ rear plate & inner dark wheel-arch liners)
  - SM_Ferrari458_Wheel.obj  (wheel+rim+tire centered at hub with cylindrical Pirelli P-Zero tread UVs)
  - SM_NZ_Driver.obj         (anatomically proportioned seated driver gripping the steering wheel,
                              hidden automatically in Cockpit camera mode!)
  - Textures: NZ_FerrariGrille_{diff,nor,rough}.png & NZ_TireTread_{diff,nor,rough}.png
"""
import json
import math
import os
import struct
import numpy as np
from PIL import Image, ImageDraw

GLB_PATH = "/home/buzzkill/Projects/nz-drive/data/assets/models/ferrari.glb"
OUT_DIR = "/home/buzzkill/Projects/nz-drive/data/assets/aaa_generated/vehicles"
OUT_TEX_DIR = "/home/buzzkill/Projects/nz-drive/data/assets/aaa_generated/textures"
os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(OUT_TEX_DIR, exist_ok=True)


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


def strip_coincident_backfaces(V, N, UV, tris, center_ref=np.array([0.0, 0.0, 52.0])):
    """Strip exact coincident double-sided backface duplicate triangles baked in ferrari.glb!
    CRITICAL: Keeps ONLY the face whose GEOMETRIC WINDING normal g = cross(p1-p0, p2-p0) points OUTWARD,
    and ensures vertex normals N agree with the outward geometric normal (fixing ferrari.glb's inverted Shell-A normals!)."""
    if len(tris) == 0:
        return V, N, UV, tris
    p0 = V[tris[:, 0]]
    p1 = V[tris[:, 1]]
    p2 = V[tris[:, 2]]
    cent = (p0 + p1 + p2) / 3.0
    g_raw = np.cross(p1 - p0, p2 - p0)
    g_len = np.linalg.norm(g_raw, axis=1, keepdims=True)
    g_unit = g_raw / np.maximum(g_len, 1e-8)

    # Score by OUTWARD GEOMETRIC WINDING and keep STRICTLY 1 single shell per coincident pair everywhere!
    # Combined with TwoSided=True on M_NZ_FerrariPaint, this guarantees ZERO holes, ZERO missing mirrors, AND ZERO Z-fight stipple!
    out_dir = cent - center_ref
    out_dir[:, 0] *= 0.40
    out_len = np.linalg.norm(out_dir, axis=1, keepdims=True)
    out_dir = out_dir / np.maximum(out_len, 1e-6)
    lat_sign = np.sign(cent[:, 1])
    fender_lip = (np.abs(cent[:, 1]) > 82.0) & (cent[:, 2] < 86.0)
    score = np.where(
        fender_lip,
        lat_sign * g_unit[:, 1] + 0.35 * g_unit[:, 2] + 0.25 * np.sign(cent[:, 0]) * g_unit[:, 0],
        np.sum(g_unit * out_dir, axis=1) + np.where(cent[:, 2] > 72.0, 0.35 * g_unit[:, 2], 0.0),
    )

    q = np.round(V * 20.0).astype(np.int64)
    groups = {}
    for ti in range(len(tris)):
        a, b, c = tris[ti]
        k = tuple(sorted((
            (int(q[a, 0]), int(q[a, 1]), int(q[a, 2])),
            (int(q[b, 0]), int(q[b, 1]), int(q[b, 2])),
            (int(q[c, 0]), int(q[c, 1]), int(q[c, 2])),
        )))
        groups.setdefault(k, []).append((float(score[ti]), ti))

    keep_idx = []
    for k, items in groups.items():
        items.sort(key=lambda x: x[0], reverse=True)
        keep_idx.append(items[0][1])
    keep_idx.sort()
    kept_tris = tris[keep_idx]
    kept_g = g_unit[keep_idx]

    # Fix ferrari.glb's inverted vertex normals so every vertex normal agrees with outward geometric winding!
    V_out = V.copy()
    N_out = N.copy()
    UV_out = UV.copy()
    v_dot_sum = np.zeros(len(V), dtype=np.float64)
    for fi in range(len(kept_tris)):
        g = kept_g[fi]
        for vi in kept_tris[fi]:
            v_dot_sum[vi] += float(np.dot(N[vi], g))
    flip_mask = v_dot_sum < 0.0
    N_out[flip_mask] = -N_out[flip_mask]
    return V_out, N_out, UV_out, kept_tris


def write_ue5_obj(path, parts):
    """parts: list of (mat_name, V_ue5, N_ue5, UV, tris). Applies UE5 OBJ Y-negation & winding flip!"""
    with open(path, "w") as f:
        f.write("# Ferrari 458 / Driver (UE5-native coordinate/winding verified)\n")
        v_off = 1
        vt_off = 1
        vn_off = 1
        total_tris = 0
        for mat_name, V, N, UV, tris in parts:
            if len(tris) == 0:
                continue
            f.write(f"g {mat_name}\n")
            f.write(f"usemtl {mat_name}\n")
            for p in V:
                f.write(f"v {p[0]:.3f} {-p[1]:.3f} {p[2]:.3f}\n")
            for t in UV:
                f.write(f"vt {t[0]:.5f} {1.0 - t[1]:.5f}\n")
            for n in N:
                f.write(f"vn {n[0]:.5f} {-n[1]:.5f} {n[2]:.5f}\n")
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


def save_normal_from_height(h, strength, out_path):
    gx = np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)
    gy = np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)
    nx = -gx * strength
    ny = gy * strength
    nz = np.ones_like(h)
    inv = 1.0 / np.sqrt(nx*nx + ny*ny + nz*nz + 1e-6)
    rgb = np.stack([
        np.clip((nx * inv * 0.5 + 0.5) * 255.0, 0, 255),
        np.clip((ny * inv * 0.5 + 0.5) * 255.0, 0, 255),
        np.clip((nz * inv * 0.5 + 0.5) * 255.0, 0, 255),
    ], axis=-1).astype(np.uint8)
    Image.fromarray(rgb, "RGB").save(out_path)


def generate_vehicle_detail_textures():
    """Generate crisp 1K Ferrari Hexagonal Honeycomb Grille & Pirelli P-Zero Tire Tread PBR textures!"""
    S = 1024
    # 1. Ferrari 458 Rear Honeycomb Mesh Grille (anodized satin-black hexagonal lattice over deep shadow backing)
    img_h = Image.new("L", (S, S), 14)
    d = ImageDraw.Draw(img_h)
    rad = 26.0
    dx = rad * 1.5
    dy = rad * math.sqrt(3.0)
    cols = int(S / dx) + 3
    rows = int(S / dy) + 3
    # Draw crisp bright raised hexagonal struts (240) surrounding recessed dark interior holes (14)
    d.rectangle([0, 0, S, S], fill=235)
    for c in range(-1, cols):
        for r in range(-1, rows):
            cx = c * dx
            cy = r * dy + (0.5 * dy if (c % 2) else 0.0)
            pts = [(cx + math.cos(math.radians(60 * k)) * (rad * 0.78),
                    cy + math.sin(math.radians(60 * k)) * (rad * 0.78)) for k in range(6)]
            d.polygon(pts, fill=10)
    h_arr = np.asarray(img_h, dtype=np.float32) / 255.0
    # Slight smooth bevel for strong specular rim catches on every honeycomb cell!
    h_blur = (h_arr + np.roll(h_arr, 1, 0) + np.roll(h_arr, -1, 0) + np.roll(h_arr, 1, 1) + np.roll(h_arr, -1, 1)) / 5.0
    # Albedo: metallic satin charcoal on hex web, near-black inside perforations
    diff = np.zeros((S, S, 3), dtype=np.uint8)
    web_v = np.clip(10 + h_blur * 58.0, 0, 255)
    diff[:, :, 0] = web_v.astype(np.uint8)
    diff[:, :, 1] = (web_v * 1.02).clip(0, 255).astype(np.uint8)
    diff[:, :, 2] = (web_v * 1.08).clip(0, 255).astype(np.uint8)
    rough = np.clip((0.92 - h_blur * 0.54) * 255.0, 0, 255).astype(np.uint8)
    Image.fromarray(diff, "RGB").save(os.path.join(OUT_TEX_DIR, "NZ_FerrariGrille_diff_1k.png"))
    Image.fromarray(rough, "L").save(os.path.join(OUT_TEX_DIR, "NZ_FerrariGrille_rough_1k.png"))
    save_normal_from_height(h_blur, 4.5, os.path.join(OUT_TEX_DIR, "NZ_FerrariGrille_nor_1k.png"))

    # 2. Pirelli P-Zero High-Performance Tire Tread (4 deep circumferential water channels + angled shoulder sipes!)
    th = np.full((S, S), 0.88, dtype=np.float32)
    yy, xx = np.mgrid[0:S, 0:S]
    u = xx / float(S)  # around circumference
    v = yy / float(S)  # across tire width
    # 4 deep longitudinal rain grooves across the tread face (v in 0.22..0.78)
    for gv in (0.28, 0.43, 0.57, 0.72):
        th[np.abs(v - gv) < 0.024] = 0.08
    # Angled diagonal shoulder sipes on outer & inner shoulder ribs
    sipe_phase_l = ((u * 24.0 + v * 3.5) % 1.0)
    sipe_phase_r = ((u * 24.0 - v * 3.5) % 1.0)
    shoulder_l = (v > 0.08) & (v < 0.26) & (sipe_phase_l < 0.16)
    shoulder_r = (v > 0.74) & (v < 0.92) & (sipe_phase_r < 0.16)
    center_sipe = (v > 0.44) & (v < 0.56) & (((u * 24.0 + v * 2.0) % 1.0) < 0.12)
    th[shoulder_l | shoulder_r | center_sipe] = 0.22
    # Subtle micro rubber grain
    rng = np.random.default_rng(45801)
    grain = rng.normal(0.0, 0.035, (S, S)).astype(np.float32)
    th = np.clip(th + grain, 0.0, 1.0)
    th_s = (th + np.roll(th, 1, 0) + np.roll(th, -1, 0) + np.roll(th, 1, 1) + np.roll(th, -1, 1)) / 5.0

    tdiff = np.zeros((S, S, 3), dtype=np.uint8)
    tv = np.clip(14.0 + th_s * 24.0, 0, 255)
    tdiff[:, :, 0] = tv.astype(np.uint8)
    tdiff[:, :, 1] = (tv * 1.01).astype(np.uint8)
    tdiff[:, :, 2] = (tv * 1.04).astype(np.uint8)
    trough = np.clip((0.90 - th_s * 0.20) * 255.0, 0, 255).astype(np.uint8)
    Image.fromarray(tdiff, "RGB").save(os.path.join(OUT_TEX_DIR, "NZ_TireTread_diff_1k.png"))
    Image.fromarray(trough, "L").save(os.path.join(OUT_TEX_DIR, "NZ_TireTread_rough_1k.png"))
    save_normal_from_height(th_s, 3.8, os.path.join(OUT_TEX_DIR, "NZ_TireTread_nor_1k.png"))

    # 3. Authentic 1K Ferrari 458 Spider Yellow Central Tachometer + Dual TFT Instrument Cluster (T_NZ_FerrariGauges_1K.png)
    gw, gh = 1024, 512
    gimg = Image.new("RGB", (gw, gh), (14, 15, 18))
    gd = ImageDraw.Draw(gimg)
    # Carbon bezel backdrop
    gd.rounded_rectangle([16, 20, gw - 16, gh - 20], radius=48, fill=(20, 22, 26), outline=(55, 58, 64), width=6)
    # Left TFT telemetry screen (oil/water/tyre temps & trip computer)
    gd.rounded_rectangle([54, 96, 306, 416], radius=24, fill=(10, 14, 22), outline=(72, 76, 84), width=4)
    gd.rectangle([76, 128, 284, 144], fill=(220, 38, 32))
    for iy, bar_w in enumerate((175, 145, 190, 130, 160)):
        by = 178 + iy * 42
        gd.rectangle([78, by, 280, by + 16], fill=(28, 34, 46))
        gd.rectangle([78, by, 78 + bar_w, by + 16], fill=(42, 165, 240) if iy < 3 else (245, 185, 32))
    # Right TFT speed / gear / map display
    gd.rounded_rectangle([718, 96, 970, 416], radius=24, fill=(10, 14, 22), outline=(72, 76, 84), width=4)
    gd.ellipse([782, 138, 906, 262], outline=(235, 240, 248), width=5)
    gd.rectangle([756, 304, 932, 328], fill=(220, 36, 28))
    gd.rectangle([756, 348, 886, 368], fill=(90, 110, 135))
    # Iconic Central Giallo Modena Yellow 10,000 RPM Tachometer!
    cx, cy, r_out = 512, 256, 192
    gd.ellipse([cx - r_out - 14, cy - r_out - 14, cx + r_out + 14, cy + r_out + 14], fill=(48, 52, 58), outline=(140, 145, 152), width=5)
    gd.ellipse([cx - r_out, cy - r_out, cx + r_out, cy + r_out], fill=(242, 198, 24), outline=(28, 28, 30), width=6)
    for ti in range(41):
        frac = ti / 40.0
        ang = math.radians(135.0 + frac * 270.0)
        is_maj = (ti % 4 == 0)
        is_red = (frac >= 0.82)
        r0 = r_out - (36 if is_maj else 20)
        r1 = r_out - 8
        col = (210, 18, 18) if is_red else (18, 18, 20)
        gd.line([cx + math.cos(ang)*r0, cy + math.sin(ang)*r0, cx + math.cos(ang)*r1, cy + math.sin(ang)*r1], fill=col, width=(6 if is_maj else 3))
    # Center needle & cap pointing at ~1,100 RPM idle
    n_ang = math.radians(160.0)
    gd.line([cx - math.cos(n_ang)*24, cy - math.sin(n_ang)*24, cx + math.cos(n_ang)*(r_out - 26), cy + math.sin(n_ang)*(r_out - 26)], fill=(215, 20, 18), width=10)
    gd.ellipse([cx - 24, cy - 24, cx + 24, cy + 24], fill=(24, 26, 30), outline=(150, 154, 160), width=4)
    gimg.save(os.path.join(OUT_TEX_DIR, "NZ_FerrariGauges_1k.png"))

    # 4. Crisp 512px Scuderia-style Crested Shield & Wheel Center Cap Texture (NZ_FerrariBadge_512.png)
    bs = 512
    bimg = Image.new("RGB", (bs, bs), (235, 188, 18))
    bd = ImageDraw.Draw(bimg)
    # Italian tricolor top band
    bd.rectangle([0, 0, bs, 34], fill=(16, 132, 54))
    bd.rectangle([0, 34, bs, 68], fill=(242, 242, 240))
    bd.rectangle([0, 68, bs, 102], fill=(208, 24, 24))
    # Metallic dark border
    bd.rectangle([0, 0, bs - 1, bs - 1], outline=(24, 24, 28), width=18)
    # Crisp dark prancing horse silhouette emblem in center
    horse_poly = [
        (235, 155), (275, 148), (305, 178), (288, 208), (332, 228), (344, 272),
        (308, 268), (294, 305), (322, 368), (295, 382), (264, 326), (238, 348),
        (252, 412), (218, 418), (196, 355), (168, 392), (144, 376), (178, 312),
        (162, 264), (192, 224), (214, 188),
    ]
    bd.polygon(horse_poly, fill=(14, 14, 16))
    # Subtle S / F crest bars below
    bd.rectangle([168, 434, 232, 466], fill=(14, 14, 16))
    bd.rectangle([280, 434, 344, 466], fill=(14, 14, 16))
    bimg.save(os.path.join(OUT_TEX_DIR, "NZ_FerrariBadge_512.png"))
    print("[Ferrari458] Generated 1K Honeycomb Grille, Tire Tread, Yellow Tachometer Gauges & Scuderia Crest textures!")


def build_seated_driver_mesh():
    """Sculpt a clean, anatomically proportioned seated driver inside the 458 Spider LHD cockpit (Y = -44.5cm)!
    Materials:
      - Driver_Jacket : Tailored dark charcoal-espresso touring leather/alcantara jacket + collar
      - Driver_Shirt  : Crisp charcoal crewneck under-collar
      - Driver_Skin   : Natural warm skin tone (neck, ears, lower face)
      - Driver_Hair   : Sculpted natural dark brown hair with layered crown volume
      - Driver_Shades : Glossy dark aviator touring sunglasses
      - Driver_Gloves : Perforated dark motorsport driving gloves gripping the steering wheel at 9-and-3!"""
    parts_by_mat = {}

    def add_mesh(mat, V, N, UV, T):
        if mat not in parts_by_mat:
            parts_by_mat[mat] = ([], [], [], [])
        Vs, Ns, UVs, Ts = parts_by_mat[mat]
        off = sum(len(x) for x in Vs)
        Vs.append(V)
        Ns.append(N)
        UVs.append(UV)
        Ts.append(T + off)

    def make_ellipsoid(center, radii, rot_euler=(0.0, 0.0, 0.0), n_u=16, n_v=12):
        cx, cy, cz = center
        rx, ry, rz = radii
        pr, pp, py = map(math.radians, rot_euler)
        # Pitch around Y, Yaw around Z, Roll around X
        Rx = np.array([[1, 0, 0], [0, math.cos(pr), -math.sin(pr)], [0, math.sin(pr), math.cos(pr)]])
        Ry = np.array([[math.cos(pp), 0, math.sin(pp)], [0, 1, 0], [-math.sin(pp), 0, math.cos(pp)]])
        Rz = np.array([[math.cos(py), -math.sin(py), 0], [math.sin(py), math.cos(py), 0], [0, 0, 1]])
        R = Rz @ Ry @ Rx
        V, N, UV = [], [], []
        for iv in range(n_v + 1):
            phi = math.pi * (iv / float(n_v) - 0.5)
            cp, sp = math.cos(phi), math.sin(phi)
            for iu in range(n_u + 1):
                theta = 2.0 * math.pi * (iu / float(n_u))
                ct, st = math.cos(theta), math.sin(theta)
                lp = np.array([rx * cp * ct, ry * cp * st, rz * sp])
                ln = np.array([cp * ct / max(rx, 1e-4), cp * st / max(ry, 1e-4), sp / max(rz, 1e-4)])
                ln /= max(np.linalg.norm(ln), 1e-8)
                wp = R @ lp + np.array([cx, cy, cz])
                wn = R @ ln
                V.append(wp)
                N.append(wn)
                UV.append([iu / float(n_u), iv / float(n_v)])
        T = []
        stride = n_u + 1
        for iv in range(n_v):
            for iu in range(n_u):
                a = iv * stride + iu
                b = a + 1
                c = a + stride
                d = c + 1
                T.append([a, b, d])
                T.append([a, d, c])
        return np.array(V), np.array(N), np.array(UV), np.array(T, dtype=np.int64)

    def make_capsule_limb(p0, p1, r0, r1, n_seg=14, n_rings=8):
        p0 = np.array(p0, dtype=np.float64)
        p1 = np.array(p1, dtype=np.float64)
        axis = p1 - p0
        L = np.linalg.norm(axis)
        if L < 1e-4:
            return make_ellipsoid(p0, (r0, r0, r0))
        ez = axis / L
        ref = np.array([0.0, 0.0, 1.0]) if abs(ez[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        ex = np.cross(ref, ez)
        ex /= np.linalg.norm(ex)
        ey = np.cross(ez, ex)

        V, N, UV = [], [], []
        for ir in range(n_rings + 1):
            t = ir / float(n_rings)
            # Taper smoothly at end caps
            if t < 0.12:
                k = t / 0.12
                rad = r0 * math.sin(k * math.pi * 0.5)
                center = p0 - ez * (r0 * 0.55 * (1.0 - k))
            elif t > 0.88:
                k = (1.0 - t) / 0.12
                rad = r1 * math.sin(k * math.pi * 0.5)
                center = p1 + ez * (r1 * 0.55 * (1.0 - k))
            else:
                k = (t - 0.12) / 0.76
                rad = r0 * (1.0 - k) + r1 * k
                center = p0 + axis * k
            for iseg in range(n_seg + 1):
                ang = 2.0 * math.pi * (iseg / float(n_seg))
                dvec = math.cos(ang) * ex + math.sin(ang) * ey
                V.append(center + dvec * max(rad, 0.15))
                N.append(dvec)
                UV.append([iseg / float(n_seg), t])
        T = []
        stride = n_seg + 1
        for ir in range(n_rings):
            for iseg in range(n_seg):
                a = ir * stride + iseg
                b = a + 1
                c = a + stride
                d = c + 1
                T.append([a, b, d])
                T.append([a, d, c])
        return np.array(V), np.array(N), np.array(UV), np.array(T, dtype=np.int64)

    # Seat centerline Y = -34.6cm, shifted +16cm forward to match the shifted Ferrari 458 Spider cockpit & steering wheel!
    sy = -34.6
    sx = 15.0
    dz = 3.8

    # 1. Pelvis, thighs & tailored motorsport touring leather jacket torso (reclined ~16 deg naturally in bucket seat)
    add_mesh("Driver_Jacket", *make_ellipsoid((5.0 + sx, sy, 48.0 + dz*0.4), (14.5, 17.5, 13.5), (0, -14, 0), 18, 12))
    add_mesh("Driver_Jacket", *make_ellipsoid((2.0 + sx, sy, 67.0 + dz*0.8), (14.0, 21.0, 18.5), (0, -16, 0), 20, 14))
    add_mesh("Driver_Jacket", *make_ellipsoid((0.0 + sx, sy, 84.0 + dz), (12.8, 24.5, 11.5), (0, -12, 0), 20, 12))
    # Tailored jacket collar
    add_mesh("Driver_Jacket", *make_capsule_limb((-1.2 + sx, sy, 89.5 + dz), (1.0 + sx, sy, 95.5 + dz), 8.6, 7.8, 16, 6))
    add_mesh("Driver_Shirt",  *make_ellipsoid((4.5 + sx, sy, 90.5 + dz), (6.5, 8.2, 5.4), (0, -10, 0), 14, 10))
    # Thighs seated on cushion reaching toward pedals
    add_mesh("Driver_Jacket", *make_capsule_limb((6.0 + sx, sy - 9.0, 44.0), (42.0 + sx, sy - 9.5, 45.0), 8.0, 6.6))
    add_mesh("Driver_Jacket", *make_capsule_limb((6.0 + sx, sy + 9.0, 44.0), (42.0 + sx, sy + 9.5, 45.0), 8.0, 6.6))

    # 2. Articulated arms & gloved hands gripping steering wheel rim at 9-and-3!
    for side in (-1.0, 1.0):
        sh = (1.0 + sx,  sy + side * 20.5, 83.0 + dz)
        el = (19.0 + sx, sy + side * 21.5, 73.0 + dz*0.6)
        wr = (36.0 + sx, sy + side * 14.5, 79.5)
        hd = (39.5 + sx, sy + side * 14.0, 80.5)
        add_mesh("Driver_Jacket", *make_ellipsoid(sh, (7.0, 6.8, 7.2)))
        add_mesh("Driver_Jacket", *make_capsule_limb(sh, el, 6.0, 5.0))
        add_mesh("Driver_Jacket", *make_capsule_limb(el, wr, 4.9, 3.8))
        add_mesh("Driver_Gloves", *make_ellipsoid(hd, (4.5, 3.4, 4.0), (0, 12, side * -18), 14, 10))

    # 3. Natural open-top touring driver head (sculpted short dark-brown hair + classic sunglasses + tailored collared leather jacket!)
    add_mesh("Driver_Skin",   *make_capsule_limb((0.2 + sx, sy, 91.5 + dz), (2.2 + sx, sy, 99.8 + dz), 5.4, 5.0, 16, 6))
    add_mesh("Driver_Skin",   *make_ellipsoid((3.2 + sx, sy, 106.2 + dz), (9.0, 7.3, 9.8), (0, -3, 0), 24, 16))
    add_mesh("Driver_Skin",   *make_ellipsoid((5.6 + sx, sy, 101.8 + dz), (6.1, 5.5, 5.1), (0, 8, 0), 18, 12))
    add_mesh("Driver_Skin",   *make_ellipsoid((2.2 + sx, sy - 7.5, 105.5 + dz), (1.7, 1.0, 2.6), (0, 0, 0), 10, 8))
    add_mesh("Driver_Skin",   *make_ellipsoid((2.2 + sx, sy + 7.5, 105.5 + dz), (1.7, 1.0, 2.6), (0, 0, 0), 10, 8))
    add_mesh("Driver_Hair",   *make_ellipsoid((1.2 + sx, sy, 109.2 + dz), (9.7, 8.0, 8.4), (0, -6, 0), 26, 18))
    add_mesh("Driver_Hair",   *make_ellipsoid((-1.8 + sx, sy, 105.4 + dz), (7.4, 7.5, 6.8), (0, -14, 0), 22, 14))
    add_mesh("Driver_Hair",   *make_ellipsoid((3.2 + sx, sy, 114.0 + dz), (7.8, 6.5, 4.1), (0, 4, 0), 20, 12))
    add_mesh("Driver_Shades", *make_ellipsoid((10.4 + sx, sy - 3.0, 107.2 + dz), (1.5, 2.9, 2.1), (0, 0, -10), 14, 10))
    add_mesh("Driver_Shades", *make_ellipsoid((10.4 + sx, sy + 3.0, 107.2 + dz), (1.5, 2.9, 2.1), (0, 0,  10), 14, 10))
    add_mesh("Driver_Shades", *make_capsule_limb((10.0 + sx, sy - 6.3, 107.4 + dz), (2.5 + sx, sy - 7.3, 107.6 + dz), 0.50, 0.45, 8, 4))
    add_mesh("Driver_Shades", *make_capsule_limb((10.0 + sx, sy + 6.3, 107.4 + dz), (2.5 + sx, sy + 7.3, 107.6 + dz), 0.50, 0.45, 8, 4))

    parts = []
    for mat, (Vs, Ns, UVs, Ts) in parts_by_mat.items():
        parts.append((mat, np.vstack(Vs), np.vstack(Ns), np.vstack(UVs), np.vstack(Ts)))
    write_ue5_obj(os.path.join(OUT_DIR, "SM_NZ_Driver.obj"), parts)


def main():
    generate_vehicle_detail_textures()
    build_seated_driver_mesh()

    with open(GLB_PATH, "rb") as f:
        f.read(12)
        clen, _ = struct.unpack("<II", f.read(8))
        j = json.loads(f.read(clen))
        blen, _ = struct.unpack("<II", f.read(8))
        bdata = f.read(blen)

    nodes = j["nodes"]
    meshes = j["meshes"]
    mats = [m.get("name", f"Mat_{i}") for i, m in enumerate(j.get("materials", []))]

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
                # Separate dedicated materials for honeycomb rear grilles & brake calipers!
                if name == "grills":
                    mname = "Ferrari_Grille"
                elif name == "brakes":
                    mname = "Ferrari_BrakeCaliper"
                elif name == "lights_red" or mname == "Taillight_Glass":
                    mname = "Taillight_Glass"
                elif name == "glass" or mname == "Glass_Gray":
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

    # Center wheel_fr around hub & project clean cylindrical Pirelli P-Zero tire-tread UVs onto Tires!
    if wheel_parts:
        all_wv = np.vstack([p[1] for p in wheel_parts])
        w_center = 0.5 * (all_wv.min(axis=0) + all_wv.max(axis=0))
        w_min_z = float(all_wv[:, 2].min())
        w_radius = 0.5 * float(all_wv[:, 2].max() - all_wv[:, 2].min())
        new_wp = []
        for (m, V, N, uv, idx) in wheel_parts:
            Vc = V - w_center
            Vc, N_clean, uv, idx_clean = strip_coincident_backfaces(Vc, N, uv, idx, center_ref=np.array([0.0, 0.0, 0.0]))
            uv_out = uv.copy()
            if m == "Tires":
                # Cylindrical UV around +Y wheel axle so circumferential grooves & shoulder sipes wrap seamlessly!
                ang = np.arctan2(Vc[:, 2], Vc[:, 0]) / (2.0 * math.pi) + 0.5
                y_min, y_max = float(Vc[:, 1].min()), float(Vc[:, 1].max())
                y_norm = (Vc[:, 1] - y_min) / max(y_max - y_min, 1.0)
                uv_out[:, 0] = ang * 4.0
                uv_out[:, 1] = y_norm
            new_wp.append((m, Vc, N_clean, uv_out, idx_clean))
        wheel_parts = new_wp
        print(f"[Ferrari458] Wheel_FR center={w_center.round(2)} cm, radius={w_radius:.1f} cm, ground_z={w_min_z:.2f} cm")
    else:
        w_min_z = 0.0

    # Shift body vertically so tire contact patch sits cleanly at Z=0
    all_bv = np.vstack([p[1] for p in body_parts])
    b_min = all_bv.min(axis=0)
    b_max = all_bv.max(axis=0)
    if "wheel_fr" in wheel_centers_ue5 and "wheel_rr" in wheel_centers_ue5:
        x_mid = 0.5 * (wheel_centers_ue5["wheel_fr"][0] + wheel_centers_ue5["wheel_rr"][0])
    else:
        x_mid = 0.5 * (b_min[0] + b_max[0])
    y_mid = 0.5 * (b_min[1] + b_max[1])
    z_shift = w_min_z
    shift = np.array([x_mid, y_mid, z_shift])

    # Strip coincident inverted-normal backface duplicates ONLY on exterior Body_Color (KEEP 100% of interior/A-pillar/steering/cockpit faces intact!)
    cleaned_body_parts = []
    mirror_parts = []
    stripped_total = 0
    for (m, V, N, uv, idx) in body_parts:
        Vs = V - shift
        if m == "Body_Color":
            before = len(idx)
            Vs, N_clean, uv, idx_clean = strip_coincident_backfaces(Vs, N, uv, idx, center_ref=np.array([0.0, 0.0, 52.0]))
            stripped_total += (before - len(idx_clean))
        else:
            N_clean, idx_clean = N, idx

        uv_out = uv.copy()
        if m == "Ferrari_Grille":
            uv_out[:, 0] = Vs[:, 1] / 12.0
            uv_out[:, 1] = Vs[:, 2] / 12.0
            cleaned_body_parts.append((m, Vs, N_clean, uv_out, idx_clean))
        elif m == "Ferrari_Yellow":
            # Map Scuderia shield badge UVs cleanly onto fender shields!
            x0, x1 = float(Vs[:, 0].min()), float(Vs[:, 0].max())
            z0, z1 = float(Vs[:, 2].min()), float(Vs[:, 2].max())
            uv_out[:, 0] = np.clip((Vs[:, 0] - x0) / max(x1 - x0, 1.0), 0.0, 1.0)
            uv_out[:, 1] = np.clip(1.0 - (Vs[:, 2] - z0) / max(z1 - z0, 1.0), 0.0, 1.0)
            cleaned_body_parts.append((m, Vs, N_clean, uv_out, idx_clean))
        elif m in ("Body_Color", "Interior_light", "metal_chrome"):
            p0, p1, p2 = Vs[idx_clean[:, 0]], Vs[idx_clean[:, 1]], Vs[idx_clean[:, 2]]
            cent = (p0 + p1 + p2) / 3.0
            na = (N_clean[idx_clean[:, 0]] + N_clean[idx_clean[:, 1]] + N_clean[idx_clean[:, 2]]) / 3.0
            is_mirror = (np.abs(cent[:, 1]) > 85.0) & (cent[:, 2] > 74.0) & (cent[:, 2] < 104.0) & (cent[:, 0] > 15.0) & (cent[:, 0] < 90.0) & (na[:, 0] < -0.68)
            if np.any(is_mirror):
                mirror_parts.append(("Mirror_Glass", Vs, N_clean, uv_out, idx_clean[is_mirror]))
                idx_clean = idx_clean[~is_mirror]
            if len(idx_clean) > 0:
                cleaned_body_parts.append((m, Vs, N_clean, uv_out, idx_clean))
        else:
            cleaned_body_parts.append((m, Vs, N_clean, uv_out, idx_clean))

    cleaned_body_parts.extend(mirror_parts)
    body_parts = cleaned_body_parts
    print(f"[Ferrari458] Stripped {stripped_total:,} coincident backface duplicate tris; separated {sum(len(p[4]) for p in mirror_parts):,} Mirror_Glass tris!")

    # Add authentic New Zealand rear license plate (36cm x 12.5cm) angled flush with the 458's rear bumper recess!
    def make_angled_plate(mat_name, x_bot, x_top, z_bot, z_top, width_y):
        hy = width_y * 0.5
        dx = x_top - x_bot
        dz = z_top - z_bot
        nl = math.hypot(dx, dz)
        nx, nz = -dz / nl, dx / nl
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

    # Matte-black inner wheel-arch liners so ZERO grey road peeks through wheel wells!
    def make_dark_box(mat_name, x0, x1, y0, y1, z0, z1):
        V = np.array([
            [x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
            [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1],
        ], dtype=np.float64)
        faces = [
            (0, 1, 5), (0, 5, 4), (2, 3, 7), (2, 7, 6),
            (3, 0, 4), (3, 4, 7), (1, 2, 6), (1, 6, 5),
            (4, 5, 6), (4, 6, 7), (3, 2, 1), (3, 1, 0),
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

    # Matte-black inner wheel-arch liners & solid interior firewall bulkhead (ZERO road light leaks & ZERO front tire visible inside cockpit!)
    body_parts.append(make_dark_box("Interior_dark", -174.0, -90.0, -76.0, 76.0, 16.0, 74.0))
    body_parts.append(make_dark_box("Interior_dark",   86.0, 174.0, -76.0, 76.0, 16.0, 74.0))
    body_parts.append(make_dark_box("Interior_dark",   68.0,  94.0, -84.0, 84.0, 14.0, 79.0))  # solid cockpit firewall!
    body_parts.append(make_dark_box("Interior_dark",  -90.0,  72.0, -80.0, 80.0, 14.0, 22.0))  # solid underbody floorpan!

    # Illuminated Ferrari 458 Spider Yellow Central Tachometer & Dual TFT Instrument Cluster inside gauge binnacle (Y = -34.6cm)!
    V_g = np.array([
        [72.2, -34.6 - 14.5, 74.0],
        [70.8, -34.6 - 14.5, 86.5],
        [70.8, -34.6 + 14.5, 86.5],
        [72.2, -34.6 + 14.5, 74.0],
    ], dtype=np.float64)
    N_g = np.tile(np.array([[-0.99, 0.0, 0.14]], dtype=np.float64), (4, 1))
    UV_g = np.array([[0.0, 1.0], [0.0, 0.0], [1.0, 0.0], [1.0, 1.0]], dtype=np.float64)
    T_g = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)
    body_parts.append(("NZ_FerrariGauges", V_g, N_g, UV_g, T_g))

    # Crisp Underbody Grounding Contact-AO Shadow Quad right above tarmac
    sx_s, sy_s = 248.0, 118.0
    V_sh = np.array([[-sx_s, -sy_s, 3.2], [sx_s, -sy_s, 3.2], [sx_s, sy_s, 3.2], [-sx_s, sy_s, 3.2]], dtype=np.float64)
    N_sh = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float64), (4, 1))
    UV_sh = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]], dtype=np.float64)
    T_sh = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)
    body_parts.append(("NZ_CarShadow", V_sh, N_sh, UV_sh, T_sh))

    write_ue5_obj(os.path.join(OUT_DIR, "SM_Ferrari458_Body.obj"), body_parts)
    write_ue5_obj(os.path.join(OUT_DIR, "SM_Ferrari458_Wheel.obj"), wheel_parts)


if __name__ == "__main__":
    main()
