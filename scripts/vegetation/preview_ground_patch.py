"""Numpy emulation of the M_NZ_Ground colour (no lighting) on a 40 m patch: checks tints and tiling offline."""
import sys, numpy as np, cv2
sys.path.insert(0, "/home/buzzkill/Projects/nz-drive/scripts/vegetation")
import vegdata as V
A = "/home/buzzkill/Projects/nz-drive/data/assets/"
def tex(p):
    im = cv2.cvtColor(cv2.imread(A + p), cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    return np.where(im <= 0.04045, im / 12.92, ((im + 0.055) / 1.055) ** 2.4)
def lin(c): c = np.array(c) / 255.0; return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
T = {"g": tex("textures_2k/leafy_grass_2k_diff.jpg"), "d": tex("textures_2k/withered_grass_2k_diff.jpg"),
     "s": tex("vegetation/textures/dry_ground_rocks_2k_diff.jpg"), "f": tex("vegetation/textures/forest_leaves_04_2k_diff.jpg"),
     "r": tex("vegetation/textures/rock_face_03_2k_diff.jpg"), "v": tex("vegetation/textures/dry_riverbed_rock_2k_diff.jpg")}
M = {k: v.reshape(-1, 3).mean(0) for k, v in T.items()}
tile = {"g": 260, "d": 300, "s": 330, "f": 280, "r": 520, "v": 360}
def samp(t, x, y, tl):
    h, w, _ = t.shape
    u = ((x / tl) % 1 * w).astype(int) % w; v = ((y / tl) % 1 * h).astype(int) % h
    return t[v, u]
cx, cy, half, res = float(sys.argv[1]), float(sys.argv[2]), float(sys.argv[3]) * 100, int(sys.argv[4])
xs = np.linspace(cx - half, cx + half, res); ys = np.linspace(cy - half, cy + half, res)
X, Y = np.meshgrid(xs, ys)
ga, gb, gc = (cv2.cvtColor(cv2.imread(str(V.NZDATA / f"Vegetation/ground_{n}.png"), cv2.IMREAD_UNCHANGED), cv2.COLOR_BGRA2RGBA).astype(np.float32) / 255 for n in "abc")
G = V.Grid(ga.shape[1], ga.shape[0])
c_, r_ = G.colrow(X, Y)
def bil(img):
    return cv2.remap(img, c_.astype(np.float32), r_.astype(np.float32), cv2.INTER_LINEAR)
a, b, c = bil(ga), bil(gb), bil(gc)
LW = np.array([0.2126, 0.7152, 0.0722])
cols = {}
for k in T:
    s = samp(T[k], X, Y, tile[k]); h = (s @ LW) / (M[k] @ LW)
    cols[k] = (np.repeat(h[..., None], 3, -1) * 0.65 + 0.35 * s / M[k], h)
tg = dict(Lush=lin((96, 122, 44)), Straw=lin((186, 166, 96)), Lawn=lin((104, 126, 58)), Dry=lin((166, 143, 100)), Scrub=lin((100, 92, 62)),
          Bare=lin((96, 94, 90)), Forest=lin((50, 42, 30)), Rock=lin((138, 135, 124)), Gravel=lin((172, 170, 160)))
dry = np.clip((c[..., 1] - 0.45) * 2.2, 0, 1) * (1 - c[..., 3])
past = tg["Lush"] * (0.88 + 0.24 * c[..., 1:2]) * (1 - dry[..., None]) + tg["Straw"] * dry[..., None]
wg = a[..., 0] + a[..., 1]
grass = past * (1 - np.clip(a[..., 1] / np.maximum(wg, 1e-3), 0, 1))[..., None] + tg["Lawn"] * np.clip(a[..., 1] / np.maximum(wg, 1e-3), 0, 1)[..., None]
scr = tg["Scrub"] + (tg["Bare"] - tg["Scrub"]) * np.clip(b[..., 3] / np.maximum(a[..., 3] + b[..., 3], 1e-3), 0, 1)[..., None]
W = [wg, a[..., 2], a[..., 3] + b[..., 3], b[..., 0], b[..., 1], b[..., 2]]
H = [cols[k][1] for k in "gdsfrv"]
W = [np.maximum(w * (0.4 + h * h) - 0.03, 0) ** 2 for w, h in zip(W, H)]
S = sum(W) + 1e-5
out = (W[0] / S)[..., None] * cols["g"][0] * grass + (W[1] / S)[..., None] * cols["d"][0] * tg["Dry"] + (W[2] / S)[..., None] * cols["s"][0] * scr \
    + (W[3] / S)[..., None] * cols["f"][0] * tg["Forest"] + (W[4] / S)[..., None] * cols["r"][0] * tg["Rock"] + (W[5] / S)[..., None] * cols["v"][0] * tg["Gravel"]
out *= (1 - 0.35 * c[..., 2:3])
srgb = np.where(out <= 0.0031308, out * 12.92, 1.055 * np.power(np.clip(out, 0, None), 1 / 2.4) - 0.055)
cv2.imwrite(sys.argv[5], cv2.cvtColor(np.clip(srgb * 255, 0, 255).astype(np.uint8), cv2.COLOR_RGB2BGR))
print(sys.argv[5])
