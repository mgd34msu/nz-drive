"""NZ-Drive roads: one road surface material for every carriageway, apron and roundabout,
kerb / footpath / berm cross-section, Kawarau-style bridge set and roadside hardware.

Hooks (setup_nz_world.py):
    phase "roads":  nz_roads.build_assets()              -> materials, textures, meshes
    level phase:    a = nz_roads.load_assets()
                    nz_roads.configure_road_actor(actor, road_record, a)   (before build_road_from_points)
                    a["surface"] is also the material for the junction-apron HISM.
"""
import json
import os

import unreal

import nz_road_xsection as xsec

PROJECT_DIR = unreal.Paths.project_dir()
REPO_ROOT = os.path.abspath(os.path.join(PROJECT_DIR, "..", ".."))
TEX_PH = os.path.join(REPO_ROOT, "data", "assets", "polyhaven_roads")
TEX_2K = os.path.join(REPO_ROOT, "data", "assets", "textures_2k")
MESH_DIR = os.path.join(REPO_ROOT, "data", "assets", "aaa_generated", "meshes")
MAT_PKG = "/Game/Roads55/Materials"
TEX_PKG = "/Game/Roads55/Textures"
MESH_PKG = "/Game/Roads55/Meshes"

SEAL_VARIANTS_CM = (260, 300, 340, 380, 420, 460, 500, 560)
KERB_BERMS = (0, 90, 180)
KERB_PATHS = (0, 150, 180, 240)

mel = unreal.MaterialEditingLibrary


def _log(msg):
    unreal.log(f"[NZRoads55] {msg}")


# ---------------------------------------------------------------------------------------------
# asset helpers
# ---------------------------------------------------------------------------------------------
def _import_texture(src, name, kind="color"):
    full = f"{TEX_PKG}/{name}"
    if unreal.EditorAssetLibrary.does_asset_exist(full):
        tex = unreal.EditorAssetLibrary.load_asset(full)
    else:
        if not os.path.exists(src):
            unreal.log_warning(f"[NZRoads55] missing texture {src}")
            return None
        task = unreal.AssetImportTask()
        task.filename = src
        task.destination_path = TEX_PKG
        task.destination_name = name
        task.replace_existing = True
        task.automated = True
        task.save = True
        unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
        tex = unreal.EditorAssetLibrary.load_asset(full)
    if isinstance(tex, unreal.Texture2D):
        if kind == "normal":
            tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
            tex.set_editor_property("srgb", False)
        elif kind == "linear":
            tex.set_editor_property("srgb", False)
        tex.set_editor_property("filter", unreal.TextureFilter.TF_TRILINEAR)
        unreal.EditorAssetLibrary.save_loaded_asset(tex)
    return tex


def _import_mesh(obj_name, dest_name=None, collision=False):
    src = os.path.join(MESH_DIR, f"{obj_name}.obj")
    dest_name = dest_name or obj_name
    full = f"{MESH_PKG}/{dest_name}"
    if not os.path.exists(src):
        unreal.log_warning(f"[NZRoads55] missing mesh {src}")
        return None
    if unreal.EditorAssetLibrary.does_asset_exist(full):
        unreal.EditorAssetLibrary.delete_asset(full)
    task = unreal.AssetImportTask()
    task.filename = src
    task.destination_path = MESH_PKG
    task.destination_name = dest_name
    task.replace_existing = True
    task.automated = True
    task.save = True
    opts = unreal.FbxImportUI()
    opts.import_mesh = True
    opts.import_materials = False
    opts.import_textures = False
    opts.import_as_skeletal = False
    opts.static_mesh_import_data.combine_meshes = True
    opts.static_mesh_import_data.auto_generate_collision = False
    opts.static_mesh_import_data.convert_scene = False
    task.options = opts
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    sm = unreal.EditorAssetLibrary.load_asset(full)
    if isinstance(sm, unreal.StaticMesh):
        sub = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
        try:
            ns = sub.get_nanite_settings(sm)
            ns.set_editor_property("enabled", False)
            sub.set_nanite_settings(sm, ns, apply_changes=True)
        except Exception:
            pass
        try:
            sub.remove_collisions(sm)
        except Exception:
            pass
        if collision:
            try:
                bs = sm.get_editor_property("body_setup")
                if bs:
                    bs.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
            except Exception:
                pass
        unreal.EditorAssetLibrary.save_loaded_asset(sm)
    return sm


def _new_material(name):
    full = f"{MAT_PKG}/{name}"
    mat = unreal.EditorAssetLibrary.load_asset(full)
    if mat is None:
        mat = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, MAT_PKG, unreal.Material, unreal.MaterialFactoryNew())
    mel.delete_all_material_expressions(mat)
    return mat


# ---------------------------------------------------------------------------------------------
# Distant-road bias against landscape LOD (fallback if the Nanite landscape is not used). Switchable at runtime and
# OFF by default: MPC_NZ_RoadLOD.RoadLodBiasMode  0 = off, 1 = depth form (vertices move along the view ray towards the
# camera: screen position unchanged, so no floating roads and no gaps at bridges/kerbs; only depth order changes),
# 2 = vertical lift clamp((d - 120 m) x 0.012, 0, 2.5 m). Mode 1 moves a vertex by lift / sin(view elevation),
# capped at 60 m and a quarter of the distance, so a road can show through at most a thin ridge that is nearer than that.
# ---------------------------------------------------------------------------------------------
LOD_MPC = "/Game/NZRoads55/MPC_NZ_RoadLOD"
LOD_BIAS_CODE = r"""
float3 v = Cam - WP;
float dist = length(v);
float lift = clamp((dist - 12000.0) * 0.012, 0.0, 250.0);
if (Mode < 0.5 || lift <= 0.0) return float3(0, 0, 0);
if (Mode < 1.5)
{
    float sinE = max(abs(v.z) / max(dist, 1.0), 0.04);
    float shift = min(lift / sinE, min(6000.0, 0.25 * dist));
    return v / max(dist, 1.0) * shift;
}
return float3(0, 0, lift);
"""


def _lod_mpc():
    mpc = unreal.EditorAssetLibrary.load_asset(LOD_MPC)
    if mpc is None:
        pkg, nm = LOD_MPC.rsplit("/", 1)
        mpc = unreal.AssetToolsHelpers.get_asset_tools().create_asset(nm, pkg, unreal.MaterialParameterCollection,
                                                                      unreal.MaterialParameterCollectionFactoryNew())
    sps = list(mpc.get_editor_property("scalar_parameters"))
    if not any(str(p.get_editor_property("parameter_name")) == "RoadLodBiasMode" for p in sps):
        p = unreal.CollectionScalarParameter()
        p.set_editor_property("parameter_name", "RoadLodBiasMode")
        p.set_editor_property("default_value", float(os.environ.get("NZ_ROAD_LOD_BIAS", "0")))
        sps.append(p)
        mpc.set_editor_property("scalar_parameters", sps)
        unreal.EditorAssetLibrary.save_loaded_asset(mpc)
    return mpc


def set_lod_bias_default(mode):
    """Set MPC_NZ_RoadLOD.RoadLodBiasMode's default (0 off, 1 depth form, 2 vertical lift) and save; no material
    recompile is needed. At runtime: UKismetMaterialLibrary::SetScalarParameterValue(MPC, RoadLodBiasMode, mode)."""
    mpc = _lod_mpc()
    sps = list(mpc.get_editor_property("scalar_parameters"))
    for p in sps:
        if str(p.get_editor_property("parameter_name")) == "RoadLodBiasMode":
            p.set_editor_property("default_value", float(mode))
    mpc.set_editor_property("scalar_parameters", sps)
    unreal.EditorAssetLibrary.save_loaded_asset(mpc)
    unreal.log(f"[NZRoads55] MPC_NZ_RoadLOD.RoadLodBiasMode default = {mode}")


def _add_lod_bias(mat):
    """WPO = LOD_BIAS_CODE(camera, world position, MPC mode)."""
    try:
        mpc = _lod_mpc()
        cust = _expr(mat, unreal.MaterialExpressionCustom, 0, 900)
        cust.set_editor_property("description", "road LOD bias")
        cust.set_editor_property("output_type", unreal.CustomMaterialOutputType.CMOT_FLOAT3)
        cust.set_editor_property("code", LOD_BIAS_CODE)
        ins = []
        for nm in ("Cam", "WP", "Mode"):
            ci = unreal.CustomInput()
            ci.set_editor_property("input_name", nm)
            ins.append(ci)
        cust.set_editor_property("inputs", ins)
        cam = _expr(mat, unreal.MaterialExpressionCameraPositionWS, -600, 900)
        wp = _expr(mat, unreal.MaterialExpressionWorldPosition, -600, 970)
        wp.set_editor_property("world_position_shader_offset", unreal.WorldPositionIncludedOffsets.WPT_EXCLUDE_ALL_SHADER_OFFSETS)
        cp = _expr(mat, unreal.MaterialExpressionCollectionParameter, -600, 1040)
        cp.set_editor_property("collection", mpc)
        cp.set_editor_property("parameter_name", "RoadLodBiasMode")
        ok = mel.connect_material_expressions(cam, "", cust, "Cam") and mel.connect_material_expressions(wp, "", cust, "WP") \
            and mel.connect_material_expressions(cp, "", cust, "Mode") \
            and mel.connect_material_property(cust, "", unreal.MaterialProperty.MP_WORLD_POSITION_OFFSET)
        if not ok:
            unreal.log_warning(f"[NZRoads55] {mat.get_name()}: LOD bias not connected")
    except Exception as e:
        unreal.log_warning(f"[NZRoads55] {mat.get_name()}: LOD bias failed ({e})")


def _save_material(mat):
    if os.environ.get("NZ_NULL_RHI", "0") != "1":
        mel.recompile_material(mat)
    else:
        try:
            mat.post_edit_change()
        except Exception:
            pass
    unreal.EditorAssetLibrary.save_loaded_asset(mat)


def _expr(mat, cls, x, y, **props):
    e = mel.create_material_expression(mat, cls, x, y)
    for k, v in props.items():
        e.set_editor_property(k, v)
    return e


