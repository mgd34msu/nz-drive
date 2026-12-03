"""NZ-Drive real buildings (v55+): materials, tile import and level spawn for the generated building meshes.

Data comes from scripts/generate_nz_buildings.py (one Nanite mesh per 500 m district tile, per-material
sections, per-building parameters in vertex colour / UV channels) via NZData/buildings_tiles.json.

  build_assets()        phase "nzbuildings": materials (shared, one per surface type) + import changed tiles
  spawn(world_ctx)      level phase: one static actor per tile (visual, Nanite, no collision) plus a hidden
                        low-poly collision proxy; returns building centre points for foliage exclusion.

Vertex data contract (see scripts/nzbld/mesh.py):
  UV0 surface metres (u along the wall / eave, v = -height or -upslope distance)
  UV1 element-local 0..1 (window pane, garage door), UV2 element size (m), UV3 (sill above room floor, room depth)
  COLOR  RGB tint (paint / stain / roof colour) or glass interior params; A per-building variation
"""
import json
import os

import unreal

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
NZDATA = os.path.join(HERE, "..", "NZData")
TEX_DIR = os.path.join(REPO, "data", "assets", "textures_arch_1k")
TEX2_DIR = os.path.join(REPO, "data", "assets", "buildings_tex")
STATE = os.path.join(REPO, "data", "work", "buildings", "ue_import_state.json")
MAT_PKG = "/Game/NZBuildings/Materials"
TEX_PKG = "/Game/NZBuildings/Textures"
MESH_PKG = "/Game/NZBuildings/Tiles"

mel = unreal.MaterialEditingLibrary
LOG = "[NZBuildings]"


def _log(msg):
    unreal.log(f"{LOG} {msg}")


# ----------------------------------------------------------------------------------------- textures
def _tex(path, name, kind="srgb"):
    full = f"{TEX_PKG}/{name}"
    if unreal.EditorAssetLibrary.does_asset_exist(full):
        return unreal.EditorAssetLibrary.load_asset(full)
    if not os.path.exists(path):
        unreal.log_warning(f"{LOG} missing texture {path}")
        return None
    task = unreal.AssetImportTask()
    task.filename = path
    task.destination_path = TEX_PKG
    task.destination_name = name
    task.replace_existing = True
    task.automated = True
    task.save = True
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    tex = unreal.EditorAssetLibrary.load_asset(full)
    if tex:
        if kind == "normal":
            tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
            tex.set_editor_property("srgb", False)
            tex.set_editor_property("flip_green_channel", True)  # Poly Haven normals are OpenGL style
        elif kind == "linear":
            tex.set_editor_property("srgb", False)
            tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_MASKS)
        unreal.EditorAssetLibrary.save_loaded_asset(tex)
    return tex


def _textures():
    T = {}
    for stem, key in (("stacked_stone_wall", "schist"), ("painted_plaster_wall", "plaster"), ("precast_concrete_wall", "concrete"),
                      ("oak_wood_planks", "wood"), ("castle_wall_slates", "slate"), ("red_brick_03", "brick")):
        T[key + "_d"] = _tex(os.path.join(TEX_DIR, f"{stem}_1k_diff.jpg"), f"T_NZB_{key}_D")
        T[key + "_n"] = _tex(os.path.join(TEX_DIR, f"{stem}_1k_nor.jpg"), f"T_NZB_{key}_N", "normal")
        T[key + "_r"] = _tex(os.path.join(TEX_DIR, f"{stem}_1k_rough.jpg"), f"T_NZB_{key}_R", "linear")
    T["sign_d"] = _tex(os.path.join(TEX2_DIR, "T_NZB_SignAtlas.png"), "T_NZB_SignAtlas", "linear")
    T["sign_n"] = T.get("plaster_n")
    T["sign_r"] = T.get("plaster_r")
    return T


# ----------------------------------------------------------------------------------------- HLSL
COMMON = r"""
float3 n0 = normalize(N);
float3 upv = float3(0, 0, 1);
float3 t = cross(upv, n0);
float tl = length(t);
t = (tl > 0.001) ? t / tl : float3(1, 0, 0);
float3 b = cross(n0, t);
float u = UV0.x;
float h = -UV0.y;
float3 base = VC.rgb;
float rough = 0.6;
float metal = 0.0;
float spec = 0.5;
float ao = 1.0;
float3 emis = float3(0, 0, 0);
float3 tn = float3(0, 0, 1);
float var = VA;
float fwh = max(fwidth(h), 1e-5);
float fwu = max(fwidth(u), 1e-5);
"""

WEATHER = r"""
// ---- weathering: soft value noise at two scales (no textures), driven by surface coordinates + building seed
float2 wq = float2(u, h) * 0.9 + var * 37.0;
float2 wi = floor(wq); float2 wf = frac(wq); wf = wf * wf * (3.0 - 2.0 * wf);
float wa = frac(sin(dot(wi, float2(127.1, 311.7))) * 43758.5453);
float wb = frac(sin(dot(wi + float2(1, 0), float2(127.1, 311.7))) * 43758.5453);
float wc = frac(sin(dot(wi + float2(0, 1), float2(127.1, 311.7))) * 43758.5453);
float wd = frac(sin(dot(wi + float2(1, 1), float2(127.1, 311.7))) * 43758.5453);
float wn = lerp(lerp(wa, wb, wf.x), lerp(wc, wd, wf.x), wf.y);
float2 sq = float2(u * 2.3, h * 0.25) + var * 11.0;
float2 si = floor(sq); float2 sf = frac(sq); sf = sf * sf * (3.0 - 2.0 * sf);
float sa = frac(sin(dot(si, float2(269.5, 183.3))) * 43758.5453);
float sb = frac(sin(dot(si + float2(1, 0), float2(269.5, 183.3))) * 43758.5453);
float streak = lerp(sa, sb, sf.x);
#if NZB_WALL
float ground = 1.0 - smoothstep(0.15, 1.0, h);          // splash-back dirt at the foot of walls (h = height above the building's lowest ground)
base *= lerp(1.0, 0.82, ground * 0.6) * lerp(0.93, 1.03, wn) * lerp(1.0, 0.92, smoothstep(0.55, 0.95, streak));
base = lerp(base, base * float3(0.92, 0.86, 0.78), ground * 0.35);
rough = saturate(rough + ground * 0.1);
#endif
#if NZB_ROOF
float lich = smoothstep(0.62, 0.9, wn) * 0.5;
base = lerp(base, base * float3(0.85, 0.92, 0.78), lich * 0.5);   // lichen / moss patches
base *= lerp(0.9, 1.08, streak);                                    // run-off streaks down the slope
rough = saturate(rough + lich * 0.25);
#endif
"""

