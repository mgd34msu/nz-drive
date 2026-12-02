#!/usr/bin/env python3
"""
Generate AAA Waka Kotahi (NZTA) Urban Street & Roundabout Clutter Assets (UE5-native OBJ winding):
  1. SM_NZ_StreetLamp.obj      (8.2m tapered galvanized steel pole, curved outreach bracket, modern LED head)
  2. SM_NZ_ChevronBoard.obj    (Waka Kotahi RG-17 yellow/black '>>>' roundabout directional chevron board on twin posts)
  3. NZ_ChevronBoard_512.png   (crisp retroreflective NZTA yellow/black chevron sign face)
  4. NZ_CarShadow_Alpha.png    (soft feathered Forza-style underbody grounding contact-AO shadow mask)
"""
import math
import os
from PIL import Image, ImageDraw

AAA_MESH_DIR = "/home/buzzkill/Projects/nz-drive/data/assets/aaa_generated/meshes"
AAA_TEX_DIR = "/home/buzzkill/Projects/nz-drive/data/assets/aaa_generated/textures"
VEH_DIR = "/home/buzzkill/Projects/nz-drive/data/assets/aaa_generated/vehicles"
os.makedirs(AAA_MESH_DIR, exist_ok=True)
os.makedirs(AAA_TEX_DIR, exist_ok=True)
os.makedirs(VEH_DIR, exist_ok=True)


class UE5Obj:
    def __init__(self):
        self.verts = []
        self.uvs = []
        self.norms = []
        self.groups = {}

    def add_quad(self, mat, p0, p1, p2, p3, uvs=((0, 0), (1, 0), (1, 1), (0, 1))):
        # Compute outward normal in right-handed UE5 space
        ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
        vx, vy, vz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        nl = math.hypot(nx, ny, nz) or 1.0
        n = (nx / nl, ny / nl, nz / nl)
        base = len(self.verts) + 1
        for p, uv in zip((p0, p1, p2, p3), uvs):
            self.verts.append(p)
            self.uvs.append(uv)
            self.norms.append(n)
        g = self.groups.setdefault(mat, [])
        g.append((base, base + 1, base + 2))
        g.append((base, base + 2, base + 3))

    def add_box(self, mat, cx, cy, cz, sx, sy, sz):
        hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
        def pt(x, y, z): return (cx + x, cy + y, cz + z)
        self.add_quad(mat, pt( hx, -hy, -hz), pt( hx,  hy, -hz), pt( hx,  hy,  hz), pt( hx, -hy,  hz))
        self.add_quad(mat, pt(-hx,  hy, -hz), pt(-hx, -hy, -hz), pt(-hx, -hy,  hz), pt(-hx,  hy,  hz))
        self.add_quad(mat, pt(-hx, -hy, -hz), pt( hx, -hy, -hz), pt( hx, -hy,  hz), pt(-hx, -hy,  hz))
        self.add_quad(mat, pt( hx,  hy, -hz), pt(-hx,  hy, -hz), pt(-hx,  hy,  hz), pt( hx,  hy,  hz))
        self.add_quad(mat, pt(-hx, -hy,  hz), pt( hx, -hy,  hz), pt( hx,  hy,  hz), pt(-hx,  hy,  hz))
        self.add_quad(mat, pt(-hx,  hy, -hz), pt( hx,  hy, -hz), pt( hx, -hy, -hz), pt(-hx, -hy, -hz))

    def add_cyl(self, mat, x0, y0, z0, x1, y1, z1, r0, r1, segs=8):
        dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
        L = math.hypot(dx, dy, dz) or 1.0
        ax, ay, az = dx / L, dy / L, dz / L
        # Orthonormal basis
        if abs(az) < 0.9:
            ux, uy, uz = -ay, ax, 0.0
        else:
            ux, uy, uz = 1.0, 0.0, 0.0
        ul = math.hypot(ux, uy, uz) or 1.0
        ux, uy, uz = ux / ul, uy / ul, uz / ul
        vx = ay * uz - az * uy
        vy = az * ux - ax * uz
        vz = ax * uy - ay * ux
        ring0, ring1 = [], []
        for i in range(segs):
            a = 2.0 * math.pi * i / segs
            ca, sa = math.cos(a), math.sin(a)
            nx, ny, nz = ca * ux + sa * vx, ca * uy + sa * vy, ca * uz + sa * vz
            ring0.append((x0 + nx * r0, y0 + ny * r0, z0 + nz * r0))
            ring1.append((x1 + nx * r1, y1 + ny * r1, z1 + nz * r1))
        for i in range(segs):
            j = (i + 1) % segs
            self.add_quad(mat, ring0[i], ring0[j], ring1[j], ring1[i])

    def save(self, path):
        with open(path, "w") as f:
            f.write("# UE5-native Waka Kotahi NZ Street Furniture\n")
            for p in self.verts:
                f.write(f"v {p[0]:.2f} {-p[1]:.2f} {p[2]:.2f}\n")
            for uv in self.uvs:
                f.write(f"vt {uv[0]:.4f} {1.0 - uv[1]:.4f}\n")
            for n in self.norms:
                f.write(f"vn {n[0]:.4f} {-n[1]:.4f} {n[2]:.4f}\n")
            for mat, tris in self.groups.items():
                f.write(f"g {mat}\nusemtl {mat}\n")
                for a, b, c in tris:
                    f.write(f"f {a}/{a}/{a} {c}/{c}/{c} {b}/{b}/{b}\n")
        print(f"[NZFurniture] Wrote {path} ({sum(len(t) for t in self.groups.values())} tris)")