def _custom_material(name, code, preamble, inputs, outputs, *, masked=False, two_sided=False, world_normal=True,
                     metallic=None, spline=True, instanced=True, nanite=False, lod_bias=False):
    """inputs: list of (pin_name, kind, arg). kind: 'uv','wpa','wpc','vn','pd','cpd'(index),'param'(name,default),
    'tex'(texture, sampler_type). outputs: list of (pin, type, material_property)."""
    mat = _new_material(name)
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED if masked else unreal.BlendMode.BLEND_OPAQUE)
    if masked:
        mat.set_editor_property("opacity_mask_clip_value", 0.5)
    mat.set_editor_property("two_sided", two_sided)
    mat.set_editor_property("tangent_space_normal", not world_normal)
    mat.set_editor_property("used_with_spline_meshes", spline)
    mat.set_editor_property("used_with_instanced_static_meshes", instanced)
    if nanite:
        mat.set_editor_property("used_with_nanite", True)

    cust = _expr(mat, unreal.MaterialExpressionCustom, 0, 0)
    cust.set_editor_property("description", name)
    cust.set_editor_property("output_type", unreal.CustomMaterialOutputType.CMOT_FLOAT3)
    cust.set_editor_property("code", code)
    try:
        cust.set_editor_property("preamble", preamble)
    except Exception:
        # older engines: inline the helpers via a define-free include is not available; prepend to code
        cust.set_editor_property("code", code)
    ci_list = []
    for pin, kind, arg in inputs:
        ci = unreal.CustomInput()
        ci.set_editor_property("input_name", pin)
        ci_list.append(ci)
    cust.set_editor_property("inputs", ci_list)
    co_list = []
    for pin, typ, _prop in outputs[1:]:
        co = unreal.CustomOutput()
        co.set_editor_property("output_name", pin)
        co.set_editor_property("output_type", typ)
        co_list.append(co)
    cust.set_editor_property("additional_outputs", co_list)

    y = -1200
    for pin, kind, arg in inputs:
        if kind == "uv":
            e = _expr(mat, unreal.MaterialExpressionTextureCoordinate, -600, y)
        elif kind == "wpa":
            e = _expr(mat, unreal.MaterialExpressionWorldPosition, -600, y)
        elif kind == "wpc":
            e = _expr(mat, unreal.MaterialExpressionWorldPosition, -600, y)
            e.set_editor_property("world_position_shader_offset", unreal.WorldPositionIncludedOffsets.WPT_CAMERA_RELATIVE)
        elif kind == "uvch":
            e = _expr(mat, unreal.MaterialExpressionTextureCoordinate, -600, y)
            e.set_editor_property("coordinate_index", int(arg))
        elif kind == "vn":
            e = _expr(mat, unreal.MaterialExpressionVertexNormalWS, -600, y)
        elif kind == "pd":
            e = _expr(mat, unreal.MaterialExpressionPixelDepth, -600, y)
        elif kind == "cpd":
            e = _expr(mat, unreal.MaterialExpressionScalarParameter, -600, y)
            e.set_editor_property("parameter_name", f"CPD{arg}")
            e.set_editor_property("default_value", 0.0)
            e.set_editor_property("use_custom_primitive_data", True)
            e.set_editor_property("primitive_data_index", int(arg))
        elif kind == "param":
            e = _expr(mat, unreal.MaterialExpressionScalarParameter, -600, y)
            e.set_editor_property("parameter_name", arg[0])
            e.set_editor_property("default_value", float(arg[1]))
        elif kind == "tex":
            e = _expr(mat, unreal.MaterialExpressionTextureObject, -600, y)
            e.set_editor_property("texture", arg[0])
            e.set_editor_property("sampler_type", arg[1])
        else:
            raise ValueError(kind)
        ok = mel.connect_material_expressions(e, "", cust, pin)
        if not ok:
            unreal.log_warning(f"[NZRoads55] {name}: failed to connect input {pin}")
        y += 70

    first = True
    for pin, typ, prop in outputs:
        out_pin = "return" if first and len(outputs) > 1 else (pin if not first else "")
        ok = mel.connect_material_property(cust, out_pin, prop)
        if not ok:
            unreal.log_warning(f"[NZRoads55] {name}: failed to connect output {out_pin}")
        first = False
    if lod_bias:
        _add_lod_bias(mat)
    if metallic is not None:
        m = _expr(mat, unreal.MaterialExpressionConstant, 300, 600)
        m.set_editor_property("r", float(metallic))
        mel.connect_material_property(m, "", unreal.MaterialProperty.MP_METALLIC)
    _save_material(mat)
    return mat


SAMP_COLOR = unreal.MaterialSamplerType.SAMPLERTYPE_COLOR
SAMP_LINEAR = unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR
SAMP_NORMAL = unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL
F1 = unreal.CustomMaterialOutputType.CMOT_FLOAT1
F3 = unreal.CustomMaterialOutputType.CMOT_FLOAT3
MP = unreal.MaterialProperty

# ---------------------------------------------------------------------------------------------
# HLSL
# ---------------------------------------------------------------------------------------------
PREAMBLE = r"""
float nz55_h11(float p) { p = frac(p * 0.1031); p *= p + 33.33; p *= p + p; return frac(p); }
float nz55_h21(float2 p) { float3 p3 = frac(float3(p.xyx) * 0.1031); p3 += dot(p3, p3.yzx + 33.33); return frac((p3.x + p3.y) * p3.z); }
float nz55_vn(float2 p)
{
    float2 i = floor(p); float2 f = frac(p); float2 u = f * f * (3.0 - 2.0 * f);
    float a = nz55_h21(i), b = nz55_h21(i + float2(1, 0)), c = nz55_h21(i + float2(0, 1)), d = nz55_h21(i + float2(1, 1));
    return lerp(lerp(a, b, u.x), lerp(c, d, u.x), u.y);
}
float nz55_fbm(float2 p, int oct)
{
    float s = 0.0, a = 0.5, n = 0.0;
    for (int k = 0; k < oct; k++) { s += a * nz55_vn(p); n += a; p = float2(p.x * 1.6 - p.y * 1.2, p.x * 1.2 + p.y * 1.6) + 7.13; a *= 0.5; }
    return s / n;
}
float nz55_line(float d, float hw, float fw)
{
    fw = max(fw, 1e-4);
    return saturate((hw + 0.5 * fw - d) / fw) * saturate(2.0 * hw / fw + 0.15);
}
float3 nz55_unpackN(float4 t) { float2 xy = t.xy * 2.0 - 1.0; return float3(xy, sqrt(saturate(1.0 - dot(xy, xy)))); }
float3 nz55_worldN(float3 vn, float2 dn)
{
    float3 N = normalize(vn);
    float3 T = normalize(cross(float3(0, 1, 0), N) + float3(1e-5, 0, 0));
    float3 B = cross(N, T);
    return normalize(N + T * dn.x + B * dn.y);
}
"""

