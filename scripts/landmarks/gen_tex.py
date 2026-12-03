"""Procedural textures for landmarks (numpy + cv2, light): data/work/landmarks/tex/

  ashlar_{diff,nor,rough}.png  channelled render scored as ashlar: 0.40 m courses, 1.2 m blocks, staggered,
                               1024 px = 2.4 m (TEXLIB tile 2.4), painted-white albedo with soft weathering
  lace_alpha.png               cast-iron lace panel mask (1 UV unit = 1 m): circles and hearts in a 0.25 m grid
"""
import os

import cv2
import numpy as np

OUT = "/home/buzzkill/Projects/nz-drive/data/work/landmarks/tex"


def ashlar():
    N = 1024
    m_per_px = 2.4 / N
    y, x = np.mgrid[0:N, 0:N] * m_per_px
    course = 0.40
    row = np.floor(y / course)
    off = (row % 2) * 0.6
    bx = np.mod(x + off, 1.2)
    by = np.mod(y, course)
    jw = 0.012
    d_h = np.minimum(by, course - by)
    d_v = np.minimum(bx, 1.2 - bx)
    joint = np.clip(1.0 - np.minimum(d_h, d_v) / jw, 0, 1)        # 1 in the joint
    height = 1.0 - joint ** 0.7
    rng = np.random.default_rng(3)
    noise = cv2.GaussianBlur(rng.random((N, N)).astype(np.float32), (0, 0), 6)
    noise = (noise - noise.mean()) / (noise.std() + 1e-6)
    fine = cv2.GaussianBlur(rng.random((N, N)).astype(np.float32), (0, 0), 1.2)
    fine = (fine - fine.mean()) / (fine.std() + 1e-6)
    h = height * 1.0 + fine * 0.04 + noise * 0.02
    gx = cv2.Sobel(h.astype(np.float32), cv2.CV_32F, 1, 0, ksize=3) * 0.6
    gy = cv2.Sobel(h.astype(np.float32), cv2.CV_32F, 0, 1, ksize=3) * 0.6
    n = np.dstack([-gx, gy, np.ones_like(gx)])     # OpenGL convention (+Y up)
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    nor = ((n * 0.5 + 0.5) * 255).astype(np.uint8)
    cv2.imwrite(os.path.join(OUT, "ashlar_nor.png"), nor[:, :, ::-1])
    # albedo: near white paint, joints slightly darker, faint streaks of weathering running down from joints
    streak = cv2.GaussianBlur(joint.astype(np.float32), (1, 61), 0) * 0.25
    alb = 0.93 - joint * 0.18 - streak * 0.25 + noise * 0.012
    alb = np.clip(alb, 0, 1)
    rgb = np.dstack([alb * 0.99, alb * 0.985, alb * 0.96])
    cv2.imwrite(os.path.join(OUT, "ashlar_diff.png"), (rgb[:, :, ::-1] * 255).astype(np.uint8))
    rough = np.clip(0.72 + joint * 0.15 + fine * 0.03, 0, 1)
    cv2.imwrite(os.path.join(OUT, "ashlar_rough.png"), (rough * 255).astype(np.uint8))


def lace():
    N = 512   # 1 m
    img = np.zeros((N, N), np.uint8)
    c = N // 4
    for i in range(4):
        for j in range(4):
            cx, cy = i * c + c // 2, j * c + c // 2
            cv2.circle(img, (cx, cy), int(c * 0.42), 255, 6)
            cv2.circle(img, (cx, cy), int(c * 0.16), 255, 5)
            for k in range(4):
                a = k * np.pi / 2 + np.pi / 4
                cv2.line(img, (cx, cy), (int(cx + np.cos(a) * c * 0.42), int(cy + np.sin(a) * c * 0.42)), 255, 4)
    for t in range(0, N + 1, c):
        cv2.line(img, (t, 0), (t, N), 255, 5)
        cv2.line(img, (0, t), (N, t), 255, 5)
    cv2.imwrite(os.path.join(OUT, "lace_alpha.png"), img)
    rgba = np.zeros((N, N, 4), np.uint8)
    rgba[:, :, 0] = 22   # B
    rgba[:, :, 1] = 30   # G  (dark green-black cast iron, sRGB)
    rgba[:, :, 2] = 26   # R
    rgba[:, :, 3] = img
    cv2.imwrite(os.path.join(OUT, "lace_rgba.png"), rgba)


def ribbed():
    """Trapezoidal long-run steel cladding (Trimdek-like): ribs every 0.19 m, 1024 px = 1.9 m (tile 1.9).
    Ribs run along V (vertical on walls). Albedo is neutral grey (tinted by the material), with faint
    vertical streaking and a slight sheen variation between sheets (0.76 m cover width)."""
    N = 1024
    m = 1.9 / N
    x = np.arange(N) * m
    p = np.mod(x, 0.19) / 0.19
    # height profile: flat pan, sloped flanks, 30 mm crown
    h = np.interp(p, [0, 0.62, 0.70, 0.92, 1.0], [0, 0, 1, 1, 0])
    hx = cv2.GaussianBlur(h.reshape(1, -1).astype(np.float32), (0, 0), 1.0).ravel()
    g = np.gradient(hx) * 18.0
    n = np.zeros((N, N, 3), np.float32)
    n[:, :, 0] = -g[None, :]
    n[:, :, 2] = 1.0
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    cv2.imwrite(os.path.join(OUT, "ribbed_nor.png"), ((n * 0.5 + 0.5) * 255).astype(np.uint8)[:, :, ::-1])
    rng = np.random.default_rng(5)
    streak = cv2.GaussianBlur(rng.random((N, N)).astype(np.float32), (0, 0), sigmaX=2, sigmaY=40)
    streak = (streak - streak.mean()) / (streak.std() + 1e-6)
    sheet = (np.floor(x / 0.76) % 2)[None, :] * 0.03
    alb = np.clip(0.62 + streak * 0.025 + sheet + hx[None, :] * 0.04, 0, 1)
    cv2.imwrite(os.path.join(OUT, "ribbed_diff.png"), (np.dstack([alb, alb, alb]) * 255).astype(np.uint8))
    rough = np.clip(0.42 + streak * 0.04 - sheet, 0, 1)
    cv2.imwrite(os.path.join(OUT, "ribbed_rough.png"), (rough * 255).astype(np.uint8))


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    ashlar()
    lace()
    ribbed()
    print("ok")
