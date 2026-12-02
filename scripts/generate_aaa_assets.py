#!/usr/bin/env python3
"""
NZ-DRIVE AAA Photogrammetry & Botanical Asset Composer (v15)
1. Generates 100% CLEAN, ZERO-ARTIFACT, 4x-SUPERSAMPLED 1K botanical foliage cards:
   - NZ_MeadowCarpet_*      : 540 gracefully arching slender alpine meadow blades (zero dirty atlas triangles, zero specular glare!)
   - NZ_GoldenTussock_*     : Lush olive-green base + 26 feathery golden-cream Otago snow-tussock / pampas plumes (Forza Horizon 6!)
   - NZ_WildflowerMeadow_*  : Rich emerald meadow blades dotted with crisp white & pale-buttercup alpine daisies on real stems
   - NZ_LupinCluster_*      : Iconic South Island Queenstown Russell Lupins (lush palmate leaves + purple/violet/pink flower spires!)
   - NZ_ConiferBough_*      : Dense multi-branch Douglas Fir evergreen bough fan composited from real fir_tree_01 2K sprigs!
2. Generates crisp NZ Highway Sign textures (Black-on-Yellow Curve Chevron + Red-Reflector White Marker Post).
3. Generates clean production .OBJ StaticMeshes:
   - SM_RoadDeckBeveled.obj      : Crowned 2-lane highway deck with sloped -145cm gravel embankment skirts
   - SM_NZ_MeadowCarpet.obj      : Curved radiating rosette grass clump (upward-blended normals -> 100% seamless ground lighting!)
   - SM_NZ_GoldenTussock.obj     : Arching fountain-shaped golden snow-tussock clump
   - SM_NZ_WildflowerPatch.obj   : Lush alpine wildflower meadow clump
   - SM_NZ_LupinCluster.obj      : Upright spreading Queenstown lakeside Russell Lupin clump
   - SM_NZ_WoodenFence.obj       : Authentic NZ weathered rural timber post-and-3-rail highway fence with deep -65cm buried posts
   - SM_NZ_AlpineSpruce_A/B/C.obj: 3 Organic Wind-Sculpted Full-Skirted Southern Alps Douglas Fir / Spruce Conifers (~1,200 tris each!)
"""

import math
import os
import random
import numpy as np
from PIL import Image, ImageDraw

REPO_ROOT = "/home/buzzkill/Projects/nz-drive"
FOLIAGE_DIR = os.path.join(REPO_ROOT, "data", "assets", "foliage")
OUT_TEX_DIR = os.path.join(REPO_ROOT, "data", "assets", "aaa_generated", "textures")
OUT_MESH_DIR = os.path.join(REPO_ROOT, "data", "assets", "aaa_generated", "meshes")
os.makedirs(OUT_TEX_DIR, exist_ok=True)
os.makedirs(OUT_MESH_DIR, exist_ok=True)


def load_img(path, mode="RGB"):
    return Image.open(path).convert(mode)


def extract_sprite(diff, alpha, nor, arm, box):
    return (diff.crop(box), alpha.crop(box), nor.crop(box), arm.crop(box))


def dilate_diffuse_into_transparent(d_np, a_np, passes=14):
    """Edge-clamped color-bleed of solid foliage RGB outward into transparent pixels (ZERO wrap-around stripes!)."""
    H, W = a_np.shape
    solid = a_np > 96
    if np.any(solid):
        avg_col = d_np[solid].mean(axis=0)
    else:
        avg_col = np.array([42.0, 74.0, 22.0], dtype=np.float32)
    cur = np.where(solid[..., None], d_np, avg_col[None, None, :])
    mask_cur = solid.copy()
    for _ in range(passes):
        if np.all(mask_cur):
            break
        pm = np.pad(mask_cur, 1, mode="edge")
        pc = np.pad(cur, ((1, 1), (1, 1), (0, 0)), mode="edge")
        acc = np.zeros_like(cur)
        cnt = np.zeros((H, W, 1), dtype=np.float32)
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            sm = pm[1 + dy : 1 + dy + H, 1 + dx : 1 + dx + W]
            sc = pc[1 + dy : 1 + dy + H, 1 + dx : 1 + dx + W]
            acc += np.where(sm[..., None], sc, 0.0)
            cnt += sm[..., None].astype(np.float32)
        fill = (~mask_cur) & (cnt[..., 0] > 0)
        cur = np.where(fill[..., None], acc / np.maximum(cnt, 1.0), cur)
        mask_cur = mask_cur | fill
    return np.clip(cur, 0, 255).astype(np.uint8)


def _draw_curved_blade(draw_d, draw_a, draw_n, draw_arm, x0, y0, length, lean_x, arch_y, base_w, col_root, col_tip, n_tilt=0.0):
    """Draw a gracefully arching, tapering botanical grass blade with subtle midrib shading & gentle normal."""
    steps = 7
    left_pts = []
    right_pts = []
    centers = []
    for i in range(steps + 1):
        t = i / float(steps)
        # Quadratic Bezier-like upward shoot + gentle outward droop at tip
        cx = x0 + lean_x * (t ** 1.35)
        cy = y0 - length * t + arch_y * (t ** 2.4)
        centers.append((cx, cy))
        # Taper cleanly to a razor point at t=1.0
        w = base_w * ((1.0 - t) ** 0.78) * (1.0 if i < steps else 0.05)
        # Tangent approximate
        tx = lean_x * 1.35 * max(0.05, t ** 0.35)
        ty = -length + arch_y * 2.4 * (t ** 1.4)
        inv = 1.0 / max(1e-4, math.hypot(tx, ty))
        nx, ny = -ty * inv, tx * inv
        left_pts.append((cx + nx * w, cy + ny * w))
        right_pts.append((cx - nx * w, cy - ny * w))

    # Draw segment by segment for smooth root-to-tip botanical color & AO gradient!
    for i in range(steps):
        t = (i + 0.5) / float(steps)
        poly = [left_pts[i], right_pts[i], right_pts[i + 1], left_pts[i + 1]]
        r = int(col_root[0] * (1.0 - t) + col_tip[0] * t)
        g = int(col_root[1] * (1.0 - t) + col_tip[1] * t)
        b = int(col_root[2] * (1.0 - t) + col_tip[2] * t)
        draw_d.polygon(poly, fill=(r, g, b))
        draw_a.polygon(poly, fill=255)
        # Gentle subtle normal (almost flat (128,128,255) -> ZERO silver specular glare, smooth ground-matched lighting!)
        nr = int(max(112, min(144, 128 + n_tilt * 14)))
        ng = int(max(114, min(142, 128 - t * 10)))
        draw_n.polygon(poly, fill=(nr, ng, 252))
        ao = int(145 + 108 * (t ** 0.75))
        rgh = int(238 - 10 * t)  # Silky matte 0.89..0.93 roughness!
        draw_arm.polygon(poly, fill=(ao, rgh, 0))