ROAD_CODE = r"""
float S0 = C0, SLen = max(C1, 0.01), MW = C2, SealHW = C3, Cls = saturate(C4), CMode = C5, NoPass = C6, EdgeOff = C7;
float ShF = C8, Seed = C9, J0 = C10, J1 = C11, Lanes = max(C12, 1.0), Rrpm = C13, KindB = C14, RoadLen = C15;
bool apron = (MW < 0.5);
float ring = (fmod(KindB, 2.0) >= 1.0) ? 1.0 : 0.0;
float bridge = fmod(floor(KindB / 2.0), 2.0);
float acs = fmod(floor(KindB / 4.0), 2.0);
float urbanK = fmod(floor(KindB / 16.0), 2.0);

float3 P = WPA * 0.01;
float2 wp = P.xy;
float S = S0 + UV.x * SLen;
float Lr = (UV.y - 0.5) * MW;

// which way V runs relative to the travel direction (screen-space gradients of U and V on the surface)
float3 dPx = ddx(WPC), dPy = ddy(WPC);
float2 dUx = ddx(UV), dUy = ddy(UV);
float a11 = dot(dPx, dPx), a12 = dot(dPx, dPy), a22 = dot(dPy, dPy);
float idet = 1.0 / max(a11 * a22 - a12 * a12, 1e-12);
float2 cu = float2(a22 * dUx.x - a12 * dUy.x, a11 * dUy.x - a12 * dUx.x) * idet;
float2 cv = float2(a22 * dUx.y - a12 * dUy.y, a11 * dUy.y - a12 * dUx.y) * idet;
float3 gU = dPx * cu.x + dPy * cu.y;
float3 gV = dPx * cv.x + dPy * cv.y;
float3 rgt = cross(float3(0, 0, 1), normalize(gU + float3(1e-7, 0, 0)));
float side = (dot(gV, rgt) > 0.0) ? -1.0 : 1.0;
float L = Lr * side;               // + = left of travel (NZ traffic keeps left)
float aL = abs(L);
float sL = (L >= 0.0) ? 1.0 : -1.0;
float JD = apron ? 0.0 : lerp(J0, J1, UV.x);
float fwL = max(fwidth(L), 1e-4);
float fwS = max(fwidth(S), 1e-4);
float farf = saturate((PD * 0.01 - 25.0) / 140.0);
float carHW = (EdgeOff > 0.1) ? EdgeOff : max(SealHW - 0.3, 1.0);

// ---------------- textures (all sampled unconditionally) ----------------
float2 uvA = wp / 2.2;
float2 uvB = float2(wp.x * 0.8253 - wp.y * 0.5646, wp.x * 0.5646 + wp.y * 0.8253) / 2.93 + float2(0.37, 0.61);
float nb = smoothstep(0.3, 0.7, nz55_vn(wp / 7.0 + 11.0));
float3 chip = lerp(Texture2DSample(TChipD, TChipDSampler, uvA).rgb, Texture2DSample(TChipD, TChipDSampler, uvB).rgb, nb) / float3(0.0519, 0.0456, 0.0376);
float chipLum = dot(chip, float3(0.3, 0.59, 0.11));
chip = lerp(chipLum.xxx, chip, 0.35);
float3 acT = Texture2DSample(TAcD, TAcDSampler, uvA * 1.05).rgb / float3(0.0592, 0.0612, 0.0618);
float2 uvG = wp / 2.4;
float3 gravT = Texture2DSample(TGrvD, TGrvDSampler, uvG).rgb;
float gravL = dot(gravT, float3(0.3, 0.59, 0.11)) / 0.115;
float3 nA = nz55_unpackN(Texture2DSample(TChipN, TChipNSampler, uvA));
float3 nBt = nz55_unpackN(Texture2DSample(TChipN, TChipNSampler, uvB));
float3 nG = nz55_unpackN(Texture2DSample(TGrvN, TGrvNSampler, uvG));
float rTex = Texture2DSample(TChipR, TChipRSampler, uvA).r;

// ---------------- reseal sections (along the road; faded to a network tone near junctions) ----------------
float baseAge = saturate(0.45 + (nz55_fbm(wp / 220.0 + 3.1, 2) - 0.5) * 0.7);
float k50 = floor(S / 50.0);
float jitK = nz55_h11(k50 * 1.37 + Seed * 91.7) * 35.0 + L * (nz55_h11(k50 * 7.11 + Seed * 3.3) - 0.5) * 0.16;
float kk = (S >= k50 * 50.0 + jitK) ? k50 : k50 - 1.0;
float pAct = lerp(0.28, 0.5, Cls);
float sec = kk - 9.0;
[loop] for (int j = 0; j < 9; j++) { float c = kk - j; if (nz55_h11(c * 3.71 + Seed * 17.3) < pAct) { sec = c; break; } }
float secB = sec * 50.0 + nz55_h11(sec * 1.37 + Seed * 91.7) * 35.0 + L * (nz55_h11(sec * 7.11 + Seed * 3.3) - 0.5) * 0.16;
float secAge = nz55_h11(sec * 5.31 + Seed * 7.9);
secAge = lerp(secAge * 0.7, 0.2 + secAge * 0.8, Cls);
float secW = apron ? 0.0 : smoothstep(14.0, 40.0, JD) * (1.0 - ring);
float age = lerp(baseAge, secAge, secW);
float dJ = S - secB;
float jointBand = secW * step(0.0, dJ) * (1.0 - smoothstep(0.10, 0.22, dJ)) * step(S, RoadLen - 1.0);

// ---------------- base seal colour ----------------
float3 tone = lerp(float3(0.068, 0.070, 0.074), float3(0.165, 0.168, 0.171), smoothstep(0.0, 1.0, age));   // kept clearly below concrete (~0.38)   // STYLE_GUIDE 2.2: pale neutral-cool chip seal
float3 sealCol = tone * lerp(float3(1, 1, 1), chip, lerp(0.75, 0.95, age));
float3 acTone = lerp(float3(0.042, 0.044, 0.047), float3(0.088, 0.090, 0.093), age);   // town asphalt: darker than chip seal
float3 acCol = acTone * lerp(float3(1, 1, 1), acT, 0.9);
float3 col = lerp(sealCol, acCol, acs);
float m1 = nz55_fbm(wp / 31.0, 3);
float m2 = nz55_vn(wp / 3.7 + 5.0);
col *= (0.93 + 0.14 * m1) * (0.97 + 0.06 * m2);
col *= 1.0 - 0.12 * jointBand;

// ---------------- wheel paths, oil line ----------------
float traffic = lerp(1.0, 0.4, Cls);
float Lw = L + (nz55_vn(float2(S / 38.0, Seed * 13.0)) - 0.5) * 0.35;
float dl;
if (CMode > 0.5 && CMode < 1.5) { float lw = min(3.6, carHW); dl = abs(abs(Lw) - lw * 0.5); }
else { float nl = (ring > 0.5) ? 1.0 : Lanes; float lw = 2.0 * carHW / nl; float xx = Lw + carHW; dl = abs(frac(xx / lw) - 0.5) * lw; }
float wq1 = (dl - 0.86) / 0.30; float wpk = exp(-wq1 * wq1);
float wq2 = (dl - 0.86) / 0.15; float wpc = exp(-wq2 * wq2);
float oil = exp(-(dl / 0.25) * (dl / 0.25)) * smoothstep(0.35, 0.75, nz55_fbm(float2(S * 0.9, L * 3.0) + Seed * 31.0, 2));
float laneFeat = apron ? 0.0 : smoothstep(6.0, 18.0, JD) * step(aL, SealHW);
float flush = laneFeat * traffic * smoothstep(0.15, 0.85, age);
col *= 1.0 - 0.16 * wpk * flush - 0.06 * wpc * laneFeat * traffic;
col *= 1.0 - 0.12 * oil * laneFeat * traffic;

// ---------------- tyre marks and grime at junctions and roundabouts ----------------
float jz = apron ? 1.0 : saturate(1.0 - (JD - 5.0) / 25.0);
jz = max(jz, ring * 0.8);
float tmN = apron ? nz55_fbm(float2(wp.x * 1.3 + wp.y * 0.4, wp.y * 0.25 - wp.x * 0.1) * float2(0.9, 3.0) + 2.0, 3)
                  : nz55_fbm(float2(S * 0.3, L * 4.5) + Seed * 5.0, 3);
float tm = smoothstep(0.55, 0.82, tmN) * jz;
col *= 1.0 - 0.22 * tm;
col *= 1.0 - 0.05 * jz * smoothstep(0.4, 0.8, nz55_vn(wp / 1.7));

// ---------------- patch repairs ----------------
float patch = 0.0, patchType = 0.0, patchEdge = 0.0;
float patchOK = apron ? 0.0 : smoothstep(5.0, 12.0, JD);
[unroll] for (int q = 0; q < 2; q++)
{
    float pc = floor(S / 16.0) - q;
    float h0 = nz55_h11(pc * 2.17 + Seed * 41.3);
    float pP = lerp(0.03, 0.16, Cls) * lerp(0.6, 1.2, age);
    float h1 = nz55_h11(pc * 3.91 + Seed * 7.7), h2 = nz55_h11(pc * 5.13 + Seed * 2.9), h3 = nz55_h11(pc * 8.37 + Seed * 1.3), h4 = nz55_h11(pc * 1.79 + Seed * 9.1);
    float plen = 1.2 + h2 * 3.5;
    float psc = pc * 16.0 + 1.0 + h1 * 12.0;
    float lane = (CMode > 0.5 && CMode < 1.5) ? ((h4 < 0.5) ? -1.0 : 1.0) : 0.0;
    float lcen = lane * min(3.6, carHW) * 0.5 + (h3 - 0.5) * 1.6;
    float pwid = 0.8 + h3 * 1.2;
    if (h4 > 0.82) { lcen = ((h4 > 0.91) ? 1.0 : -1.0) * (carHW - 0.35); pwid = 0.8 + h2 * 0.8; }
    float e = (nz55_vn(float2(S, L) * 3.0 + pc) - 0.5) * 0.08;
    float dd = max(abs(S - psc) / (plen * 0.5), abs(L - lcen) / (pwid * 0.5)) + e;
    float inside = (1.0 - smoothstep(0.985, 1.0, dd)) * step(h0, pP) * patchOK;
    float rim = (1.0 - smoothstep(0.0, 0.05 / (pwid * 0.5), abs(dd - 1.0))) * step(0.5, h1) * step(h0, pP) * patchOK;
    if (inside > patch) { patchType = h2; }
    patch = max(patch, inside);
    patchEdge = max(patchEdge, rim);
}
float3 patchAC = sealCol * 0.86 * lerp(float3(1, 1, 1), acT, 0.5);
float3 patchChip = sealCol * lerp(0.88, 1.10, frac(patchType * 7.3));
col = lerp(col, (patchType < 0.45) ? patchAC : patchChip, patch);
col = lerp(col, col * 0.6, patchEdge * 0.5 * (1.0 - farf));

// ---------------- crack sealing ----------------
float crackZone = apron ? smoothstep(0.55, 0.8, nz55_vn(wp / 30.0)) * 0.6
                        : smoothstep(0.5, 0.8, nz55_vn(float2(S / 55.0, Seed * 3.0 + 1.7))) * smoothstep(0.3, 0.9, age) * lerp(0.4, 1.0, Cls);
float2 cq = apron ? wp * 0.5 : float2(S * 0.35, L * 1.1);
float cn = nz55_fbm(cq + Seed * 13.0, 3);
float crack = nz55_line(abs(cn - 0.5), 0.006, max(fwidth(cn), 1e-4)) * crackZone * 0.6;
float cjoint = (CMode > 0.5 && CMode < 1.5) ? nz55_line(abs(L - 0.22 - (nz55_vn(float2(S * 0.5, 3.0)) - 0.5) * 0.12), 0.025, fwL) * crackZone * laneFeat : 0.0;
float sealant = max(crack, cjoint) * (1.0 - farf * 0.7) * step(aL, SealHW);
col = lerp(col, col * 0.55, sealant * 0.8);

// ---------------- seal edge, gravel shoulder, grass encroachment, outer mask ----------------
float opac = 1.0, shoulderMask = 0.0, grassMix = 0.0;
if (!apron)
{
    float eb = lerp(0.01, 0.12, Cls) * lerp(0.6, 1.2, age);
    float en = nz55_fbm(float2(S / 2.7, sL * 5.3 + Seed * 11.0), 3) - 0.5;
    float bite = smoothstep(0.72, 0.95, nz55_vn(float2(S / 1.4, sL * 7.7 + Seed * 3.0))) * eb * 1.5;
    float sealEdge = (ShF > 0.5) ? (SealHW + en * 0.05 - bite) : SealHW;
    float inSeal = saturate((sealEdge - aL) / fwL + 0.5);
    float shW = lerp(0.35, 1.45, nz55_vn(float2(S / 23.0, sL * 3.7 + Seed * 5.0)));
    float jag = (nz55_fbm(wp * 2.2 + 9.0, 3) - 0.5) * 0.35 + (nz55_vn(wp * 0.6) - 0.5) * 0.3;
    float outer = max(SealHW + shW + jag, sealEdge + 0.25);
    opac = (ShF > 0.5) ? step(aL, outer) : step(aL, SealHW + 0.02);
    shoulderMask = 1.0 - inSeal;
    grassMix = (ShF > 0.5) ? smoothstep(outer - 1.0, outer - 0.05, aL) * smoothstep(0.3, 0.6, nz55_fbm(wp * 1.4 + 2.0, 2)) * step(sealEdge + 0.15, aL) : 0.0;
    float nearEdge = (1.0 - smoothstep(0.0, 0.5, sealEdge - aL)) * inSeal * step(0.5, ShF);
    col = lerp(col, col * 1.12 + float3(0.006, 0.005, 0.004), nearEdge * 0.4);
}
else
{
    float rUV = length(UV - 0.5) * 2.0;
    opac = step(rUV, 0.96 + (nz55_fbm(wp * 2.2 + 9.0, 3) - 0.5) * 0.10);
}
float3 gravCol = float3(0.235, 0.228, 0.215) * lerp(1.0, gravL, 0.7) * (0.9 + 0.2 * m1);
float3 grassCol = lerp(float3(0.040, 0.056, 0.020), float3(0.10, 0.088, 0.050), nz55_vn(wp * 0.9));
gravCol = lerp(gravCol, grassCol, grassMix);
col = lerp(col, gravCol, shoulderMask);

// ---------------- pavement markings (Waka Kotahi TCD manual Part 5) ----------------
float paintAge = saturate(nz55_h11(floor(S / 350.0) * 1.9 + Seed * 23.0) * lerp(0.5, 1.0, Cls) + age * 0.25);
float mfade = apron ? 0.0 : smoothstep(SealHW + 1.0, SealHW + 4.5, JD) * (1.0 - ring);
float phase = Seed * 10.0;
float cyc = frac((S + phase) / 10.0) * 10.0;
float dash = nz55_line(abs(cyc - 1.5), 1.5, fwS);            // 3 m stripe, 7 m gap
float npF = (fmod(NoPass, 2.0) >= 1.0) ? 1.0 : 0.0;           // no passing for traffic travelling along the spline (left lane)
float npB = (NoPass >= 2.0) ? 1.0 : 0.0;
float white = 0.0, yellow = 0.0;
if (CMode > 0.5 && CMode < 1.5)
{
    if (npF > 0.5 && npB > 0.5)
    {
        yellow = max(nz55_line(abs(L - 0.10), 0.05, fwL), nz55_line(abs(L + 0.10), 0.05, fwL));
    }
    else
    {
        white = nz55_line(aL, 0.05, fwL) * dash;
        yellow = max(npF * nz55_line(abs(L - 0.20), 0.05, fwL), npB * nz55_line(abs(L + 0.20), 0.05, fwL));
    }
}
else if (CMode > 2.5)
{
    // one-way town street with parking (KartaView 2019, Church St frames 396988226 / 396988234): one 3.5 m traffic
    // lane between continuous white lines; where the seal is wide enough (>= 11.2 m) 60-degree angle parking on the
    // right with white bay lines every 2.6 m of kerb, parallel parking on the left; a white straight-ahead arrow
    // in the lane 18-23 m before each junction (TCD Part 5)
    float wide = step(5.6, SealHW);
    float Lr = (wide > 0.5) ? (-SealHW + 5.5) : -1.75;      // L < 0 is the right of travel
    float Ll = Lr + 3.5;
    white = max(nz55_line(abs(L - Lr), 0.05, fwL), nz55_line(abs(L - Ll), 0.05, fwL));
    if (wide > 0.5 && L < Lr && L > -SealHW + 0.25)
    {
        float sp = 2.6 / 0.866;                               // bay pitch along the kerb for 2.6 m bays at 60 deg
        float u = (S - (Lr - L) * 0.5774) / sp;
        float db = abs(frac(u + 0.5) - 0.5) * sp * 0.866;
        white = max(white, nz55_line(db, 0.05, max(fwS, fwL)));
    }
    // straight-ahead arrow: shaft 3.5 m x 0.15 m, head 1.5 m long x 0.9 m wide, pointing along travel
    float dJs = ddx(JD) * ddx(S) + ddy(JD) * ddy(S);
    float tA = (dJs < 0.0) ? (23.0 - JD) : -1.0;            // only when approaching the junction
    float Lc = 0.5 * (Lr + Ll);
    float lx = abs(L - Lc);
    float shaft = step(0.0, tA) * step(tA, 3.5) * (1.0 - smoothstep(0.075, 0.075 + fwL, lx));
    float hx = tA - 3.5;
    float head = step(0.0, hx) * step(hx, 1.5) * (1.0 - smoothstep(0.45 * (1.0 - hx / 1.5), 0.45 * (1.0 - hx / 1.5) + fwL, lx));
    white = max(white, max(shaft, head));
}
else if (CMode > 1.5)
{
    float lw = 2.0 * carHW / Lanes;
    float xx = L + carHW;
    float dB = abs(frac(xx / lw + 0.5) - 0.5) * lw;
    white = nz55_line(dB, 0.05, fwL) * dash * step(0.3, xx) * step(xx, 2.0 * carHW - 0.3);
}
if (EdgeOff > 0.1) white = max(white, nz55_line(abs(aL - EdgeOff), 0.05, fwL));
white *= mfade; yellow *= mfade;
// urban kerbed streets: broken yellow no-stopping lines along both kerbs on the last 10 m before a junction
// (TCD Part 5 / Road User Rule: no stopping within 6 m of an intersection; marks 1 m with 1 m gaps, 0.3 m off the kerb)
if (urbanK > 0.5 && !apron)
{
    float nsZone = step(SealHW + 1.0, JD) * (1.0 - step(SealHW + 10.0, JD));
    float nsDash = step(frac(S / 2.0), 0.5);
    yellow = max(yellow, nz55_line(abs(aL - (SealHW - 0.30)), 0.05, fwL) * nsDash * nsZone);
}
float pw = nz55_fbm(float2(S * 2.1, L * 14.0) + Seed * 3.0, 3);
float paintA = saturate(1.0 - lerp(0.05, 0.6, paintAge) * smoothstep(0.35, 0.75, pw) * 1.6 - wpk * 0.35 * paintAge);
paintA *= lerp(1.0, saturate(chipLum * 0.9 + 0.35), 0.55 * paintAge);
float3 whiteCol = lerp(float3(0.70, 0.70, 0.68), float3(0.46, 0.46, 0.44), paintAge);
float3 yellowCol = lerp(float3(0.62, 0.40, 0.03), float3(0.45, 0.31, 0.06), paintAge);
float wA = white * paintA * (1.0 - shoulderMask);
float yA = yellow * paintA;
col = lerp(col, whiteCol * lerp(1.0, 0.85 + 0.3 * chipLum, 0.4), wA);
col = lerp(col, yellowCol, yA);
float paint = max(wA, yA);

// raised reflective pavement markers: white, 100 mm, centreline, one per 10 m cycle in the gap
float rr = 0.0; float2 rq = float2(0, 0);
if (Rrpm > 0.5 && CMode > 0.5 && CMode < 1.5)
{
    rq = float2(cyc - 6.5, L);
    float dq = max(abs(rq.x), abs(rq.y));
    rr = (1.0 - smoothstep(0.045, 0.055, dq)) * mfade;
}
col = lerp(col, float3(0.55, 0.55, 0.52), rr);

// bridge deck expansion joints at the abutments
float bj = 0.0;
if (bridge > 0.5) { float dEnd = min(abs(S - 0.6), abs(S - (RoadLen - 0.6))); bj = nz55_line(dEnd, 0.12, fwS); }
col = lerp(col, float3(0.15, 0.15, 0.16), bj);

// ---------------- roughness / specular / normal / opacity ----------------
float rough = lerp(0.80, 0.95, rTex);
rough = lerp(rough, 0.80, acs);                    // asphalt smoother than chip seal, never glossy
rough -= 0.12 * wpk * flush + 0.06 * oil * laneFeat + 0.08 * tm;
rough = lerp(rough, lerp(0.70, 0.85, age), patch * 0.5);
rough = lerp(rough, 0.36, sealant);
rough = lerp(rough, 0.55, paint);
rough = lerp(rough, 0.30, rr);
rough = lerp(rough, 0.38, bj);
rough = lerp(rough, 0.93, shoulderMask);
Rough = saturate(rough);
Spec = lerp(0.32, 0.30, shoulderMask);           // low F0: no beige sheen at grazing sun angles
float2 nBxy = float2(nBt.x * 0.8253 + nBt.y * 0.5646, -nBt.x * 0.5646 + nBt.y * 0.8253);
float2 dn = lerp(nA.xy, nBxy, nb);
float str = lerp(0.9, 0.35, saturate(wpk * flush + patch * 0.3 + paint * 0.6 + acs * 0.5)) * (1.0 - farf * 0.8);
dn = lerp(dn * str, nG.xy * 1.1, shoulderMask);
dn += rr * normalize(rq + 1e-5) * smoothstep(0.02, 0.05, max(abs(rq.x), abs(rq.y))) * 1.2;
Nrm = nz55_worldN(VN, dn);
Opac = opac;
return max(col, 0.0);
"""