TAIL = r"""
tn = normalize(tn);
float3 nn = normalize(tn.x * t + tn.y * b + tn.z * n0);
Nrm = nn;
Rough = rough;
Metal = metal;
Spec = spec;
Emis = emis;
AO = ao;
return base * lerp(1.0, ao, 0.5);
"""

# per-kind bodies --------------------------------------------------------------------------------
K = {}
K["weatherboard"] = r"""
float P = 0.15;
float f = frac(h / P);
float k = saturate(1.5 - fwh / P * 3.0);
float butt = 1.0 - smoothstep(0.0, 0.07, f);
float3 tb = lerp(normalize(float3(0, -0.10, 1)), float3(0, -0.95, 0.3), butt);
tn = normalize(lerp(float3(0, 0, 1), tb, k));
ao = lerp(0.86, lerp(1.0, 0.42, smoothstep(0.78, 1.0, f)), k);
float3 pn = TN.Sample(TNSampler, float2(u, h) / 1.3).xyz * 2 - 1;
tn = normalize(tn + float3(pn.xy * 0.25, 0));
rough = 0.5;
base = VC.rgb * (0.94 + 0.06 * TD.Sample(TDSampler, float2(u, h) / 1.3).r);
"""
K["board_batten"] = r"""
float P = 0.30;
float x = frac(u / P) * P;
float k = saturate(1.5 - fwu / 0.05 * 2.0);
float e1 = smoothstep(0.0, 0.006, x) * (1 - smoothstep(0.006, 0.012, x));
float e2 = smoothstep(0.045, 0.051, x) * (1 - smoothstep(0.051, 0.057, x));
tn = normalize(lerp(float3(0, 0, 1), float3(-0.9 * e1 + 0.9 * e2, 0, 1), k));
ao = lerp(0.9, (x > 0.057 && x < 0.08) ? 0.7 : 1.0, k);
rough = 0.55;
float3 pn = TN.Sample(TNSampler, float2(u, h) / 1.4).xyz * 2 - 1;
tn = normalize(tn + float3(pn.xy * 0.2, 0));
"""
K["cedar"] = r"""
float P = 0.135;
float board = floor(u / P);
float x = frac(u / P);
float k = saturate(1.5 - fwu / P * 3.0);
float hs = frac(sin(board * 12.9898 + 4.1) * 43758.5453);
float g = 1.0 - smoothstep(0.0, 0.05, x);
tn = normalize(lerp(float3(0, 0, 1), float3(0.8 * g, 0, 1), k));
ao = lerp(0.92, lerp(1.0, 0.55, g), k);
float3 wood = TD.Sample(TDSampler, float2(h * 0.35 + hs * 3.1, u * 1.6)).rgb;
float3 cedar = float3(0.50, 0.32, 0.20) * (0.7 + 0.6 * dot(wood, float3(0.33, 0.33, 0.33)));
base = cedar * VC.rgb * lerp(0.85, 1.15, hs);
rough = 0.72;
"""
K["plaster"] = r"""
float3 pn = TN.Sample(TNSampler, float2(u, h) / 1.6).xyz * 2 - 1;
tn = normalize(float3(pn.xy * 0.55, 1));
base = VC.rgb * (0.92 + 0.08 * TD.Sample(TDSampler, float2(u, h) / 1.6).r);
rough = 0.86;
"""
K["brick"] = r"""
float2 st = float2(u, h) / 1.0;
float3 bc = TD.Sample(TDSampler, st).rgb;
base = bc * VC.rgb * 1.1;
float3 pn = TN.Sample(TNSampler, st).xyz * 2 - 1;
tn = normalize(float3(pn.xy * 1.1, 1));
rough = saturate(TR.Sample(TRSampler, st).r * 1.05);
"""
K["schist"] = r"""
float2 st = float2(u, h) / 2.5 + float2(var * 7.3, 0);
float3 sc = TD.Sample(TDSampler, st).rgb;
float sl = dot(sc, float3(0.3, 0.59, 0.11));
base = lerp(float3(sl, sl, sl) * float3(1.0, 0.97, 0.92), sc, 0.45) * 1.2 * VC.rgb;
float3 pn = TN.Sample(TNSampler, st).xyz * 2 - 1;
tn = normalize(float3(pn.xy * 1.2, 1));
rough = saturate(TR.Sample(TRSampler, st).r * 1.05);
"""
K["metal_wall"] = r"""
float P = 0.19;
float x = frac(u / P);
float k = saturate(1.5 - fwu / P * 3.0);
float s = (x < 0.04) ? -0.9 : ((x < 0.12) ? 0.0 : ((x < 0.16) ? 0.9 : 0.0));
tn = normalize(lerp(float3(0, 0, 1), float3(s, 0, 1), k));
ao = lerp(0.95, (x > 0.16 && x < 0.22) ? 0.8 : 1.0, k);
rough = 0.38;
spec = 0.6;
"""
K["concrete"] = r"""
float2 st = float2(u, h) / 2.5;
base = TD.Sample(TDSampler, st).rgb * VC.rgb * 1.25;
float3 pn = TN.Sample(TNSampler, st).xyz * 2 - 1;
tn = normalize(float3(pn.xy * 0.8, 1));
float jx = frac(u / 3.6) * 3.6;
float j = 1.0 - smoothstep(0.006, 0.012, min(jx, 3.6 - jx));
ao = lerp(1.0, 0.55, j * saturate(1.5 - fwu * 20));
rough = 0.9;
"""
K["corrugate"] = r"""
float P = 0.0762;
float k = saturate(1.5 - fwu / P * 3.0);
float ph = 6.2831853 * u / P;
tn = normalize(lerp(float3(0, 0, 1), float3(-0.62 * cos(ph), 0, 1), k));
ao = lerp(0.93, 0.82 + 0.18 * (0.5 + 0.5 * sin(ph)), k);
float lum = dot(VC.rgb, float3(0.3, 0.59, 0.11));
float sat = max(VC.r, max(VC.g, VC.b)) - min(VC.r, min(VC.g, VC.b));
metal = (lum > 0.45 && sat < 0.03) ? 0.85 : 0.0;
rough = (metal > 0.5) ? 0.42 : 0.36;
float streak = TD.Sample(TDSampler, float2(u * 0.4, h * 0.05) + var).r;
base = VC.rgb * (0.88 + 0.2 * streak);
spec = 0.55;
"""
K["trimdek"] = r"""
float P = 0.19;
float x = frac(u / P);
float k = saturate(1.5 - fwu / P * 3.0);
float s = (x < 0.035) ? -0.95 : ((x < 0.125) ? 0.0 : ((x < 0.16) ? 0.95 : ((frac(x * 6.0) < 0.08) ? 0.25 : 0.0)));
tn = normalize(lerp(float3(0, 0, 1), float3(s, 0, 1), k));
ao = lerp(0.94, (x > 0.16 && x < 0.21) ? 0.78 : 1.0, k);
float lum = dot(VC.rgb, float3(0.3, 0.59, 0.11));
float sat = max(VC.r, max(VC.g, VC.b)) - min(VC.r, min(VC.g, VC.b));
metal = (lum > 0.45 && sat < 0.03) ? 0.85 : 0.0;
rough = 0.36;
float streak = TD.Sample(TDSampler, float2(u * 0.4, h * 0.05) + var).r;
base = VC.rgb * (0.9 + 0.16 * streak);
spec = 0.55;
"""
K["tile"] = r"""
float P = 0.34;
float f = frac(h / P);
float k = saturate(1.5 - fwh / P * 3.0);
float butt = 1.0 - smoothstep(0.0, 0.08, f);
float ph = 6.2831853 * u / 0.30;
float3 tb = lerp(normalize(float3(-0.45 * cos(ph), -0.15, 1)), float3(0, -0.9, 0.4), butt);
tn = normalize(lerp(float3(0, 0, 1), tb, k));
ao = lerp(0.85, lerp(1.0, 0.45, smoothstep(0.8, 1.0, f)), k);
float hs = frac(sin(dot(floor(float2(u / 0.30, h / P)), float2(12.9898, 78.233))) * 43758.5453);
base = VC.rgb * lerp(0.85, 1.1, hs) * (0.9 + 0.2 * TD.Sample(TDSampler, float2(u, h) / 1.5).r);
rough = 0.78;
"""
K["membrane"] = r"""
base = VC.rgb * (0.85 + 0.3 * TD.Sample(TDSampler, float2(u, h) / 3.0).r);
rough = 0.88;
"""
K["paint"] = r"""
float3 pn = TN.Sample(TNSampler, float2(u, h) / 1.5).xyz * 2 - 1;
tn = normalize(float3(pn.xy * 0.12, 1));
rough = 0.45;
"""
K["door"] = r"""
float2 p = float2(UV1.x * UV2.x, (1 - UV1.y) * UV2.y);
float2 sz = max(UV2, float2(0.3, 0.3));
float ins = 0.1;
float inner = step(ins, p.x) * step(p.x, sz.x - ins) * step(ins, p.y) * step(p.y, sz.y - ins);
float split = step(abs(p.y - sz.y * 0.55), 0.05);
float pnl = inner * (1 - split);
tn = normalize(float3(0, 0, 1));
ao = lerp(1.0, 0.88, pnl);
rough = 0.42;
float hx = min(abs(p.x - ins), abs(p.x - (sz.x - ins)));
float hy = min(abs(p.y - ins), abs(p.y - (sz.y - ins)));
ao *= lerp(1.0, 0.7, (1 - smoothstep(0.0, 0.012, min(hx, hy))) * inner);
"""
K["metal_trim"] = r"""
rough = 0.32;
metal = 0.25;
spec = 0.6;
"""
K["garage"] = r"""
float2 p = float2(UV1.x * UV2.x, (1 - UV1.y) * UV2.y);
float panels = 4.0;
float fy = frac(p.y / max(UV2.y, 0.5) * panels);
float groove = 1.0 - smoothstep(0.0, 0.012, min(fy, 1 - fy) * max(UV2.y, 0.5) / panels);
float ribbed = step(0.5, var);
float rib = ribbed * (1 - smoothstep(0.0, 0.004, abs(frac(p.y / 0.1) - 0.5) * 0.1 - 0.045));
tn = normalize(float3(0, (fy < 0.5 ? 0.6 : -0.6) * groove + 0.3 * rib, 1));
ao = lerp(1.0, 0.55, groove);
rough = 0.4;
spec = 0.55;
"""
K["deck"] = r"""
float P = 0.14;
float x = frac(h / P);
float board = floor(h / P);
float hs = frac(sin(board * 91.17) * 43758.5453);
float k = saturate(1.5 - fwh / P * 3.0);
float g = 1.0 - smoothstep(0.0, 0.05, min(x, 1 - x));
float3 wood = TD.Sample(TDSampler, float2(u * 0.35 + hs * 5.0, h * 2.0)).rgb;
base = VC.rgb * (0.7 + 0.6 * dot(wood, float3(0.33, 0.33, 0.33))) * lerp(0.85, 1.1, hs);
ao = lerp(1.0, 0.4, g * k);
rough = 0.75;
"""
K["foundation"] = r"""
float2 st = float2(u, h) / 2.0;
base = VC.rgb * (0.78 + 0.45 * TD.Sample(TDSampler, st).r);
float3 pn = TN.Sample(TNSampler, st).xyz * 2 - 1;
tn = normalize(float3(pn.xy * 0.6, 1));
rough = 0.92;
"""
K["glass"] = r"""
float w = max(UV2.x, 0.2);
float hg = max(UV2.y, 0.2);
float sill = UV3.x;
float D = max(UV3.y, 2.5);
float3 tt = -t;
float3 V = normalize(CV);
float3 d = -float3(dot(V, tt), dot(V, upv), dot(V, n0));
d.z = min(d.z, -0.02);
float3 p = float3(UV1.x * w, (1 - UV1.y) * hg, 0);
float RW = max(w + 1.4, 3.4);
float x0 = w * 0.5 - RW * 0.5, x1 = w * 0.5 + RW * 0.5;
float y0 = -sill, y1 = -sill + 2.55 + step(0.66, frac(VC.r * 3.7)) * 0.4;
float tx = (d.x > 0 ? (x1 - p.x) : (x0 - p.x)) / (abs(d.x) > 1e-4 ? d.x : 1e-4);
float ty = (d.y > 0 ? (y1 - p.y) : (y0 - p.y)) / (abs(d.y) > 1e-4 ? d.y : 1e-4);
float tz = -D / d.z;
float tm = min(tx, min(ty, tz));
float3 hp = p + d * tm;
float dep = saturate(-hp.z / D);
float seed = VC.r;
float3 wallc = lerp(float3(0.78, 0.75, 0.69), float3(0.62, 0.66, 0.67), frac(seed * 7.13));
wallc = lerp(wallc, float3(0.55, 0.50, 0.42), step(0.8, frac(seed * 3.1)));
float3 c;
if (tm == tz) {
    c = wallc * 0.9;
    float fx = (hp.x - x0) / (x1 - x0);
    float cx = frac(seed * 5.71);
    float sofa = step(abs(fx - cx), 0.22) * step(hp.y - y0, 0.85);
    c = lerp(c, float3(0.20, 0.18, 0.17), sofa);
    float art = step(abs(fx - frac(seed * 2.3)), 0.1) * step(abs(hp.y - y0 - 1.55), 0.3) * step(0.4, frac(seed * 9.1));
    c = lerp(c, float3(0.25, 0.32, 0.38), art);
} else if (tm == ty) {
    c = (d.y < 0) ? lerp(float3(0.30, 0.21, 0.14), float3(0.36, 0.34, 0.31), step(0.5, frac(seed * 3.3))) : float3(0.84, 0.84, 0.82);
} else {
    c = wallc * 0.78;
    float shelf = step(0.7, frac(seed * 13.7)) * step(hp.y - y0, 1.9) * step(-hp.z, D * 0.8) * step(0.3, -hp.z);
    c = lerp(c, float3(0.28, 0.22, 0.17), shelf);
}
float lit = lerp(1.0, 0.32, dep) * lerp(0.55, 1.0, VC.b);
c *= lit;
float blind = step(UV1.y, VC.g);
float slat = 0.82 + 0.18 * step(0.5, frac((1 - UV1.y) * hg / 0.05));
c = lerp(c, float3(0.80, 0.78, 0.74) * slat * lerp(0.7, 1.0, VC.b), blind);
float curtain = step(0.75, frac(seed * 11.3)) * (step(UV1.x, 0.12) + step(0.88, UV1.x));
c = lerp(c, float3(0.70, 0.66, 0.60) * 0.8, saturate(curtain));
float noint = step(VC.b, 0.001);
c *= (1 - noint);
base = c * 0.18;
emis = c * InteriorEmissive;
rough = 0.03;
spec = 0.5;
metal = 0.0;
tn = float3(0, 0, 1);
"""

