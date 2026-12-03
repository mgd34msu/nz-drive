"""
NZ-Drive generic vehicle importer (Unreal half).

Reads data/assets/vehicles_build/<car>/manifest.json (written by scripts/import_vehicle.py) and builds
  /Game/Vehicles/Shared/        shared role master materials + shared detail textures (built once, used by every car)
  /Game/Vehicles/Cars/<Id>/     SM_<Id>_Body / _Wheel_XX / _Caliper_XX, MI_<Id>_<slot> material instances, car textures

Run alone (only touches /Game/Vehicles, no level changes):
  NZ_NULL_RHI=1 UnrealEditor-Cmd NZDrive.uproject -ExecutePythonScript=.../nz_vehicle_import.py -NullRHI -unattended
or from setup_nz_world.py (props phase) via nz_vehicle_import.import_all().

Material roles (one definition, every car):
  paint, rim, caliper                         -> M_NZCar_Paint   (clear coat over base; colour/metal/rough per role)
  glass, lens_clear                           -> M_NZCar_Glass   (translucent, forward-shaded reflections)
  decal                                       -> M_NZCar_SurfaceMasked
  everything else (tyre_*, brake_disc, leather*, alcantara, carbon, plastic_*, metal_*, chrome, carpet, liner,
  grille, lamp_*, gauge, plate, badge, mirror, trim_red, rim_inner) -> M_NZCar_Surface
Lamp slots expose 'LampIntensity' (0 = off) driven at runtime by ANZChaosVehiclePawn; paint slots expose 'BaseColor'.
"""
import glob
import json
import os

import unreal

import setup_nz_world as nzw

REPO = nzw.REPO_ROOT
BUILD_ROOT = os.path.join(REPO, "data", "assets", "vehicles_build")
SHARED = "/Game/Vehicles/Shared"
SHARED_TEX = SHARED + "/Textures"
MATLIB_VERSION = 9

mel = unreal.MaterialEditingLibrary
atools = unreal.AssetToolsHelpers.get_asset_tools()
eal = unreal.EditorAssetLibrary


def log(msg):
    unreal.log(f"[NZVehicleImport] {msg}")


# ------------------------------------------------------------------------------------------- material graph helpers
def _expr(mat, cls, x, y):
    return mel.create_material_expression(mat, cls, x, y)


def _scalar(mat, name, val, x, y):
    e = _expr(mat, unreal.MaterialExpressionScalarParameter, x, y)
    e.set_editor_property("parameter_name", name)
    e.set_editor_property("default_value", float(val))
    return e


def _vector(mat, name, rgb, x, y):
    e = _expr(mat, unreal.MaterialExpressionVectorParameter, x, y)
    e.set_editor_property("parameter_name", name)
    e.set_editor_property("default_value", unreal.LinearColor(rgb[0], rgb[1], rgb[2], 1.0))
    return e


def _const3(mat, rgb, x, y):
    e = _expr(mat, unreal.MaterialExpressionConstant3Vector, x, y)
    e.set_editor_property("constant", unreal.LinearColor(rgb[0], rgb[1], rgb[2], 1.0))
    return e


def _texparam(mat, name, default_tex, sampler, uv, x, y):
    e = _expr(mat, unreal.MaterialExpressionTextureSampleParameter2D, x, y)
    e.set_editor_property("parameter_name", name)
    e.set_editor_property("texture", default_tex)
    e.set_editor_property("sampler_type", sampler)
    if uv is not None:
        mel.connect_material_expressions(uv, "", e, "UVs")
    return e


def _bin(mat, cls, a, b, x, y, a_out="", b_out=""):
    e = _expr(mat, cls, x, y)
    mel.connect_material_expressions(a, a_out, e, "A")
    mel.connect_material_expressions(b, b_out, e, "B")
    return e


def _lerp(mat, a, b, alpha, x, y, a_out="", b_out="", al_out=""):
    e = _expr(mat, unreal.MaterialExpressionLinearInterpolate, x, y)
    mel.connect_material_expressions(a, a_out, e, "A")
    mel.connect_material_expressions(b, b_out, e, "B")
    mel.connect_material_expressions(alpha, al_out, e, "Alpha")
    return e


def _fresh_material(name):
    full = f"{SHARED}/{name}"
    if eal.does_asset_exist(full):
        mat = eal.load_asset(full)
    else:
        mat = atools.create_asset(name, SHARED, unreal.Material, unreal.MaterialFactoryNew())
    mel.delete_all_material_expressions(mat)
    return mat