KERB_CODE = r"""
float S = C0 + UV.x * max(C1, 0.01);
float w = UV.y * 10.0;                 // metres outward from the seal edge
float pStart = C2, pWidth = C3, Seed = C9;
float3 P = WPA * 0.01;
float3 N0 = normalize(VN);
float fwS = max(fwidth(S), 1e-4), fwW = max(fwidth(w), 1e-4);
float m1 = nz55_fbm(P.xy / 9.0, 3), m2 = nz55_vn(P.xy / 1.3);
float3 col; float rough; float2 dn;
if (Zone < 0.5)
{
    // cast in-situ kerb and channel
    float2 uvK = float2(S, w + P.z) / 1.23;
    float3 t = Texture2DSample(TConcD, TConcDSampler, uvK).rgb / float3(0.4854, 0.4668, 0.3378);
    float tl = dot(t, float3(0.3, 0.59, 0.11));
    col = float3(0.30, 0.295, 0.28) * lerp(1.0, tl, 0.6) * (0.85 + 0.3 * m1);
    float chan = 1.0 - smoothstep(0.20, 0.30, w);
    float silt = chan * smoothstep(0.3, 0.7, nz55_fbm(float2(S * 0.6, w * 8.0) + Seed, 3));
    col = lerp(col, col * float3(0.55, 0.5, 0.44), chan * 0.6);
    col = lerp(col, float3(0.07, 0.06, 0.045), silt * 0.55);
    float joint = nz55_line(abs(frac(S / 3.0 + 0.5) - 0.5) * 3.0, 0.004, fwS);
    col *= 1.0 - 0.6 * joint;
    rough = lerp(0.78, 0.92, m2) - chan * 0.15;
    float3 n = nz55_unpackN(Texture2DSample(TConcN, TConcNSampler, uvK));
    dn = n.xy * 0.6;
}
else if (Zone < 1.5)
{
    // broom-finished concrete footpath: tooled joints every 1.8 m, sawn expansion joint every 9 m, trowelled margins
    float u = w - pStart;
    float2 uvP = float2(S, u) / 2.5;
    float3 t = Texture2DSample(TPathD, TPathDSampler, uvP).rgb / float3(0.1795, 0.1419, 0.1017);
    float tl = dot(t, float3(0.3, 0.59, 0.11));
    float bay = floor((S + Seed * 9.0) / 9.0);
    float bayTone = 0.95 + 0.1 * nz55_h11(bay * 3.7 + Seed * 5.0);
    col = float3(0.33, 0.32, 0.30) * lerp(1.0, tl, 0.55) * bayTone * (0.88 + 0.24 * m1);
    float stain = smoothstep(0.55, 0.85, nz55_fbm(P.xy * 0.7 + 4.0, 3));
    col *= 1.0 - 0.25 * stain;
    float gum = step(0.985, nz55_h21(floor(P.xy * 9.0))) * 0.6;
    col *= 1.0 - gum * 0.5;
    float edgeD = min(u, pWidth - u);
    float margin = 1.0 - smoothstep(0.04, 0.06, edgeD);
    col = lerp(col, col * 1.08, margin);
    float tooled = max(nz55_line(abs(frac((S + Seed * 9.0) / 1.8 + 0.5) - 0.5) * 1.8, 0.004, fwS), nz55_line(abs(edgeD - 0.05), 0.003, fwW));
    float expj = nz55_line(abs(frac((S + Seed * 9.0) / 9.0 + 0.5) - 0.5) * 9.0, 0.007, fwS);
    col *= 1.0 - 0.35 * tooled - 0.5 * expj;
    col = lerp(col, col * 0.8, (1.0 - smoothstep(0.0, 0.3, u)) * 0.5);
    rough = lerp(0.80, 0.9, m2) - margin * 0.08;
    float3 n = nz55_unpackN(Texture2DSample(TPathN, TPathNSampler, uvP));
    dn = n.xy * 0.5;
}
else
{
    // mown grass berm / batter
    float2 uvG = P.xy / 1.6;
    float3 t = Texture2DSample(TGrassD, TGrassDSampler, uvG).rgb;
    float3 t2 = Texture2DSample(TGrassD, TGrassDSampler, uvG * 0.37 + 0.31).rgb;
    col = lerp(t, t2, 0.5) * float3(0.55, 0.7, 0.45) * (0.8 + 0.4 * m1);
    col = lerp(col, float3(0.09, 0.08, 0.05), smoothstep(0.6, 0.9, m2) * 0.4);
    rough = 0.95;
    float3 n = nz55_unpackN(Texture2DSample(TGrassN, TGrassNSampler, uvG));
    dn = n.xy * 0.8;
}
Rough = saturate(rough);
Spec = 0.4;
Nrm = nz55_worldN(VN, dn);
return max(col, 0.0);
"""

