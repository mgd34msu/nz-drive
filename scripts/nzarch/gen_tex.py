"""Generate the archetype textures (numpy + OpenCV, light, < 1 GB):

  .venv/bin/python -I scripts/nzarch/gen_tex.py [--bricks]   (peak 0.74 GB without --bricks: run directly, not in the lane)

Output: data/assets/buildings_arch/tex/
  brick_<palette>_{diff,nor,rough}.png  NZ 230 x 76 mm brick, 10 mm raked joints, stretcher bond; tile = 2.40 m x 2.408 m
                                        (10 bricks x 28 courses), per-brick colour from the palette, flecks, chipped arrises
  streak_alpha.png                      rain/grime streak decal under sills and spouting (1 x 1 UV = the decal quad)
  lichen_mask.png                       tiling blotch mask for roof lichen and moss (tile 4 m)
  conc_block_{diff,nor,rough}.png       390 x 190 mm concrete block foundation wall, tile 2.0 m x 2.0 m
Every texture tiles.
"""
import os
import sys

import cv2
import numpy as np

REPO = "/home/buzzkill/Projects/nz-drive"
OUT = os.path.join(REPO, "data", "assets", "buildings_arch", "tex")

# palettes: list of (weight, sRGB) brick body colours, mortar sRGB
PALETTES = {
    # 1960s-80s NZ clay bricks seen on Otago/Southland houses: mottled red-brown with dark flashed bricks
    "red_brown": dict(bricks=[(5, (128, 62, 44)), (4, (112, 52, 38)), (3, (146, 78, 56)), (2, (92, 44, 34)),
                              (1, (160, 98, 70)), (1, (74, 40, 34))], mortar=(176, 170, 158)),
    # orange-tan rustic (Huntly / Midland "Rustic")
    "tan": dict(bricks=[(5, (170, 112, 74)), (4, (152, 96, 62)), (3, (186, 132, 92)), (2, (130, 80, 54)),
                        (1, (110, 70, 50))], mortar=(190, 184, 170)),
    # cream / fawn (common on 1970s-80s houses)
    "cream": dict(bricks=[(5, (196, 172, 134)), (4, (182, 156, 118)), (3, (208, 188, 152)), (2, (164, 138, 104)),
                          (1, (150, 122, 92))], mortar=(196, 192, 182)),
    # dark brown "clinker" / chocolate
    "dark": dict(bricks=[(5, (86, 54, 42)), (4, (72, 46, 38)), (3, (100, 64, 48)), (2, (60, 40, 34)),
                         (1, (120, 76, 56))], mortar=(150, 146, 138)),
}

N = 2048
BW, BH, J = 0.230, 0.076, 0.010     # brick face and joint (m)
COLS, ROWS = 10, 28
TW, TH = COLS * (BW + J), ROWS * (BH + J)   # 2.40 x 2.408 m


def wblur(img, k, sigma):
    """Gaussian blur with wrap-around borders (tileable)."""
    k = k if isinstance(k, tuple) else (k, k)
    pad = int(max(k[0], k[1], 6 * sigma + 1)) // 2 + 1
    big = np.pad(img, ((pad, pad), (pad, pad)), mode="wrap")
    big = cv2.GaussianBlur(big, k, sigma)
    return big[pad:-pad, pad:-pad]


def tile_noise(shape, scale_px, rng, octaves=3):
    """Tileable value noise by blurring wrapped white noise (FFT-free: blur with BORDER_WRAP)."""
    h, w = shape
    acc = np.zeros(shape, np.float32)
    amp, tot = 1.0, 0.0
    s = scale_px
    for _ in range(octaves):
        n = rng.random(shape).astype(np.float32)
        k = int(max(3, s * 2) // 2 * 2 + 1)
        n = wblur(n, (k, k), s / 2.0)
        n = (n - n.mean()) / (n.std() + 1e-6)
        acc += amp * n
        tot += amp
        amp *= 0.5
        s = max(1.0, s / 2.0)
    return acc / tot


def srgb_to_lin(c):
    c = np.asarray(c, np.float32) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def lin_to_srgb8(c):
    c = np.clip(c, 0, 1)
    s = np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)
    return np.clip(s * 255 + 0.5, 0, 255).astype(np.uint8)


def height_to_normal(h, strength_px):
    """Tileable tangent-space normal (OpenGL convention, +Y up) from height in metres per pixel units."""
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5
    nx = -dx * strength_px
    ny = dy * strength_px          # image rows go down; OpenGL green is up
    nz = np.ones_like(h)
    L = np.sqrt(nx * nx + ny * ny + nz * nz)
    n = np.stack([nx / L, ny / L, nz / L], -1)
    return ((n * 0.5 + 0.5) * 255 + 0.5).astype(np.uint8)


def save_rgb(path, rgb):
    cv2.imwrite(path, cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))