K["sign"] = r"""
float idx = floor(UV3.x + 0.5);
float colI = fmod(idx, 2.0);
float rowI = floor(idx / 2.0);
float A = max(UV2.x, 0.1) / max(UV2.y, 0.05);
float tw = min(0.9, 0.78 * 8.0 / A);
float th = tw * A / 8.0;
float2 q = (UV1 - float2(0.5 - tw * 0.5, 0.5 - th * 0.5)) / float2(tw, th);
float inside = step(0.0, q.x) * step(q.x, 1.0) * step(0.0, q.y) * step(q.y, 1.0);
float2 auv = float2((colI + saturate(q.x)) / 2.0, (rowI + saturate(q.y)) / 16.0);
float m = TD.Sample(TDSampler, auv).r * inside;
float lum = dot(VC.rgb, float3(0.3, 0.59, 0.11));
float3 txt = (lum > 0.45) ? float3(0.04, 0.04, 0.045) : float3(0.93, 0.92, 0.88);
base = lerp(VC.rgb, txt, m);
rough = 0.42;
"""

K["proxy"] = r"""
rough = 0.7;
spec = 0.4;
"""

# material name -> (kind, textures key prefix or None)
MATS = {
    "wall_weatherboard": ("weatherboard", "plaster"),
    "wall_brick": ("brick", "brick"),
    "wall_plaster": ("plaster", "plaster"),
    "wall_schist": ("schist", "slate"),
    "wall_cedar": ("cedar", "wood"),
    "wall_board_batten": ("board_batten", "plaster"),
    "wall_metal": ("metal_wall", None),
    "wall_concrete": ("concrete", "concrete"),
    "roof_corrugate": ("corrugate", "concrete"),
    "roof_trimdek": ("trimdek", "concrete"),
    "roof_tile": ("tile", "concrete"),
    "roof_membrane": ("membrane", "concrete"),
    "trim_paint": ("paint", "plaster"),
    "metal_trim": ("metal_trim", None),
    "glass": ("glass", None),
    "door_garage": ("garage", None),
    "door_entry": ("door", None),
    "foundation": ("foundation", "concrete"),
    "deck_timber": ("deck", "wood"),
    "sign": ("sign", "sign"),
    "appliance": ("paint", "plaster"),
    "roof_underside": ("paint", "plaster"),
    "frame_timber": ("paint", "plaster"),
    "proxy": ("proxy", None),
}