STRUCT_CODE = r"""
float3 P = WPA * 0.01;
float3 N = normalize(VN);
float3 bw = pow(abs(N), 4.0); bw /= (bw.x + bw.y + bw.z);
float3 tx = Texture2DSample(TConcD, TConcDSampler, P.yz / 1.23).rgb;
float3 ty = Texture2DSample(TConcD, TConcDSampler, P.xz / 1.23).rgb;
float3 tz = Texture2DSample(TConcD, TConcDSampler, P.xy / 1.23).rgb;
float3 t = (tx * bw.x + ty * bw.y + tz * bw.z) / float3(0.4854, 0.4668, 0.3378);
float tl = dot(t, float3(0.3, 0.59, 0.11));
float m1 = nz55_fbm(P.xy / 6.0 + P.z * 0.1, 3);
float3 col = float3(0.34, 0.335, 0.32) * lerp(1.0, tl, 0.6) * (0.85 + 0.3 * m1);
float vert = 1.0 - bw.z;
float streak = nz55_fbm(float2((P.x + P.y) * 2.5, P.z * 0.12), 3);
col *= 1.0 - vert * 0.35 * smoothstep(0.4, 0.8, streak);
float lift = nz55_line(abs(frac(P.z / 1.2) - 0.5) * 1.2, 0.006, max(fwidth(P.z), 1e-4)) * vert;
col *= 1.0 - 0.25 * lift;
float waterline = saturate(1.0 - (P.z - 309.0) / 2.5) * vert;
col = lerp(col, col * float3(0.45, 0.47, 0.42), waterline * 0.8);
Rough = 0.85 + 0.1 * m1;
Spec = 0.4;
float3 nx = nz55_unpackN(Texture2DSample(TConcN, TConcNSampler, P.yz / 1.23));
float3 nz = nz55_unpackN(Texture2DSample(TConcN, TConcNSampler, P.xy / 1.23));
Nrm = normalize(N + (float3(0, nx.x, nx.y) * bw.x + float3(nx.x, 0, nx.y) * bw.y + float3(nz.x, nz.y, 0) * bw.z) * 0.5);
return col;
"""

GALV_CODE = r"""
float3 P = WPA * 0.01;
float n1 = nz55_fbm(P.xy * 1.7 + P.z * 1.3, 3);
float n2 = nz55_vn((P.xy + P.z) * 14.0);
float dull = smoothstep(0.4, 0.75, n1);
float3 col = lerp(float3(0.60, 0.61, 0.62), float3(0.46, 0.47, 0.47), dull) * (0.92 + 0.12 * n2);
Rough = lerp(0.46, 0.68, dull) + 0.05 * n2;
Spec = 0.5;
Nrm = normalize(VN);
return col;
"""

PAINT_CODE = r"""
float3 P = WPA * 0.01;
float n1 = nz55_fbm(P.xy * 0.8 + P.z * 0.6, 3);
float3 col = BaseC * (0.85 + 0.3 * n1);
col = lerp(col, col * float3(0.75, 0.62, 0.5), smoothstep(0.65, 0.9, nz55_vn(float2(P.x + P.y, P.z * 0.3) * 3.0)) * 0.4);
Rough = RoughC + 0.1 * n1;
Spec = 0.5;
Nrm = normalize(VN);
return col;
"""


def _paint_material(name, rgb, rough, metallic=0.0, two_sided=False):
    mat = _new_material(name)
    mat.set_editor_property("two_sided", two_sided)
    mat.set_editor_property("tangent_space_normal", False)
    mat.set_editor_property("used_with_spline_meshes", True)
    mat.set_editor_property("used_with_instanced_static_meshes", True)
    cust = _expr(mat, unreal.MaterialExpressionCustom, 0, 0)
    cust.set_editor_property("output_type", unreal.CustomMaterialOutputType.CMOT_FLOAT3)
    cust.set_editor_property("code", PAINT_CODE)
    cust.set_editor_property("preamble", PREAMBLE)
    ins = []
    for nm in ("WPA", "VN", "BaseC", "RoughC"):
        ci = unreal.CustomInput()
        ci.set_editor_property("input_name", nm)
        ins.append(ci)
    cust.set_editor_property("inputs", ins)
    outs = []
    for nm, t in (("Rough", F1), ("Spec", F1), ("Nrm", F3)):
        co = unreal.CustomOutput()
        co.set_editor_property("output_name", nm)
        co.set_editor_property("output_type", t)
        outs.append(co)
    cust.set_editor_property("additional_outputs", outs)
    mel.connect_material_expressions(_expr(mat, unreal.MaterialExpressionWorldPosition, -500, -200), "", cust, "WPA")
    mel.connect_material_expressions(_expr(mat, unreal.MaterialExpressionVertexNormalWS, -500, -100), "", cust, "VN")
    bc = _expr(mat, unreal.MaterialExpressionConstant3Vector, -500, 0)
    bc.set_editor_property("constant", unreal.LinearColor(rgb[0], rgb[1], rgb[2], 1.0))
    mel.connect_material_expressions(bc, "", cust, "BaseC")
    rc = _expr(mat, unreal.MaterialExpressionConstant, -500, 100)
    rc.set_editor_property("r", float(rough))
    mel.connect_material_expressions(rc, "", cust, "RoughC")
    mel.connect_material_property(cust, "return", MP.MP_BASE_COLOR)
    mel.connect_material_property(cust, "Rough", MP.MP_ROUGHNESS)
    mel.connect_material_property(cust, "Spec", MP.MP_SPECULAR)
    mel.connect_material_property(cust, "Nrm", MP.MP_NORMAL)
    m = _expr(mat, unreal.MaterialExpressionConstant, 300, 300)
    m.set_editor_property("r", float(metallic))
    mel.connect_material_property(m, "", MP.MP_METALLIC)
    _save_material(mat)
    return mat


def _flat_material(name, rgb, rough, emissive=0.0):
    mat = _new_material(name)
    mat.set_editor_property("used_with_instanced_static_meshes", True)
    bc = _expr(mat, unreal.MaterialExpressionConstant3Vector, -400, 0)
    bc.set_editor_property("constant", unreal.LinearColor(rgb[0], rgb[1], rgb[2], 1.0))
    mel.connect_material_property(bc, "", MP.MP_BASE_COLOR)
    rc = _expr(mat, unreal.MaterialExpressionConstant, -400, 120)
    rc.set_editor_property("r", float(rough))
    mel.connect_material_property(rc, "", MP.MP_ROUGHNESS)
    if emissive > 0.0:
        em = _expr(mat, unreal.MaterialExpressionMultiply, -200, 200)
        em.set_editor_property("const_b", float(emissive))
        mel.connect_material_expressions(bc, "", em, "A")
        mel.connect_material_property(em, "", MP.MP_EMISSIVE_COLOR)
    _save_material(mat)
    return mat