def _defaults():
    # Defaults must match each sampler's colour space or the whole material fails to compile (checkerboard).
    white = eal.load_asset(f"{SHARED_TEX}/T_NZCar_White_D")
    flat = eal.load_asset("/Engine/EngineMaterials/DefaultNormal")
    return white, flat


def _white_linear():
    return eal.load_asset(f"{SHARED_TEX}/T_NZCar_White_R")


def build_surface_master(name="M_NZCar_Surface", masked=False):
    """Opaque default-lit PBR with optional source textures, detail normal and lamp emissive."""
    white, flat = _defaults()
    mat = _fresh_material(name)
    mat.set_editor_property("two_sided", True)
    if masked:
        mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
    S = unreal.MaterialSamplerType
    uv = _expr(mat, unreal.MaterialExpressionTextureCoordinate, -1500, 0)
    # base colour
    base_col = _vector(mat, "BaseColor", (0.5, 0.5, 0.5), -1100, -500)
    base_tex = _texparam(mat, "BaseTex", white, S.SAMPLERTYPE_COLOR, uv, -1100, -380)
    base = _bin(mat, unreal.MaterialExpressionMultiply, base_col, base_tex, -800, -440, "", "RGB")
    mel.connect_material_property(base, "", unreal.MaterialProperty.MP_BASE_COLOR)
    if masked:
        mel.connect_material_property(base_tex, "A", unreal.MaterialProperty.MP_OPACITY_MASK)
    # normal: source normal map * strength, plus tiled detail normal (leather grain, prism optics, weave ...)
    flat_n = _const3(mat, (0, 0, 1), -1100, 40)
    n_tex = _texparam(mat, "NormalTex", flat, S.SAMPLERTYPE_NORMAL, uv, -1100, 120)
    n_str = _scalar(mat, "NormalStrength", 1.0, -1100, 300)
    n1 = _lerp(mat, flat_n, n_tex, n_str, -800, 120, "", "RGB")
    d_tiling = _scalar(mat, "DetailTiling", 1.0, -1500, 380)
    uv_d = _bin(mat, unreal.MaterialExpressionMultiply, uv, d_tiling, -1300, 380)
    d_tex = _texparam(mat, "DetailNormalTex", flat, S.SAMPLERTYPE_NORMAL, uv_d, -1100, 400)
    d_str = _scalar(mat, "DetailStrength", 0.0, -1100, 580)
    d1 = _lerp(mat, flat_n, d_tex, d_str, -800, 400, "", "RGB")
    d_off = _bin(mat, unreal.MaterialExpressionSubtract, d1, flat_n, -620, 400)
    n_sum = _bin(mat, unreal.MaterialExpressionAdd, n1, d_off, -460, 200)
    n_norm = _expr(mat, unreal.MaterialExpressionNormalize, -300, 200)
    mel.connect_material_expressions(n_sum, "", n_norm, "")
    mel.connect_material_property(n_norm, "", unreal.MaterialProperty.MP_NORMAL)
    # roughness / metallic / specular (with optional glTF metal-rough texture and a roughness detail texture)
    rough = _scalar(mat, "Roughness", 0.5, -1100, 700)
    r_tex = _texparam(mat, "RoughTex", _white_linear(), S.SAMPLERTYPE_LINEAR_COLOR, uv, -1100, 780)
    r_mix = _scalar(mat, "RoughTexMix", 0.0, -1100, 960)
    r1 = _lerp(mat, rough, r_tex, r_mix, -800, 760, "", "R")
    mr_tex = _texparam(mat, "MRTex", _white_linear(), S.SAMPLERTYPE_LINEAR_COLOR, uv, -1100, 1040)
    mr_mix = _scalar(mat, "MRMix", 0.0, -1100, 1220)
    one = _expr(mat, unreal.MaterialExpressionConstant, -900, 1100)
    one.set_editor_property("r", 1.0)
    mr_r = _lerp(mat, one, mr_tex, mr_mix, -800, 1060, "", "G")
    r2 = _bin(mat, unreal.MaterialExpressionMultiply, r1, mr_r, -600, 800)
    mel.connect_material_property(r2, "", unreal.MaterialProperty.MP_ROUGHNESS)
    metal = _scalar(mat, "Metallic", 0.0, -1100, 1300)
    mr_m = _lerp(mat, one, mr_tex, mr_mix, -800, 1200, "", "B")
    m2 = _bin(mat, unreal.MaterialExpressionMultiply, metal, mr_m, -600, 1250)
    mel.connect_material_property(m2, "", unreal.MaterialProperty.MP_METALLIC)
    spec = _scalar(mat, "Specular", 0.5, -1100, 1400)
    mel.connect_material_property(spec, "", unreal.MaterialProperty.MP_SPECULAR)
    # emissive = EmissiveColor * EmissiveTex * (EmissiveBase + LampIntensity)
    e_col = _vector(mat, "EmissiveColor", (0, 0, 0), -1100, 1500)
    e_tex = _texparam(mat, "EmissiveTex", white, S.SAMPLERTYPE_COLOR, uv, -1100, 1620)
    e_base = _scalar(mat, "EmissiveBase", 0.0, -1100, 1800)
    lamp = _scalar(mat, "LampIntensity", 0.0, -1100, 1880)
    e_sum = _bin(mat, unreal.MaterialExpressionAdd, e_base, lamp, -800, 1840)
    e1 = _bin(mat, unreal.MaterialExpressionMultiply, e_col, e_tex, -800, 1560, "", "RGB")
    e2 = _bin(mat, unreal.MaterialExpressionMultiply, e1, e_sum, -600, 1600)
    mel.connect_material_property(e2, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    nzw.save_material_safe(mat)
    return mat


def build_paint_master():
    """Automotive paint: clear coat over a base layer. Same response in every light: no fresnel darkening tricks,
    the depth comes from the clear-coat reflection (Lumen reflections in Showcase)."""
    mat = _fresh_material("M_NZCar_Paint")
    mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_CLEAR_COAT)
    mat.set_editor_property("two_sided", True)
    col = _vector(mat, "BaseColor", (0.5, 0.008, 0.006), -900, -300)
    # backfaces (inside of panels / arches seen through gaps) render as dark primer, not bright paint
    tss = _expr(mat, unreal.MaterialExpressionTwoSidedSign, -900, -120)
    tss_c = _expr(mat, unreal.MaterialExpressionClamp, -720, -120)
    mel.connect_material_expressions(tss, "", tss_c, "")
    back = _const3(mat, (0.012, 0.012, 0.014), -720, -40)
    base = _lerp(mat, back, col, tss_c, -480, -200)
    mel.connect_material_property(base, "", unreal.MaterialProperty.MP_BASE_COLOR)
    for name, val, prop, y in (
        ("Metallic", 0.0, unreal.MaterialProperty.MP_METALLIC, 80),
        ("Roughness", 0.45, unreal.MaterialProperty.MP_ROUGHNESS, 160),
        ("Specular", 0.5, unreal.MaterialProperty.MP_SPECULAR, 240),
        ("ClearCoat", 1.0, unreal.MaterialProperty.MP_CUSTOM_DATA0, 320),
        ("ClearCoatRoughness", 0.035, unreal.MaterialProperty.MP_CUSTOM_DATA1, 400),
    ):
        mel.connect_material_property(_scalar(mat, name, val, -480, y), "", prop)
    nzw.save_material_safe(mat)
    return mat