def _expr(mat, cls, x, y, **props):
    e = mel.create_material_expression(mat, cls, x, y)
    for k, v in props.items():
        e.set_editor_property(k, v)
    return e


def _build_material(name, kind, texkey, T):
    full = f"{MAT_PKG}/M_NZB_{name}"
    mat = unreal.EditorAssetLibrary.load_asset(full)
    if mat is None:
        mat = unreal.AssetToolsHelpers.get_asset_tools().create_asset(f"M_NZB_{name}", MAT_PKG, unreal.Material, unreal.MaterialFactoryNew())
    mel.delete_all_material_expressions(mat)
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_OPAQUE)
    mat.set_editor_property("tangent_space_normal", False)
    mat.set_editor_property("used_with_nanite", True)
    mat.set_editor_property("used_with_instanced_static_meshes", True)
    wall = kind in ("weatherboard", "board_batten", "cedar", "plaster", "brick", "schist", "metal_wall", "concrete", "foundation")
    roof = kind in ("corrugate", "trimdek", "tile", "membrane")
    defs = f"#define NZB_WALL {1 if wall else 0}\n#define NZB_ROOF {1 if roof else 0}\n"
    code = defs + COMMON + K[kind] + (WEATHER if (wall or roof) else "") + TAIL
    cust = _expr(mat, unreal.MaterialExpressionCustom, -200, 0)
    cust.set_editor_property("description", f"NZB_{kind}")
    cust.set_editor_property("output_type", unreal.CustomMaterialOutputType.CMOT_FLOAT3)
    cust.set_editor_property("code", code)
    ins = ["UV0", "UV1", "UV2", "UV3", "VC", "VA", "N", "CV", "InteriorEmissive"]
    uses_tex = "TD." in code or "TN." in code or "TR." in code
    if uses_tex:
        ins += ["TD", "TN", "TR"]
    cil = []
    for nm in ins:
        ci = unreal.CustomInput()
        ci.set_editor_property("input_name", nm)
        cil.append(ci)
    cust.set_editor_property("inputs", cil)
    outs = [("Nrm", unreal.CustomMaterialOutputType.CMOT_FLOAT3), ("Rough", unreal.CustomMaterialOutputType.CMOT_FLOAT1),
            ("Metal", unreal.CustomMaterialOutputType.CMOT_FLOAT1), ("Spec", unreal.CustomMaterialOutputType.CMOT_FLOAT1),
            ("Emis", unreal.CustomMaterialOutputType.CMOT_FLOAT3), ("AO", unreal.CustomMaterialOutputType.CMOT_FLOAT1)]
    col = []
    for nm, ty in outs:
        co = unreal.CustomOutput()
        co.set_editor_property("output_name", nm)
        co.set_editor_property("output_type", ty)
        col.append(co)
    cust.set_editor_property("additional_outputs", col)
    y = -600
    for i in range(4):
        e = _expr(mat, unreal.MaterialExpressionTextureCoordinate, -700, y, coordinate_index=i)
        mel.connect_material_expressions(e, "", cust, f"UV{i}")
        y += 70
    vc = _expr(mat, unreal.MaterialExpressionVertexColor, -700, y)
    mel.connect_material_expressions(vc, "", cust, "VC")
    mel.connect_material_expressions(vc, "A", cust, "VA")
    y += 70
    vn = _expr(mat, unreal.MaterialExpressionVertexNormalWS, -700, y)
    mel.connect_material_expressions(vn, "", cust, "N")
    y += 70
    cv = _expr(mat, unreal.MaterialExpressionCameraVectorWS, -700, y)
    mel.connect_material_expressions(cv, "", cust, "CV")
    y += 70
    ie = _expr(mat, unreal.MaterialExpressionScalarParameter, -700, y, parameter_name="InteriorEmissive", default_value=0.6)
    mel.connect_material_expressions(ie, "", cust, "InteriorEmissive")
    y += 70
    if uses_tex:
        key = texkey or "plaster"
        for pin, suffix, st in (("TD", "_d", unreal.MaterialSamplerType.SAMPLERTYPE_COLOR),
                                ("TN", "_n", unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL),
                                ("TR", "_r", unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR)):
            tex = T.get(key + suffix) or T.get("plaster" + suffix)
            e = _expr(mat, unreal.MaterialExpressionTextureObject, -700, y)
            if tex:
                e.set_editor_property("texture", tex)
            e.set_editor_property("sampler_type", st)
            mel.connect_material_expressions(e, "", cust, pin)
            y += 70
    mel.connect_material_property(cust, "", unreal.MaterialProperty.MP_BASE_COLOR)
    mel.connect_material_property(cust, "Nrm", unreal.MaterialProperty.MP_NORMAL)
    mel.connect_material_property(cust, "Rough", unreal.MaterialProperty.MP_ROUGHNESS)
    mel.connect_material_property(cust, "Metal", unreal.MaterialProperty.MP_METALLIC)
    mel.connect_material_property(cust, "Spec", unreal.MaterialProperty.MP_SPECULAR)
    mel.connect_material_property(cust, "Emis", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    mel.connect_material_property(cust, "AO", unreal.MaterialProperty.MP_AMBIENT_OCCLUSION)
    if os.environ.get("NZ_NULL_RHI", "0") != "1":
        mel.recompile_material(mat)
    else:
        try:
            mat.post_edit_change()
        except Exception:
            pass
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    return mat


def build_materials():
    T = _textures()
    out = {}
    for name, (kind, texkey) in MATS.items():
        out[name] = _build_material(name, kind, texkey, T)
    _log(f"built {len(out)} building materials")
    return out


def load_materials():
    out = {}
    for name in MATS:
        m = unreal.EditorAssetLibrary.load_asset(f"{MAT_PKG}/M_NZB_{name}")
        if m:
            out[name] = m
    return out


# ----------------------------------------------------------------------------------------- import
def _pipeline(collision_mesh=False):
    pipe = unreal.InterchangeGenericAssetsPipeline()

    def sp(obj, prop, val):
        try:
            obj.set_editor_property(prop, val)
            return True
        except Exception as ex:
            unreal.log_warning(f"{LOG} pipeline property {prop}: {ex}")
            return False
    try:
        mp = pipe.get_editor_property("material_pipeline")
        sp(mp, "import_materials", False)
    except Exception as ex:
        unreal.log_warning(f"{LOG} material pipeline: {ex}")
    try:
        cm = pipe.get_editor_property("common_meshes_properties")
        sp(cm, "vertex_color_import_option", unreal.InterchangeVertexColorImportOption.IVCIO_REPLACE)
        sp(cm, "recompute_normals", False)
        sp(cm, "recompute_tangents", True)
        sp(cm, "use_mikk_t_space", True)
        sp(cm, "import_lods", False)
        sp(cm, "remove_degenerates", True)
        sp(cm, "use_full_precision_u_vs", True)
        sp(cm, "keep_sections_separate", False)
    except Exception as ex:
        unreal.log_warning(f"{LOG} common mesh props: {ex}")
    try:
        msh = pipe.get_editor_property("mesh_pipeline")
        sp(msh, "build_nanite", not collision_mesh)
        sp(msh, "import_static_meshes", True)
        sp(msh, "import_skeletal_meshes", False)
        sp(msh, "collision", False)
        sp(msh, "generate_lightmap_u_vs", False)
    except Exception as ex:
        unreal.log_warning(f"{LOG} mesh pipeline: {ex}")
    try:
        cp = pipe.get_editor_property("common_skeletal_meshes_and_animations_properties")
        sp(cp, "import_only_animations", False)
    except Exception:
        pass
    return pipe


def _import_glb(path, dest_dir, collision_mesh=False):
    """Import one .glb (may hold several meshes) into dest_dir; returns {asset_name: StaticMesh}."""
    if unreal.EditorAssetLibrary.does_directory_exist(dest_dir):
        unreal.EditorAssetLibrary.delete_directory(dest_dir)
    task = unreal.AssetImportTask()
    task.filename = path
    task.destination_path = dest_dir
    task.replace_existing = True
    task.automated = True
    task.save = False
    ov = unreal.InterchangePipelineStackOverride()
    ov.add_pipeline(_pipeline(collision_mesh))
    task.options = ov
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    out = {}
    for ap in unreal.EditorAssetLibrary.list_assets(dest_dir, recursive=True):
        obj = unreal.EditorAssetLibrary.load_asset(ap)
        if isinstance(obj, unreal.StaticMesh):
            out[obj.get_name()] = obj
        elif isinstance(obj, (unreal.MaterialInterface, unreal.Texture)):
            unreal.EditorAssetLibrary.delete_asset(ap)
    return out


def _pick(meshes, name):
    if name in meshes:
        return meshes[name]
    for k, v in meshes.items():
        if k.endswith(name) or k == "SM_" + name:
            return v
    return None


def _setup_mesh(sm, mats, nanite=True, collision=False):
    sub = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    sms = sm.get_editor_property("static_materials")
    changed = False
    for smat in sms:
        slot = str(smat.material_slot_name)
        for k in mats:
            if slot == k or slot.startswith(k) or slot.endswith(k):
                if mats[k] is not None:
                    smat.set_editor_property("material_interface", mats[k])
                    changed = True
                break
    if changed:
        sm.set_editor_property("static_materials", sms)
    if False and not nanite:  # rebuilding to drop Nanite costs more than it saves on these tiny meshes
        try:
            ns = sub.get_nanite_settings(sm)
            if ns.get_editor_property("enabled"):
                ns.set_editor_property("enabled", False)
                sub.set_nanite_settings(sm, ns, apply_changes=True)
        except Exception as ex:
            unreal.log_warning(f"{LOG} nanite: {ex}")
    bs = sm.get_editor_property("body_setup")
    if bs:
        try:
            bs.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE if collision else unreal.CollisionTraceFlag.CTF_USE_DEFAULT)
        except Exception:
            pass