def build_streetlamp():
    # +X points OUT over the carriageway! Base buried -40cm for slopes.
    m = UE5Obj()
    # Concrete plinth base + tapered octagonal galvanized steel column (8.2m tall)
    m.add_cyl("Mat_Steel", 0, 0, -45, 0, 0, 40, 14.0, 12.0, 8)
    m.add_cyl("Mat_Steel", 0, 0, 40, 0, 0, 760, 10.5, 6.2, 8)
    # Curved outreach arm reaching +185cm over road lane
    m.add_cyl("Mat_Steel", 0, 0, 750, 70, 0, 805, 5.2, 4.4, 8)
    m.add_cyl("Mat_Steel", 70, 0, 805, 185, 0, 825, 4.4, 3.8, 8)
    # Modern sleek NZ LED luminaire housing + glowing glass diffuser underside
    m.add_box("Mat_Steel", 205, 0, 828, 62, 26, 9)
    m.add_box("Mat_LampGlow", 205, 0, 822.5, 50, 20, 2.5)
    m.save(os.path.join(AAA_MESH_DIR, "SM_NZ_StreetLamp.obj"))


def build_chevron_board():
    # Waka Kotahi RG-17 Roundabout Directional Chevron Board (2.4m wide x 0.65m tall, facing +X!)
    m = UE5Obj()
    # Twin galvanized steel posts buried -50cm
    m.add_cyl("Mat_Steel", -4, -78, -50, -4, -78, 150, 4.2, 4.2, 8)
    m.add_cyl("Mat_Steel", -4,  78, -50, -4,  78, 150, 4.2, 4.2, 8)
    # Back aluminum sign plate
    m.add_box("Mat_Steel", -2, 0, 122, 3.5, 240, 62)
    # Front retroreflective chevron face facing +X (towards oncoming roundabout traffic!)
    # Outward +X normal in right-handed UE5 space: (0.2,-118,92)->(0.2,118,92)->(0.2,118,152)->(0.2,-118,152) => cross=(+1,0,0)!
    m.add_quad(
        "Mat_ChevronFace",
        (0.2, -118,  92),
        (0.2,  118,  92),
        (0.2,  118, 152),
        (0.2, -118, 152),
        uvs=((1.0, 1.0), (0.0, 1.0), (0.0, 0.0), (1.0, 0.0)),
    )
    m.save(os.path.join(AAA_MESH_DIR, "SM_NZ_ChevronBoard.obj"))

    # Crisp Waka Kotahi bright amber-yellow & black '>>>' chevron board texture (512x160)
    im = Image.new("RGB", (512, 160), (242, 192, 18))
    dr = ImageDraw.Draw(im)
    dr.rectangle([4, 4, 507, 155], outline=(18, 18, 20), width=6)
    for x0 in (40, 175, 310, 445):
        poly = [(x0, 18), (x0 + 62, 18), (x0 + 115, 80), (x0 + 62, 142), (x0, 142), (x0 + 53, 80)]
        dr.polygon(poly, fill=(18, 18, 20))
    im.save(os.path.join(AAA_TEX_DIR, "NZ_ChevronBoard_512.png"))
    print("[NZFurniture] Wrote NZ_ChevronBoard_512.png")


def build_car_shadow_mask():
    # Soft feathered super-elliptical underbody contact-AO shadow mask (512x256)
    w, h = 512, 256
    im = Image.new("L", (w, h), 0)
    px = im.load()
    for y in range(h):
        ny = (y / (h - 1.0)) * 2.0 - 1.0
        for x in range(w):
            nx = (x / (w - 1.0)) * 2.0 - 1.0
            # Rounded rectangle superellipse matching Ferrari 458 planform
            r = (abs(nx / 0.86) ** 3.2 + abs(ny / 0.82) ** 3.2) ** (1.0 / 3.2)
            # Solid dark core under chassis/tires, smooth feather to 0 at border
            a = max(0.0, min(1.0, (1.12 - r) / 0.42))
            a = a * a * (3.0 - 2.0 * a)
            px[x, y] = int(round(a * 225.0))
    im.save(os.path.join(VEH_DIR, "NZ_CarShadow_Alpha.png"))
    print("[NZFurniture] Wrote NZ_CarShadow_Alpha.png")


if __name__ == "__main__":
    build_streetlamp()
    build_chevron_board()
    build_car_shadow_mask()
