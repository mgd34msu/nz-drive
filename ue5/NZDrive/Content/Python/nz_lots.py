"""NZ-Drive lots and street dressing (lots agent): fences, walls, gates, driveways, paths, letterboxes, bins,
clotheslines, tanks, retaining walls, parked cars.

Asset step (its own phase, never inside the level phase):  NZ_BUILD_PHASE=lots  -> build_assets()
    imports data/assets/lots/meshes/*.obj, data/assets/lots/cars/*.glb, textures, and builds the materials
    under /Game/Lots.
Level hook '# @nz-hook lots prop,structure lots' in setup_nz_world.py -> spawn(world_ctx)
    only places existing assets (seconds), and is a no-op unless NZ_LOTS=1 (coordinator rule until the hook is
    accepted for integration).

Placement data: ue5/NZDrive/Content/NZData/lots/*.json (scripts/lots/build_lot_plan.py, build_street_parking.py),
2D only: every height comes from the landscape loaded at spawn (UNZCivilLibrary.ProbeGroundHeights), so the
terrain can be replaced and the lots re-ground without a rebuild of the plan. Everything is spawned per 200 m
cell through nz_streaming.spawn_instances (kind 'prop' for small things and cars, 'structure' for driveways,
paths and retaining walls).
"""
import hashlib
import json
import math
import os

import unreal

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../.."))
NZDATA = os.path.join(ROOT, "ue5/NZDrive/Content/NZData")
LOTS = os.path.join(NZDATA, "lots")
MESH_DIR = os.path.join(ROOT, "data/assets/lots/meshes")
CAR_DIR = os.path.join(ROOT, "data/assets/lots/cars")
LTEX = os.path.join(ROOT, "data/assets/lots/textures")
ARCH = os.path.join(ROOT, "data/assets/textures_arch_1k")
ROADTEX = os.path.join(ROOT, "data/assets/polyhaven_roads")
TEX2K = os.path.join(ROOT, "data/assets/textures_2k")
PKG = "/Game/Lots"
mel = unreal.MaterialEditingLibrary
MP = unreal.MaterialProperty
eal = unreal.EditorAssetLibrary


def _log(msg):
    unreal.log(f"[NZLots] {msg}")


def _hf(*keys):
    h = hashlib.sha1("|".join(str(k) for k in keys).encode()).digest()
    return int.from_bytes(h[:4], "little") / 2 ** 32


# ------------------------------------------------------------------------------------------------ materials
# slot -> (kind, params). kind: paint (rgb, rough, metal) | uv (tex stem dir, tint, uv scale m, rough) |
# world (box-mapped world UV; tex, tint, metres per tile) | masked (tex)
PAINT = {
    "Mat_Lot_WhitePaint": ((0.80, 0.80, 0.77), 0.5, 0.0), "Mat_Lot_BlackAlu": ((0.018, 0.018, 0.02), 0.45, 0.6),
    "Mat_Lot_Wire": ((0.42, 0.42, 0.41), 0.4, 0.9), "Mat_Lot_Galv": ((0.47, 0.48, 0.48), 0.45, 0.85),
    "Mat_Lot_Line": ((0.75, 0.75, 0.72), 0.5, 0.0), "Mat_Lot_Dark": ((0.012, 0.012, 0.013), 0.6, 0.0),
    "Mat_Lot_Charcoal": ((0.035, 0.037, 0.04), 0.45, 0.3), "Mat_Lot_Steel": ((0.6, 0.6, 0.6), 0.3, 0.9),
    "Mat_Lot_LB_Red": ((0.40, 0.025, 0.02), 0.45, 0.2), "Mat_Lot_LB_Green": ((0.03, 0.14, 0.05), 0.45, 0.2),
    "Mat_Lot_LB_Black": ((0.02, 0.02, 0.02), 0.45, 0.2), "Mat_Lot_LB_White": ((0.75, 0.75, 0.72), 0.45, 0.1),
    "Mat_Lot_LB_Yellow": ((0.62, 0.42, 0.02), 0.45, 0.1), "Mat_Lot_LB_Blue": ((0.03, 0.07, 0.25), 0.45, 0.2),
    "Mat_Lot_BinBody": ((0.035, 0.07, 0.045), 0.55, 0.0), "Mat_Lot_LidRed": ((0.40, 0.03, 0.02), 0.5, 0.0),
    "Mat_Lot_LidYellow": ((0.66, 0.46, 0.02), 0.5, 0.0), "Mat_Lot_TankGreen": ((0.05, 0.10, 0.06), 0.6, 0.0),
    "Mat_Lot_Oxblood": ((0.16, 0.025, 0.025), 0.45, 0.3), "Mat_Lot_PostRed": ((0.45, 0.05, 0.02), 0.45, 0.1),
    "Mat_Lot_ShelterGlass": ((0.08, 0.10, 0.11), 0.08, 0.2), "Mat_Lot_Chalk": ((0.03, 0.035, 0.03), 0.8, 0.0),
}
UVTEX = {   # slot -> (diffuse path, normal path, rough path, tint rgb, metres per tile)
    "Mat_Lot_Timber": (f"{ARCH}/weathered_plank_siding_1k", (0.78, 0.70, 0.62), 1.2),
    "Mat_Lot_Stain": (f"{ARCH}/black_painted_planks_1k", (0.55, 0.42, 0.34), 1.2),
    "Mat_Lot_SilverTimber": (f"{ARCH}/weathered_plank_siding_1k", (0.82, 0.80, 0.76), 1.2),
    "Mat_Lot_Batten": (f"{ARCH}/weathered_plank_siding_1k", (0.85, 0.82, 0.72), 1.2),
    "Mat_Lot_PinePost": (f"{ARCH}/weathered_plank_siding_1k", (0.80, 0.82, 0.70), 1.0),
    "Mat_Lot_Schist": (f"{ARCH}/stacked_stone_wall_1k", (0.95, 0.93, 0.90), 1.6),
    "Mat_Lot_Render": (f"{ARCH}/painted_plaster_wall_1k", (0.92, 0.90, 0.84), 2.0),
    "Mat_Lot_Concrete": (f"{ROADTEX}/brushed_concrete_2_2k", (0.95, 0.95, 0.93), 2.0),
}
WORLDTEX = {  # world box-mapped (retaining walls, slab surfaces): (texture base, tint, metres per tile)
    "Mat_Lot_SchistWorld": (f"{ARCH}/stacked_stone_wall_1k", (0.95, 0.93, 0.9), 1.6),
    "Mat_Lot_BlockWorld": (f"{ARCH}/precast_concrete_wall_1k", (0.9, 0.9, 0.88), 2.4),
    "Mat_Lot_SleeperWorld": (f"{ARCH}/oak_wood_planks_1k", (0.45, 0.38, 0.30), 1.2),
    "Mat_Lot_CribWorld": (f"{ARCH}/precast_concrete_wall_1k", (0.8, 0.8, 0.78), 1.2),
    "Surf_concrete": (f"{ROADTEX}/brushed_concrete_2_2k", (0.95, 0.95, 0.93), 2.5),
    "Surf_asphalt": (f"{ROADTEX}/clean_asphalt_2k", (0.85, 0.85, 0.86), 3.0),
    "Surf_aggregate": (f"{ROADTEX}/tarred_gravel_2k", (1.05, 1.0, 0.95), 1.8),
    "Surf_pavers": (f"{LTEX}/T_Lot_Pavers", (1.0, 1.0, 1.0), 2.0),
    "Surf_gravel": (f"{TEX2K}/gravel_road_2k", (1.08, 1.04, 0.98), 2.5),
    "Surf_schistflag": (f"{LTEX}/T_Lot_Flagstone", (1.0, 1.0, 1.0), 2.0),
}
CAR_COLOURS = [  # NZ fleet: white, silver and grey dominate
    ("White", (0.78, 0.78, 0.76), .26), ("Silver", (0.42, 0.43, 0.44), .2), ("Grey", (0.12, 0.125, 0.13), .14),
    ("Black", (0.012, 0.012, 0.014), .12), ("Blue", (0.02, 0.06, 0.20), .08), ("Red", (0.32, 0.02, 0.02), .07),
    ("Green", (0.03, 0.08, 0.04), .04), ("Champagne", (0.42, 0.36, 0.26), .05), ("Bronze", (0.16, 0.10, 0.06), .04)]