def import_tiles(mats, only=None):
    """Import every changed cell .glb (one Interchange call per cell: cell mesh, large-building meshes, their
    collision and HLOD proxies) into /Game/NZBuildings/Tiles/<cell>/."""
    path = os.path.join(NZDATA, "buildings_tiles.json")
    if not os.path.exists(path):
        unreal.log_warning(f"{LOG} no buildings_tiles.json")
        return 0
    with open(path) as f:
        tiles = [t for t in json.load(f) if "glb_path" in t]
    state = {}
    if os.path.exists(STATE):
        try:
            with open(STATE) as f:
                state = json.load(f)
        except Exception:
            state = {}
    bb = os.environ.get("NZB_IMPORT_BBOX_CM", "")
    bb = [float(v) for v in bb.split(",")] if bb else None
    by_glb = {}
    for t in tiles:
        if only and t["mesh_name"] not in only:
            continue
        if bb and not (bb[0] <= t["origin_cm"][0] <= bb[2] and bb[1] <= t["origin_cm"][1] <= bb[3]):
            continue
        by_glb.setdefault(t["glb_path"], []).append(t)
    n = 0
    eal = unreal.EditorAssetLibrary
    for glb, ts in sorted(by_glb.items()):
        cell = os.path.splitext(os.path.basename(glb))[0]
        dest = f"{MESH_PKG}/{cell}"
        if eal.does_directory_exist(dest) and state.get(cell) == ts[0].get("hash"):
            continue
        meshes = _import_glb(glb, dest)
        if not meshes:
            unreal.log_warning(f"{LOG} import failed {glb}")
            continue
        for t in ts:
            sm = _pick(meshes, t["mesh_name"])
            if sm:
                _setup_mesh(sm, mats, nanite=True, collision=False)
            cm = _pick(meshes, t.get("col_mesh", ""))
            if cm:
                _setup_mesh(cm, {}, nanite=False, collision=True)
            pm = _pick(meshes, t.get("proxy_mesh", ""))
            if pm:
                _setup_mesh(pm, {"proxy": mats.get("proxy")}, nanite=False, collision=False)
        eal.save_directory(dest, only_if_is_dirty=False, recursive=True)
        state[cell] = ts[0].get("hash")
        n += 1
        if n % 10 == 0:
            _log(f"imported {n} cells ...")
            with open(STATE, "w") as f:
                json.dump(state, f)
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w") as f:
        json.dump(state, f)
    _log(f"imported {n} changed cells of {len(by_glb)}")
    return n


