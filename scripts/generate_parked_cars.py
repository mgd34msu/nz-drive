#!/usr/bin/env python3
"""
Generate complete, watertight 4-wheeled everyday NZ parked/traffic vehicle meshes
(SM_NZ_ParkedSedan.obj & SM_NZ_ParkedSUV.obj) ready for GPU-instanced HISM with
PerInstanceRandom multi-color automotive clearcoat paint!
All coordinates in UE5 cm (+X forward, +Y right, +Z up, tires resting cleanly at Z=0.0).
Material slots:
  - Car_Paint     : Multi-color PerInstanceRandom automotive metallic clearcoat
  - Car_Glass     : Dark reflective tinted cabin windows
  - Car_Trim      : Matte dark grille, bumpers, wheel arches & mirrors
  - Car_Tire      : Dark charcoal rubber tires
  - Car_Alloy     : Brushed silver alloy rims
  - Car_Headlight : Clear/bright front lenses
  - Car_Taillight : Ruby red rear lenses
"""
import math
import os
import numpy as np

OUT_DIR = "/home/buzzkill/Projects/nz-drive/data/assets/aaa_generated/vehicles"
os.makedirs(OUT_DIR, exist_ok=True)


def add_extruded_profile(parts, mat_name, profile_xz, half_w_profile, z_scale=1.0):
    """Build a smooth rounded automotive fuselage lofted across Y from -half_w to +half_w."""
    # profile_xz: list of (x, z_bot, z_top, half_w_bot, half_w_top) from rear to front
    # Cross-section stations at each X: bottom-left, side-lower-left, shoulder-left, roof-left, roof-right, shoulder-right, side-lower-right, bottom-right
    rings = []
    for x, zb, zm, zt, wb, wm, wt in profile_xz:
        ring = [
            (x, -wb * 0.88, zb),
            (x, -wb,        zb + (zm - zb) * 0.25),
            (x, -wm,        zm),
            (x, -wt,        zt),
            (x,  wt,        zt),
            (x,  wm,        zm),
            (x,  wb,        zb + (zm - zb) * 0.25),
            (x,  wb * 0.88, zb),
        ]
        rings.append(ring)
    verts, norms, uvs, tris = [], [], [], []
    n_s = len(rings)
    n_r = len(rings[0])
    # Side quads
    for i in range(n_s - 1):
        for j in range(n_r):
            jn = (j + 1) % n_r
            p00 = np.array(rings[i][j], dtype=np.float64)
            p10 = np.array(rings[i + 1][j], dtype=np.float64)
            p11 = np.array(rings[i + 1][jn], dtype=np.float64)
            p01 = np.array(rings[i][jn], dtype=np.float64)
            n = np.cross(p10 - p00, p11 - p00)
            nl = np.linalg.norm(n)
            n = n / nl if nl > 1e-8 else np.array([0.0, 0.0, 1.0])
            b = len(verts)
            verts.extend([p00, p10, p11, p01])
            norms.extend([n, n, n, n])
            uvs.extend([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
            tris.extend([[b, b + 1, b + 2], [b, b + 2, b + 3]])
    # End caps (rear i=0, front i=-1)
    for idx, flip in ((0, True), (n_s - 1, False)):
        pts = [np.array(p, dtype=np.float64) for p in rings[idx]]
        ctr = np.mean(pts, axis=0)
        n = np.array([-1.0, 0.0, 0.0]) if flip else np.array([1.0, 0.0, 0.0])
        for j in range(n_r):
            jn = (j + 1) % n_r
            b = len(verts)
            if flip:
                verts.extend([ctr, pts[jn], pts[j]])
            else:
                verts.extend([ctr, pts[j], pts[jn]])
            norms.extend([n, n, n])
            uvs.extend([[0.5, 0.5], [1.0, 0.0], [0.0, 0.0]])
            tris.append([b, b + 1, b + 2])
    parts.setdefault(mat_name, []).append((np.array(verts), np.array(norms), np.array(uvs), np.array(tris, dtype=np.int64)))


def add_box(parts, mat_name, cx, cy, cz, sx, sy, sz):
    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    V = np.array([
        [cx - hx, cy - hy, cz - hz], [cx + hx, cy - hy, cz - hz], [cx + hx, cy + hy, cz - hz], [cx - hx, cy + hy, cz - hz],
        [cx - hx, cy - hy, cz + hz], [cx + hx, cy - hy, cz + hz], [cx + hx, cy + hy, cz + hz], [cx - hx, cy + hy, cz + hz],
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
    parts.setdefault(mat_name, []).append((np.array(verts), np.array(norms), np.array(uvs), np.array(tris, dtype=np.int64)))


def add_wheel(parts, cx, cy, cz, radius, width, segs=22):
    """3D cylinder wheel (rubber tire + inset alloy rim) aligned along Y axis."""
    hy = width * 0.5
    for mat_name, r_out, y0, y1 in (
        ("Car_Tire",  radius,        cy - hy,        cy + hy),
        ("Car_Alloy", radius * 0.64, cy - hy - 0.8,  cy + hy + 0.8),
    ):
        verts, norms, uvs, tris = [], [], [], []
        for i in range(segs):
            a0 = 2.0 * math.pi * i / segs
            a1 = 2.0 * math.pi * (i + 1) / segs
            c0, s0 = math.cos(a0), math.sin(a0)
            c1, s1 = math.cos(a1), math.sin(a1)
            # Tread strip
            p00 = np.array([cx + c0 * r_out, y0, cz + s0 * r_out])
            p10 = np.array([cx + c1 * r_out, y0, cz + s1 * r_out])
            p11 = np.array([cx + c1 * r_out, y1, cz + s1 * r_out])
            p01 = np.array([cx + c0 * r_out, y1, cz + s0 * r_out])
            n0 = np.array([c0, 0.0, s0])
            n1 = np.array([c1, 0.0, s1])
            b = len(verts)
            verts.extend([p00, p10, p11, p01])
            norms.extend([n0, n1, n1, n0])
            uvs.extend([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
            tris.extend([[b, b + 1, b + 2], [b, b + 2, b + 3]])
            # Both sidewalls
            for yside, ny, rev in ((y0, -1.0, True), (y1, 1.0, False)):
                ctr = np.array([cx, yside, cz])
                pa = np.array([cx + c0 * r_out, yside, cz + s0 * r_out])
                pb = np.array([cx + c1 * r_out, yside, cz + s1 * r_out])
                ns = np.array([0.0, ny, 0.0])
                b = len(verts)
                verts.extend([ctr, pb, pa] if rev else [ctr, pa, pb])
                norms.extend([ns, ns, ns])
                uvs.extend([[0.5, 0.5], [1.0, 0.0], [0.0, 0.0]])
                tris.append([b, b + 1, b + 2])
        parts.setdefault(mat_name, []).append((np.array(verts), np.array(norms), np.array(uvs), np.array(tris, dtype=np.int64)))


def write_obj(path, parts):
    with open(path, "w") as f:
        f.write("# NZ-DRIVE Complete 4-Wheeled Parked Vehicle (UE5-native)\n")
        v_off = 1
        total_t = 0
        for mat_name, chunks in parts.items():
            f.write(f"g {mat_name}\n")
            f.write(f"usemtl {mat_name}\n")
            for V, N, UV, T in chunks:
                for p in V:
                    f.write(f"v {p[0]:.3f} {-p[1]:.3f} {p[2]:.3f}\n")
                for t in UV:
                    f.write(f"vt {t[0]:.4f} {1.0 - t[1]:.4f}\n")
                for n in N:
                    f.write(f"vn {n[0]:.4f} {-n[1]:.4f} {n[2]:.4f}\n")
                for a, b, c in T:
                    ia, ib, ic = int(a) + v_off, int(b) + v_off, int(c) + v_off
                    f.write(f"f {ia}/{ia}/{ia} {ic}/{ic}/{ic} {ib}/{ib}/{ib}\n")
                v_off += len(V)
                total_t += len(T)
    print(f"[ParkedVeh] Wrote {os.path.basename(path)} ({total_t:,} tris, {len(parts)} material slots)")


def build_sedan():
    parts = {}
    # Sleek modern NZ touring sedan / hatchback (4.55m x 1.84m x 1.44m)
    lower_body = [
        (-226.0, 26.0, 76.0, 92.0, 82.0, 87.0, 80.0),
        (-202.0, 22.0, 80.0, 96.0, 88.0, 92.0, 84.0),
        (-130.0, 20.0, 82.0, 98.0, 90.0, 92.0, 85.0),
        (  65.0, 20.0, 80.0, 96.0, 90.0, 92.0, 84.0),
        ( 165.0, 21.0, 72.0, 85.0, 88.0, 90.0, 80.0),
        ( 224.0, 23.0, 56.0, 68.0, 80.0, 84.0, 72.0),
        ( 232.0, 28.0, 46.0, 54.0, 68.0, 72.0, 62.0),
    ]
    add_extruded_profile(parts, "Car_Paint", lower_body, 1.0)
    # Greenhouse / cabin glass & roof
    cabin_glass = [
        (-168.0, 93.0, 114.0, 138.0, 79.0, 73.0, 63.0),
        (-112.0, 95.0, 122.0, 144.0, 81.0, 74.0, 64.0),
        (  12.0, 95.0, 122.0, 144.0, 81.0, 74.0, 64.0),
        (  94.0, 92.0, 112.0, 136.0, 78.0, 72.0, 62.0),
    ]
    add_extruded_profile(parts, "Car_Glass", cabin_glass, 1.0)
    # Painted roof cap over glass greenhouse
    add_box(parts, "Car_Paint", -46.0, 0.0, 143.5, 148.0, 124.0, 4.5)
    # Lower bumpers, grille, side mirrors, lights
    add_box(parts, "Car_Trim", 229.0, 0.0, 42.0, 10.0, 136.0, 22.0)
    add_box(parts, "Car_Trim", -225.0, 0.0, 34.0, 10.0, 148.0, 18.0)
    for sy in (-1.0, 1.0):
        add_box(parts, "Car_Paint", 62.0, sy * 97.0, 96.0, 14.0, 16.0, 9.0)
        add_box(parts, "Car_Headlight", 224.0, sy * 64.0, 68.0, 14.0, 32.0, 13.0)
        add_box(parts, "Car_Taillight", -224.0, sy * 62.0, 82.0, 10.0, 38.0, 13.0)
    # 4 real wheels resting cleanly at Z=0 (radius 33cm, center Z=33cm)
    for wx in (-136.0, 138.0):
        for sy in (-1.0, 1.0):
            add_wheel(parts, wx, sy * 83.0, 33.0, 33.0, 23.0)
    write_obj(os.path.join(OUT_DIR, "SM_NZ_ParkedSedan.obj"), parts)


def build_suv():
    parts = {}
    # Classic Queenstown Subaru/Toyota AWD Alpine SUV (4.65m x 1.92m x 1.68m)
    lower_body = [
        (-232.0, 32.0, 86.0, 104.0, 86.0, 92.0, 86.0),
        (-195.0, 28.0, 90.0, 106.0, 92.0, 96.0, 88.0),
        (  65.0, 28.0, 90.0, 106.0, 92.0, 96.0, 88.0),
        ( 175.0, 30.0, 84.0, 100.0, 90.0, 94.0, 84.0),
        ( 228.0, 32.0, 68.0,  86.0, 82.0, 86.0, 76.0),
        ( 236.0, 36.0, 56.0,  70.0, 72.0, 76.0, 66.0),
    ]
    add_extruded_profile(parts, "Car_Paint", lower_body, 1.0)
    cabin_glass = [
        (-216.0, 102.0, 136.0, 166.0, 84.0, 78.0, 70.0),
        (-155.0, 104.0, 138.0, 168.0, 86.0, 80.0, 72.0),
        (  38.0, 104.0, 138.0, 168.0, 86.0, 80.0, 72.0),
        ( 108.0, 100.0, 128.0, 158.0, 82.0, 76.0, 68.0),
    ]
    add_extruded_profile(parts, "Car_Glass", cabin_glass, 1.0)
    add_box(parts, "Car_Paint", -66.0, 0.0, 167.5, 224.0, 140.0, 5.5)
    # Roof rails (iconic Queenstown ski SUV!)
    for sy in (-1.0, 1.0):
        add_box(parts, "Car_Trim", -66.0, sy * 62.0, 173.5, 195.0, 4.5, 5.0)
        add_box(parts, "Car_Paint", 68.0, sy * 102.0, 108.0, 15.0, 18.0, 11.0)
        add_box(parts, "Car_Headlight", 228.0, sy * 66.0, 80.0, 14.0, 34.0, 15.0)
        add_box(parts, "Car_Taillight", -230.0, sy * 68.0, 96.0, 10.0, 34.0, 18.0)
    add_box(parts, "Car_Trim", 234.0, 0.0, 54.0, 12.0, 142.0, 26.0)
    add_box(parts, "Car_Trim", -231.0, 0.0, 42.0, 12.0, 154.0, 22.0)
    # 4 larger SUV wheels resting cleanly at Z=0 (radius 37cm, center Z=37cm)
    for wx in (-142.0, 142.0):
        for sy in (-1.0, 1.0):
            add_wheel(parts, wx, sy * 88.0, 37.0, 37.0, 26.0)
    write_obj(os.path.join(OUT_DIR, "SM_NZ_ParkedSUV.obj"), parts)


if __name__ == "__main__":
    build_sedan()
    build_suv()