def _tex(path_noext, kind="srgb"):
    """import a texture file (jpg or png) once into /Game/Lots/Textures."""
    for ext in (".jpg", ".png"):
        for suf in ("",):
            fp = path_noext + suf + ext
            if os.path.exists(fp):
                break
        else:
            continue
        break
    else:
        return None
    name = "T_" + os.path.basename(path_noext).replace("T_", "")
    full = f"{PKG}/Textures/{name}"
    if eal.does_asset_exist(full):
        return eal.load_asset(full)
    task = unreal.AssetImportTask()
    task.filename = fp
    task.destination_path = f"{PKG}/Textures"
    task.destination_name = name
    task.replace_existing = True
    task.automated = True
    task.save = True
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    t = eal.load_asset(full)
    if isinstance(t, unreal.Texture2D):
        if kind == "normal":
            t.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
            t.set_editor_property("srgb", False)
        elif kind == "linear":
            t.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_MASKS)
            t.set_editor_property("srgb", False)
        eal.save_loaded_asset(t)
    return t


def _texset(base):
    """(diffuse, normal, rough) for a Poly Haven style base path .../name_1k or .../T_Lot_X."""
    if os.path.basename(base).startswith("T_Lot"):
        return _tex(base + "_diff"), _tex(base + "_nor", "normal"), None
    return _tex(base + "_diff"), (_tex(base + "_nor_gl", "normal") or _tex(base + "_nor", "normal")), _tex(base + "_rough", "linear")


def _new_mat(name):
    full = f"{PKG}/Materials/{name}"
    m = eal.load_asset(full)
    if m is None:
        m = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, f"{PKG}/Materials", unreal.Material, unreal.MaterialFactoryNew())
    mel.delete_all_material_expressions(m)
    m.set_editor_property("used_with_instanced_static_meshes", True)
    try:
        m.set_editor_property("used_with_nanite", True)
    except Exception:
        pass
    return m


def _e(m, cls, x, y, **kw):
    e = mel.create_material_expression(m, cls, x, y)
    for k, v in kw.items():
        e.set_editor_property(k, v)
    return e


def _save(m):
    if os.environ.get("NZ_NULL_RHI", "0") != "1":
        mel.recompile_material(m)
    eal.save_loaded_asset(m)