def _draw_feathery_plume(draw_d, draw_a, draw_n, draw_arm, x0, y0, stalk_len, lean_x, arch_y, plume_col, rng):
    """Draw a Forza Horizon 6 feathery Otago snow-tussock / pampas seedhead plume with delicate radiating spikelets!"""
    # Slender golden-olive stem
    stem_root = (78, 86, 36)
    stem_tip = (162, 148, 92)
    _draw_curved_blade(draw_d, draw_a, draw_n, draw_arm, x0, y0, stalk_len * 0.92, lean_x * 0.92, arch_y * 0.88, 6.5, stem_root, stem_tip, rng.uniform(-0.5, 0.5))

    # Feathery plume along upper 46% of stalk (soft cream-wheat spikelets fanning upward & gently drooping)
    n_spikelets = 44
    for k in range(n_spikelets):
        frac = k / float(n_spikelets - 1)
        t = 0.50 + 0.50 * frac
        cx = x0 + lean_x * (t ** 1.35)
        cy = y0 - stalk_len * t + arch_y * (t ** 2.4)
        # Plume tapers softly toward the tip and bottom
        envelope = math.sin(frac * math.pi) ** 0.65 * 0.85 + 0.15
        side = -1.0 if (k % 2 == 0) else 1.0
        sp_len = (58.0 + rng.uniform(-16.0, 26.0)) * envelope
        sp_lean = side * sp_len * rng.uniform(0.32, 0.72) + lean_x * 0.12
        sp_arch = sp_len * rng.uniform(0.18, 0.42)
        shade = rng.uniform(0.84, 1.12) * (0.86 + 0.18 * frac)
        c_base = (
            int(min(238, plume_col[0] * shade * 0.86)),
            int(min(226, plume_col[1] * shade * 0.84)),
            int(min(182, plume_col[2] * shade * 0.80)),
        )
        c_tip = (
            int(min(246, plume_col[0] * shade * 1.06)),
            int(min(236, plume_col[1] * shade * 1.04)),
            int(min(198, plume_col[2] * shade * 1.00)),
        )
        _draw_curved_blade(draw_d, draw_a, draw_n, draw_arm, cx, cy, sp_len, sp_lean, sp_arch, 4.2 * envelope + 1.8, c_base, c_tip, side * 0.35)


def _draw_lupin_spire(draw_d, draw_a, draw_n, draw_arm, x0, y0, stalk_len, lean_x, col_dark, col_bright, rng):
    """Draw an iconic Queenstown / Lake Wakatipu South Island Russell Lupin flower spire!"""
    _draw_curved_blade(draw_d, draw_a, draw_n, draw_arm, x0, y0, stalk_len * 0.68, lean_x * 0.68, 12.0, 8.0, (24, 52, 16), (48, 86, 26), 0.0)
    # Layered peaflower florets from 42% up to 100% of spire, tapering to a conical point
    n_tiers = 22
    for i in range(n_tiers):
        frac = i / float(n_tiers - 1)
        t = 0.40 + 0.60 * frac
        cx = x0 + lean_x * (t ** 1.25)
        cy = y0 - stalk_len * t
        width = (1.0 - frac * 0.78) * 34.0 + 6.0
        n_fl = max(2, int(round(5.0 - 3.0 * frac)))
        for j in range(n_fl):
            fx = cx + rng.uniform(-width, width)
            fy = cy + rng.uniform(-10.0, 10.0)
            rx = rng.uniform(9.0, 15.0) * (1.0 - 0.38 * frac)
            ry = rng.uniform(8.0, 13.0) * (1.0 - 0.38 * frac)
            lit = rng.uniform(0.35, 1.0) * (0.72 + 0.35 * frac)
            cr = int(min(248, col_dark[0] * (1.0 - lit) + col_bright[0] * lit))
            cg = int(min(240, col_dark[1] * (1.0 - lit) + col_bright[1] * lit))
            cb = int(min(252, col_dark[2] * (1.0 - lit) + col_bright[2] * lit))
            bbox = [fx - rx, fy - ry, fx + rx, fy + ry]
            draw_d.ellipse(bbox, fill=(cr, cg, cb))
            draw_a.ellipse(bbox, fill=255)
            draw_n.ellipse(bbox, fill=(128, 124, 252))
            draw_arm.ellipse(bbox, fill=(int(180 + 70 * frac), 232, 0))