# ---------------------------------------------------------------------------------------------
# phase "roads"
# ---------------------------------------------------------------------------------------------
def build_assets():
    if os.environ.get("NZ_ROADS_NET_ONLY", "0") == "1":
        build_roadnet_assets()
        return
    t = {}
    t["chip_d"] = _import_texture(os.path.join(TEX_PH, "tarred_gravel_2k_diff.jpg"), "T_ChipSeal_D")
    t["chip_n"] = _import_texture(os.path.join(TEX_PH, "tarred_gravel_2k_nor.jpg"), "T_ChipSeal_N", "normal")
    t["chip_r"] = _import_texture(os.path.join(TEX_PH, "tarred_gravel_2k_rough.jpg"), "T_ChipSeal_R", "linear")
    t["ac_d"] = _import_texture(os.path.join(TEX_PH, "clean_asphalt_2k_diff.jpg"), "T_Asphalt_D")
    t["grv_d"] = _import_texture(os.path.join(TEX_2K, "gravel_road_2k_diff.jpg"), "T_Gravel_D")
    t["grv_n"] = _import_texture(os.path.join(TEX_2K, "gravel_road_2k_nor.jpg"), "T_Gravel_N", "normal")
    t["path_d"] = _import_texture(os.path.join(TEX_PH, "brushed_concrete_2_2k_diff.jpg"), "T_Footpath_D")
    t["path_n"] = _import_texture(os.path.join(TEX_PH, "brushed_concrete_2_2k_nor.jpg"), "T_Footpath_N", "normal")
    t["conc_d"] = _import_texture(os.path.join(TEX_PH, "rough_concrete_2k_diff.jpg"), "T_Concrete_D")
    t["conc_n"] = _import_texture(os.path.join(TEX_PH, "rough_concrete_2k_nor.jpg"), "T_Concrete_N", "normal")
    t["grass_d"] = _import_texture(os.path.join(TEX_2K, "leafy_grass_2k_diff.jpg"), "T_Lawn_D")
    t["grass_n"] = _import_texture(os.path.join(TEX_2K, "leafy_grass_2k_nor.jpg"), "T_Lawn_N", "normal")

    road_inputs = [("UV", "uv", None), ("WPA", "wpa", None), ("WPC", "wpc", None), ("VN", "vn", None), ("PD", "pd", None)]
    road_inputs += [(f"C{i}", "cpd", i) for i in range(16)]
    road_inputs += [
        ("TChipD", "tex", (t["chip_d"], SAMP_COLOR)),
        ("TChipN", "tex", (t["chip_n"], SAMP_NORMAL)),
        ("TChipR", "tex", (t["chip_r"], SAMP_LINEAR)),
        ("TAcD", "tex", (t["ac_d"], SAMP_COLOR)),
        ("TGrvD", "tex", (t["grv_d"], SAMP_COLOR)),
        ("TGrvN", "tex", (t["grv_n"], SAMP_NORMAL)),
    ]
    outs = [("BaseColor", F3, MP.MP_BASE_COLOR), ("Rough", F1, MP.MP_ROUGHNESS), ("Spec", F1, MP.MP_SPECULAR),
            ("Nrm", F3, MP.MP_NORMAL), ("Opac", F1, MP.MP_OPACITY_MASK)]
    _custom_material("M_NZ_RoadSurface", ROAD_CODE, PREAMBLE, road_inputs, outs, masked=True, lod_bias=True)

    kerb_inputs = [("UV", "uv", None), ("WPA", "wpa", None), ("VN", "vn", None)]
    kerb_inputs += [(f"C{i}", "cpd", i) for i in (0, 1, 2, 3, 9)]
    kerb_inputs += [("Zone", "param", ("Zone", 0.0)),
                    ("TConcD", "tex", (t["conc_d"], SAMP_COLOR)), ("TConcN", "tex", (t["conc_n"], SAMP_NORMAL)),
                    ("TPathD", "tex", (t["path_d"], SAMP_COLOR)), ("TPathN", "tex", (t["path_n"], SAMP_NORMAL)),
                    ("TGrassD", "tex", (t["grass_d"], SAMP_COLOR)), ("TGrassN", "tex", (t["grass_n"], SAMP_NORMAL))]
    kouts = [("BaseColor", F3, MP.MP_BASE_COLOR), ("Rough", F1, MP.MP_ROUGHNESS), ("Spec", F1, MP.MP_SPECULAR), ("Nrm", F3, MP.MP_NORMAL)]
    kerb_parent = _custom_material("M_NZ_KerbFootpath", KERB_CODE, PREAMBLE, kerb_inputs, kouts, lod_bias=True)
    for zone, mi_name in ((0.0, "MI_NZ_Kerb"), (1.0, "MI_NZ_Footpath"), (2.0, "MI_NZ_Berm")):
        full = f"{MAT_PKG}/{mi_name}"
        mi = unreal.EditorAssetLibrary.load_asset(full)
        if mi is None:
            mi = unreal.AssetToolsHelpers.get_asset_tools().create_asset(mi_name, MAT_PKG, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        mel.set_material_instance_parent(mi, kerb_parent)
        mel.set_material_instance_scalar_parameter_value(mi, "Zone", zone)
        unreal.EditorAssetLibrary.save_loaded_asset(mi)

    s_inputs = [("WPA", "wpa", None), ("VN", "vn", None),
                ("TConcD", "tex", (t["conc_d"], SAMP_COLOR)), ("TConcN", "tex", (t["conc_n"], SAMP_NORMAL))]
    _custom_material("M_NZ_StructConcrete", STRUCT_CODE, PREAMBLE, s_inputs, kouts, nanite=True)
    _custom_material("M_NZ_Galvanised", GALV_CODE, PREAMBLE, [("WPA", "wpa", None), ("VN", "vn", None)], kouts,
                     two_sided=True, metallic=1.0)
    _paint_material("M_NZ_GirderPaint", (0.20, 0.215, 0.23), 0.55)
    _flat_material("M_NZ_EMP_Body", (0.72, 0.72, 0.70), 0.45)
    _flat_material("M_NZ_EMP_Red", (0.60, 0.015, 0.01), 0.18, emissive=0.15)
    _flat_material("M_NZ_EMP_White", (0.78, 0.78, 0.74), 0.18, emissive=0.08)

    for h in SEAL_VARIANTS_CM:
        _import_mesh(f"SM_NZRoad55_S{h}", collision=True)
    for side in ("L", "R"):
        for b in KERB_BERMS:
            for f in KERB_PATHS:
                _import_mesh(f"SM_NZKerb55_{side}_B{b}_F{f}", collision=True)
    _import_mesh("SM_NZBridge55_Deck", collision=True)
    _import_mesh("SM_NZApron55", collision=True)
    for n in ("SM_NZBridge55_Pier", "SM_NZBridge55_Post", "SM_NZGuardrail55_Beam", "SM_NZGuardrail55_Post", "SM_NZEdgeMarker55"):
        _import_mesh(n)
    emp = unreal.EditorAssetLibrary.load_asset(f"{MESH_PKG}/SM_NZEdgeMarker55")
    if emp:
        for i, mn in enumerate(("M_NZ_EMP_Body", "M_NZ_EMP_Red", "M_NZ_EMP_White")):
            m = unreal.EditorAssetLibrary.load_asset(f"{MAT_PKG}/{mn}")
            if m and i < len(emp.get_editor_property("static_materials")):
                emp.set_material(i, m)
        unreal.EditorAssetLibrary.save_loaded_asset(emp)
    reimport_road_mask()
    build_roadnet_assets()
    _log("road surface, kerb/footpath, structural concrete, galvanised steel materials and v55 meshes built")


def reimport_road_mask():
    """Re-import road_mask.png into the existing /Game/Textures/Terrain/Queenstown_RoadMask in place, so the
    landscape material keeps its reference (written by scripts/engineer_nz_roads.py --v55-postprocess)."""
    src = os.path.join(PROJECT_DIR, "Content", "NZData", "road_mask.png")
    if not os.path.exists(src):
        return
    task = unreal.AssetImportTask()
    task.filename = os.path.abspath(src)
    task.destination_path = "/Game/Textures/Terrain"
    task.destination_name = "Queenstown_RoadMask"
    task.replace_existing = True
    task.automated = True
    task.save = True
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    tex = unreal.EditorAssetLibrary.load_asset("/Game/Textures/Terrain/Queenstown_RoadMask")
    if isinstance(tex, unreal.Texture2D):
        tex.set_editor_property("srgb", False)
        tex.set_editor_property("mip_gen_settings", unreal.TextureMipGenSettings.TMGS_NO_MIPMAPS)
        unreal.EditorAssetLibrary.save_loaded_asset(tex)
        _log("road_mask.png re-imported in place")


# ---------------------------------------------------------------------------------------------
# level phase
# ---------------------------------------------------------------------------------------------
def load_assets():
    def L(p):
        return unreal.EditorAssetLibrary.load_asset(p)
    a = {
        "surface": L(f"{MAT_PKG}/M_NZ_RoadSurface"),
        "kerb": L(f"{MAT_PKG}/MI_NZ_Kerb"),
        "footpath": L(f"{MAT_PKG}/MI_NZ_Footpath"),
        "berm": L(f"{MAT_PKG}/MI_NZ_Berm"),
        "struct": L(f"{MAT_PKG}/M_NZ_StructConcrete"),
        "galv": L(f"{MAT_PKG}/M_NZ_Galvanised"),
        "girder": L(f"{MAT_PKG}/M_NZ_GirderPaint"),
        "decks": [L(f"{MESH_PKG}/SM_NZRoad55_S{h}") for h in SEAL_VARIANTS_CM],
        "bridge_deck": L(f"{MESH_PKG}/SM_NZBridge55_Deck"),
        "apron": L(f"{MESH_PKG}/SM_NZApron55"),
        "bridge_pier": L(f"{MESH_PKG}/SM_NZBridge55_Pier"),
        "bridge_post": L(f"{MESH_PKG}/SM_NZBridge55_Post"),
        "gr_beam": L(f"{MESH_PKG}/SM_NZGuardrail55_Beam"),
        "gr_post": L(f"{MESH_PKG}/SM_NZGuardrail55_Post"),
        "emp": L(f"{MESH_PKG}/SM_NZEdgeMarker55"),
    }
    keys, meshes = [], []
    for side in ("L", "R"):
        for b in KERB_BERMS:
            for f in KERB_PATHS:
                m = L(f"{MESH_PKG}/SM_NZKerb55_{side}_B{b}_F{f}")
                if m:
                    keys.append(f"B{b}_F{f}")
                    meshes.append(m)
    a["kerb_keys"] = keys
    a["kerb_meshes"] = meshes
    a["ok"] = bool(a["surface"]) and all(a["decks"])
    if not a["ok"]:
        unreal.log_warning("[NZRoads55] v55 road assets missing; run NZ_BUILD_PHASE=roads first. Falling back to v54 roads.")
    return a


def configure_road_actor(actor, r, a):
    """Set the v55 properties on an NZRoadSplineActor before build_road_from_points()."""
    if not a or not a.get("ok"):
        return
    xs = xsec.cross_section(r)
    sp = actor.set_editor_property
    sp("RoadSurfaceMaterial", a["surface"])
    sp("DeckVariantMeshes", a["decks"])
    sp("DeckVariantSealHalfCm", [float(h) for h in SEAL_VARIANTS_CM])
    sp("DeckOuterBeyondSealCm", 260.0)
    sp("SealHalfWidthCm", float(xs["seal_half_m"]) * 100.0)
    sp("MaintenanceClass", float(xs["maintenance"]))
    sp("EdgeLineOffsetCm", float(xs["edge_line_m"]) * 100.0)
    sp("bGravelShoulder", bool(xs["gravel_shoulder"]))
    sp("bCentreRRPM", bool(xs["rrpm"]))
    sp("bAsphaltSurface", bool(xs["asphalt"]))
    sp("bNoPassingLines", True)
    sp("RoadSeed", float(xs["seed"]))
    sp("bKerbLeft", bool(xs["kerb_left"]))
    sp("bKerbRight", bool(xs["kerb_right"]))
    sp("BermLeftCm", int(round(float(xs["berm_left_m"]) * 100)))
    sp("BermRightCm", int(round(float(xs["berm_right_m"]) * 100)))
    sp("FootpathLeftCm", int(round(float(xs["footpath_left_m"]) * 100)))
    sp("FootpathRightCm", int(round(float(xs["footpath_right_m"]) * 100)))
    sp("KerbStripKeys", a["kerb_keys"])
    sp("KerbStripMeshes", a["kerb_meshes"])
    sp("KerbMaterial", a["kerb"])
    sp("FootpathMaterial", a["footpath"])
    sp("BermMaterial", a["berm"])
    sp("StructuralConcreteMaterial", a["struct"])
    sp("GalvanisedMaterial", a["galv"])
    sp("GirderMaterial", a["girder"])
    if a["bridge_deck"]:
        sp("BridgeDeckMesh", a["bridge_deck"])
        sp("BridgeDeckModelHalfCm", 440.0)
    if a["bridge_pier"]:
        sp("BridgePierMesh", a["bridge_pier"])
    sp("BridgePostMesh", a["bridge_post"])
    sp("bBuildBridgeStructure", bool(r.get("build_bridge_structure", True)))
    if r.get("lanes") is not None:
        sp("LaneCount", int(r["lanes"]))
    sp("BridgePierSpacingCm", 4500.0)
    sp("GuardrailBeamMesh", a["gr_beam"])
    sp("GuardrailPostMesh", a["gr_post"])
    sp("EdgeMarkerMesh", a["emp"])
    sp("bEdgeMarkerPosts", bool(xs["edge_marker_posts"]))
    wp = r.get("width_profile")
    if wp:
        try:      # needs the editor binaries with the width-profile properties (NZRoadSplineActor, 2026-12-02)
            sp("WidthStationsCm", [float(q[0]) for q in wp])
            sp("WidthHalfCm", [float(q[1]) for q in wp])
        except Exception as e:
            unreal.log_warning(f"[NZRoads55] {r.get('name')}: width profile not applied ({e})")
    boxes = roadnet_suppress_boxes()
    if boxes:
        sp("SuppressDeckBoxes", [unreal.Vector4(b[0], b[1], b[2], b[3]) for b in boxes])


def register_grass_corridor(roads):
    """Give NZLandscapeBuilder the road corridor (centre samples every 2.8 m + clear half-width) for verge grass."""
    if not hasattr(unreal.NZLandscapeBuilder, "set_road_corridor"):
        return
    pts, clear = [], []
    for r in roads:
        p = r.get("points_cm", [])
        if len(p) < 2:
            continue
        cw = xsec.clear_half_width_m(r) * 100.0
        n = len(p)
        segs = n if r.get("closed_loop") else n - 1
        for k in range(segs):
            a, b = p[k], p[(k + 1) % n]
            dx, dy = b[0] - a[0], b[1] - a[1]
            steps = max(1, int((dx * dx + dy * dy) ** 0.5 / 280.0))
            for s in range(steps):
                t = s / float(steps)
                pts.append(unreal.Vector(a[0] + dx * t, a[1] + dy * t, a[2]))
                clear.append(cw)
    if os.path.exists(STAGES_JSON):
        for stage, info in json.load(open(STAGES_JSON)).get("stages", {}).items():
            f = os.path.join(REPO_ROOT, info["dir"], "network_roads.json")
            if not info.get("enabled", True) or not os.path.exists(f):
                continue
            for nr in json.load(open(f))["roads"]:
                p = nr["centreline"]
                for k in range(len(p) - 1):
                    a, b = p[k], p[k + 1]
                    dx, dy = b[0] - a[0], b[1] - a[1]
                    steps = max(1, int((dx * dx + dy * dy) ** 0.5 / 280.0))
                    for st in range(steps):
                        t = st / float(steps)
                        pts.append(unreal.Vector(a[0] + dx * t, a[1] + dy * t, a[2]))
                        clear.append(float(nr["clear_half_cm"]))
    unreal.NZLandscapeBuilder.set_road_corridor(pts, clear)
    _log(f"registered {len(pts)} road corridor samples for verge grass")


# =============================================================================================
# Road network tiles (scripts/build_road_network.py): one merged carriageway surface, kerbs and
# footpaths per streaming cell. Phase "roads" imports them; the level phase spawns one actor per tile.
# =============================================================================================
NET_PKG = "/Game/RoadNet"
STAGES_JSON = os.path.join(PROJECT_DIR, "Content", "NZData", "roadnet_stages.json")

NET_ROAD_HEADER = r"""
float S = U0.x, L = U0.y;
float roadIdx = U1.x, JDr = U1.y;
float NoPass = U2.x, KindB = U2.y;
float SealHW = max(U3.x, 0.5), EdgeOff = U3.y;
float Cls = saturate(U4.x), Seed = U4.y;
float CMode = fmod(U5.x, 8.0), Lanes = max(floor(U5.x / 8.0), 1.0);
float Rrpm = fmod(U5.y, 2.0), ShF = fmod(floor(U5.y / 2.0), 2.0), Zone = floor(U5.y / 4.0);
float jmode = 1.0 - smoothstep(SealHW + 1.5, SealHW + 5.0, JDr);     // junction core: road frames mix here
bool apron = jmode > 0.5;
float JD = JDr;
float ring = (fmod(KindB, 2.0) >= 1.0) ? 1.0 : 0.0;
float bridge = fmod(floor(KindB / 2.0), 2.0);
float acs = fmod(floor(KindB / 4.0), 2.0);
float gravelRoad = fmod(floor(KindB / 8.0), 2.0);
float urbanK = fmod(floor(KindB / 16.0), 2.0);
float RoadLen = 1e6;
float3 P = WPA * 0.01;
float2 wp = P.xy;
float aL = abs(L);
float sL = (L >= 0.0) ? 1.0 : -1.0;
float fwL = max(fwidth(L), 1e-4);
float fwS = max(fwidth(S), 1e-4);
float farf = saturate((PD * 0.01 - 25.0) / 140.0);
float carHW = (EdgeOff > 0.1) ? EdgeOff : max(SealHW - 0.3, 1.0);
"""


def _net_road_code():
    """ROAD_CODE with the per-segment custom-primitive-data header replaced by per-vertex road-frame data."""
    body = ROAD_CODE
    start = body.index("// ---------------- textures")
    body = NET_ROAD_HEADER + body[start:]
    # in the network the polygon is the outline: the seal zone is never masked; the shoulder zone keeps the irregular
    # outer edge; mixed-frame junction triangles never show shoulder or gravel
    body = body.replace("    opac = (ShF > 0.5) ? step(aL, outer) : step(aL, SealHW + 0.02);",
                        "    opac = (Zone > 0.5 && ShF > 0.5) ? max(step(aL, outer), jmode) : 1.0;")
    body = body.replace("    shoulderMask = 1.0 - inSeal;",
                        "    shoulderMask = (Zone > 0.5 || ShF > 0.5) ? (1.0 - inSeal) * (1.0 - jmode) : 0.0;\n"
                        "    shoulderMask = max(shoulderMask, gravelRoad);")
    body = body.replace("""    float rUV = length(UV - 0.5) * 2.0;
    opac = step(rUV, 0.96 + (nz55_fbm(wp * 2.2 + 9.0, 3) - 0.5) * 0.10);""", "    opac = 1.0;")
    return body


NET_KERB_CODE = KERB_CODE.replace("float S = C0 + UV.x * max(C1, 0.01);", "float S = UV.x;").replace(
    "float w = UV.y * 10.0;                 // metres outward from the seal edge",
    "float w = UV.y + WOff;                 // metres outward from the seal edge (kerb strips: channel starts at -0.30 m)").replace(
    "float pStart = C2, pWidth = C3, Seed = C9;", "float pStart = 0.0, pWidth = PathW, Seed = 0.37;")


def _phys_material(name, friction):
    full = f"{NET_PKG}/Physics/{name}"
    pm = unreal.EditorAssetLibrary.load_asset(full)
    if pm is None:
        pm = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, f"{NET_PKG}/Physics", unreal.PhysicalMaterial, unreal.PhysicalMaterialFactoryNew())
    pm.set_editor_property("friction", float(friction))
    unreal.EditorAssetLibrary.save_loaded_asset(pm)
    return pm