def build_glass_master():
    mat = _fresh_material("M_NZCar_Glass")
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
    mat.set_editor_property("two_sided", True)
    for mode in ("TLM_SURFACE_FORWARD_SHADING", "TLM_SURFACE_PER_PIXEL_LIGHTING"):
        if hasattr(unreal.TranslucencyLightingMode, mode):
            mat.set_editor_property("translucency_lighting_mode", getattr(unreal.TranslucencyLightingMode, mode))
            break
    mel.connect_material_property(_vector(mat, "Tint", (0.02, 0.025, 0.03), -500, -200), "", unreal.MaterialProperty.MP_BASE_COLOR)
    # Fresnel: nearly clear looking through (inside view), reflective and darker at grazing angles (outside view)
    fres = _expr(mat, unreal.MaterialExpressionFresnel, -760, 40)
    fres.set_editor_property("exponent", 3.0)
    fres.set_editor_property("base_reflect_fraction", 0.04)
    op_lo = _scalar(mat, "Opacity", 0.18, -760, 160)
    op_hi = _scalar(mat, "OpacityGrazing", 0.75, -760, 240)
    op = _lerp(mat, op_lo, op_hi, fres, -520, 120)
    mel.connect_material_property(op, "", unreal.MaterialProperty.MP_OPACITY)
    for name, val, prop, y in (
        ("Roughness", 0.02, unreal.MaterialProperty.MP_ROUGHNESS, 80),
        ("Specular", 0.5, unreal.MaterialProperty.MP_SPECULAR, 160),
        ("Metallic", 0.0, unreal.MaterialProperty.MP_METALLIC, 320),
    ):
        mel.connect_material_property(_scalar(mat, name, val, -500, y), "", prop)
    nzw.save_material_safe(mat)
    return mat