def _materials_hash():
    import hashlib
    h = hashlib.sha1((COMMON + TAIL + json.dumps(K, sort_keys=True) + json.dumps(MATS, sort_keys=True)).encode())
    return h.hexdigest()[:16]


def build_assets(only=None):
    """Rebuild the materials only when their code changed (saves ~4 min of shader compiles per run)."""
    mh = _materials_hash()
    st = {}
    if os.path.exists(STATE):
        try:
            with open(STATE) as f:
                st = json.load(f)
        except Exception:
            st = {}
    have = all(unreal.EditorAssetLibrary.does_asset_exist(f"{MAT_PKG}/M_NZB_{n}") for n in MATS)
    if os.environ.get("NZB_SKIP_MATERIALS", "0") == "1" or (have and st.get("_materials") == mh):
        mats = load_materials()
        _log("materials unchanged; reusing")
    else:
        mats = build_materials()
        st["_materials"] = mh
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        with open(STATE, "w") as f:
            json.dump(st, f)
    import_tiles(mats, only)
    if os.path.exists(os.path.join(KIT_DIR, "kit.json")):
        _kit_paint_master()
        _kit_glass()
        import_kit()
    unreal.EditorAssetLibrary.save_directory("/Game/NZBuildings", only_if_is_dirty=True, recursive=True)


# ----------------------------------------------------------------------------------------- kit (authored parts)
KIT_DIR = os.path.join(REPO, "data", "assets", "buildings_kit")
KIT_PKG = "/Game/NZBuildings/Kit"

KIT_PAINT = r"""
float3 n0 = normalize(N);
Nrm = n0;
Rough = R;
Metal = M;
Spec = 0.5;
Emis = float3(0, 0, 0);
AO = 1.0;
return Tint.rgb;
"""


def _kit_paint_master():
    """Master for kit parts: tint, roughness and metallic as parameters (one instance per joinery colour)."""
    full = f"{MAT_PKG}/M_NZB_kit_paint"
    mat = unreal.EditorAssetLibrary.load_asset(full)
    if mat is None:
        mat = unreal.AssetToolsHelpers.get_asset_tools().create_asset("M_NZB_kit_paint", MAT_PKG, unreal.Material, unreal.MaterialFactoryNew())
    mel.delete_all_material_expressions(mat)
    mat.set_editor_property("used_with_nanite", True)
    mat.set_editor_property("used_with_instanced_static_meshes", True)
    tint = _expr(mat, unreal.MaterialExpressionVectorParameter, -600, -200, parameter_name="Tint", default_value=unreal.LinearColor(0.8, 0.8, 0.8, 1))
    r = _expr(mat, unreal.MaterialExpressionScalarParameter, -600, 0, parameter_name="Rough", default_value=0.35)
    m = _expr(mat, unreal.MaterialExpressionScalarParameter, -600, 100, parameter_name="Metal", default_value=0.2)
    mel.connect_material_property(tint, "", unreal.MaterialProperty.MP_BASE_COLOR)
    mel.connect_material_property(r, "", unreal.MaterialProperty.MP_ROUGHNESS)
    mel.connect_material_property(m, "", unreal.MaterialProperty.MP_METALLIC)
    if os.environ.get("NZ_NULL_RHI", "0") != "1":
        mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    return mat