def brick(name, pal, seed):
    rng = np.random.default_rng(seed)
    H = int(round(N * TH / TW))
    ppm = N / TW
    yy, xx = np.mgrid[0:H, 0:N].astype(np.float32)
    xm, ym = xx / ppm, yy / ppm
    row = np.floor(ym / (BH + J)).astype(int)
    off = (row % 2) * (BW + J) / 2
    xb = (xm + off) % TW
    col = np.floor(xb / (BW + J)).astype(int) % COLS
    fx = xb - col * (BW + J)            # 0..BW+J within the brick module
    fy = ym - row * (BH + J)
    # distance into the brick face from its nearest edge (m); joint where fx > BW or fy > BH
    inx = np.minimum(fx, BW - fx)
    iny = np.minimum(fy, BH - fy)
    is_brick = (fx < BW) & (fy < BH)
    d_edge = np.where(is_brick, np.minimum(inx, iny), 0.0)
    # per-brick colour
    ids = (row % ROWS) * COLS + col
    w = np.array([p[0] for p in pal["bricks"]], np.float64)
    choice = rng.choice(len(w), size=ROWS * COLS, p=w / w.sum())
    base = srgb_to_lin([pal["bricks"][k][1] for k in choice])        # (n, 3) linear
    jitter = rng.normal(1.0, 0.07, size=(ROWS * COLS, 1)).astype(np.float32)
    tint = rng.normal(0.0, 0.025, size=(ROWS * COLS, 3)).astype(np.float32)
    bc = np.clip(base * jitter + tint * base, 0, 1)[ids]               # (H, N, 3)
    # within-brick variation: fire flashing gradient along the brick, speckle and flecks
    grad = (rng.random(ROWS * COLS)[ids] - 0.5) * 0.35 * (fx / BW - 0.5)
    n1 = tile_noise((H, N), 6, rng)
    n2 = tile_noise((H, N), 1.2, rng, octaves=1)
    fleck = (rng.random((H, N)) > 0.985).astype(np.float32)
    fleck = wblur(fleck, (3, 3), 0.7) * 2.5
    shade = 1.0 + grad[..., None] + 0.06 * n1[..., None] + 0.05 * n2[..., None] - 0.25 * np.clip(fleck, 0, 1)[..., None]
    # chipped/rounded arrises are a touch darker; face edges get worn
    chip = np.clip(1.0 - d_edge / 0.006, 0, 1) * (0.5 + 0.5 * (tile_noise((H, N), 2, rng, 1) > 0.4))
    shade = shade - 0.12 * chip[..., None]
    mortar = srgb_to_lin(pal["mortar"]) * (1.0 + 0.10 * tile_noise((H, N), 3, rng)[..., None] + 0.06 * n2[..., None])
    col_lin = np.where(is_brick[..., None], bc * shade, mortar)
    # grime gathers on the top of each joint ledge
    diff = lin_to_srgb8(col_lin)
    # height: brick face 0 with rounded arris, raked joint 6 mm back
    face = -0.0015 * np.clip(1.0 - d_edge / 0.004, 0, 1) ** 2 + 0.0004 * n1 + 0.0003 * n2
    hgt = np.where(is_brick, face, -0.006 + 0.0006 * n2)
    hgt = wblur(hgt.astype(np.float32), (3, 3), 0.8)
    nor = height_to_normal(hgt * ppm, 1.0)
    rough = np.where(is_brick, 0.80 + 0.08 * n2, 0.93)
    rough8 = np.clip(rough * 255, 0, 255).astype(np.uint8)
    save_rgb(os.path.join(OUT, f"brick_{name}_diff.png"), diff)
    save_rgb(os.path.join(OUT, f"brick_{name}_nor.png"), nor)
    cv2.imwrite(os.path.join(OUT, f"brick_{name}_rough.png"), rough8)


def conc_block(seed=7):
    """390 x 190 mm concrete block, 10 mm struck joints recessed 8 mm, rounded arrises, pitted faces, a faint
    block-to-block tone (shows through paint). Tile 2.0 m."""
    rng = np.random.default_rng(seed)
    n = 2048
    tw = 2.0
    ppm = n / tw
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32) / ppm
    bw, bh, j = 0.390, 0.190, 0.010
    row = np.floor(yy / (bh + j)).astype(int)
    xb = (xx + (row % 2) * 0.2) % tw
    col = np.floor(xb / (bw + j)).astype(int)
    fx = xb % (bw + j)
    fy = yy - row * (bh + j)
    isb = (fx < bw) & (fy < bh)
    d_edge = np.where(isb, np.minimum(np.minimum(fx, bw - fx), np.minimum(fy, bh - fy)), 0.0)
    ids = (row % 10) * 5 + (col % 5)
    tone = rng.normal(1.0, 0.045, 50).astype(np.float32)[ids]
    n1 = tile_noise((n, n), 10, rng)
    n2 = tile_noise((n, n), 1.0, rng, 1)
    pores = (rng.random((n, n)) > 0.985).astype(np.float32)
    pores = wblur(pores, (3, 3), 0.6)
    base = srgb_to_lin((150, 148, 142))
    c = base * (tone[..., None] + 0.05 * n1[..., None] + 0.05 * n2[..., None] - 0.25 * np.clip(pores, 0, 1)[..., None])
    c = np.where(isb[..., None], c, srgb_to_lin((128, 126, 120)) * (1 + 0.06 * n2[..., None]))
    save_rgb(os.path.join(OUT, "conc_block_diff.png"), lin_to_srgb8(c))
    face = -0.002 * np.clip(1.0 - d_edge / 0.006, 0, 1) ** 2 + 0.0006 * n1 + 0.0004 * n2 - 0.0012 * np.clip(pores, 0, 1)
    h = np.where(isb, face, -0.008 + 0.0005 * n2)
    h = wblur(h.astype(np.float32), (5, 5), 1.0)
    save_rgb(os.path.join(OUT, "conc_block_nor.png"), height_to_normal(h * ppm, 1.0))
    rough = np.where(isb, 0.86 + 0.05 * n2, 0.94)
    cv2.imwrite(os.path.join(OUT, "conc_block_rough.png"), np.clip(rough * 255, 0, 255).astype(np.uint8))
    # cavity map (joints and pores) for dirt accumulation in materials
    cav = np.where(isb, np.clip(pores, 0, 1) * 0.6, 1.0)
    cv2.imwrite(os.path.join(OUT, "conc_block_cav.png"), (wblur(cav.astype(np.float32), (5, 5), 1.2) * 255).astype(np.uint8))