def render_botanical_card(out_prefix, mode="meadow", seed=42):
    """Render a 4x supersampled (2048x2048 -> 1024x1024) ZERO-ARTIFACT botanical card!"""
    S = 2048
    OUT = 1024
    rng = random.Random(seed)
    img_d = Image.new("RGB", (S, S), (0, 0, 0))
    img_a = Image.new("L", (S, S), 0)
    img_n = Image.new("RGB", (S, S), (128, 128, 255))
    img_arm = Image.new("RGB", (S, S), (200, 236, 0))

    draw_d = ImageDraw.Draw(img_d)
    draw_a = ImageDraw.Draw(img_a)
    draw_n = ImageDraw.Draw(img_n)
    draw_arm = ImageDraw.Draw(img_arm)

    # 1. Dense layered natural alpine grass blades (back shadow layer -> mid lush layer -> sunlit foreground tips)
    n_blades = 540 if mode == "meadow" else (460 if mode == "wildflower" else (360 if mode == "tussock" else 340))
    for i in range(n_blades):
        layer = i / float(n_blades)  # 0=back dark core, 1=front sunlit tips
        u = rng.gauss(0.5, 0.165)
        u = max(0.11, min(0.89, u))
        x0 = u * S
        edge_fade = 1.0 - abs(u - 0.5) * 1.45
        y0 = S * rng.uniform(0.95, 1.04)

        if mode == "meadow":
            length = S * rng.uniform(0.38, 0.78) * (0.62 + 0.52 * edge_fade)
            base_w = rng.uniform(9.5, 18.0)
            c_root_base = (34, 48, 18)
            c_tip_base = (84, 102, 38) if rng.random() < 0.68 else (106, 112, 44)
        elif mode == "wildflower":
            length = S * rng.uniform(0.32, 0.68) * (0.65 + 0.48 * edge_fade)
            base_w = rng.uniform(9.0, 16.5)
            c_root_base = (32, 46, 18)
            c_tip_base = (78, 98, 36)
        elif mode == "tussock":
            length = S * rng.uniform(0.32, 0.64) * (0.66 + 0.48 * edge_fade)
            base_w = rng.uniform(8.0, 14.5)
            c_root_base = (38, 54, 16)
            c_tip_base = (138, 128, 50) if rng.random() < 0.58 else (88, 114, 34)
        else:  # lupin
            length = S * rng.uniform(0.26, 0.52) * (0.68 + 0.44 * edge_fade)
            base_w = rng.uniform(11.0, 19.0)
            c_root_base = (24, 52, 16)
            c_tip_base = (66, 112, 32)

        shade = (0.68 + 0.48 * layer) * rng.uniform(0.88, 1.14)
        col_root = tuple(int(min(220, c * shade * 0.85)) for c in c_root_base)
        col_tip = tuple(int(min(235, c * shade)) for c in c_tip_base)

        # Natural radiating fan outward from clump center + gentle wind curve
        lean_x = (u - 0.5) * S * rng.uniform(0.34, 0.78) + rng.uniform(-110.0, 110.0)
        arch_y = length * rng.uniform(0.14, 0.36)
        _draw_curved_blade(draw_d, draw_a, draw_n, draw_arm, x0, y0, length, lean_x, arch_y, base_w, col_root, col_tip, rng.uniform(-0.8, 0.8))

    # 2. Mode-specific hero botanical details (feathery plumes, white meadow daisies, or Queenstown lupin spires!)
    if mode == "tussock":
        plume_palette = [
            (218, 196, 148),
            (204, 180, 130),
            (228, 210, 168),
            (192, 166, 114),
        ]
        for k in range(26):
            u = max(0.18, min(0.82, rng.gauss(0.5, 0.14)))
            x0 = u * S
            y0 = S * rng.uniform(0.95, 1.02)
            edge_fade = 1.0 - abs(u - 0.5) * 1.15
            stalk_len = S * rng.uniform(0.64, 0.90) * (0.76 + 0.28 * edge_fade)
            lean_x = (u - 0.5) * S * rng.uniform(0.28, 0.65) + rng.uniform(-75.0, 145.0)  # Gentle alpine breeze sweep!
            arch_y = stalk_len * rng.uniform(0.16, 0.32)
            _draw_feathery_plume(draw_d, draw_a, draw_n, draw_arm, x0, y0, stalk_len, lean_x, arch_y, rng.choice(plume_palette), rng)

    elif mode == "wildflower":
        # Crisp white & soft-buttercup alpine meadow blossoms perched directly on slender upright green stems!
        for k in range(72):
            u = max(0.16, min(0.84, rng.gauss(0.5, 0.16)))
            x0 = u * S
            y0 = S * rng.uniform(0.92, 1.01)
            edge_fade = 1.0 - abs(u - 0.5) * 1.25
            stem_len = S * rng.uniform(0.36, 0.72) * (0.68 + 0.42 * edge_fade)
            lean_x = (u - 0.5) * S * rng.uniform(0.26, 0.58) + rng.uniform(-65.0, 65.0)
            arch_y = stem_len * rng.uniform(0.08, 0.20)
            _draw_curved_blade(draw_d, draw_a, draw_n, draw_arm, x0, y0, stem_len, lean_x, arch_y, 5.0, (24, 54, 14), (58, 98, 26), 0.0)
            fx = x0 + lean_x
            fy = y0 - stem_len + arch_y
            is_white = rng.random() < 0.80
            petal_col = (236, 238, 228) if is_white else (234, 202, 58)
            core_col = (212, 174, 42) if is_white else (178, 122, 24)
            r = rng.uniform(14.0, 24.0)
            for p in range(6):
                ang = p * (math.pi / 3.0) + rng.uniform(-0.18, 0.18)
                px = fx + math.cos(ang) * (r * 0.70)
                py = fy + math.sin(ang) * (r * 0.58)
                pr = r * 0.46
                bbox = [px - pr, py - pr, px + pr, py + pr]
                draw_d.ellipse(bbox, fill=petal_col)
                draw_a.ellipse(bbox, fill=255)
                draw_n.ellipse(bbox, fill=(128, 124, 252))
                draw_arm.ellipse(bbox, fill=(242, 234, 0))
            cb = [fx - r * 0.34, fy - r * 0.34, fx + r * 0.34, fy + r * 0.34]
            draw_d.ellipse(cb, fill=core_col)
            draw_a.ellipse(cb, fill=255)

    elif mode == "lupin":
        lupin_palettes = [
            ((78, 28, 128), (156, 88, 218)),   # Classic Queenstown deep violet-purple
            ((112, 34, 118), (206, 108, 198)), # Magenta-lavender Russell lupin
            ((54, 42, 134), (118, 104, 222)),  # Alpine indigo-blue lupin
            ((146, 52, 98), (232, 136, 178)),  # Soft pink Queenstown lupin
        ]
        for k in range(13):
            u = max(0.20, min(0.80, rng.gauss(0.5, 0.14)))
            x0 = u * S
            y0 = S * rng.uniform(0.94, 1.01)
            edge_fade = 1.0 - abs(u - 0.5) * 1.15
            stalk_len = S * rng.uniform(0.58, 0.88) * (0.76 + 0.30 * edge_fade)
            lean_x = (u - 0.5) * S * rng.uniform(0.20, 0.44) + rng.uniform(-50.0, 50.0)
            cd, cb = rng.choice(lupin_palettes)
            _draw_lupin_spire(draw_d, draw_a, draw_n, draw_arm, x0, y0, stalk_len, lean_x, cd, cb, rng)

    # Downsample 4x (2048 -> 1024) for razor-crisp anti-aliased botanical edges!
    img_d = img_d.resize((OUT, OUT), Image.Resampling.LANCZOS)
    img_a = img_a.resize((OUT, OUT), Image.Resampling.LANCZOS)
    img_n = img_n.resize((OUT, OUT), Image.Resampling.BILINEAR)
    img_arm = img_arm.resize((OUT, OUT), Image.Resampling.BILINEAR)

    # Clean strict zero-alpha safety margin on left/right/top -> ZERO rectangular borders!
    a_np = np.asarray(img_a, dtype=np.uint8).copy()
    a_np[:, :24] = 0
    a_np[:, OUT - 24 :] = 0
    a_np[:24, :] = 0

    # Natural gentle root AO gradient at bottom 22% so sunlit grass tips pop warmly above dark mossy ground!
    d_np = np.asarray(img_d, dtype=np.float32)
    y_grad = np.linspace(1.12, 0.66, OUT, dtype=np.float32)[:, None, None]
    d_np = np.clip(d_np * y_grad, 0, 255)
    d_clean = dilate_diffuse_into_transparent(d_np, a_np, passes=14)

    Image.fromarray(d_clean, "RGB").save(os.path.join(OUT_TEX_DIR, f"{out_prefix}_diff_1k.png"))
    Image.fromarray(a_np, "L").save(os.path.join(OUT_TEX_DIR, f"{out_prefix}_alpha_1k.png"))
    img_n.save(os.path.join(OUT_TEX_DIR, f"{out_prefix}_nor_dx_1k.png"))
    img_arm.save(os.path.join(OUT_TEX_DIR, f"{out_prefix}_arm_1k.png"))
    print(f"[AAA] Rendered 4x-AA botanical 1K card: {out_prefix} (coverage={100.0*(a_np>110).mean():.1f}%)")