def _kit_glass():
    """Kit glazing: the generator's interior shader with per-instance random room, blinds and lights."""
    code = COMMON.replace("float var = VA;", "float var = PR;") + K["glass"].replace("VC.r", "PR").replace("VC.g", "(step(0.55, frac(PR * 7.3)) * frac(PR * 13.1) * 0.8)").replace("VC.b", "(0.35 + 0.65 * frac(PR * 3.7))") + TAIL
    full = f"{MAT_PKG}/M_NZB_kit_glass"
    mat = unreal.EditorAssetLibrary.load_asset(full)
    if mat is None:
        mat = unreal.AssetToolsHelpers.get_asset_tools().create_asset("M_NZB_kit_glass", MAT_PKG, unreal.Material, unreal.MaterialFactoryNew())
    mel.delete_all_material_expressions(mat)
    mat.set_editor_property("tangent_space_normal", False)
    mat.set_editor_property("used_with_nanite", True)
    mat.set_editor_property("used_with_instanced_static_meshes", True)
    cust = _expr(mat, unreal.MaterialExpressionCustom, -200, 0)
    cust.set_editor_property("output_type", unreal.CustomMaterialOutputType.CMOT_FLOAT3)
    cust.set_editor_property("code", "#define NZB_WALL 0\n#define NZB_ROOF 0\n" + code)
    names = ["UV0", "UV1", "UV2", "UV3", "VC", "VA", "N", "CV", "InteriorEmissive", "PR"]
    cil = []
    for nm in names:
        ci = unreal.CustomInput()
        ci.set_editor_property("input_name", nm)
        cil.append(ci)
    cust.set_editor_property("inputs", cil)
    col = []
    for nm, ty in (("Nrm", unreal.CustomMaterialOutputType.CMOT_FLOAT3), ("Rough", unreal.CustomMaterialOutputType.CMOT_FLOAT1),
                   ("Metal", unreal.CustomMaterialOutputType.CMOT_FLOAT1), ("Spec", unreal.CustomMaterialOutputType.CMOT_FLOAT1),
                   ("Emis", unreal.CustomMaterialOutputType.CMOT_FLOAT3), ("AO", unreal.CustomMaterialOutputType.CMOT_FLOAT1)):
        co = unreal.CustomOutput()
        co.set_editor_property("output_name", nm)
        co.set_editor_property("output_type", ty)
        col.append(co)
    cust.set_editor_property("additional_outputs", col)
    y = -600
    for i in range(4):
        e = _expr(mat, unreal.MaterialExpressionTextureCoordinate, -700, y, coordinate_index=i)
        mel.connect_material_expressions(e, "", cust, f"UV{i}")
        y += 70
    vc = _expr(mat, unreal.MaterialExpressionVertexColor, -700, y)
    mel.connect_material_expressions(vc, "", cust, "VC")
    mel.connect_material_expressions(vc, "A", cust, "VA")
    mel.connect_material_expressions(_expr(mat, unreal.MaterialExpressionVertexNormalWS, -700, y + 70), "", cust, "N")
    mel.connect_material_expressions(_expr(mat, unreal.MaterialExpressionCameraVectorWS, -700, y + 140), "", cust, "CV")
    mel.connect_material_expressions(_expr(mat, unreal.MaterialExpressionScalarParameter, -700, y + 210, parameter_name="InteriorEmissive", default_value=0.6), "", cust, "InteriorEmissive")
    mel.connect_material_expressions(_expr(mat, unreal.MaterialExpressionPerInstanceRandom, -700, y + 280), "", cust, "PR")
    for pin, prop in (("", unreal.MaterialProperty.MP_BASE_COLOR), ("Nrm", unreal.MaterialProperty.MP_NORMAL), ("Rough", unreal.MaterialProperty.MP_ROUGHNESS),
                      ("Metal", unreal.MaterialProperty.MP_METALLIC), ("Spec", unreal.MaterialProperty.MP_SPECULAR), ("Emis", unreal.MaterialProperty.MP_EMISSIVE_COLOR)):
        mel.connect_material_property(cust, pin, prop)
    if os.environ.get("NZ_NULL_RHI", "0") != "1":
        mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    return mat


_mi_cache = {}


def _kit_mi(master, key, rgb, rough, metal):
    name = f"MI_NZB_kit_{key}"
    if name in _mi_cache:
        return _mi_cache[name]
    full = f"{MAT_PKG}/{name}"
    mi = unreal.EditorAssetLibrary.load_asset(full)
    if mi is None:
        mi = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, MAT_PKG, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    mi.set_editor_property("parent", master)
    unreal.MaterialEditingLibrary.set_material_instance_vector_parameter_value(mi, "Tint", unreal.LinearColor(rgb[0], rgb[1], rgb[2], 1))
    unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(mi, "Rough", rough)
    unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(mi, "Metal", metal)
    unreal.EditorAssetLibrary.save_loaded_asset(mi)
    _mi_cache[name] = mi
    return mi


def import_kit():
    kj = os.path.join(KIT_DIR, "kit.json")
    if not os.path.exists(kj):
        return {}
    with open(kj) as f:
        parts = json.load(f)["parts"]
    out = {}
    for name, info in parts.items():
        dest = f"{KIT_PKG}/{name}"
        if unreal.EditorAssetLibrary.does_directory_exist(dest):
            m = _cell_meshes(dest)
            if m:
                out[name] = next(iter(m.values()))
                continue
        m = _import_glb(info["file"], dest)
        if m:
            sm = next(iter(m.values()))
            unreal.EditorAssetLibrary.save_directory(dest, only_if_is_dirty=False, recursive=True)
            out[name] = sm
    _log(f"kit parts ready: {len(out)}")
    return out


def _kit_materials(sm, colour_key, rgb, glass):
    """Per-slot materials for one kit part in one joinery colour."""
    paint = unreal.EditorAssetLibrary.load_asset(f"{MAT_PKG}/M_NZB_kit_paint")
    mats = []
    for smat in sm.get_editor_property("static_materials"):
        slot = str(smat.material_slot_name)
        if "glass" in slot:
            mats.append(glass)
        elif "frame" in slot or "sill" in slot:
            mats.append(_kit_mi(paint, f"frame_{colour_key}", rgb, 0.35, 0.3 if colour_key != "white" else 0.1))
        elif "flash" in slot:
            mats.append(_kit_mi(paint, f"flash_{colour_key}", [min(1.0, c * 1.05) for c in rgb], 0.4, 0.3))
        elif "timber" in slot:
            mats.append(_kit_mi(paint, "timber_white", (0.86, 0.85, 0.81), 0.5, 0.0))
        elif "door" in slot:
            mats.append(_kit_mi(paint, f"door_{colour_key}", rgb, 0.45, 0.1))
        elif "metal" in slot:
            mats.append(_kit_mi(paint, "metal", (0.6, 0.6, 0.6), 0.3, 0.9))
        elif "appliance" in slot:
            mats.append(_kit_mi(paint, "appliance", (0.88, 0.88, 0.86), 0.4, 0.0))
        else:
            mats.append(_kit_mi(paint, "rubber", (0.03, 0.03, 0.03), 0.7, 0.0))
    return mats