def build_roadnet_assets():
    if not os.path.exists(STAGES_JSON):
        return
    reg = json.load(open(STAGES_JSON))
    t = {
        "chip_d": unreal.EditorAssetLibrary.load_asset(f"{TEX_PKG}/T_ChipSeal_D"),
        "chip_n": unreal.EditorAssetLibrary.load_asset(f"{TEX_PKG}/T_ChipSeal_N"),
        "chip_r": unreal.EditorAssetLibrary.load_asset(f"{TEX_PKG}/T_ChipSeal_R"),
        "ac_d": unreal.EditorAssetLibrary.load_asset(f"{TEX_PKG}/T_Asphalt_D"),
        "grv_d": unreal.EditorAssetLibrary.load_asset(f"{TEX_PKG}/T_Gravel_D"),
        "grv_n": unreal.EditorAssetLibrary.load_asset(f"{TEX_PKG}/T_Gravel_N"),
        "conc_d": unreal.EditorAssetLibrary.load_asset(f"{TEX_PKG}/T_Concrete_D"),
        "conc_n": unreal.EditorAssetLibrary.load_asset(f"{TEX_PKG}/T_Concrete_N"),
        "path_d": unreal.EditorAssetLibrary.load_asset(f"{TEX_PKG}/T_Footpath_D"),
        "path_n": unreal.EditorAssetLibrary.load_asset(f"{TEX_PKG}/T_Footpath_N"),
        "grass_d": unreal.EditorAssetLibrary.load_asset(f"{TEX_PKG}/T_Lawn_D"),
        "grass_n": unreal.EditorAssetLibrary.load_asset(f"{TEX_PKG}/T_Lawn_N"),
    }
    ins = [("WPA", "wpa", None), ("VN", "vn", None), ("PD", "pd", None)]
    ins += [(f"U{i}", "uvch", i) for i in range(6)]
    ins += [("TChipD", "tex", (t["chip_d"], SAMP_COLOR)), ("TChipN", "tex", (t["chip_n"], SAMP_NORMAL)),
            ("TChipR", "tex", (t["chip_r"], SAMP_LINEAR)), ("TAcD", "tex", (t["ac_d"], SAMP_COLOR)),
            ("TGrvD", "tex", (t["grv_d"], SAMP_COLOR)), ("TGrvN", "tex", (t["grv_n"], SAMP_NORMAL))]
    outs = [("BaseColor", F3, MP.MP_BASE_COLOR), ("Rough", F1, MP.MP_ROUGHNESS), ("Spec", F1, MP.MP_SPECULAR),
            ("Nrm", F3, MP.MP_NORMAL), ("Opac", F1, MP.MP_OPACITY_MASK)]
    m_road = _custom_material("M_NZ_RoadNetSurface", _net_road_code(), PREAMBLE, ins, outs, masked=True, spline=False, lod_bias=True)
    kins = [("UV", "uvch", 0), ("WPA", "wpa", None), ("VN", "vn", None), ("Zone", "param", ("Zone", 0.0)),
            ("WOff", "param", ("WOff", 0.30)), ("PathW", "param", ("PathW", 10.0)),
            ("TConcD", "tex", (t["conc_d"], SAMP_COLOR)), ("TConcN", "tex", (t["conc_n"], SAMP_NORMAL)),
            ("TPathD", "tex", (t["path_d"], SAMP_COLOR)), ("TPathN", "tex", (t["path_n"], SAMP_NORMAL)),
            ("TGrassD", "tex", (t["grass_d"], SAMP_COLOR)), ("TGrassN", "tex", (t["grass_n"], SAMP_NORMAL))]
    kouts = [("BaseColor", F3, MP.MP_BASE_COLOR), ("Rough", F1, MP.MP_ROUGHNESS), ("Spec", F1, MP.MP_SPECULAR), ("Nrm", F3, MP.MP_NORMAL)]
    m_kf = _custom_material("M_NZ_RoadNetKerbFootpath", NET_KERB_CODE, PREAMBLE, kins, kouts, spline=False, lod_bias=True)
    pm = {"seal": _phys_material("PM_NZ_ChipSeal", 1.0), "conc": _phys_material("PM_NZ_Concrete", 0.95)}
    m_road.set_editor_property("phys_material", pm["seal"])
    unreal.EditorAssetLibrary.save_loaded_asset(m_road)
    for mi_name, zone, woff in (("MI_NZ_NetKerb", 0.0, 0.30), ("MI_NZ_NetFootpath", 1.0, 0.0), ("MI_NZ_NetBerm", 2.0, 0.0)):
        full = f"{NET_PKG}/{mi_name}"
        mi = unreal.EditorAssetLibrary.load_asset(full)
        if mi is None:
            mi = unreal.AssetToolsHelpers.get_asset_tools().create_asset(mi_name, NET_PKG, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        mel.set_material_instance_parent(mi, m_kf)
        mel.set_material_instance_scalar_parameter_value(mi, "Zone", zone)
        mel.set_material_instance_scalar_parameter_value(mi, "WOff", woff)
        mi.set_editor_property("phys_material", pm["conc"])
        unreal.EditorAssetLibrary.save_loaded_asset(mi)
    # distant stand-in material: plain sealed-road tone (stand-in meshes carry no road-frame data)
    m_hl = unreal.EditorAssetLibrary.load_asset(f"{NET_PKG}/M_NZ_RoadHLOD")
    if m_hl is None:
        m_hl = unreal.AssetToolsHelpers.get_asset_tools().create_asset("M_NZ_RoadHLOD", NET_PKG, unreal.Material, unreal.MaterialFactoryNew())
    mel.delete_all_material_expressions(m_hl)
    bc = _expr(m_hl, unreal.MaterialExpressionConstant3Vector, -300, 0)
    bc.set_editor_property("constant", unreal.LinearColor(0.16, 0.165, 0.17, 1.0))
    mel.connect_material_property(bc, "", MP.MP_BASE_COLOR)
    rc = _expr(m_hl, unreal.MaterialExpressionConstant, -300, 120)
    rc.set_editor_property("r", 0.85)
    mel.connect_material_property(rc, "", MP.MP_ROUGHNESS)
    _save_material(m_hl)
    mats = {"RoadSurface": m_road, "Kerb": unreal.EditorAssetLibrary.load_asset(f"{NET_PKG}/MI_NZ_NetKerb"),
            "Footpath": unreal.EditorAssetLibrary.load_asset(f"{NET_PKG}/MI_NZ_NetFootpath"),
            "Berm": unreal.EditorAssetLibrary.load_asset(f"{NET_PKG}/MI_NZ_NetBerm"), "RoadSurfaceHLOD": m_hl}

    sub = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    for stage, info in reg.get("stages", {}).items():
        if not info.get("enabled", True):
            continue
        sdir = os.path.join(REPO_ROOT, info["dir"])
        tiles = json.load(open(os.path.join(sdir, "tiles.json")))["tiles"]
        pkg = f"{NET_PKG}/{stage}"
        n_ok = 0
        nb = os.environ.get("NZ_NET_BOUNDS")      # "x0,y0,x1,y1": import only tiles touching this area (scratch tests)
        nbb = [float(v) for v in nb.split(",")] if nb else None
        suffixes = ("",) if os.environ.get("NZ_NET_SKIP_HLOD", "0") == "1" else ("", "_HLOD")
        for tl in tiles:
            if nbb:
                b0 = tl["bounds_cm"]
                if b0[2] < nbb[0] or b0[0] > nbb[2] or b0[3] < nbb[1] or b0[1] > nbb[3]:
                    continue
            for suffix in suffixes:
                src = os.path.join(sdir, "tiles", tl["name"] + suffix + ".glb")
                if not os.path.exists(src):
                    continue
                name = "SM_" + tl["name"] + suffix
                full = f"{pkg}/{name}"
                if unreal.EditorAssetLibrary.does_asset_exist(full):
                    unreal.EditorAssetLibrary.delete_asset(full)
                task = unreal.AssetImportTask()
                task.filename = src
                task.destination_path = f"{pkg}/_import_{name}"
                task.replace_existing = True
                task.automated = True
                task.save = True
                unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
                sm = None
                for ap in unreal.EditorAssetLibrary.list_assets(f"{pkg}/_import_{name}", recursive=True):
                    a = unreal.EditorAssetLibrary.load_asset(ap)
                    if isinstance(a, unreal.StaticMesh) and sm is None:
                        sm = a
                if sm is None:
                    unreal.log_warning(f"[NZRoadNet] import failed {src}")
                    continue
                unreal.EditorAssetLibrary.rename_asset(sm.get_path_name().split(".")[0], full)
                unreal.EditorAssetLibrary.delete_directory(f"{pkg}/_import_{name}")
                sm = unreal.EditorAssetLibrary.load_asset(full)
                try:
                    bs = sub.get_lod_build_settings(sm, 0)
                    bs.set_editor_property("use_full_precision_u_vs", True)
                    bs.set_editor_property("generate_lightmap_u_vs", False)
                    bs.set_editor_property("recompute_normals", False)
                    bs.set_editor_property("remove_degenerates", False)
                    sub.set_lod_build_settings(sm, 0, bs)
                except Exception as ex:
                    unreal.log_warning(f"[NZRoadNet] build settings {name}: {ex}")
                try:
                    ns = sub.get_nanite_settings(sm)
                    ns.set_editor_property("enabled", False)
                    sub.set_nanite_settings(sm, ns, apply_changes=True)
                except Exception:
                    pass
                for i, slot in enumerate(sm.get_editor_property("static_materials")):
                    nm = str(slot.get_editor_property("material_slot_name"))
                    key = "RoadSurfaceHLOD" if suffix else next((k for k in ("Kerb", "Footpath", "Berm", "RoadSurface") if nm.startswith(k)), "RoadSurface")
                    sm.set_material(i, mats[key])
                if not suffix:
                    try:
                        bsu = sm.get_editor_property("body_setup")
                        bsu.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
                    except Exception:
                        pass
                unreal.EditorAssetLibrary.save_loaded_asset(sm)
                n_ok += 1
        _log(f"road network stage {stage}: imported {n_ok} tile meshes")


def roadnet_suppress_boxes():
    """Boxes (min x, min y, max x, max y cm) covered by enabled road-network stages."""
    if not os.path.exists(STAGES_JSON):
        return []
    reg = json.load(open(STAGES_JSON))
    out = []
    for stage, info in reg.get("stages", {}).items():
        if info.get("enabled", True):
            out += [tuple(b) for b in info.get("boxes_cm", [])]
    return out


def spawn_roadnet(actor_sys):
    """Spawn one static-mesh actor per road-network tile (until the streaming helper exists, through this level save)."""
    if not os.path.exists(STAGES_JSON):
        return 0, []
    reg = json.load(open(STAGES_JSON))
    n = 0
    markings = []
    for stage, info in reg.get("stages", {}).items():
        if not info.get("enabled", True):
            continue
        sdir = os.path.join(REPO_ROOT, info["dir"])
        tiles = json.load(open(os.path.join(sdir, "tiles.json")))["tiles"]
        for tl in tiles:
            sm = unreal.EditorAssetLibrary.load_asset(f"{NET_PKG}/{stage}/SM_{tl['name']}")
            if not sm:
                continue
            o = tl["origin_cm"]
            if hasattr(unreal, "NZStreamingLibrary"):
                # streaming contract (NZ_STREAMING.md): one actor per 200 m Main cell, kind "road"
                import nz_streaming as S
                xf = unreal.Transform(location=unreal.Vector(o[0], o[1], o[2]))
                a = S.spawn_static_mesh(sm, xf, kind="road", name="RoadNet", collision=True, cast_shadow=True)
            else:
                a = actor_sys.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(o[0], o[1], o[2]))
                a.set_actor_label(f"RoadNet_{stage}_{tl['name']}")
                c = a.static_mesh_component
                c.set_static_mesh(sm)
                c.set_mobility(unreal.ComponentMobility.STATIC)
                c.set_collision_profile_name("BlockAll")
                c.set_editor_property("cast_shadow", True)
            n += 1
        mp = os.path.join(sdir, "markings.json")
        if os.path.exists(mp):
            markings += json.load(open(mp))
    _log(f"spawned {n} road-network tile actors, {len(markings)} new-junction markings")
    return n, markings


def network_exclusion_points():
    """Centre samples (every 2.8 m) of road-network roads, for the vegetation/prop exclusion list."""
    out = []
    if not os.path.exists(STAGES_JSON):
        return out
    for stage, info in json.load(open(STAGES_JSON)).get("stages", {}).items():
        f = os.path.join(REPO_ROOT, info["dir"], "network_roads.json")
        if not info.get("enabled", True) or not os.path.exists(f):
            continue
        for nr in json.load(open(f))["roads"]:
            p = nr["centreline"]
            for k in range(len(p) - 1):
                a, b = p[k], p[k + 1]
                dx, dy = b[0] - a[0], b[1] - a[1]
                steps = max(1, int((dx * dx + dy * dy) ** 0.5 / 280.0))
                for st in range(steps):
                    t = st / float(steps)
                    out.append(unreal.Vector(a[0] + dx * t, a[1] + dy * t, a[2]))
    return out