def _master_paint():
    m = _new_mat("M_Lot_Paint")
    col = _e(m, unreal.MaterialExpressionVectorParameter, -800, 0, parameter_name="Colour", default_value=unreal.LinearColor(0.5, 0.5, 0.5, 1))
    wp = _e(m, unreal.MaterialExpressionWorldPosition, -1000, 200)
    nz = _e(m, unreal.MaterialExpressionNoise, -800, 200, scale=0.02, levels=3, output_min=0.85, output_max=1.1)
    mel.connect_material_expressions(wp, "", nz, "Position")
    mul = _e(m, unreal.MaterialExpressionMultiply, -500, 0)
    mel.connect_material_expressions(col, "", mul, "A")
    mel.connect_material_expressions(nz, "", mul, "B")
    mel.connect_material_property(mul, "", MP.MP_BASE_COLOR)
    r = _e(m, unreal.MaterialExpressionScalarParameter, -500, 200, parameter_name="Roughness", default_value=0.5)
    mel.connect_material_property(r, "", MP.MP_ROUGHNESS)
    me = _e(m, unreal.MaterialExpressionScalarParameter, -500, 300, parameter_name="Metallic", default_value=0.0)
    mel.connect_material_property(me, "", MP.MP_METALLIC)
    _save(m)
    return m