def spawn_kit(tiles, parts):
    """Instanced kit parts per cell, grouped by (part, colour), through the streaming helper."""
    try:
        import nz_streaming as S
    except Exception:
        return 0
    glass = unreal.EditorAssetLibrary.load_asset(f"{MAT_PKG}/M_NZB_kit_glass")
    n = 0
    seen = set()
    for t in tiles:
        kp = t.get("kit_path")
        if not kp or kp in seen or not os.path.exists(kp):
            continue
        seen.add(kp)
        with open(kp) as f:
            pl = json.load(f)
        groups = {}
        for k in pl:
            groups.setdefault((k["part"], k["colour"], tuple(k["rgb"])), []).append(k)
        for (part, ck, rgb), ks in groups.items():
            sm = parts.get(part)
            if sm is None:
                continue
            xfs = [unreal.Transform(location=unreal.Vector(*k["loc"]), rotation=unreal.Rotator(roll=0.0, pitch=0.0, yaw=k["yaw"]), scale=unreal.Vector(1, 1, 1)) for k in ks]
            mats = _kit_materials(sm, f"{ck}_{'%02x%02x%02x' % tuple(int(c * 255) for c in rgb)}", rgb, glass)
            S.spawn_instances(sm, xfs, kind="building", name=f"Bld_Kit_{part}", materials=mats, collision=False, cast_shadow=True)
            n += len(xfs)
    _log(f"kit instances spawned: {n}")
    return n


# ----------------------------------------------------------------------------------------- level
def _find_sm(folder):
    if not unreal.EditorAssetLibrary.does_directory_exist(folder):
        return None
    for ap in unreal.EditorAssetLibrary.list_assets(folder, recursive=True):
        o = unreal.EditorAssetLibrary.load_asset(ap)
        if isinstance(o, unreal.StaticMesh):
            return o
    return None


_cell_cache = {}


def _cell_meshes(folder):
    if folder not in _cell_cache:
        out = {}
        if unreal.EditorAssetLibrary.does_directory_exist(folder):
            for ap in unreal.EditorAssetLibrary.list_assets(folder, recursive=True):
                o = unreal.EditorAssetLibrary.load_asset(ap)
                if isinstance(o, unreal.StaticMesh):
                    out[o.get_name()] = o
        _cell_cache[folder] = out
    return _cell_cache[folder]


def _streaming_live():
    """The streaming helper's spawners need the C++ UNZStreamingLibrary (NZ_STREAMING.md)."""
    try:
        import nz_streaming  # noqa: F401
        return hasattr(unreal, "NZStreamingLibrary")
    except Exception:
        return False


def spawn(world_ctx=None):
    """Spawn every building cell mesh (kind 'building', one actor per mesh, each inside one 200 m Main cell) and its
    hidden collision proxy (kind 'prop').  Returns building points for foliage exclusion (empty if nothing spawned).
    Uses nz_streaming when its C++ library is live; otherwise plain static mesh actors (interim, pre-World-Partition)."""
    path = os.path.join(NZDATA, "buildings_tiles.json")
    if not os.path.exists(path):
        return []
    with open(path) as f:
        tiles = [t for t in json.load(f) if "glb_path" in t]
    live = _streaming_live()
    S = None
    if live:
        import nz_streaming as S
    actor_sys = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    n = 0
    for t in tiles:
        name = t["mesh_name"]
        cell = os.path.splitext(os.path.basename(t["glb_path"]))[0]
        meshes = _cell_meshes(f"{MESH_PKG}/{cell}")
        sm = _pick(meshes, name)
        if sm is None:
            continue
        smc = _pick(meshes, t.get("col_mesh", "-"))
        ox, oy, oz = t["origin_cm"]
        xf = unreal.Transform(location=unreal.Vector(ox, oy, oz), rotation=unreal.Rotator(0, 0, 0), scale=unreal.Vector(1, 1, 1))
        label = "Bld_Big" if t.get("single_building") else "Bld_Tile"
        if live:
            a = S.spawn_static_mesh(sm, xf, kind="building", name=f"{label}_{name.split('_b')[-1]}" if t.get("single_building") else label,
                                    collision=False, cast_shadow=True)
            if smc is not None:
                c = S.spawn_static_mesh(smc, xf, kind="prop", name=label + "_Col", collision=True, cast_shadow=False)
                cc = c.static_mesh_component
                cc.set_editor_property("hidden_in_game", True)
                cc.set_visibility(False)
                cc.set_collision_profile_name("BlockAll")
            n += 1 if a else 0
            continue
        a = actor_sys.spawn_actor_from_object(sm, unreal.Vector(ox, oy, oz), unreal.Rotator(0, 0, 0))
        if a:
            a.set_actor_label(f"NZB_{name}")
            comp = a.static_mesh_component
            comp.set_editor_property("mobility", unreal.ComponentMobility.STATIC)
            comp.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
            comp.set_editor_property("cast_shadow", True)
            n += 1
        if smc is not None:
            c = actor_sys.spawn_actor_from_object(smc, unreal.Vector(ox, oy, oz), unreal.Rotator(0, 0, 0))
            if c:
                c.set_actor_label(f"NZB_{name}_col")
                cc = c.static_mesh_component
                cc.set_editor_property("mobility", unreal.ComponentMobility.STATIC)
                cc.set_editor_property("hidden_in_game", True)
                cc.set_editor_property("cast_shadow", False)
                cc.set_visibility(False)
                cc.set_collision_profile_name("BlockAll")
                cc.set_collision_enabled(unreal.CollisionEnabled.QUERY_AND_PHYSICS)
    if live and n:
        try:
            parts = {}
            kj = os.path.join(KIT_DIR, "kit.json")
            if os.path.exists(kj):
                with open(kj) as f:
                    for name in json.load(f)["parts"]:
                        m = _cell_meshes(f"{KIT_PKG}/{name}")
                        if m:
                            parts[name] = next(iter(m.values()))
            spawn_kit(tiles, parts)
        except Exception as ex:
            unreal.log_warning(f"{LOG} kit spawn failed: {ex}")
    _log(f"spawned {n} building meshes ({sum(t.get('building_count', 0) for t in tiles):,} real buildings), streaming helper={'yes' if live else 'no (interim)'}")
    pts = []
    if n == 0:
        return pts
    ex = os.path.join(NZDATA, "buildings_excl.json")
    if os.path.exists(ex):
        with open(ex) as f:
            for x, y, z in json.load(f):
                pts.append(unreal.Vector(x, y, z))
    return pts


if __name__ == "__main__":
    build_assets()