def generate_botanical_cards():
    # 1. 100% Clean Zero-Artifact Botanical Cards (Forza Horizon 6 meadow, feathery snow-tussock, wildflowers & Queenstown lupins!)
    render_botanical_card("NZ_MeadowCarpet", mode="meadow", seed=101)
    render_botanical_card("NZ_GoldenTussock", mode="tussock", seed=202)
    render_botanical_card("NZ_WildflowerMeadow", mode="wildflower", seed=303)
    render_botanical_card("NZ_LupinCluster", mode="lupin", seed=404)

    # 2. Dense Photorealistic Douglas Fir Conifer Bough Fan Card from REAL fir_tree_01 2K needle sprigs!
    ft_dir = os.path.join(FOLIAGE_DIR, "fir_tree_01", "textures_2k")
    ft_d = load_img(os.path.join(ft_dir, "fir_tree_01_twig_diff_2k.png"))
    ft_a = load_img(os.path.join(ft_dir, "fir_tree_01_twig_alpha_2k.png"), "L")
    ft_n = load_img(os.path.join(ft_dir, "fir_tree_01_twig_nor_dx_2k.png"))
    ft_ar = load_img(os.path.join(ft_dir, "fir_tree_01_twig_arm_2k.png"))

    sprig_boxes = [
        (360, 80, 880, 680),
        (1310, 75, 1930, 795),
        (610, 820, 1320, 1600),
        (1275, 895, 1970, 1715),
    ]
    sprigs = [extract_sprite(ft_d, ft_a, ft_n, ft_ar, b) for b in sprig_boxes]

    W, H = 1024, 1024
    b_diff = Image.new("RGB", (W, H), (0, 0, 0))
    b_alpha = Image.new("L", (W, H), 0)
    b_nor = Image.new("RGB", (W, H), (128, 128, 255))
    b_arm = Image.new("RGB", (W, H), (160, 224, 0))
    rng_b = random.Random(505)

    bough_layout = [
        (0.50, 0.98, 0.85,   0.0, 0.72),
        (0.36, 0.92, 0.75,  32.0, 0.78),
        (0.64, 0.92, 0.75, -32.0, 0.78),
        (0.28, 0.78, 0.70,  46.0, 0.85),
        (0.72, 0.78, 0.70, -46.0, 0.85),
        (0.50, 0.74, 0.88,   4.0, 0.88),
        (0.36, 0.64, 0.72,  28.0, 0.92),
        (0.64, 0.64, 0.72, -28.0, 0.92),
        (0.26, 0.56, 0.62,  42.0, 0.95),
        (0.74, 0.56, 0.62, -42.0, 0.95),
        (0.50, 0.52, 0.82,  -5.0, 0.98),
        (0.38, 0.44, 0.65,  22.0, 1.02),
        (0.62, 0.44, 0.65, -22.0, 1.02),
        (0.50, 0.34, 0.70,   2.0, 1.06),
        (0.42, 0.84, 0.68,  16.0, 0.80),
        (0.58, 0.84, 0.68, -16.0, 0.80),
    ]
    for idx, (cxf, botf, sc, rot, sh) in enumerate(bough_layout):
        d, a, n, ar = sprigs[idx % len(sprigs)]
        nw = max(32, int(d.width * sc))
        nh = max(32, int(d.height * sc))
        d2 = d.resize((nw, nh), Image.Resampling.BILINEAR)
        a2 = a.resize((nw, nh), Image.Resampling.BILINEAR)
        n2 = n.resize((nw, nh), Image.Resampling.BILINEAR)
        ar2 = ar.resize((nw, nh), Image.Resampling.BILINEAR)
        if idx % 2 == 1:
            d2 = d2.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            a2 = a2.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            n2 = n2.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            ar2 = ar2.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        ang_b = rot + rng_b.uniform(-4, 4)
        d2 = d2.rotate(ang_b, resample=Image.Resampling.BILINEAR, expand=True)
        a2 = a2.rotate(ang_b, resample=Image.Resampling.BILINEAR, expand=True)
        n2 = n2.rotate(ang_b, resample=Image.Resampling.BILINEAR, expand=True)
        ar2 = ar2.rotate(ang_b, resample=Image.Resampling.BILINEAR, expand=True)

        arr = np.asarray(d2, dtype=np.float32) * sh
        d2 = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
        px = int(cxf * W - d2.width * 0.5)
        py = int(botf * H - d2.height * 0.72)
        clean_a = a2.point(lambda v: 255 if v > 110 else 0)
        b_diff.paste(d2, (px, py), clean_a)
        b_nor.paste(n2, (px, py), clean_a)
        b_arm.paste(ar2, (px, py), clean_a)
        old_a = np.asarray(b_alpha, dtype=np.uint8)
        nl = Image.new("L", (W, H), 0)
        nl.paste(clean_a, (px, py))
        b_alpha.paste(Image.fromarray(np.maximum(old_a, np.asarray(nl, dtype=np.uint8)), "L"))

    ba_np = np.asarray(b_alpha, dtype=np.uint8).copy()
    ba_np[:, :18] = 0
    ba_np[:, W - 18:] = 0
    ba_np[:18, :] = 0
    bd_np = np.asarray(b_diff, dtype=np.float32)
    bd_clean = dilate_diffuse_into_transparent(bd_np, ba_np, passes=12)

    Image.fromarray(bd_clean, "RGB").save(os.path.join(OUT_TEX_DIR, "NZ_ConiferBough_diff_1k.png"))
    Image.fromarray(ba_np, "L").save(os.path.join(OUT_TEX_DIR, "NZ_ConiferBough_alpha_1k.png"))
    b_nor.save(os.path.join(OUT_TEX_DIR, "NZ_ConiferBough_nor_dx_1k.png"))
    b_arm.save(os.path.join(OUT_TEX_DIR, "NZ_ConiferBough_arm_1k.png"))
    print(f"[AAA] Generated 1K real-photogrammetry Douglas Fir bough card (coverage={100.0*(ba_np>110).mean():.1f}%)")