def streak(seed=11):
    """Streak decal alpha, tileable in x: an irregular, broken top edge (where water leaves the sill or barge),
    runs of varied width and length fading downward, no straight edges anywhere."""
    rng = np.random.default_rng(seed)
    w, h = 1024, 1024
    yy = np.arange(h, dtype=np.float32)[:, None]
    xs = np.arange(w, dtype=np.float32)[None, :]
    a = np.zeros((h, w), np.float32)
    for _ in range(140):
        x = rng.uniform(0, w)
        L = rng.uniform(0.08, 0.95) * h * rng.uniform(0.5, 1.0)
        wd = rng.uniform(2, 22)
        s = rng.uniform(0.15, 0.9)
        y0 = rng.uniform(0, 0.08) * h
        wob = x + rng.uniform(2, 6) * np.sin(yy / rng.uniform(30, 140) + rng.uniform(0, 6))
        dx = np.minimum(np.abs(xs - wob), w - np.abs(xs - wob))     # wrap in x
        g = np.exp(-(dx ** 2) / (2 * wd * wd))
        prof = np.clip((yy - y0) / max(L, 1.0), 0, 1)
        prof = np.where(yy < y0, 0.0, (1 - prof) ** rng.uniform(1.2, 2.5)) * s
        a = np.maximum(a, g * prof)
    # broken wash under the top edge: noise-modulated, never a straight band
    edge = tile_noise((1, w), 25, rng, 3)[0]
    depth = (0.05 + 0.06 * (edge - edge.min()) / (np.ptp(edge) + 1e-6)) * h
    band = np.clip(1 - yy / depth[None, :], 0, 1) ** 1.3 * 0.45
    band *= np.clip(tile_noise((h, w), 12, rng, 2) * 0.6 + 0.7, 0, 1)
    a = np.maximum(a, band)
    a *= np.clip(tile_noise((h, w), 30, rng, 3) * 0.35 + 0.85, 0, 1)
    a = wblur(a, (0, 0), 1.0) if False else cv2.GaussianBlur(a, (0, 0), 1.0)
    cv2.imwrite(os.path.join(OUT, "streak_alpha.png"), np.clip(a * 255, 0, 255).astype(np.uint8))
    # soft blotch for patches of dirt / splash at the base and around fittings: radial, ragged edge
    m = tile_noise((512, 512), 20, rng, 4)
    r = np.hypot(*(np.mgrid[0:512, 0:512] - 255.5)) / 256.0
    blot = np.clip((1 - r) * 1.6 + m * 0.5 - 0.4, 0, 1) ** 1.5
    cv2.imwrite(os.path.join(OUT, "blotch_alpha.png"), (blot * 255).astype(np.uint8))


def lichen(seed=5):
    rng = np.random.default_rng(seed)
    n = 1024
    m = tile_noise((n, n), 18, rng, 4)
    spots = tile_noise((n, n), 2.5, rng, 2)
    a = np.clip((m - 0.9) * 1.4, 0, 1) * np.clip((spots + 0.2) * 1.6, 0, 1)
    dots = (rng.random((n, n)) > 0.996).astype(np.float32)
    dots = cv2.dilate(dots, np.ones((5, 5), np.uint8))
    dots = wblur(dots, (5, 5), 1.0)
    a = np.clip(a + dots * 0.8 * np.clip(m + 0.6, 0, 1), 0, 1)
    cv2.imwrite(os.path.join(OUT, "lichen_mask.png"), (a * 255).astype(np.uint8))


def main():
    os.makedirs(OUT, exist_ok=True)
    if "--bricks" in sys.argv:
        for i, (k, p) in enumerate(PALETTES.items()):
            brick(k, p, 100 + i)
            print("brick", k, flush=True)
    conc_block()
    streak()
    lichen()
    print("done", OUT)


if __name__ == "__main__":
    main()
