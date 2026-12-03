"""Side-view software render of generated OBJ meshes (sanity check). Colour from the UV convention."""
import sys, os, numpy as np
from PIL import Image, ImageDraw
D = "/home/buzzkill/Projects/nz-drive/data/assets/vegetation/meshes"
def load(p):
    v, t, f = [], [], []
    for line in open(p):
        if line.startswith("v "): v.append([float(a) for a in line.split()[1:4]])
        elif line.startswith("vt "): t.append([float(a) for a in line.split()[1:3]])
        elif line.startswith("f "): f.append([int(a.split("/")[0]) - 1 for a in line.split()[1:4]])
    return np.array(v), np.array(t), np.array(f)
def col(u, vv):
    if u >= 0.8: return np.array([95, 80, 62])
    if u >= 0.5: return np.array([190, 165, 110]) * (0.8 + 0.2 * vv)
    g = np.array([70, 105, 35]) * (1 - vv) + np.array([140, 160, 70]) * vv
    return g * (0.85 + 0.3 * (u * 2))
names = sys.argv[1:]
tiles = []
for nm in names:
    v, t, f = load(os.path.join(D, nm + ".obj"))
    S = 360; img = Image.new("RGB", (S, S), (235, 240, 245)); d = ImageDraw.Draw(img)
    ext = max(np.ptp(v[:, 0]), np.ptp(v[:, 2]), 1)
    sc = (S - 30) / ext; cx = (v[:, 0].max() + v[:, 0].min()) / 2
    a = np.radians(30); ry = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    order = np.argsort(-(v[f].mean(1)[:, 1]))
    for tri in f[order]:
        p = v[tri]
        n = np.cross(p[1] - p[0], p[2] - p[0]); n = n / (np.linalg.norm(n) + 1e-9)
        sh = 0.55 + 0.45 * abs(n @ np.array([0.4, -0.5, 0.75]))
        uv = t[tri].mean(0)
        c = tuple(int(x) for x in np.clip(col(uv[0], uv[1]) * sh, 0, 255))
        pts = [((q[0] - cx) * sc + S / 2, S - 15 - (q[2] - v[:, 2].min()) * sc) for q in p]
        d.polygon(pts, fill=c)
    d.text((4, 4), f"{nm}  {np.ptp(v[:,0]):.0f}x{np.ptp(v[:,1]):.0f}x{np.ptp(v[:,2]):.0f} cm", fill=(0, 0, 0))
    tiles.append(img)
sheet = Image.new("RGB", (360 * min(4, len(tiles)), 360 * ((len(tiles) + 3) // 4)), "white")
for k, im in enumerate(tiles): sheet.paste(im, ((k % 4) * 360, (k // 4) * 360))
sheet.save("/home/buzzkill/Projects/nz-drive/data/work/vegetation/preview/meshes_sheet.png")