def generate_nz_sign_textures():
    S = 512
    img = Image.new("RGB", (S, S), (235, 178, 12))
    draw = ImageDraw.Draw(img)
    draw.rectangle([10, 10, S - 10, S - 10], outline=(24, 24, 24), width=14)
    pts = [(135, 60), (265, 60), (415, S // 2), (265, S - 60), (135, S - 60), (285, S // 2)]
    draw.polygon(pts, fill=(18, 18, 20))
    img.save(os.path.join(OUT_TEX_DIR, "NZ_ChevronSign_512.png"))

    mw, mh = 256, 512
    mimg = Image.new("RGB", (mw, mh), (232, 234, 230))
    mdraw = ImageDraw.Draw(mimg)
    mdraw.rectangle([0, 48, mw, 138], fill=(215, 22, 22))
    mdraw.rectangle([0, mh - 55, mw, mh], fill=(125, 122, 112))
    mimg.save(os.path.join(OUT_TEX_DIR, "NZ_MarkerPost_512.png"))


def write_obj(path, verts, uvs, norms, faces, groups=None):
    with open(path, "w") as f:
        f.write("# NZ-DRIVE AAA Generated Mesh\n")
        for x, y, z in verts:
            f.write(f"v {x:.4f} {y:.4f} {z:.4f}\n")
        for u, v in uvs:
            f.write(f"vt {u:.5f} {v:.5f}\n")
        for nx, ny, nz in norms:
            f.write(f"vn {nx:.5f} {ny:.5f} {nz:.5f}\n")
        if groups:
            for gname, gfaces in groups:
                f.write(f"usemtl {gname}\n")
                for a, b, c in gfaces:
                    f.write(f"f {a}/{a}/{a} {b}/{b}/{b} {c}/{c}/{c}\n")
        else:
            for a, b, c in faces:
                f.write(f"f {a}/{a}/{a} {b}/{b}/{b} {c}/{c}/{c}\n")
    total_f = sum(len(gf) for _, gf in groups) if groups else len(faces)
    print(f"[AAA] Wrote {os.path.basename(path)}: {len(verts)} verts, {total_f} tris")


def generate_beveled_road_deck():
    # Crisp 2-lane highway deck with STRICT upward (0,0,1) normals across carriageway & flat narrow gravel verge
    # (100% eliminates the curved convex sausage-tube highlight along highway edges!)
    profile = [
        (-56.0, -145.0, 0.000, -0.70, 0.71),
        (-49.0,  -13.0, 0.035, -0.25, 0.968),
        (-44.8,   -0.4, 0.068,  0.00, 1.000),
        (-40.5,    0.8, 0.112,  0.00, 1.000),
        (-28.0,    1.8, 0.220,  0.00, 1.000),
        (  0.0,    2.5, 0.500,  0.00, 1.000),
        ( 28.0,    1.8, 0.780,  0.00, 1.000),
        ( 40.5,    0.8, 0.888,  0.00, 1.000),
        ( 44.8,   -0.4, 0.932,  0.00, 1.000),
        ( 49.0,  -13.0, 0.965,  0.25, 0.968),
        ( 56.0, -145.0, 1.000,  0.70, 0.71),
    ]
    x_steps = 4
    verts, uvs, norms, faces = [], [], [], []
    n_p = len(profile)
    for ix in range(x_steps + 1):
        u = ix / float(x_steps)
        x = -50.0 + 100.0 * u
        for y, z, v, ny, nz in profile:
            verts.append((x, y, z))
            uvs.append((u, 1.0 - v))
            norms.append((0.0, ny, nz))
    for ix in range(x_steps):
        for ip in range(n_p - 1):
            i00 = ix * n_p + ip + 1
            i10 = (ix + 1) * n_p + ip + 1
            i01 = ix * n_p + (ip + 1) + 1
            i11 = (ix + 1) * n_p + (ip + 1) + 1
            faces.append((i00, i10, i11))
            faces.append((i00, i11, i01))
    write_obj(os.path.join(OUT_MESH_DIR, "SM_RoadDeckBeveled.obj"), verts, uvs, norms, faces)


def generate_urban_road_deck():
    """Real New Zealand urban street deck (Queenstown CBD, Arrowtown, Frankton, Five Mile):
    Slot 0 = NZ basalt asphalt carriageway (-41..+41)
    Slot 1 = Raised 14cm bevelled concrete kerbs + 1.8m brushed-concrete pedestrian footpaths on both sides!"""
    verts, uvs, norms = [], [], []
    asph_faces, conc_faces = [], []

    def extrude(prof, face_list, x_steps=4):
        base = len(verts) + 1
        n_p = len(prof)
        for ix in range(x_steps + 1):
            u = ix / float(x_steps)
            x = -50.0 + 100.0 * u
            for y, z, v, ny, nz in prof:
                verts.append((x, y, z))
                uvs.append((u, 1.0 - v))
                norms.append((0.0, ny, nz))
        for ix in range(x_steps):
            for ip in range(n_p - 1):
                i00 = base + ix * n_p + ip
                i10 = base + (ix + 1) * n_p + ip
                i01 = base + ix * n_p + (ip + 1)
                i11 = base + (ix + 1) * n_p + (ip + 1)
                face_list.append((i00, i10, i11))
                face_list.append((i00, i11, i01))

    # Slot 0: Crowned flat-normal urban carriageway (v=0.145..0.855 -> concrete gutter starts RIGHT outside white edge line, ZERO brown dirt strip!)
    extrude([
        (-41.5, 0.8, 0.145, 0.0, 1.0),
        (-28.0, 1.8, 0.240, 0.0, 1.0),
        (  0.0, 2.5, 0.500, 0.0, 1.0),
        ( 28.0, 1.8, 0.760, 0.0, 1.0),
        ( 41.5, 0.8, 0.855, 0.0, 1.0),
    ], asph_faces, x_steps=4)

    # Slot 1: Raised 14cm NZ concrete kerb + gutter + crisp 1.35m residential concrete footpath + buried foundation skirt!
    for side in (-1.0, 1.0):
        p = [
            (41.5 * side,   0.8, 0.00,  0.0,  1.0),
            (42.6 * side,   0.4, 0.06,  0.0,  1.0),  # concrete dish gutter
            (43.0 * side,  14.5, 0.16, -side, 0.15), # crisp 14cm kerb face
            (44.5 * side,  15.2, 0.24,  0.0,  1.0),  # kerb top
            (56.5 * side,  16.6, 0.76,  0.0,  1.0),  # realistic 1.35m NZ residential footpath!
            (57.8 * side,  -6.0, 0.84,  side, 0.20), # outer footpath edge
            (64.0 * side, -135.0, 1.00, side * 0.7, 0.7),
        ]
        if side < 0:
            p = list(reversed(p))
        extrude(p, conc_faces, x_steps=2)

    write_obj(os.path.join(OUT_MESH_DIR, "SM_RoadDeckUrban.obj"), verts, uvs, norms, None, groups=[
        ("Mat_Asphalt", asph_faces),
        ("Mat_Concrete", conc_faces),
    ])


def generate_grass_clump_mesh(filename, width_cm, height_cm, num_cards=10, bend_cm=22.0, seed=11, spread_ratio=0.24):
    """Build an organic fanning rosette grass clump / continuous meadow carpet with PURE upward-blended (0, 0, 1) vertex normals
    so grass blends 100% seamlessly into sunlit terrain with ZERO cardboard shading seams!"""
    rng = random.Random(seed)
    verts, uvs, norms, faces = [], [], [], []
    for c in range(num_cards):
        ang = (c / float(num_cards)) * math.pi + rng.uniform(-0.24, 0.24)
        rad_off = rng.uniform(0.0, width_cm * spread_ratio)
        ang_off = rng.uniform(0.0, 2.0 * math.pi)
        ox = math.cos(ang_off) * rad_off
        oy = math.sin(ang_off) * rad_off

        half_w = width_cm * rng.uniform(0.32, 0.44)
        h = height_cm * rng.uniform(0.76, 1.16)
        dx, dy = math.cos(ang), math.sin(ang)
        px, py = -dy, dx
        bend = bend_cm * rng.uniform(0.40, 1.10) * (1.0 if (c % 2 == 0) else -1.0)

        base_idx = len(verts) + 1
        for iz, t in enumerate((0.0, 0.52, 1.0)):
            z = t * h - 10.0  # Anchor root 10cm below surface so slopes never float!
            b_off = (t * t) * bend
            w_scale = 0.84 + 0.30 * t
            for ix, s in enumerate((-1.0, 1.0)):
                vx = ox + dx * (s * half_w * w_scale) + px * b_off
                vy = oy + dy * (s * half_w * w_scale) + py * b_off
                verts.append((vx, vy, z))
                uvs.append((0.0 if ix == 0 else 1.0, t))
                # Pure gentle upward normal -> matches landscape lighting 1:1 (Forza Horizon foliage technique!)
                nx = dx * s * 0.06
                ny = dy * s * 0.06
                nz = 0.996
                inv = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
                norms.append((nx * inv, ny * inv, nz * inv))
        for iz in range(2):
            r0 = base_idx + iz * 2
            r1 = r0 + 2
            faces.append((r0, r0 + 1, r1 + 1))
            faces.append((r0, r1 + 1, r1))
    write_obj(os.path.join(OUT_MESH_DIR, filename), verts, uvs, norms, faces)


def generate_alpine_spruce_mesh(filename, height_cm=1450.0, base_radius_cm=380.0, num_tiers=17, seed=42):
    rng = random.Random(seed)
    verts, uvs, norms = [], [], []
    bark_faces, bough_faces = [], []

    n_sides = 8
    n_rings = 7
    lean_x = rng.uniform(-35.0, 35.0)
    lean_y = rng.uniform(-35.0, 35.0)
    trunk_base_r = height_cm * 0.026
    ring_start = len(verts) + 1
    for ir in range(n_rings):
        t = ir / float(n_rings - 1)
        z = -45.0 + (height_cm * 0.96 + 45.0) * t
        r = trunk_base_r * ((1.0 - t) ** 0.85) + 4.0
        cx = lean_x * (t * t)
        cy = lean_y * (t * t)
        for iside in range(n_sides + 1):
            a = (iside / float(n_sides)) * 2.0 * math.pi
            ca, sa = math.cos(a), math.sin(a)
            verts.append((cx + ca * r, cy + sa * r, z))
            uvs.append((iside / float(n_sides) * 2.0, t * 6.0))
            norms.append((ca, sa, 0.08))
    stride = n_sides + 1
    for ir in range(n_rings - 1):
        for iside in range(n_sides):
            i00 = ring_start + ir * stride + iside
            i10 = i00 + 1
            i01 = i00 + stride
            i11 = i01 + 1
            bark_faces.append((i00, i10, i11))
            bark_faces.append((i00, i11, i01))

    for it in range(num_tiers):
        tf = it / float(max(1, num_tiers - 1))
        tier_len_base = base_radius_cm * ((1.0 - tf) ** 0.72) + 65.0
        n_boughs = max(5, int(round(10.5 - 4.8 * tf)))
        az_offset = it * 1.18 + rng.uniform(-0.35, 0.35)

        cx = lean_x * (tf * tf)
        cy = lean_y * (tf * tf)

        for ib in range(n_boughs):
            z_tier = height_cm * (0.09 + 0.85 * tf) + rng.uniform(-height_cm * 0.042, height_cm * 0.042)
            tier_len = tier_len_base * rng.uniform(0.72, 1.28)
            bough_w = tier_len * rng.uniform(0.88, 1.18)
            az = az_offset + (ib / float(n_boughs)) * 2.0 * math.pi + rng.uniform(-0.26, 0.26)
            dx, dy = math.cos(az), math.sin(az)
            rx, ry = -dy, dx

            droop_end = tier_len * (-0.52 + 0.72 * tf) + rng.uniform(-42.0, 28.0)
            droop_mid = droop_end * 0.42 - 18.0 * (1.0 - tf)
            roll_tilt = rng.uniform(-0.38, 0.38)

            b_start = len(verts) + 1
            for iy, v_t in enumerate((0.0, 0.52, 1.0)):
                rad = 6.0 + v_t * tier_len
                z_b = z_tier + (droop_mid if iy == 1 else (droop_end if iy == 2 else 18.0))
                w_row = bough_w * (0.42 if iy == 0 else (0.68 if iy == 1 else 0.52))
                for ix, s in enumerate((-1.0, 0.0, 1.0)):
                    z_cup = -abs(s) * w_row * 0.28 + s * w_row * roll_tilt
                    vx = cx + dx * rad + rx * (s * w_row)
                    vy = cy + dy * rad + ry * (s * w_row)
                    vz = z_b + z_cup
                    verts.append((vx, vy, vz))
                    uvs.append((0.5 + 0.5 * s, v_t))
                    nx = dx * (0.45 + 0.45 * v_t) + rx * (s * 0.35)
                    ny = dy * (0.45 + 0.45 * v_t) + ry * (s * 0.35)
                    nz = 0.50 + 0.36 * tf
                    inv = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
                    norms.append((nx * inv, ny * inv, nz * inv))

            for iy in range(2):
                for ix in range(2):
                    r0 = b_start + iy * 3 + ix
                    r1 = r0 + 3
                    bough_faces.append((r0, r0 + 1, r1 + 1))
                    bough_faces.append((r0, r1 + 1, r1))

    top_z = height_cm * 0.88
    spire_h = height_cm * 0.16
    spire_w = base_radius_cm * 0.18
    for ang in (0.0, math.pi * 0.5):
        dx, dy = math.cos(ang), math.sin(ang)
        b_start = len(verts) + 1
        for iz, vt in enumerate((0.0, 1.0)):
            for ix, s in enumerate((-1.0, 1.0)):
                verts.append((lean_x + dx * s * spire_w * (1.0 - 0.5 * vt), lean_y + dy * s * spire_w * (1.0 - 0.5 * vt), top_z + vt * spire_h))
                uvs.append((0.0 if ix == 0 else 1.0, vt))
                norms.append((dx * s * 0.4, dy * s * 0.4, 0.91))
        bough_faces.append((b_start, b_start + 1, b_start + 3))
        bough_faces.append((b_start, b_start + 3, b_start + 2))

    write_obj(os.path.join(OUT_MESH_DIR, filename), verts, uvs, norms, [], groups=[("Mat_Bark", bark_faces), ("Mat_Boughs", bough_faces)])


def generate_broad_alpine_pine_mesh(filename, height_cm=1380.0, crown_radius_cm=540.0, seed=404):
    """Build an irregular, wind-gnarled BROAD-CROWNED NZ ALPINE PINE / MOUNTAIN CEDAR (~1,200 tris!)
    Breaks up pyramidal spruce uniformity with wider asymmetric flat-topped evergreen foliage pads (like Forza Horizon 6!)."""
    rng = random.Random(seed)
    verts, uvs, norms = [], [], []
    bark_faces, bough_faces = [], []

    # 1. Curved gnarled trunk with slight multi-bend
    n_sides = 8
    n_rings = 8
    lean_x = rng.uniform(-70.0, 70.0)
    lean_y = rng.uniform(-70.0, 70.0)
    trunk_base_r = height_cm * 0.032
    ring_start = len(verts) + 1
    for ir in range(n_rings):
        t = ir / float(n_rings - 1)
        z = -50.0 + (height_cm * 0.90 + 50.0) * t
        r = trunk_base_r * ((1.0 - t) ** 0.78) + 6.0
        cx = lean_x * math.sin(t * math.pi * 0.65)
        cy = lean_y * (t * t)
        for iside in range(n_sides + 1):
            a = (iside / float(n_sides)) * 2.0 * math.pi
            ca, sa = math.cos(a), math.sin(a)
            verts.append((cx + ca * r, cy + sa * r, z))
            uvs.append((iside / float(n_sides) * 2.0, t * 6.0))
            norms.append((ca, sa, 0.08))
    stride = n_sides + 1
    for ir in range(n_rings - 1):
        for iside in range(n_sides):
            i00 = ring_start + ir * stride + iside
            i10 = i00 + 1
            i01 = i00 + stride
            i11 = i01 + 1
            bark_faces.append((i00, i10, i11))
            bark_faces.append((i00, i11, i01))

    # 2. Broad irregular asymmetric evergreen bough pads (crisp fine-scaled silhouette, zero oversized bough blobs!)
    num_tiers = 17
    for it in range(num_tiers):
        tf = it / float(num_tiers - 1)
        envelope = math.sin((0.18 + 0.80 * tf) * math.pi) ** 0.55
        tier_len_base = crown_radius_cm * envelope + 65.0
        n_boughs = max(6, int(round(10.0 - 2.5 * tf)))
        az_offset = it * 1.45 + rng.uniform(-0.4, 0.4)
        cx = lean_x * math.sin(tf * math.pi * 0.65)
        cy = lean_y * (tf * tf)

        for ib in range(n_boughs):
            z_tier = height_cm * (0.20 + 0.74 * tf) + rng.uniform(-height_cm * 0.050, height_cm * 0.050)
            tier_len = tier_len_base * rng.uniform(0.68, 1.24)
            bough_w = tier_len * rng.uniform(0.86, 1.12)
            az = az_offset + (ib / float(n_boughs)) * 2.0 * math.pi + rng.uniform(-0.32, 0.32)
            dx, dy = math.cos(az), math.sin(az)
            rx, ry = -dy, dx

            droop_end = tier_len * (-0.22 + 0.34 * tf) + rng.uniform(-45.0, 55.0)
            droop_mid = droop_end * 0.55 + 22.0
            roll_tilt = rng.uniform(-0.34, 0.34)

            b_start = len(verts) + 1
            for iy, v_t in enumerate((0.0, 0.52, 1.0)):
                rad = 10.0 + v_t * tier_len
                z_b = z_tier + (droop_mid if iy == 1 else (droop_end if iy == 2 else 14.0))
                w_row = bough_w * (0.45 if iy == 0 else (0.76 if iy == 1 else 0.58))
                for ix, s in enumerate((-1.0, 0.0, 1.0)):
                    z_cup = -abs(s) * w_row * 0.22 + s * w_row * roll_tilt
                    verts.append((cx + dx * rad + rx * (s * w_row), cy + dy * rad + ry * (s * w_row), z_b + z_cup))
                    uvs.append((0.5 + 0.5 * s, v_t))
                    nx = dx * (0.40 + 0.40 * v_t) + rx * (s * 0.32)
                    ny = dy * (0.40 + 0.40 * v_t) + ry * (s * 0.32)
                    nz = 0.62 + 0.28 * tf
                    inv = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
                    norms.append((nx * inv, ny * inv, nz * inv))

            for iy in range(2):
                for ix in range(2):
                    r0 = b_start + iy * 3 + ix
                    r1 = r0 + 3
                    bough_faces.append((r0, r0 + 1, r1 + 1))
                    bough_faces.append((r0, r1 + 1, r1))

    write_obj(os.path.join(OUT_MESH_DIR, filename), verts, uvs, norms, [], groups=[("Mat_Bark", bark_faces), ("Mat_Boughs", bough_faces)])


def generate_nz_wooden_fence():
    """Authentic NZ weathered rural timber post-and-3-rail highway fence with deep -65cm buried posts (ZERO floating legs!)."""
    verts, uvs, norms, faces = [], [], [], []
    def add_box(cx, cy, cz, sx, sy, sz):
        hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
        box_faces = [
            ((0, 0, 1),  [(-hx,-hy, hz),( hx,-hy, hz),( hx, hy, hz),(-hx, hy, hz)]),
            ((0, 0,-1),  [(-hx, hy,-hz),( hx, hy,-hz),( hx,-hy,-hz),(-hx,-hy,-hz)]),
            ((0, 1, 0),  [(-hx, hy,-hz),(-hx, hy, hz),( hx, hy, hz),( hx, hy,-hz)]),
            ((0,-1, 0),  [( hx,-hy,-hz),( hx,-hy, hz),(-hx,-hy, hz),(-hx,-hy,-hz)]),
            ((1, 0, 0),  [( hx, hy,-hz),( hx, hy, hz),( hx,-hy, hz),( hx,-hy,-hz)]),
            ((-1,0, 0),  [(-hx,-hy,-hz),(-hx,-hy, hz),(-hx, hy, hz),(-hx, hy,-hz)]),
        ]
        for (nx, ny, nz), pts in box_faces:
            b = len(verts) + 1
            for (px, py, pz), (u, v) in zip(pts, [(0,0),(1,0),(1,1),(0,1)]):
                verts.append((cx + px, cy + py, cz + pz))
                uvs.append((u, v))
                norms.append((nx, ny, nz))
            faces.append((b, b + 1, b + 2))
            faces.append((b, b + 2, b + 3))
    # Posts extend from -65cm underground to +118cm above ground (183cm tall -> always deeply rooted!)
    add_box(-100.0, 0.0, 26.5, 14.0, 14.0, 183.0)
    add_box( 100.0, 0.0, 26.5, 14.0, 14.0, 183.0)
    # 3 weathered timber rails spanning slightly over 404cm so adjacent spans overlap seamlessly!
    for rz in (34.0, 68.0, 102.0):
        add_box(0.0, 8.0, rz, 408.0, 5.0, 11.0)
    write_obj(os.path.join(OUT_MESH_DIR, "SM_NZ_WoodenFence.obj"), verts, uvs, norms, faces)


def generate_nz_driveway_mesh():
    """Clean 3.8m x 9.5m weathered concrete residential driveway slab with -115cm foundation skirt (NEVER floats on Otago hills!)."""
    verts, uvs, norms, faces = [], [], [], []
    hx, hy, hz = 475.0, 190.0, 62.5
    cz = -52.5  # Top sits at +10cm above ground pivot, skirt extends down to -115cm underground!
    box_faces = [
        ((0, 0, 1),  [(-hx,-hy, hz),( hx,-hy, hz),( hx, hy, hz),(-hx, hy, hz)]),
        ((0, 1, 0),  [(-hx, hy,-hz),(-hx, hy, hz),( hx, hy, hz),( hx, hy,-hz)]),
        ((0,-1, 0),  [( hx,-hy,-hz),( hx,-hy, hz),(-hx,-hy, hz),(-hx,-hy,-hz)]),
        ((1, 0, 0),  [( hx, hy,-hz),( hx, hy, hz),( hx,-hy, hz),( hx,-hy,-hz)]),
        ((-1,0, 0),  [(-hx,-hy,-hz),(-hx,-hy, hz),(-hx, hy, hz),(-hx, hy,-hz)]),
    ]
    for (nx, ny, nz), pts in box_faces:
        b = len(verts) + 1
        for (px, py, pz), (u, v) in zip(pts, [(0,0),(1,0),(1,1),(0,1)]):
            verts.append((px, py, cz + pz))
            uvs.append((u, v))
            norms.append((nx, ny, nz))
        faces.append((b, b + 1, b + 2))
        faces.append((b, b + 2, b + 3))
    write_obj(os.path.join(OUT_MESH_DIR, "SM_NZ_Driveway.obj"), verts, uvs, norms, faces)


def generate_nz_foundation_plinth():
    """Weathered concrete hillside retaining foundation plinth (10m x 10m x 4.5m deep, top at Z=0) for Queenstown hillside houses."""
    verts, uvs, norms, faces = [], [], [], []
    hx, hy, hz = 500.0, 500.0, 225.0
    cz = -225.0
    box_faces = [
        ((0, 0, 1),  [(-hx,-hy, hz),( hx,-hy, hz),( hx, hy, hz),(-hx, hy, hz)]),
        ((0, 1, 0),  [(-hx, hy,-hz),(-hx, hy, hz),( hx, hy, hz),( hx, hy,-hz)]),
        ((0,-1, 0),  [( hx,-hy,-hz),( hx,-hy, hz),(-hx,-hy, hz),(-hx,-hy,-hz)]),
        ((1, 0, 0),  [( hx, hy,-hz),( hx, hy, hz),( hx,-hy, hz),( hx,-hy,-hz)]),
        ((-1,0, 0),  [(-hx,-hy,-hz),(-hx,-hy, hz),(-hx, hy, hz),(-hx, hy,-hz)]),
    ]
    for (nx, ny, nz), pts in box_faces:
        b = len(verts) + 1
        for (px, py, pz), (u, v) in zip(pts, [(0,0),(1,0),(1,1),(0,1)]):
            verts.append((px, py, cz + pz))
            uvs.append((u, v))
            norms.append((nx, ny, nz))
        faces.append((b, b + 1, b + 2))
        faces.append((b, b + 2, b + 3))
    write_obj(os.path.join(OUT_MESH_DIR, "SM_NZ_FoundationPlinth.obj"), verts, uvs, norms, faces)


if __name__ == "__main__":
    generate_botanical_cards()
    generate_nz_sign_textures()
    generate_beveled_road_deck()
    generate_urban_road_deck()
    generate_nz_driveway_mesh()
    generate_nz_foundation_plinth()
    # Natural compact upright meadow grass tuft (95cm wide x 42cm tall -> kills flat splayed ground fans!)
    generate_grass_clump_mesh("SM_NZ_MeadowCarpet.obj", width_cm=95.0, height_cm=42.0, num_cards=12, bend_cm=11.0, seed=11, spread_ratio=0.30)
    generate_grass_clump_mesh("SM_NZ_GoldenTussock.obj", width_cm=195.0, height_cm=86.0, num_cards=10, bend_cm=22.0, seed=22)
    generate_grass_clump_mesh("SM_NZ_WildflowerPatch.obj", width_cm=165.0, height_cm=48.0, num_cards=10, bend_cm=12.0, seed=33, spread_ratio=0.36)
    generate_grass_clump_mesh("SM_NZ_LupinCluster.obj", width_cm=150.0, height_cm=86.0, num_cards=8, bend_cm=14.0, seed=44)
    generate_nz_wooden_fence()
    generate_alpine_spruce_mesh("SM_NZ_AlpineSpruce_A.obj", height_cm=1550.0, base_radius_cm=420.0, num_tiers=18, seed=101)
    generate_alpine_spruce_mesh("SM_NZ_AlpineSpruce_B.obj", height_cm=1220.0, base_radius_cm=365.0, num_tiers=15, seed=202)
    generate_alpine_spruce_mesh("SM_NZ_AlpineSpruce_C.obj", height_cm=1880.0, base_radius_cm=470.0, num_tiers=20, seed=303)
    generate_broad_alpine_pine_mesh("SM_NZ_AlpinePine_Broad.obj", height_cm=1280.0, crown_radius_cm=385.0, seed=404)
    print("[AAA] ALL v17 4x-AA olive-emerald botanical cards, Lupins, broad pine & full-skirted conifers complete!")