def _master_tex(world):
    """mesh-UV (world=False) or world box-mapped (world=True) textured surface with tint and tiling."""
    m = _new_mat("M_Lot_World" if world else "M_Lot_UV")
    scale = _e(m, unreal.MaterialExpressionScalarParameter, -1600, 400, parameter_name="MetresPerTile", default_value=1.0)
    if world:
        wp = _e(m, unreal.MaterialExpressionWorldPosition, -1800, 0)
        inv = _e(m, unreal.MaterialExpressionDivide, -1400, 300)
        k = _e(m, unreal.MaterialExpressionConstant, -1600, 300, r=1.0 / 100.0)
        mel.connect_material_expressions(k, "", inv, "A")
        mel.connect_material_expressions(scale, "", inv, "B")
        sc = _e(m, unreal.MaterialExpressionMultiply, -1400, 0)
        mel.connect_material_expressions(wp, "", sc, "A")
        mel.connect_material_expressions(inv, "", sc, "B")
        xy = _e(m, unreal.MaterialExpressionComponentMask, -1200, -100, r=True, g=True, b=False, a=False)
        xz = _e(m, unreal.MaterialExpressionComponentMask, -1200, 0, r=True, g=False, b=True, a=False)
        yz = _e(m, unreal.MaterialExpressionComponentMask, -1200, 100, r=False, g=True, b=True, a=False)
        for e_ in (xy, xz, yz):
            mel.connect_material_expressions(sc, "", e_, "")
        nrm = _e(m, unreal.MaterialExpressionVertexNormalWS, -1400, 500)
        ab = _e(m, unreal.MaterialExpressionAbs, -1200, 500)
        mel.connect_material_expressions(nrm, "", ab, "")
        nz_ = _e(m, unreal.MaterialExpressionComponentMask, -1050, 450, r=False, g=False, b=True, a=False)
        nx_ = _e(m, unreal.MaterialExpressionComponentMask, -1050, 550, r=True, g=False, b=False, a=False)
        mel.connect_material_expressions(ab, "", nz_, "")
        mel.connect_material_expressions(ab, "", nx_, "")
        # side faces: x-facing -> yz, else xz ; top: xy
        side = _e(m, unreal.MaterialExpressionIf, -900, 50)
        mel.connect_material_expressions(nx_, "", side, "A")
        half = _e(m, unreal.MaterialExpressionConstant, -1050, 650, r=0.7071)
        mel.connect_material_expressions(half, "", side, "B")
        mel.connect_material_expressions(yz, "", side, "AGreaterThanB")
        mel.connect_material_expressions(xz, "", side, "ALessThanB")
        mel.connect_material_expressions(xz, "", side, "AEqualsB")
        uv = _e(m, unreal.MaterialExpressionIf, -750, 0)
        mel.connect_material_expressions(nz_, "", uv, "A")
        mel.connect_material_expressions(half, "", uv, "B")
        mel.connect_material_expressions(xy, "", uv, "AGreaterThanB")
        mel.connect_material_expressions(side, "", uv, "ALessThanB")
        mel.connect_material_expressions(side, "", uv, "AEqualsB")
    else:
        tc = _e(m, unreal.MaterialExpressionTextureCoordinate, -1400, 0)
        uv = _e(m, unreal.MaterialExpressionDivide, -1000, 0)
        mel.connect_material_expressions(tc, "", uv, "A")
        mel.connect_material_expressions(scale, "", uv, "B")
    d = _e(m, unreal.MaterialExpressionTextureSampleParameter2D, -500, -100, parameter_name="Diffuse")
    n = _e(m, unreal.MaterialExpressionTextureSampleParameter2D, -500, 200, parameter_name="Normal")
    n.set_editor_property("sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL)
    r = _e(m, unreal.MaterialExpressionTextureSampleParameter2D, -500, 500, parameter_name="Rough")
    r.set_editor_property("sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_GRAYSCALE)
    for t in (d, n, r):
        mel.connect_material_expressions(uv, "", t, "UVs")
    tint = _e(m, unreal.MaterialExpressionVectorParameter, -500, -300, parameter_name="Tint", default_value=unreal.LinearColor(1, 1, 1, 1))
    wp2 = _e(m, unreal.MaterialExpressionWorldPosition, -700, -450)
    nz = _e(m, unreal.MaterialExpressionNoise, -500, -450, scale=0.01, levels=2, output_min=0.88, output_max=1.08)
    mel.connect_material_expressions(wp2, "", nz, "Position")
    mul = _e(m, unreal.MaterialExpressionMultiply, -250, -150)
    mel.connect_material_expressions(d, "RGB", mul, "A")
    mel.connect_material_expressions(tint, "", mul, "B")
    mul2 = _e(m, unreal.MaterialExpressionMultiply, -100, -150)
    mel.connect_material_expressions(mul, "", mul2, "A")
    mel.connect_material_expressions(nz, "", mul2, "B")
    mel.connect_material_property(mul2, "", MP.MP_BASE_COLOR)
    mel.connect_material_property(n, "RGB", MP.MP_NORMAL)
    rs = _e(m, unreal.MaterialExpressionScalarParameter, -250, 650, parameter_name="RoughScale", default_value=1.0)
    rm = _e(m, unreal.MaterialExpressionMultiply, -100, 500)
    mel.connect_material_expressions(r, "R", rm, "A")
    mel.connect_material_expressions(rs, "", rm, "B")
    mel.connect_material_property(rm, "", MP.MP_ROUGHNESS)
    _save(m)
    return m


def _master_masked():
    m = _new_mat("M_Lot_Masked")
    m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
    m.set_editor_property("two_sided", True)
    tc = _e(m, unreal.MaterialExpressionTextureCoordinate, -700, 0)
    t = _e(m, unreal.MaterialExpressionTextureSampleParameter2D, -500, 0, parameter_name="Diffuse")
    mel.connect_material_expressions(tc, "", t, "UVs")
    mel.connect_material_property(t, "RGB", MP.MP_BASE_COLOR)
    mel.connect_material_property(t, "A", MP.MP_OPACITY_MASK)
    me = _e(m, unreal.MaterialExpressionConstant, -300, 200, r=0.85)
    mel.connect_material_property(me, "", MP.MP_METALLIC)
    _save(m)
    return m


def _mi(name, parent, scalars=None, vectors=None, textures=None):
    full = f"{PKG}/Materials/{name}"
    mi = eal.load_asset(full) or unreal.AssetToolsHelpers.get_asset_tools().create_asset(
        name, f"{PKG}/Materials", unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(mi, parent)
    for k, v in (scalars or {}).items():
        mel.set_material_instance_scalar_parameter_value(mi, k, float(v))
    for k, v in (vectors or {}).items():
        mel.set_material_instance_vector_parameter_value(mi, k, unreal.LinearColor(v[0], v[1], v[2], 1.0))
    for k, v in (textures or {}).items():
        if v:
            mel.set_material_instance_texture_parameter_value(mi, k, v)
    eal.save_loaded_asset(mi)
    return mi


def build_materials():
    paint = _master_paint()
    uvm = _master_tex(False)
    wm = _master_tex(True)
    msk = _master_masked()
    mats = {}
    for slot, (rgb, rough, met) in PAINT.items():
        mats[slot] = _mi("MI" + slot[3:], paint, {"Roughness": rough, "Metallic": met}, {"Colour": rgb})
    for slot, (base, tint, mpt) in UVTEX.items():
        d, n, r = _texset(base)
        mats[slot] = _mi("MI" + slot[3:], uvm, {"MetresPerTile": mpt}, {"Tint": tint}, {"Diffuse": d, "Normal": n, "Rough": r})
    for slot, (base, tint, mpt) in WORLDTEX.items():
        d, n, r = _texset(base)
        mats[slot] = _mi("MI_Lot_" + slot.replace("Mat_Lot_", ""), wm, {"MetresPerTile": mpt, "RoughScale": 1.0 if r else 0.0},
                         {"Tint": tint}, {"Diffuse": d, "Normal": n, "Rough": r})
    mats["Mat_Lot_ChainMesh"] = _mi("MI_Lot_ChainMesh", msk, textures={"Diffuse": _tex(os.path.join(LTEX, "T_Lot_ChainLink"))})
    mats["Mat_Lot_Surface"] = mats["Surf_concrete"]
    for name, rgb, _w in CAR_COLOURS:
        _mi(f"MI_Lot_CarPaint_{name}", paint, {"Roughness": 0.22, "Metallic": 0.55 if name in ("Silver", "Grey", "Champagne", "Bronze", "Blue") else 0.1},
            {"Colour": rgb})
    return mats


# ------------------------------------------------------------------------------------------------ meshes
def _import_obj(path, name, mats, collision):
    full = f"{PKG}/Meshes/{name}"
    if eal.does_asset_exist(full):
        eal.delete_asset(full)
    task = unreal.AssetImportTask()
    task.filename = path
    task.destination_path = f"{PKG}/Meshes"
    task.destination_name = name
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
    sm = eal.load_asset(full)
    if not isinstance(sm, unreal.StaticMesh):
        return None
    sub = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    try:
        ns = sub.get_nanite_settings(sm)
        ns.set_editor_property("enabled", False)
        sub.set_nanite_settings(sm, ns, apply_changes=True)
    except Exception:
        pass
    try:
        sub.remove_collisions(sm)
        if collision:
            sub.add_simple_collisions(sm, unreal.ScriptCollisionShapeType.BOX)
    except Exception as ex:
        unreal.log_warning(f"[NZLots] collision {name}: {ex}")
    for i, s in enumerate(sm.get_editor_property("static_materials")):
        slot = str(s.material_slot_name)
        for k, m in mats.items():
            if slot == k or slot.startswith(k + "_") or slot.endswith(k):
                sm.set_material(i, m)
                break
    eal.save_loaded_asset(sm)
    return sm


COLLIDE = ("SM_Lot_Fence", "SM_Lot_Wall", "SM_Lot_Pier", "SM_Lot_Retain", "SM_Lot_Gate", "SM_Lot_Letterbox", "SM_Lot_WaterTank",
           "SM_Lot_Post", "SM_Lot_Bench", "SM_Lot_LitterBin", "SM_Lot_Bollard", "SM_Lot_BusShelter", "SM_Lot_PayMachine",
           "SM_Lot_PicnicTable")


def _import_car(path, name):
    dest = f"{PKG}/Cars/{name}"
    if eal.does_directory_exist(dest):
        eal.delete_directory(dest)
    pipe = unreal.InterchangeGenericAssetsPipeline()
    try:
        msh = pipe.get_editor_property("mesh_pipeline")
        msh.set_editor_property("build_nanite", True)
        msh.set_editor_property("import_static_meshes", True)
        msh.set_editor_property("import_skeletal_meshes", False)
        msh.set_editor_property("combine_static_meshes", True)
        msh.set_editor_property("collision", False)
    except Exception as ex:
        unreal.log_warning(f"[NZLots] car pipeline: {ex}")
    task = unreal.AssetImportTask()
    task.filename = path
    task.destination_path = dest
    task.replace_existing = True
    task.automated = True
    task.save = True
    ov = unreal.InterchangePipelineStackOverride()
    ov.add_pipeline(pipe)
    task.options = ov
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    sm = None
    for ap in eal.list_assets(dest, recursive=True):
        o = eal.load_asset(ap)
        if isinstance(o, unreal.StaticMesh):
            sm = o
    if sm is None:
        return None
    sub = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    try:
        ns = sub.get_nanite_settings(sm)
        ns.set_editor_property("enabled", True)
        sub.set_nanite_settings(sm, ns, apply_changes=True)
    except Exception:
        pass
    try:
        sub.remove_collisions(sm)
        sub.add_simple_collisions(sm, unreal.ScriptCollisionShapeType.BOX)
    except Exception:
        pass
    eal.save_loaded_asset(sm)
    return sm


STATE = os.path.join(ROOT, "data/work/lots/import_state.json")


def build_assets():
    """Incremental: a mesh or car is re-imported only when its source file changed (NZ_LOTS_FORCE=1 forces all),
    so a repeat asset step stays short."""
    force = os.environ.get("NZ_LOTS_FORCE", "0") == "1"
    state = {}
    if os.path.exists(STATE) and not force:
        try:
            state = json.load(open(STATE))
        except Exception:
            state = {}
    mats = build_materials()

    def stale(fp, asset_path):
        key = os.path.relpath(fp, ROOT)
        mt = os.path.getmtime(fp)
        return force or state.get(key) != mt or not eal.does_asset_exist(asset_path), key, mt
    n = 0
    for fn in sorted(os.listdir(MESH_DIR)):
        if fn.endswith(".obj"):
            nm = fn[:-4]
            fp = os.path.join(MESH_DIR, fn)
            st, key, mt = stale(fp, f"{PKG}/Meshes/{nm}")
            if st and _import_obj(fp, nm, mats, nm.startswith(COLLIDE)):
                n += 1
                state[key] = mt
    nc = 0
    mp = os.path.join(CAR_DIR, "cars_manifest.json")
    if os.path.exists(mp):
        man = json.load(open(mp))
        for name in man:
            fp = os.path.join(CAR_DIR, name + ".glb")
            if not os.path.exists(fp):
                continue
            st, key, mt = stale(fp, f"{PKG}/Cars/{name}")
            if st and _import_car(fp, name):
                nc += 1
                state[key] = mt
    json.dump(state, open(STATE, "w"), indent=0)
    _log(f"assets: {n} lot meshes and {nc} cars (re)imported, {len(mats)} materials")


# ------------------------------------------------------------------------------------------------ spawn
def _probe(world_ctx, pts):
    if not pts:
        return []
    zs = unreal.NZCivilLibrary.probe_ground_heights(world_ctx, [unreal.Vector2D(x, y) for x, y in pts], -1.0e9)
    return [None if z < -1.0e8 else z for z in zs]


_BOUNDS = []


def _in_area(x, y, margin=0.0):
    """scratch builds: only the area under test (bounds read once); full builds: everything."""
    if not _BOUNDS:
        b = None
        try:
            import nz_assembly
            b = nz_assembly.scratch_bounds() if nz_assembly.scratch_name() else None
        except Exception:
            b = None
        _BOUNDS.append(b)
    b = _BOUNDS[0]
    if b is None:
        return True
    return b[0] - margin <= x <= b[2] + margin and b[1] - margin <= y <= b[3] + margin


def _xf(x, y, z, yaw=0.0, pitch=0.0, roll=0.0, sx=1.0, sy=1.0, sz=1.0):
    return unreal.Transform(location=unreal.Vector(x, y, z), rotation=unreal.Rotator(roll=roll, pitch=pitch, yaw=yaw),
                            scale=unreal.Vector(sx, sy, sz))


def _slab_xforms(world_ctx, segs, dz=4.0, ov=15.0):
    """[x0, y0, x1, y1, width_cm] -> unit-slab transforms grounded at both ends and rolled to the cross-slope."""
    pts = []
    for s in segs:
        dx, dy = s[2] - s[0], s[3] - s[1]
        L = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / L, dx / L
        mx, my = 0.5 * (s[0] + s[2]), 0.5 * (s[1] + s[3])
        hw = max(0.5 * s[4], 30.0)
        pts += [(s[0], s[1]), (s[2], s[3]), (mx + nx * hw, my + ny * hw), (mx - nx * hw, my - ny * hw)]
    zs = _probe(world_ctx, pts)
    xfs = []
    for k, s in enumerate(segs):
        za, zb, zr, zl = zs[4 * k: 4 * k + 4]
        if None in (za, zb, zr, zl):
            continue
        dx, dy = s[2] - s[0], s[3] - s[1]
        L = math.hypot(dx, dy)
        if L < 5:
            continue
        ux, uy = dx / L, dy / L
        hw = max(0.5 * s[4], 30.0)
        yaw = math.degrees(math.atan2(dy, dx))
        pitch = math.degrees(math.atan2(zb - za, L))
        roll = -math.degrees(math.atan2(zr - zl, 2 * hw))
        xfs.append(_xf(s[0] - ux * ov, s[1] - uy * ov, za + dz, yaw, pitch, roll, (math.hypot(L, zb - za) + 2 * ov) / 100.0, s[4] / 100.0, 1.0))
    return xfs


def _load(name):
    return eal.load_asset(f"{PKG}/Meshes/{name}")


NOMINAL = {"SM_Lot_FencePostWire": 400.0, "SM_Lot_FenceChain": 280.0, "SM_Lot_WallBlock": 200.0, "SM_Lot_WallSchist": 200.0}
CULL = {  # mesh prefix -> (cull cm, shadow)
    "SM_Lot_FencePostWire": (16000.0, False), "SM_Lot_PostWire": (22000.0, True), "SM_Lot_Fence": (26000.0, True),
    "SM_Lot_Post": (18000.0, True), "SM_Lot_Wall": (30000.0, True), "SM_Lot_Pier": (22000.0, True),
    "SM_Lot_Gate": (22000.0, True), "SM_Lot_CattleStop": (15000.0, True), "SM_Lot_Letterbox": (12000.0, True),
    "SM_Lot_Bin": (9000.0, True), "SM_Lot_Clothesline": (12000.0, True), "SM_Lot_WaterTank": (30000.0, True),
    "SM_Lot_BusShelter": (25000.0, True), "SM_Lot_Bollard": (12000.0, True), "SM_Lot_Bistro": (9000.0, True),
    "SM_Lot_Bench": (12000.0, True), "SM_Lot_LitterBin": (12000.0, True), "SM_Lot_SandwichBoard": (8000.0, True),
    "SM_Lot_TrolleyShelter": (20000.0, True),
}


def _cull(mesh):
    for k in sorted(CULL, key=len, reverse=True):
        if mesh.startswith(k):
            return CULL[k]
    return (15000.0, True)


def spawn(world_ctx):
    import nz_streaming as S
    if not os.path.isdir(LOTS) or not eal.does_asset_exist(f"{PKG}/Meshes/SM_Lot_Slab"):
        _log("no lots data or assets (run the 'lots' asset phase): skipped")
        return 0
    stats = {}
    total = 0

    def emit(mesh_name, xfs, kind="prop", materials=None, collision=False, cull=None, shadow=None, label=None):
        nonlocal total
        if not xfs:
            return
        sm = _load(mesh_name) if isinstance(mesh_name, str) else mesh_name
        if sm is None:
            _log(f"missing mesh {mesh_name}")
            return
        c, sh = _cull(mesh_name if isinstance(mesh_name, str) else "")
        S.spawn_instances(sm, xfs, kind=kind, name=label or f"NZLots_{mesh_name}", materials=materials, collision=collision,
                          cast_shadow=sh if shadow is None else shadow, cull_distance_cm=cull or c)
        stats[label or mesh_name] = stats.get(label or mesh_name, 0) + len(xfs)
        total += len(xfs)

    # ---------------- fences: bays, posts, gates
    F = json.load(open(os.path.join(LOTS, "lots_fences.json")))
    for mesh, segs in F["bay_meshes"].items():
        segs = [s for s in segs if _in_area(s[0], s[1], 500.0)]
        pts = []
        for s in segs:
            pts += [(s[0], s[1]), (s[2], s[3])]
        zs = _probe(world_ctx, pts)
        xfs = []
        nom = NOMINAL.get(mesh, 240.0)
        tan10 = math.tan(math.radians(10.0))
        for k, s in enumerate(segs):
            za, zb = zs[2 * k], zs[2 * k + 1]
            if za is None or zb is None:
                continue
            dx, dy = s[2] - s[0], s[3] - s[1]
            L = math.hypot(dx, dy)
            if L < 20:
                continue
            dz = zb - za
            yaw = math.degrees(math.atan2(dy, dx))
            if abs(dz) <= L * tan10:
                pitch = math.degrees(math.atan2(dz, L))
                xfs.append(_xf(s[0], s[1], za - 2.0, yaw, pitch, 0.0, math.hypot(L, dz) / nom, 1.0, 1.0))
            else:
                xfs.append(_xf(s[0], s[1], 0.5 * (za + zb) - 4.0, yaw, 0.0, 0.0, L / nom, 1.0, 1.0))
        emit(mesh, xfs, collision=mesh.startswith(COLLIDE) and "PostWire" not in mesh)
    for mesh, ps in F["posts"].items():
        ps = [p for p in ps if _in_area(p[0], p[1], 500.0)]
        zs = _probe(world_ctx, [(p[0], p[1]) for p in ps])
        xfs = [_xf(p[0], p[1], z, p[2] if len(p) > 2 else 0.0) for p, z in zip(ps, zs) if z is not None]
        emit(mesh, xfs)
    for mesh, gs in F["gates"].items():
        gs = [g for g in gs if _in_area(g[0], g[1], 500.0)]
        zs = _probe(world_ctx, [(g[0], g[1]) for g in gs])
        xfs = []
        for g, z in zip(gs, zs):
            if z is None:
                continue
            yaw = g[2]
            w = g[3] * 100.0
            if mesh in ("SM_Lot_GateFarm", "SM_Lot_GateTimber5"):
                nomw = 420.0 if mesh == "SM_Lot_GateFarm" else 360.0
                a = math.radians(yaw)
                # hinge at one side of the opening; the meshes start at x = 0
                x0, y0 = g[0] - math.cos(a) * w / 2, g[1] - math.sin(a) * w / 2
                xfs.append(_xf(x0, y0, z, yaw, 0, 0, w / nomw, 1, 1))
            elif mesh == "SM_Lot_CattleStop":
                a = math.radians(yaw)
                xfs.append(_xf(g[0] - math.cos(a) * 190.0, g[1] - math.sin(a) * 190.0, z, yaw))
            else:
                a = math.radians(yaw)
                xfs.append(_xf(g[0] - math.cos(a) * 50.0, g[1] - math.sin(a) * 50.0, z, yaw))
        emit(mesh, xfs, collision=mesh != "SM_Lot_CattleStop")
    # ---------------- props (lot furniture + town-centre street furniture)
    P = json.load(open(os.path.join(LOTS, "lots_props.json")))
    sp = os.path.join(LOTS, "lots_street_props.json")
    if os.path.exists(sp):
        for mesh, lst in json.load(open(sp))["meshes"].items():
            P["meshes"].setdefault(mesh, []).extend(lst)
    for mesh, lst in P["meshes"].items():
        lst = [t for t in lst if _in_area(t[0], t[1], 300.0)]
        zs = _probe(world_ctx, [(t[0], t[1]) for t in lst])
        xfs = []
        for t, z in zip(lst, zs):
            if z is None:
                continue
            sx = t[3] if (len(t) > 3 and mesh == "SM_Lot_LetterboxRowRail") else 1.0
            xfs.append(_xf(t[0], t[1], z, t[2], 0, 0, sx, 1, 1))
        emit(mesh, xfs, collision=mesh.startswith(COLLIDE))
    # ---------------- slabs: driveways, aprons, paths, gravel aprons (kind structure: part of the built HLOD)
    SL = json.load(open(os.path.join(LOTS, "lots_slabs.json")))
    slab = _load("SM_Lot_Slab")
    for surf, segs in SL["surfaces"].items():
        segs = [s for s in segs if _in_area(s[0], s[1], 300.0)]
        key = surf.replace("path_", "")
        mi = eal.load_asset(f"{PKG}/Materials/MI_Lot_Surf_{key}")
        pts = []
        for s in segs:
            dx, dy = s[2] - s[0], s[3] - s[1]
            L = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / L, dx / L
            mx, my = 0.5 * (s[0] + s[2]), 0.5 * (s[1] + s[3])
            hw = 0.5 * s[4]
            pts += [(s[0], s[1]), (s[2], s[3]), (mx + nx * hw, my + ny * hw), (mx - nx * hw, my - ny * hw)]
        zs = _probe(world_ctx, pts)
        xfs = []
        for k, s in enumerate(segs):
            za, zb, zr, zl = zs[4 * k: 4 * k + 4]
            if None in (za, zb, zr, zl):
                continue
            dx, dy = s[2] - s[0], s[3] - s[1]
            L = math.hypot(dx, dy)
            if L < 10:
                continue
            ux, uy = dx / L, dy / L
            yaw = math.degrees(math.atan2(dy, dx))
            pitch = math.degrees(math.atan2(zb - za, L))
            # +Y (UE right of travel) is (nx, ny) = (-uy, ux) side 'r'
            roll = -math.degrees(math.atan2(zr - zl, s[4]))
            ov = 15.0     # overlap the next slab so bends and grade changes never open a gap
            xfs.append(_xf(s[0] - ux * ov, s[1] - uy * ov, za + 4.0, yaw, pitch, roll,
                           (math.hypot(L, zb - za) + 2 * ov) / 100.0, s[4] / 100.0, 1.0))
        emit(slab, xfs, kind="structure", materials=[mi] if mi else None, cull=40000.0, shadow=False, label=f"NZLots_Slab_{surf}")
    # ---------------- car parks: asphalt seal tiles, white bay lines, trolley shelters
    cpp = os.path.join(LOTS, "lots_carparks.json")
    if os.path.exists(cpp):
        CP = json.load(open(cpp))
        for key, mat, dz, label in (("seal", "MI_Lot_Surf_asphalt", 3.0, "NZLots_CarparkSeal"), ("lines", "MI_Lot_WhitePaint", 4.5, "NZLots_BayLines")):
            segs = [s for s in CP.get(key, []) if _in_area(s[0], s[1], 300.0)]
            xfs = _slab_xforms(world_ctx, segs, dz, 10.0 if key == "seal" else 0.0)
            emit(slab, xfs, kind="structure" if key == "seal" else "prop", materials=[eal.load_asset(f"{PKG}/Materials/{mat}")],
                 cull=40000.0 if key == "seal" else 15000.0, shadow=False, label=label)
        for mesh, lst in CP.get("props", {}).items():
            lst = [t for t in lst if _in_area(t[0], t[1], 300.0)]
            zs = _probe(world_ctx, [(t[0], t[1]) for t in lst])
            emit(mesh, [_xf(t[0], t[1], z, t[2]) for t, z in zip(lst, zs) if z is not None], collision=True, cull=20000.0)
    # ---------------- retaining walls
    W = json.load(open(os.path.join(LOTS, "lots_walls.json")))
    wall_x = {}
    for w in W["walls"]:
        pts = [p for p in w["pts"]]
        if not _in_area(pts[0][0], pts[0][1], 300.0):
            continue
        mesh = W["meshes"].get(w["type"], "SM_Lot_RetainBlock")
        for a, b in zip(pts[:-1], pts[1:]):
            dx, dy = b[0] - a[0], b[1] - a[1]
            L = math.hypot(dx, dy)
            if L < 20:
                continue
            nx, ny = -dy / L, dx / L
            wall_x.setdefault(mesh, []).append((a, b, nx, ny, w["h"], w["high"]))
    for mesh, segs in wall_x.items():
        pts = []
        for a, b, nx, ny, h, hi in segs:
            m = (0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1]))
            pts += [(m[0] + nx * 150, m[1] + ny * 150), (m[0] - nx * 150, m[1] - ny * 150)]
        zs = _probe(world_ctx, pts)
        xfs = []
        for k, (a, b, nx, ny, h, hi) in enumerate(segs):
            z1, z2 = zs[2 * k], zs[2 * k + 1]
            if z1 is None or z2 is None:
                continue
            # local +Y (right of a->b in UE) must point at the retained (high) ground
            hz, lz = (z1, z2) if z1 >= z2 else (z2, z1)
            high_is_n = z1 >= z2
            # UE right of travel a->b is (-uy, ux) rotated: with yaw along a->b, local +Y = (-sin, cos) = (nx, ny)
            if not high_is_n:
                a, b = b, a
            dx, dy = b[0] - a[0], b[1] - a[1]
            L = math.hypot(dx, dy)
            height = max(float(h), hz - lz + 10.0)
            height = min(height, 350.0)
            yaw = math.degrees(math.atan2(dy, dx))
            xfs.append(_xf(a[0], a[1], hz + 8.0 - height, yaw, 0, 0, L / 100.0, 1.0, height / 100.0))
        emit(mesh, xfs, kind="structure", collision=True, cull=35000.0)
    # ---------------- parked cars
    _spawn_cars(world_ctx, emit, stats)
    _log(f"spawned {total} instances: {json.dumps(stats)[:3000]}")
    return total


def _car_models():
    mp = os.path.join(CAR_DIR, "cars_manifest.json")
    if not os.path.exists(mp):
        return {}
    man = json.load(open(mp))
    out = {}
    fronts = {}
    fp = os.path.join(CAR_DIR, "cars_front.json")
    if os.path.exists(fp):
        fronts = json.load(open(fp))
    for name, info in man.items():
        sm = None
        for ap in eal.list_assets(f"{PKG}/Cars/{name}", recursive=True) if eal.does_directory_exist(f"{PKG}/Cars/{name}") else []:
            o = eal.load_asset(ap)
            if isinstance(o, unreal.StaticMesh):
                sm = o
        if sm is None:
            continue
        if fronts.get(name, {}).get("exclude"):
            continue
        paint_idx = None
        for i, s in enumerate(sm.get_editor_property("static_materials")):
            if str(s.material_slot_name).lower().startswith("paint"):
                paint_idx = i
        out.setdefault(info["class"], []).append((name, sm, paint_idx, float(fronts.get(name, {}).get("yaw", 0.0))))
    return out


def _spawn_cars(world_ctx, emit, stats):
    models = _car_models()
    if not models:
        _log("no parked-car models imported: cars skipped")
        return
    cars = []
    for fn in ("lots_cars_lots.json", "lots_cars_street.json"):
        p = os.path.join(LOTS, fn)
        if os.path.exists(p):
            cars += json.load(open(p))["cars"]
    cars = [c for c in cars if _in_area(c[0], c[1], 300.0)]
    # ground: highest of landscape and any road / slab surface just above it
    zs = _probe(world_ctx, [(c[0], c[1]) for c in cars])
    buckets = {}
    colours = [(n, w) for n, _rgb, w in CAR_COLOURS]
    for c, z in zip(cars, zs):
        if z is None:
            continue
        x, y, yaw, cls = c[0], c[1], c[2], c[3]
        lst = models.get(cls) or models.get("hatch") or next(iter(models.values()))
        name, sm, pidx, yoff = lst[int(_hf("m", round(x), round(y)) * len(lst)) % len(lst)]
        r = _hf("c", round(x), round(y))
        acc = 0.0
        col = colours[-1][0]
        for n, w in colours:
            acc += w
            if r <= acc:
                col = n
                break
        zr = _surface_z(world_ctx, x, y, z)
        buckets.setdefault((name, col), (sm, pidx, []))[2].append(_xf(x, y, zr + 1.0, yaw + yoff))
    for (name, col), (sm, pidx, xfs) in buckets.items():
        mats = None
        if pidx is not None:
            mi = eal.load_asset(f"{PKG}/Materials/MI_Lot_CarPaint_{col}")
            mats = [sm.get_material(i) for i in range(pidx + 1)]   # keep the model's own materials, recolour the paint
            if mi:
                mats[pidx] = mi
        emit(sm, xfs, kind="prop", materials=mats, collision=True, cull=30000.0, shadow=True, label=f"NZLots_Car_{name}_{col}")


def _surface_z(world_ctx, x, y, z_land):
    """road deck / slab top just above the landscape (cars sit on the road mesh, not the carved landscape)."""
    try:
        hits = unreal.SystemLibrary.line_trace_multi(world_ctx, unreal.Vector(x, y, z_land + 120.0), unreal.Vector(x, y, z_land - 40.0),
                                                     unreal.TraceTypeQuery.TRACE_TYPE_QUERY1, False, [],
                                                     unreal.DrawDebugTrace.NONE, True)
    except Exception:
        return z_land
    best = z_land
    for h in hits or []:
        try:
            t = h.to_tuple()
            loc = t[4]
            actor = t[9]
            lab = actor.get_actor_label() if actor else ""
        except Exception:
            continue
        if lab.startswith(("NZLots_Car", "NZB_", "NZ_Urban")):
            continue
        if z_land - 5.0 <= loc.z <= z_land + 60.0:
            best = max(best, loc.z)
    return best