def build_headlamp_light_function():
    """Light function for the headlamp spot lights: samples a beam pattern across the spot cone
    (TexCoord = cone UV). FlipU / FlipV handle the light-space axis convention."""
    mat = _fresh_material("M_NZCar_HeadlampLF")
    mat.set_editor_property("material_domain", unreal.MaterialDomain.MD_LIGHT_FUNCTION)
    uv = _expr(mat, unreal.MaterialExpressionTextureCoordinate, -1200, 0)
    one = _expr(mat, unreal.MaterialExpressionConstant2Vector, -1200, 120)
    one.set_editor_property("r", 1.0)
    one.set_editor_property("g", 1.0)
    inv = _bin(mat, unreal.MaterialExpressionSubtract, one, uv, -1000, 80)
    fu = _scalar(mat, "FlipU", 0.0, -1000, 200)
    fv = _scalar(mat, "FlipV", 0.0, -1000, 280)
    mu = _expr(mat, unreal.MaterialExpressionComponentMask, -850, 0)
    mu.set_editor_property("r", True)
    mel.connect_material_expressions(uv, "", mu, "")
    mv = _expr(mat, unreal.MaterialExpressionComponentMask, -850, 60)
    mv.set_editor_property("g", True)
    mel.connect_material_expressions(uv, "", mv, "")
    iu = _expr(mat, unreal.MaterialExpressionComponentMask, -850, 120)
    iu.set_editor_property("r", True)
    mel.connect_material_expressions(inv, "", iu, "")
    iv = _expr(mat, unreal.MaterialExpressionComponentMask, -850, 180)
    iv.set_editor_property("g", True)
    mel.connect_material_expressions(inv, "", iv, "")
    u2 = _lerp(mat, mu, iu, fu, -650, 40)
    v2 = _lerp(mat, mv, iv, fv, -650, 140)
    app = _expr(mat, unreal.MaterialExpressionAppendVector, -500, 80)
    mel.connect_material_expressions(u2, "", app, "A")
    mel.connect_material_expressions(v2, "", app, "B")
    tex = _texparam(mat, "Pattern", _white_linear(), unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR, app, -350, 60)
    gain = _scalar(mat, "Gain", 1.0, -350, 260)
    out = _bin(mat, unreal.MaterialExpressionMultiply, tex, gain, -150, 100, "R", "")
    mel.connect_material_property(out, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    nzw.save_material_safe(mat)
    return mat


def shared_ies():
    """Headlamp IES light profiles (TextureLightProfile)."""
    src = os.path.join(BUILD_ROOT, "_shared", "textures")
    for fp in sorted(glob.glob(os.path.join(src, "*.ies"))):
        stem = os.path.splitext(os.path.basename(fp))[0]
        full = f"{SHARED_TEX}/{stem}"
        if eal.does_asset_exist(full):
            eal.delete_asset(full)
        task = unreal.AssetImportTask()
        task.filename = fp
        task.destination_path = SHARED_TEX
        task.destination_name = stem
        task.replace_existing = True
        task.automated = True
        task.save = True
        atools.import_asset_tasks([task])
        if not eal.does_asset_exist(full):
            FAILURES.append(f"IES profile import failed: {fp}")


def shared_textures():
    src = os.path.join(BUILD_ROOT, "_shared", "textures")
    out = {}
    for fp in sorted(glob.glob(os.path.join(src, "*.png"))):
        stem = os.path.splitext(os.path.basename(fp))[0]
        is_n = stem.endswith("_N")
        is_lin = stem.endswith("_R")
        full = f"{SHARED_TEX}/{stem}"
        if eal.does_asset_exist(full):
            eal.delete_asset(full)
        out[stem] = nzw.import_texture(fp, SHARED_TEX, stem, is_normal=is_n, is_linear=is_lin)
    return out


def ensure_shared(force=False):
    marker = os.path.join(BUILD_ROOT, "_shared", f".ue_matlib_v{MATLIB_VERSION}")
    masters = {}
    have = all(eal.does_asset_exist(f"{SHARED}/{n}") for n in ("M_NZCar_Surface", "M_NZCar_SurfaceMasked", "M_NZCar_Paint", "M_NZCar_Glass"))
    if force or not have or not os.path.exists(marker):
        tex = shared_textures()
        shared_ies()
        masters["surface"] = build_surface_master()
        masters["masked"] = build_surface_master("M_NZCar_SurfaceMasked", masked=True)
        masters["paint"] = build_paint_master()
        masters["glass"] = build_glass_master()
        # light-function beam replaced by IES profiles; remove the old (non-compiling) asset
        if eal.does_asset_exist(f"{SHARED}/M_NZCar_HeadlampLF"):
            eal.delete_asset(f"{SHARED}/M_NZCar_HeadlampLF")
        open(marker, "w").write("ok\n")
    else:
        masters = {k: eal.load_asset(f"{SHARED}/{n}") for k, n in (("surface", "M_NZCar_Surface"), ("masked", "M_NZCar_SurfaceMasked"),
                                                                  ("paint", "M_NZCar_Paint"), ("glass", "M_NZCar_Glass"))}
        tex = {os.path.basename(a).split(".")[0]: eal.load_asset(a) for a in eal.list_assets(SHARED_TEX, recursive=False)}
    return masters, tex


# ------------------------------------------------------------------------------------------- role table
def role_defaults(role, T):
    """(master, scalars, vectors, textures) for a role. T = shared texture dict."""
    s, v, t = {}, {}, {}
    m = "surface"
    if role in ("paint",):
        m = "paint"
    elif role in ("rim", "caliper"):
        m = "paint"
        s.update(Metallic=1.0, Roughness=0.32, ClearCoat=1.0, ClearCoatRoughness=0.06)
        v["BaseColor"] = (0.55, 0.56, 0.57) if role == "rim" else (0.6, 0.01, 0.01)
    elif role in ("glass", "lens_clear"):
        m = "glass"
        if role == "lens_clear":
            v["Tint"] = (0.6, 0.62, 0.64)
            s.update(Opacity=0.07, Roughness=0.01, Specular=0.6)
        else:
            v["Tint"] = (0.010, 0.013, 0.016)
            s.update(Opacity=0.10, OpacityGrazing=0.8, Roughness=0.015, Specular=0.6)
    elif role == "skin":
        v["BaseColor"] = (0.86, 0.80, 0.77)
        t.update(DetailNormalTex=T.get("T_NZCar_Leather_N"))
        s.update(Roughness=0.46, Specular=0.35, NormalStrength=1.0, DetailStrength=0.12, DetailTiling=6.0)
    elif role == "eye":
        m = "masked"
        v["BaseColor"] = (1, 1, 1)
        s.update(Roughness=0.08, Specular=0.6)
    elif role == "hair":
        m = "masked"
        v["BaseColor"] = (1, 1, 1)
        s.update(Roughness=0.55, Specular=0.3)
    elif role == "cloth":
        v["BaseColor"] = (1, 1, 1)
        s.update(Roughness=0.85, Specular=0.3)
    elif role == "decal":
        m = "masked"
        s.update(Roughness=0.3)
        v["BaseColor"] = (1, 1, 1)
    elif role == "tyre_tread":
        t.update(BaseTex=T.get("T_NZCar_TyreTread_D"), NormalTex=T.get("T_NZCar_TyreTread_N"), RoughTex=T.get("T_NZCar_TyreTread_R"))
        v["BaseColor"] = (1, 1, 1)
        s.update(RoughTexMix=1.0, Specular=0.35)
    elif role == "tyre_sidewall":
        t.update(BaseTex=T.get("T_NZCar_TyreSidewall_D"), NormalTex=T.get("T_NZCar_TyreSidewall_N"), RoughTex=T.get("T_NZCar_TyreSidewall_R"))
        v["BaseColor"] = (1.5, 1.5, 1.5)
        s.update(RoughTexMix=1.0, Specular=0.35)
    elif role == "tyre":  # textured source tyre (sidewall art in the model's own atlas)
        v["BaseColor"] = (1, 1, 1)
        s.update(Roughness=0.82, Specular=0.35, Metallic=0.0)
    elif role == "brake_disc":
        t.update(BaseTex=T.get("T_NZCar_Disc_D"), NormalTex=T.get("T_NZCar_Disc_N"), RoughTex=T.get("T_NZCar_Disc_R"))
        v["BaseColor"] = (1, 1, 1)
        s.update(Metallic=1.0, RoughTexMix=1.0)
    elif role in ("leather", "leather_accent"):
        t.update(DetailNormalTex=T.get("T_NZCar_Leather_N"))
        v["BaseColor"] = (0.03, 0.028, 0.027) if role == "leather" else (0.3, 0.02, 0.02)
        s.update(DetailStrength=0.3, DetailTiling=1.0, Roughness=0.42, Specular=0.45)
    elif role == "alcantara":
        t.update(DetailNormalTex=T.get("T_NZCar_Liner_N"))
        v["BaseColor"] = (0.016, 0.016, 0.017)
        s.update(DetailStrength=0.12, DetailTiling=3.0, Roughness=0.95, Specular=0.3)
    elif role == "carbon":
        t.update(BaseTex=T.get("T_NZCar_Carbon_D"), NormalTex=T.get("T_NZCar_Carbon_N"))
        v["BaseColor"] = (1.6, 1.6, 1.6)
        s.update(Roughness=0.14, Specular=0.6, NormalStrength=0.6)
    elif role in ("plastic_black", "rim_inner"):
        t.update(DetailNormalTex=T.get("T_NZCar_Liner_N"))
        v["BaseColor"] = (0.022, 0.022, 0.024)
        s.update(Roughness=0.62, Specular=0.4, DetailStrength=0.18, DetailTiling=2.0)
    elif role == "plastic_gloss":
        v["BaseColor"] = (0.010, 0.010, 0.011)
        s.update(Roughness=0.12, Specular=0.6)
    elif role == "plastic_grey":
        v["BaseColor"] = (0.08, 0.08, 0.085)
        s.update(Roughness=0.55)
    elif role == "metal_black":
        v["BaseColor"] = (0.035, 0.035, 0.038)
        s.update(Metallic=0.8, Roughness=0.28)
    elif role == "metal_brushed":
        v["BaseColor"] = (0.55, 0.56, 0.57)
        s.update(Metallic=1.0, Roughness=0.32)
    elif role == "chrome":
        v["BaseColor"] = (0.92, 0.92, 0.93)
        s.update(Metallic=1.0, Roughness=0.06)
    elif role == "mirror":
        v["BaseColor"] = (0.55, 0.57, 0.6)
        s.update(Metallic=1.0, Roughness=0.04)
    elif role == "carpet":
        t.update(DetailNormalTex=T.get("T_NZCar_Liner_N"))
        v["BaseColor"] = (0.018, 0.018, 0.019)
        s.update(Roughness=0.95, Specular=0.25, DetailStrength=0.12, DetailTiling=3.0)
    elif role == "liner":
        t.update(DetailNormalTex=T.get("T_NZCar_Liner_N"))
        v["BaseColor"] = (0.014, 0.014, 0.015)
        s.update(Roughness=0.88, Specular=0.3, DetailStrength=0.9)
    elif role == "grille":
        t.update(BaseTex=T.get("T_NZCar_Grille_D"), NormalTex=T.get("T_NZCar_Grille_N"), RoughTex=T.get("T_NZCar_Grille_R"))
        v["BaseColor"] = (1, 1, 1)
        s.update(Metallic=0.5, RoughTexMix=1.0)
    elif role == "trim_red":
        v["BaseColor"] = (0.35, 0.01, 0.01)
        s.update(Roughness=0.3)
    elif role.startswith("lamp_"):
        t.update(DetailNormalTex=T.get("T_NZCar_LensPrism_N"))
        s.update(Roughness=0.05, Specular=0.65, DetailStrength=0.85, EmissiveBase=0.0, LampIntensity=0.0)
        if role == "lamp_tail":
            v.update(BaseColor=(0.20, 0.004, 0.004), EmissiveColor=(14.0, 0.30, 0.10))
        elif role == "lamp_indicator":
            v.update(BaseColor=(0.32, 0.12, 0.005), EmissiveColor=(10.0, 4.0, 0.2))
        elif role == "lamp_reverse":
            v.update(BaseColor=(0.5, 0.5, 0.52), EmissiveColor=(8.0, 8.0, 8.0))
        else:  # lamp_head: chrome-backed reflector look when off
            v.update(BaseColor=(0.62, 0.64, 0.67), EmissiveColor=(16.0, 16.0, 15.0))
            s.update(Metallic=0.85, Roughness=0.08)
    elif role == "mirror_live":   # texture bound at runtime to a rear-view scene capture
        v.update(BaseColor=(0.02, 0.02, 0.02), EmissiveColor=(1.0, 1.0, 1.0))
        s.update(Roughness=0.05, Specular=0.6, EmissiveBase=0.9)
    elif role == "readout":       # texture bound at runtime to a canvas with live speed / gear
        v.update(BaseColor=(0.0, 0.0, 0.0), EmissiveColor=(1.0, 1.0, 1.0))
        s.update(Roughness=0.2, Specular=0.4, EmissiveBase=1.2)
    elif role == "gauge":
        v.update(BaseColor=(1, 1, 1), EmissiveColor=(1.0, 1.0, 1.0))
        s.update(Roughness=0.18, Specular=0.45, EmissiveBase=0.55)
    elif role == "plate":
        v["BaseColor"] = (1, 1, 1)
        s.update(Roughness=0.32, Metallic=0.25)
    elif role == "badge":
        v["BaseColor"] = (1, 1, 1)
        s.update(Roughness=0.12, Metallic=0.2, Specular=0.7)
    else:
        v["BaseColor"] = (0.03, 0.03, 0.03)
        s.update(Roughness=0.6)
    return m, s, v, {k: x for k, x in t.items() if x is not None}


ROLE_LOOK_ONLY = {"leather", "leather_accent", "alcantara", "plastic_black", "plastic_gloss", "plastic_grey", "metal_black",
                  "metal_brushed", "chrome", "carpet", "caliper", "brake_disc", "rim_inner", "grille", "liner", "mirror"}

PAINT_FINISH = {"solid": (0.0, 0.25), "metallic": (0.55, 0.36), "pearl": (0.35, 0.33), "matte": (0.0, 0.7)}


def make_mi(path, name, parent):
    full = f"{path}/{name}"
    if eal.does_asset_exist(full):
        mi = eal.load_asset(full)
    else:
        mi = atools.create_asset(name, path, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(mi, parent)
    try:
        mel.clear_all_material_instance_parameters(mi)
    except Exception:
        pass
    return mi


def import_car(car_dir, masters, T):
    man = json.load(open(os.path.join(car_dir, "manifest.json")))
    Id = man["Id"]
    dest = man["asset_dir"]
    tex_dest = dest + "/Textures"
    paints = []
    ge = os.path.join(car_dir, "garage_entry.json")
    if os.path.exists(ge):
        paints = json.load(open(ge)).get("paints", [])
    role_params = man.get("role_params", {})

    car_tex = {}

    def car_texture(rel, is_normal=False, is_linear=False):
        if not rel:
            return None
        fp = rel if os.path.isabs(rel) else os.path.join(REPO, rel)
        stem = os.path.splitext(os.path.basename(fp))[0]
        if not stem.startswith("T_"):
            stem = "T_" + stem
        key = (stem, is_normal)
        if key not in car_tex:
            full = f"{tex_dest}/{stem}"
            if eal.does_asset_exist(full):
                eal.delete_asset(full)
            car_tex[key] = nzw.import_texture(fp, tex_dest, stem, is_normal=is_normal, is_linear=is_linear)
        return car_tex[key]

    mis = {}
    for slot, info in man["slots"].items():
        role = info["role"]
        master, s, v, t = role_defaults(role, T)
        rp = dict(role_params.get(role, {}))
        rp.update(info.get("params", {}))
        if role == "paint" and paints:
            p0 = paints[0]
            v["BaseColor"] = tuple(p0["color"])
            met, rough = PAINT_FINISH.get(p0.get("finish", "solid"), (0.0, 0.5))
            s.update(Metallic=met, Roughness=rough)
        if "base_color" in rp:
            v["BaseColor"] = tuple(rp["base_color"])
        for key, pname in (("metallic", "Metallic"), ("roughness", "Roughness"), ("clear_coat", "ClearCoat"),
                           ("clear_coat_roughness", "ClearCoatRoughness"), ("specular", "Specular")):
            if key in rp:
                s[pname] = float(rp[key])
        if "texture" in rp:
            tx = car_texture(rp["texture"])
            if tx:
                t["BaseTex"] = tx
                v["BaseColor"] = (1, 1, 1)
        src = dict(info.get("textures", {}))
        # Cabin and hardware roles take their look from the shared role materials: a model's packed atlas colour and
        # metal-rough maps on these surfaces gave glossy, speckled or silver results (991.2 / 992). Keep only the
        # normal map, at reduced strength, for shape detail.
        if role in ROLE_LOOK_ONLY:
            src.pop("base", None)
            src.pop("mr", None)
            src.pop("emissive", None)
            if src.get("normal"):
                s["NormalStrength"] = 0.5
        if master in ("surface", "masked"):
            if src.get("base"):
                t["BaseTex"] = car_texture(src["base"])
                f = info.get("source_factors", {}).get("base_color", [1, 1, 1, 1])
                v["BaseColor"] = (f[0], f[1], f[2])
            elif role == "tyre":
                v["BaseColor"] = (0.034, 0.034, 0.036)
                if role in ("lamp_tail", "lamp_indicator", "lamp_reverse"):
                    t["EmissiveTex"] = t["BaseTex"]
            if src.get("normal"):
                t["NormalTex"] = car_texture(src["normal"], is_normal=True)
            if src.get("mr") and role not in ("tyre",):
                t["MRTex"] = car_texture(src["mr"], is_linear=True)
                s["MRMix"] = 1.0
            if src.get("emissive"):
                t["EmissiveTex"] = car_texture(src["emissive"])
        mi = make_mi(dest, f"MI_{Id}_{slot}", masters[master])
        for k, val in s.items():
            mel.set_material_instance_scalar_parameter_value(mi, k, float(val))
        for k, val in v.items():
            mel.set_material_instance_vector_parameter_value(mi, k, unreal.LinearColor(val[0], val[1], val[2], 1.0))
        for k, val in t.items():
            if val:
                mel.set_material_instance_texture_parameter_value(mi, k, val)
        eal.save_loaded_asset(mi)
        mis[slot] = mi

    for key, mesh_name in man["meshes"].items():
        obj = os.path.join(car_dir, f"{mesh_name}.obj")
        sm = nzw.import_obj_mesh(obj, dest, mesh_name, disable_nanite=True, gen_collision=False)
        if not sm:
            unreal.log_warning(f"[NZVehicleImport] import failed: {obj}")
            continue
        for si, smat in enumerate(sm.get_editor_property("static_materials")):
            sn = str(smat.material_slot_name)
            mi = mis.get(sn) or mis.get(sn.split("__")[0])
            if mi:
                sm.set_material(si, mi)
            else:
                FAILURES.append(f"{mesh_name}: slot '{sn}' has no role material")
        eal.save_loaded_asset(sm)
    log(f"{Id}: {len(man['meshes'])} meshes, {len(mis)} material instances -> {dest}")


FAILURES = []
CHECK_PATH = os.path.join(REPO, "data", "work", "vehicles", "import_check.json")


def verify_car_assets(man):
    """Every section of every imported mesh must use an MI whose parent is one of the shared masters."""
    masters = {f"{SHARED}/{n}" for n in ("M_NZCar_Surface", "M_NZCar_SurfaceMasked", "M_NZCar_Paint", "M_NZCar_Glass")}
    for key, mesh_name in man["meshes"].items():
        sm = eal.load_asset(f"{man['asset_dir']}/{mesh_name}")
        if not isinstance(sm, unreal.StaticMesh):
            FAILURES.append(f"{mesh_name}: mesh missing after import")
            continue
        for si, smat in enumerate(sm.get_editor_property("static_materials")):
            mi = smat.material_interface
            parent = mi.get_editor_property("parent") if isinstance(mi, unreal.MaterialInstanceConstant) else None
            ppath = parent.get_path_name().split(".")[0] if parent else ""
            if mi is None or ppath not in masters:
                FAILURES.append(f"{mesh_name}: section {si} '{smat.material_slot_name}' material={mi.get_name() if mi else None} parent={ppath or None}")


def import_all(only=None, force_shared=False):
    masters, T = ensure_shared(force=force_shared)
    if only is None:
        only = os.environ.get("NZ_CAR_IDS", "")
    ids = [x for x in only.split(",") if x] if isinstance(only, str) else list(only)
    n = 0
    for mf in sorted(glob.glob(os.path.join(BUILD_ROOT, "*", "manifest.json"))):
        car_dir = os.path.dirname(mf)
        if ids and os.path.basename(car_dir) not in ids:
            continue
        import_car(car_dir, masters, T)
        verify_car_assets(json.load(open(os.path.join(car_dir, "manifest.json"))))
        n += 1
    os.makedirs(os.path.dirname(CHECK_PATH), exist_ok=True)
    json.dump({"imported": n, "failures": FAILURES}, open(CHECK_PATH, "w"), indent=1)
    if FAILURES:
        for f in FAILURES:
            unreal.log_error(f"[NZVehicleImport] FAIL {f}")
    log(f"imported {n} cars, {len(FAILURES)} failures (see {CHECK_PATH})")


if __name__ == "__main__":
    import_all(force_shared=os.environ.get("NZ_FORCE_SHARED", "0") == "1")
