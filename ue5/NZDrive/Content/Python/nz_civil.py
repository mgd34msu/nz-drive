"""NZ-Drive v55 civil structures, signage and roadside hardware (civil-structures agent).

Phase "civil" (NZ_BUILD_PHASE=civil): import meshes (data/assets/civil/meshes), sign atlases
(data/assets/civil/signs) and build materials under /Game/Civil.
Level assembly (called from setup_nz_world.py section 7):
  override_road_actor(actor, r)   after nz_roads.configure_road_actor: turns off the road actor's own fences, EMPs,
                                  chevrons and guardrails (this module supplies them) and hands bridges it models
                                  the deck-only switch.
  spawn_all(world_ctx)            signs (civil_signs.json), roadside hardware (civil_roadside.json) and bridge
                                  structures (civil_bridges.json), bucketed per streaming cell.

Streaming: every instance is assigned to a square cell (CELL_CM, origin CELL_ORIGIN; overridable by
map_manifest.json "streaming" {"cell_cm", "origin_cm"} or the helper in NZ_STREAMING.md once published). One host
actor per (cell, mesh group); bridges are one actor each.
"""
import json
import math
import os

import unreal

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../.."))
NZDATA = os.path.join(ROOT, "ue5/NZDrive/Content/NZData")
MESH_DIR = os.path.join(ROOT, "data/assets/civil/meshes")
SIGN_DIR = os.path.join(ROOT, "data/assets/civil/signs")
MESH_PKG = "/Game/Civil/Meshes"
TEX_PKG = "/Game/Civil/Textures"
MAT_PKG = "/Game/Civil/Materials"
CELL_CM = 20000.0   # NZ_STREAMING.md grid "Main": 200 m cells from (0, 0)
CELL_ORIGIN = (0.0, 0.0)
mel = unreal.MaterialEditingLibrary
MP = unreal.MaterialProperty

# material slot name -> (material asset, rgb, roughness, metallic, emissive)
PAINTS = {
    "Mat_Galv": ("M_Civil_Galvanised", (0.42, 0.43, 0.42), 0.48, 0.85, 0.0),
    "Mat_Timber": ("M_Civil_TimberGuard", (0.33, 0.29, 0.22), 0.85, 0.0, 0.0),
    "Mat_FenceTimber": ("M_Civil_FencePost", (0.30, 0.28, 0.24), 0.9, 0.0, 0.0),
    "Mat_Waratah": ("M_Civil_Waratah", (0.10, 0.11, 0.10), 0.55, 0.3, 0.0),
    "Mat_FenceWire": ("M_Civil_FenceWire", (0.48, 0.48, 0.46), 0.42, 0.9, 0.0),
    "Mat_EMPWhite": ("M_Civil_EMPWhite", (0.80, 0.80, 0.77), 0.45, 0.0, 0.0),
    "Mat_EMPOrange": ("M_Civil_EMPOrange", (0.90, 0.20, 0.02), 0.45, 0.0, 0.02),
    "Mat_EMPRed": ("M_Civil_EMPRed", (0.55, 0.03, 0.03), 0.45, 0.0, 0.0),
    "Mat_ReflWhite": ("M_Civil_ReflWhite", (0.85, 0.85, 0.85), 0.2, 0.0, 0.15),
    "Mat_ReflYellow": ("M_Civil_ReflYellow", (0.85, 0.55, 0.02), 0.2, 0.0, 0.15),
    "Mat_Delineator": ("M_Civil_TerminalDelineator", (0.85, 0.62, 0.02), 0.35, 0.0, 0.05),
    "Mat_LuminaireBody": ("M_Civil_LuminaireBody", (0.20, 0.21, 0.22), 0.4, 0.6, 0.0),
    "Mat_LuminaireLens": ("M_Civil_LuminaireLens", (0.75, 0.74, 0.70), 0.15, 0.0, 0.0),
    "Mat_PaintBlack": ("M_Civil_PaintBlack", (0.025, 0.027, 0.03), 0.45, 0.2, 0.0),
    "Mat_PaintGrey": ("M_Civil_PaintGrey", (0.18, 0.19, 0.19), 0.45, 0.2, 0.0),
    "Mat_PoleConcrete": ("M_Civil_PoleConcrete", (0.46, 0.45, 0.42), 0.85, 0.0, 0.0),
    "Mat_PoleTimber": ("M_Civil_PoleTimber", (0.27, 0.23, 0.18), 0.88, 0.0, 0.0),
    "Mat_PoleTimberArm": ("M_Civil_PoleTimberArm", (0.25, 0.22, 0.17), 0.88, 0.0, 0.0),
    "Mat_Insulator": ("M_Civil_Insulator", (0.32, 0.30, 0.27), 0.25, 0.0, 0.0),
    "Mat_TransformerGrey": ("M_Civil_TransformerGrey", (0.36, 0.40, 0.38), 0.5, 0.2, 0.0),
    "Mat_Conductor": ("M_Civil_Conductor", (0.25, 0.25, 0.24), 0.5, 0.8, 0.0),
    "Mat_Concrete": ("M_Civil_Concrete", (0.48, 0.47, 0.44), 0.88, 0.0, 0.0),
    "Mat_PipeDark": ("M_Civil_PipeDark", (0.02, 0.02, 0.02), 0.9, 0.0, 0.0),
    "Mat_SignalHousing": ("M_Civil_SignalHousing", (0.02, 0.02, 0.02), 0.5, 0.0, 0.0),
    "Mat_SignalBackboard": ("M_Civil_SignalBackboard", (0.02, 0.02, 0.02), 0.5, 0.0, 0.0),
    "Mat_SignalRed": ("M_Civil_SignalRed", (0.25, 0.01, 0.01), 0.2, 0.0, 0.0),
    "Mat_SignalAmber": ("M_Civil_SignalAmber", (0.25, 0.10, 0.0), 0.2, 0.0, 0.0),
    "Mat_SignalGreen": ("M_Civil_SignalGreen", (0.0, 0.40, 0.18), 0.2, 0.0, 4.0),
    "Mat_Steel": ("M_Civil_BridgeSteel", (0.30, 0.31, 0.32), 0.55, 0.7, 0.0),
    "Mat_Weathering": ("M_Civil_WeatheringSteel", (0.20, 0.085, 0.04), 0.75, 0.3, 0.0),
    "Mat_StructConcrete": ("M_Civil_StructConcrete", (0.52, 0.51, 0.48), 0.86, 0.0, 0.0),
    "Mat_OldConcrete": ("M_Civil_OldConcrete", (0.45, 0.43, 0.39), 0.9, 0.0, 0.0),
    "Mat_Schist": ("M_Civil_Schist", (0.34, 0.32, 0.28), 0.9, 0.0, 0.0),
    "Mat_DeckTimber": ("M_Civil_DeckTimber", (0.30, 0.25, 0.19), 0.85, 0.0, 0.0),
    "Mat_TrussTimber": ("M_Civil_TrussTimber", (0.26, 0.22, 0.17), 0.85, 0.0, 0.0),
    "Mat_GateSteel": ("M_Civil_GateSteel", (0.42, 0.44, 0.45), 0.55, 0.6, 0.0),
    "Mat_WhitePaint": ("M_Civil_WhitePaint", (0.78, 0.79, 0.78), 0.45, 0.1, 0.0),
    "Mat_GatePaint": ("M_Civil_GatePaint", (0.20, 0.27, 0.22), 0.6, 0.4, 0.0),
    "Mat_PathSurface": ("M_Civil_PathSurface", (0.38, 0.37, 0.35), 0.8, 0.0, 0.0),
    "Mat_Asphalt": ("M_Civil_BridgeAsphalt", (0.07, 0.07, 0.07), 0.8, 0.0, 0.0),
}

ROADSIDE_CULL = {  # mesh -> (cull cm, shadow, collision)
    "SM_NZFenceWires8": (12000.0, False, False), "SM_NZFenceWaratah": (14000.0, True, False), "SM_NZFencePost": (25000.0, True, False),
    "SM_NZFarmGate": (20000.0, True, True), "SM_NZEdgeMarker_B": (40000.0, True, False), "SM_NZEdgeMarker_C": (40000.0, True, False), "SM_NZEdgeMarker_Snow": (40000.0, True, False), "SM_NZSnowPole": (40000.0, True, False),
    "SM_NZWBeamBay": (45000.0, True, True), "SM_NZGuardPostTimber": (30000.0, True, False), "SM_NZGuardPostSteel": (30000.0, True, False),
    "SM_NZGuardTerminalHead": (40000.0, True, True), "SM_NZCulvertHeadwall": (20000.0, True, False),
    "SM_NZTrafficSignalPole": (40000.0, True, True), "SM_NZPowerPoleConcrete": (150000.0, True, True), "SM_NZPowerPoleTimber": (150000.0, True, True),
    "SM_NZPowerPoleHead": (80000.0, True, False), "SM_NZPoleTransformer": (60000.0, True, False),
}


def _log(msg):
    unreal.log(f"[NZCivil] {msg}")


def _cell_params():
    cell, origin = CELL_CM, CELL_ORIGIN
    try:
        m = json.load(open(os.path.join(NZDATA, "map_manifest.json")))
        s = ((m.get("streaming") or {}).get("grids") or {}).get("Main") or {}
        cell = float(s.get("cell_cm", cell))
        o = s.get("origin_cm")
        if o:
            origin = (float(o[0]), float(o[1]))
    except Exception:
        pass
    return cell, origin


def cell_of(x, y, cell, origin):
    return int(math.floor((x - origin[0]) / cell)), int(math.floor((y - origin[1]) / cell))


# ------------------------------------------------------------------------------------------------ assets
def _import_tex(src, name, alpha=False):
    full = f"{TEX_PKG}/{name}"
    if unreal.EditorAssetLibrary.does_asset_exist(full):
        unreal.EditorAssetLibrary.delete_asset(full)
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
        tex.set_editor_property("filter", unreal.TextureFilter.TF_TRILINEAR)
        tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_DEFAULT)
        try:
            tex.set_editor_property("max_texture_size", 4096)
        except Exception:
            pass
        unreal.EditorAssetLibrary.save_loaded_asset(tex)
    return tex


def _import_mesh(name, collision=False):
    src = os.path.join(MESH_DIR, f"{name}.obj")
    full = f"{MESH_PKG}/{name}"
    if not os.path.exists(src):
        return None
    if unreal.EditorAssetLibrary.does_asset_exist(full):
        unreal.EditorAssetLibrary.delete_asset(full)
    task = unreal.AssetImportTask()
    task.filename = src
    task.destination_path = MESH_PKG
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
        _assign_slots(sm)
        unreal.EditorAssetLibrary.save_loaded_asset(sm)
    return sm


def _new_material(name):
    full = f"{MAT_PKG}/{name}"
    mat = unreal.EditorAssetLibrary.load_asset(full)
    if mat is None:
        mat = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, MAT_PKG, unreal.Material, unreal.MaterialFactoryNew())
    mel.delete_all_material_expressions(mat)
    mat.set_editor_property("used_with_instanced_static_meshes", True)
    mat.set_editor_property("used_with_spline_meshes", True)
    return mat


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


def _paint(name, rgb, rough, metallic, emissive):
    """Weathered paint: base colour varied by large-scale world noise (+-12%) so repeated hardware never reads as
    identical plastic; roughness varied likewise."""
    mat = _new_material(name)
    bc = _expr(mat, unreal.MaterialExpressionConstant3Vector, -700, 0)
    bc.set_editor_property("constant", unreal.LinearColor(rgb[0], rgb[1], rgb[2], 1.0))
    wp = _expr(mat, unreal.MaterialExpressionWorldPosition, -900, 200)
    nz = _expr(mat, unreal.MaterialExpressionNoise, -700, 200)
    nz.set_editor_property("scale", 0.012)
    nz.set_editor_property("levels", 3)
    nz.set_editor_property("output_min", 0.88)
    nz.set_editor_property("output_max", 1.12)
    mel.connect_material_expressions(wp, "", nz, "Position")
    mul = _expr(mat, unreal.MaterialExpressionMultiply, -450, 0)
    mel.connect_material_expressions(bc, "", mul, "A")
    mel.connect_material_expressions(nz, "", mul, "B")
    mel.connect_material_property(mul, "", MP.MP_BASE_COLOR)
    rc = _expr(mat, unreal.MaterialExpressionMultiply, -450, 150)
    rc.set_editor_property("const_a", float(rough))
    mel.connect_material_expressions(nz, "", rc, "B")
    mel.connect_material_property(rc, "", MP.MP_ROUGHNESS)
    mc = _expr(mat, unreal.MaterialExpressionConstant, -450, 300)
    mc.set_editor_property("r", float(metallic))
    mel.connect_material_property(mc, "", MP.MP_METALLIC)
    if emissive > 0:
        em = _expr(mat, unreal.MaterialExpressionMultiply, -450, 400)
        em.set_editor_property("const_b", float(emissive))
        mel.connect_material_expressions(bc, "", em, "A")
        mel.connect_material_property(em, "", MP.MP_EMISSIVE_COLOR)
    _save_material(mat)
    return mat


def _sign_material(name, masked):
    """Sign face: atlas rect from per-instance custom data (u0, v0, du, dv); back face Aircraft Grey BS381C 693."""
    mat = _new_material(name)
    mat.set_editor_property("two_sided", True)
    if masked:
        mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
        mat.set_editor_property("opacity_mask_clip_value", 0.5)
    tc = _expr(mat, unreal.MaterialExpressionTextureCoordinate, -1400, 0)
    cds = []
    for i in range(4):
        c = _expr(mat, unreal.MaterialExpressionPerInstanceCustomData, -1400, 120 + 80 * i)
        c.set_editor_property("data_index", i)
        cds.append(c)
    off = _expr(mat, unreal.MaterialExpressionAppendVector, -1200, 120)
    mel.connect_material_expressions(cds[0], "", off, "A")
    mel.connect_material_expressions(cds[1], "", off, "B")
    scl = _expr(mat, unreal.MaterialExpressionAppendVector, -1200, 260)
    mel.connect_material_expressions(cds[2], "", scl, "A")
    mel.connect_material_expressions(cds[3], "", scl, "B")
    mul = _expr(mat, unreal.MaterialExpressionMultiply, -1050, 60)
    mel.connect_material_expressions(tc, "", mul, "A")
    mel.connect_material_expressions(scl, "", mul, "B")
    add = _expr(mat, unreal.MaterialExpressionAdd, -900, 60)
    mel.connect_material_expressions(mul, "", add, "A")
    mel.connect_material_expressions(off, "", add, "B")
    ts = _expr(mat, unreal.MaterialExpressionTextureSampleParameter2D, -700, 0)
    ts.set_editor_property("parameter_name", "Atlas")
    mel.connect_material_expressions(add, "", ts, "UVs")
    grey = _expr(mat, unreal.MaterialExpressionConstant3Vector, -700, 300)
    grey.set_editor_property("constant", unreal.LinearColor(0.33, 0.35, 0.32, 1.0))   # Aircraft Grey 693 (linear)
    sgn = _expr(mat, unreal.MaterialExpressionTwoSidedSign, -700, 420)
    sat = _expr(mat, unreal.MaterialExpressionSaturate, -550, 420)
    mel.connect_material_expressions(sgn, "", sat, "")
    lerp = _expr(mat, unreal.MaterialExpressionLinearInterpolate, -350, 100)
    mel.connect_material_expressions(grey, "", lerp, "A")
    mel.connect_material_expressions(ts, "RGB", lerp, "B")
    mel.connect_material_expressions(sat, "", lerp, "Alpha")
    mel.connect_material_property(lerp, "", MP.MP_BASE_COLOR)
    # retroreflective sheeting reads slightly brighter than paint in daylight; tiny emissive lift on the face only
    em = _expr(mat, unreal.MaterialExpressionMultiply, -350, 260)
    mel.connect_material_expressions(ts, "RGB", em, "A")
    em2 = _expr(mat, unreal.MaterialExpressionMultiply, -200, 260)
    mel.connect_material_expressions(em, "", em2, "A")
    mel.connect_material_expressions(sat, "", em2, "B")
    k = _expr(mat, unreal.MaterialExpressionConstant, -350, 360)
    k.set_editor_property("r", 0.06)
    mel.connect_material_expressions(k, "", em, "B")
    mel.connect_material_property(em2, "", MP.MP_EMISSIVE_COLOR)
    r = _expr(mat, unreal.MaterialExpressionConstant, -350, 480)
    r.set_editor_property("r", 0.38)
    mel.connect_material_property(r, "", MP.MP_ROUGHNESS)
    if masked:
        mel.connect_material_property(ts, "A", MP.MP_OPACITY_MASK)
    _save_material(mat)
    return mat


_MAT_CACHE = {}


def _mat(slot):
    if slot in _MAT_CACHE:
        return _MAT_CACHE[slot]
    spec = PAINTS.get(slot)
    m = unreal.EditorAssetLibrary.load_asset(f"{MAT_PKG}/{spec[0]}") if spec else None
    _MAT_CACHE[slot] = m
    return m


def _assign_slots(sm):
    mats = sm.get_editor_property("static_materials")
    for i, sml in enumerate(mats):
        nm = str(sml.get_editor_property("material_slot_name"))
        for slot in PAINTS:
            if nm == slot or nm.startswith(slot + "_") or nm.endswith(slot):
                m = _mat(slot)
                if m:
                    sm.set_material(i, m)
                break


def build_assets():
    for slot, (name, rgb, rough, met, em) in PAINTS.items():
        _paint(name, rgb, rough, met, em)
    _MAT_CACHE.clear()
    signs_masked = _sign_material("M_Civil_SignFace_Masked", True)
    signs_opaque = _sign_material("M_Civil_SignFace_Opaque", False)
    n_tex = 0
    for fn in sorted(os.listdir(SIGN_DIR)):
        if not (fn.startswith("NZSignAtlas") and fn.endswith(".png")):
            continue
        base = fn[:-4]
        tex = _import_tex(os.path.join(SIGN_DIR, fn), "T_" + base)
        parent = signs_masked if base.startswith("NZSignAtlasM") else signs_opaque
        mi_name = "MI_" + base
        full = f"{MAT_PKG}/{mi_name}"
        mi = unreal.EditorAssetLibrary.load_asset(full) or unreal.AssetToolsHelpers.get_asset_tools().create_asset(
            mi_name, MAT_PKG, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        mel.set_material_instance_parent(mi, parent)
        mel.set_material_instance_texture_parameter_value(mi, "Atlas", tex)
        unreal.EditorAssetLibrary.save_loaded_asset(mi)
        n_tex += 1
    n_mesh = 0
    for fn in sorted(os.listdir(MESH_DIR)):
        if fn.endswith(".obj"):
            name = fn[:-4]
            coll = name.startswith(("SM_NZBridge", "SM_NZWBeamBay", "SM_NZGuardTerminal", "SM_NZPowerPole", "SM_NZTrafficSignal", "SM_NZFarmGate")) and not name.startswith("SM_NZBridgeLOD")
            if _import_mesh(name, collision=coll):
                n_mesh += 1
    _log(f"civil assets: {n_mesh} meshes, {n_tex} sign atlas pages, {len(PAINTS)} paints")


# ------------------------------------------------------------------------------------------------ level
_BRIDGES = None


def _bridges():
    global _BRIDGES
    if _BRIDGES is None:
        try:
            _BRIDGES = {int(b["road_id"]): b for b in json.load(open(os.path.join(NZDATA, "civil_bridges.json")))["bridges"] if b.get("road_id")}
        except Exception:
            _BRIDGES = {}
    return _BRIDGES


def active():
    """Hooks are no-ops unless the civil agent's own cycle sets NZ_CIVIL=1 (coordinator rule until integration)."""
    if os.environ.get("NZ_CIVIL", "0") != "1":
        return False
    return (os.path.exists(os.path.join(NZDATA, "civil_roadside.json")) and hasattr(unreal, "NZCivilLibrary")
            and unreal.EditorAssetLibrary.does_asset_exist(f"{MESH_PKG}/SM_NZSignPlate"))


def override_road_actor(actor, r):
    """Minimal hook: the civil module supplies roadside hardware, so the road actor's own copies are turned off."""
    if not active():
        return
    def sp(k, v):
        try:
            actor.set_editor_property(k, v)
        except Exception:
            pass
    sp("RuralFenceMesh", None)          # removes the tan three-rail board fences
    sp("bEdgeMarkerPosts", False)
    sp("EdgeMarkerMesh", None)
    sp("MarkerPostMesh", None)
    sp("ChevronSignMesh", None)
    sp("bGenerateGuardrailsOnCurves", False)
    b = _bridges().get(int(r.get("id", 0)))
    if b:
        sp("bBuildBridgeStructure", False)
        sp("BridgePierMesh", None)
        sp("BridgePostMesh", None)
        seal = unreal.EditorAssetLibrary.load_asset(f"{MESH_PKG}/SM_NZBridgeSeal")
        if seal:
            sp("DeckVariantMeshes", [seal])
            sp("DeckVariantSealHalfCm", [400.0])
            sp("DeckOuterBeyondSealCm", 260.0)
        if b.get("seal_half_cm"):
            sp("SealHalfWidthCm", float(b["seal_half_cm"]))
        if b.get("one_lane"):
            sp("bIsOneWay", True)       # suppresses the centreline (one-lane bridge: no centreline)
            sp("LaneCount", 1)


def _built_index():
    eng = json.load(open(os.path.join(NZDATA, "roads_engineered.json")))
    grid = set()
    for r in eng["roads"]:
        p = r["points_cm"]
        for i in range(len(p) - 1):
            a, b = p[i], p[i + 1]
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            n = max(1, int(L / 1500.0))
            for k in range(n + 1):
                t = k / n
                grid.add((int((a[0] + (b[0] - a[0]) * t) // 2000), int((a[1] + (b[1] - a[1]) * t) // 2000)))
    def near(x, y, rad_cells=2):
        cx, cy = int(x // 2000), int(y // 2000)
        for dx in range(-rad_cells, rad_cells + 1):
            for dy in range(-rad_cells, rad_cells + 1):
                if (cx + dx, cy + dy) in grid:
                    return True
        return False
    return near


def _xf(x, y, z, yaw=0.0, pitch=0.0, roll=0.0, sx=1.0, sy=1.0, sz=1.0):
    return unreal.Transform(location=unreal.Vector(x, y, z), rotation=unreal.Rotator(roll=roll, pitch=pitch, yaw=yaw),
                            scale=unreal.Vector(sx, sy, sz))


def _probe(world_ctx, pts):
    """Landscape heights for [(x, y)] (None where no landscape)."""
    if not pts:
        return []
    zs = unreal.NZCivilLibrary.probe_ground_heights(world_ctx, [unreal.Vector2D(x, y) for x, y in pts], -1.0e9)
    return [None if z < -1.0e8 else z for z in zs]


def _spawn_cells(world_ctx, mesh, buckets, label, cull, shadow, collision, mat=None, custom=None, folder="Civil", kind="prop"):
    """buckets: {(cx, cy): [Transform]} -> one instanced host actor per streaming cell.
    custom: {(cx, cy): [[f0, f1, f2, f3], ...]} per-instance custom data (sign atlas rects)."""
    n = 0
    for (cx, cy), xfs in buckets.items():
        if not xfs:
            continue
        flat = []
        nc = 0
        if custom is not None:
            nc = 4
            for v in custom[(cx, cy)]:
                flat += [float(v[0]), float(v[1]), float(v[2]), float(v[3])]
        a = unreal.NZCivilLibrary.spawn_civil_instances(world_ctx, mesh, mat, f"{label}_c{cx}_{cy}", f"{folder}/c{cx}_{cy}",
                                                        xfs, flat, nc, cull, shadow, collision)
        if a:
            n += len(xfs)
            try:
                import nz_streaming
                nz_streaming.register(a, kind, label)
            except Exception:
                pass
    return n


def _scratch_filter():
    """Scratch builds (NZ_STREAMING.md s11): skip everything outside the area early."""
    try:
        import nz_assembly
        b = nz_assembly.scratch_bounds()       # evaluated once: in_scratch_bounds() re-reads the manifest per call
    except Exception:
        b = None
    if b is None:
        return lambda x, y: True
    m = 30000.0
    x0, y0, x1, y1 = b[0] - m, b[1] - m, b[2] + m, b[3] + m
    return lambda x, y: x0 <= x <= x1 and y0 <= y <= y1


def spawn_all(world_ctx):
    if not active():
        _log("civil data/assets missing: legacy signage path stays active")
        return False
    cell, origin = _cell_params()
    inb = _scratch_filter()
    nb0 = _built_index()
    near_built = lambda x, y: inb(x, y) and nb0(x, y)
    only_built = os.environ.get("NZ_CIVIL_ALL", "0") != "1"
    L = unreal.EditorAssetLibrary.load_asset
    # ---------------- signs
    sd = json.load(open(os.path.join(NZDATA, "civil_signs.json")))
    posts = [p for p in sd["posts"] if p["plates"] and inb(p["x"], p["y"]) and (not only_built or p.get("near_built") or near_built(p["x"], p["y"]))]
    gzs = _probe(world_ctx, [(p["x"], p["y"]) for p in posts])
    plate_b, plate_c = {}, {}
    post_b = {"SM_NZSignPost76": {}, "SM_NZSignPost60": {}}
    rails_b = {}
    n_posts = 0
    misses = sum(1 for z in gzs if z is None)
    if posts and misses == len(posts):
        unreal.log_warning(f"[NZCivil] no landscape under any of {len(posts)} sign posts: terrain hook missing?")
    for p, gz in zip(posts, gzs):
        if gz is None:
            continue
        gz -= 2.0
        c = cell_of(p["x"], p["y"], cell, origin)
        top = max(pl["z"] + pl["h"] for pl in p["plates"])
        kind = p.get("post", "chs76")
        ny = math.radians(p["plates"][0]["yaw"])
        rx, ry = -math.sin(ny), math.cos(ny)       # along the plate
        widest = max(pl["w"] for pl in p["plates"])
        if kind != "on_pole":
            pm = "SM_NZSignPost60" if kind in ("chs60", "marker_post") else "SM_NZSignPost76"
            offs = [0.0] if kind != "twin_chs76" else [-0.3 * widest, 0.3 * widest]
            for o in offs:
                post_b[pm].setdefault(c, []).append(_xf(p["x"] + rx * o, p["y"] + ry * o, gz, 0, 0, 0, 1, 1, (top + 4.0) / 100.0))
            n_posts += 1
        for pl in p["plates"]:
            yaw = pl["yaw"]
            a = math.radians(yaw)
            nx, nyy = math.cos(a), math.sin(a)
            fwd = 0.0 if pl.get("double") else (5.5 if kind != "on_pole" else 11.0)
            x, y, z = p["x"] + nx * fwd, p["y"] + nyy * fwd, gz + pl["z"]
            key = (pl["atlas"], pl["page"])
            plate_b.setdefault(key, {}).setdefault(c, []).append(_xf(x, y, z, yaw, 0, 0, 1, pl["w"] / 100.0, pl["h"] / 100.0))
            plate_c.setdefault(key, {}).setdefault(c, []).append(pl["uv"])
            if not pl.get("double") and pl["w"] >= 55.0 and kind != "on_pole":
                rails_b.setdefault(c, []).append(_xf(x - nx * 0.2, y - nyy * 0.2, z, yaw, 0, 0, 1, pl["w"] / 100.0, pl["h"] / 100.0))
    plate_mesh = L(f"{MESH_PKG}/SM_NZSignPlate")
    n_pl = 0
    for (aset, page), buckets in plate_b.items():
        mi = L(f"{MAT_PKG}/MI_NZSignAtlas{aset}_{page}")
        n_pl += _spawn_cells(world_ctx, plate_mesh, buckets, f"NZCivil_Signs{aset}{page}", 32000.0, True, False, mi, plate_c[(aset, page)], "Civil/Signs")
    for pm, b in post_b.items():
        _spawn_cells(world_ctx, L(f"{MESH_PKG}/{pm}"), b, f"NZCivil_{pm}", 32000.0, True, False, folder="Civil/Signs")
    _spawn_cells(world_ctx, L(f"{MESH_PKG}/SM_NZSignBackRails"), rails_b, "NZCivil_SignRails", 12000.0, False, False, folder="Civil/Signs")
    _log(f"signs: {n_pl} plates on {n_posts} posts (only_built={only_built})")
    # ---------------- roadside hardware
    rd = json.load(open(os.path.join(NZDATA, "civil_roadside.json")))
    tot = 0
    for mesh_name, inst in rd["groups"].items():
        sm = L(f"{MESH_PKG}/{mesh_name}")
        if not sm:
            _log(f"missing mesh {mesh_name}")
            continue
        keep = []
        for it in inst:
            if it[0] == "S":
                x, y = (it[1] + it[4]) / 2.0, (it[2] + it[5]) / 2.0
            else:
                x, y = it[0], it[1]
            if not inb(x, y) or (only_built and not near_built(x, y)):
                continue
            keep.append(it)
        pts = []
        for it in keep:
            if it[0] == "S":
                pts += [(it[1], it[2]), (it[4], it[5])]
            else:
                pts.append((it[0], it[1]))
        zs = _probe(world_ctx, pts)
        b = {}
        k = 0
        for it in keep:
            if it[0] == "S":
                _, ax, ay, adz, bx, by, bdz, base, centred, flip, sy, sz = it
                za, zb = zs[k], zs[k + 1]
                k += 2
                if za is None or zb is None:
                    continue
                A = (ax, ay, za + adz)
                B = (bx, by, zb + bdz)
                dx, dy, dz = B[0] - A[0], B[1] - A[1], B[2] - A[2]
                Lh = math.hypot(dx, dy)
                L3 = math.sqrt(dx * dx + dy * dy + dz * dz)
                yaw = math.degrees(math.atan2(dy, dx))
                pitch = math.degrees(math.atan2(dz, Lh))
                if flip:
                    yaw += 180.0
                    pitch = -pitch
                o = ((A[0] + B[0]) / 2, (A[1] + B[1]) / 2, (A[2] + B[2]) / 2) if centred else A
                b.setdefault(cell_of(o[0], o[1], cell, origin), []).append(_xf(o[0], o[1], o[2], yaw, pitch, 0.0, L3 / base, sy, sz))
            else:
                x, y, dz, yaw, pitch, roll, sx, sy, sz = it
                z = zs[k]
                k += 1
                if z is None:
                    continue
                b.setdefault(cell_of(x, y, cell, origin), []).append(_xf(x, y, z + dz, yaw, pitch, roll, sx, sy, sz))
        cull, shadow, coll = ROADSIDE_CULL.get(mesh_name, (50000.0, True, False))
        if mesh_name.startswith("SM_NZConductorSpan"):
            cull, shadow, coll = 90000.0, False, False
        if mesh_name.startswith(("SM_NZLight", "SM_NZPipePole", "SM_NZBollard")):
            cull, shadow, coll = 60000.0, True, False
        tot += _spawn_cells(world_ctx, sm, b, f"NZCivil_{mesh_name}", cull, shadow, coll, folder="Civil/Roadside")
    _log(f"roadside hardware: {tot} instances")
    # ---------------- bridges
    try:
        spawn_bridges(world_ctx)
    except Exception as ex:
        unreal.log_warning(f"[NZCivil] bridge spawn failed: {ex}")
    return True


def spawn_bridges(world_ctx):
    """One actor per bridge piece (each <= 180 m, kind 'structure'); piers are unit meshes grounded on the loaded
    terrain (scaled to the probed depth)."""
    path = os.path.join(NZDATA, "civil_bridges.json")
    if not os.path.exists(path):
        return
    bd = json.load(open(path))
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    L = unreal.EditorAssetLibrary.load_asset
    cell, origin = _cell_params()
    n = 0
    piers = {}
    inb = _scratch_filter()
    for b in bd["bridges"]:
        o = b["origin_cm"]
        if not inb(o[0], o[1]):
            continue
        for mesh_name in b.get("meshes", [b.get("mesh")]):
            sm = L(f"{MESH_PKG}/{mesh_name}")
            if not sm:
                continue
            a = eas.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(o[0], o[1], o[2]))
            a.set_actor_label(f"Civil_Bridge_{mesh_name[12:]}")
            try:
                a.set_folder_path(f"NZ/structure/{b['key']}")
            except Exception:
                pass
            smc = a.static_mesh_component
            smc.set_static_mesh(sm)
            smc.set_editor_property("mobility", unreal.ComponentMobility.STATIC)
            smc.set_collision_profile_name("BlockAll")
            try:
                import nz_streaming
                nz_streaming.register(a, "structure", f"Civil_Bridge_{mesh_name[12:]}")
            except Exception:
                pass
            n += 1
        for p in b.get("piers", []):
            piers.setdefault(p["type"], []).append(p)
    mesh_of = {"column_hammer": "SM_NZBridgePier_ColumnUnit", "twin_column": "SM_NZBridgePier_TwinUnit", "wall": "SM_NZBridgePier_WallUnit",
               "dam_pier": "SM_NZBridgePier_DamUnit", "masonry_pier": "SM_NZBridgePier_MasonryUnit", "timber_trestle": "SM_NZBridgePier_TrestleUnit",
               "trestle_bent": "SM_NZBridgePier_TrestleBentUnit"}
    np_ = 0
    for typ, lst in piers.items():
        zs = _probe(world_ctx, [(p["x"], p["y"]) for p in lst])
        b, bh = {}, {}
        for p, gz in zip(lst, zs):
            if gz is None:
                continue
            depth = p["top"] - gz + 150.0     # 1.5 m into the ground / river bed
            if depth < 60.0:
                continue
            wy = p["width"] / 100.0 if typ in ("twin_column", "wall", "masonry_pier", "timber_trestle", "trestle_bent") else (15.5 if typ == "dam_pier" else 1.0)
            c = cell_of(p["x"], p["y"], cell, origin)
            b.setdefault(c, []).append(_xf(p["x"], p["y"], p["top"], p["yaw"], 0, 0, 1.0, wy, depth / 100.0))
            if typ == "column_hammer":
                bh.setdefault(c, []).append(_xf(p["x"], p["y"], p["top"], p["yaw"], 0, 0, 1.0, p["width"] / 760.0, 1.0))
            np_ += 1
        sm = L(f"{MESH_PKG}/{mesh_of.get(typ, 'SM_NZBridgePier_WallUnit')}")
        if sm:
            _spawn_cells(world_ctx, sm, b, f"Civil_BridgePier_{typ}", 300000.0, True, True, folder="Civil/Bridges", kind="structure")
        if bh:
            _spawn_cells(world_ctx, L(f"{MESH_PKG}/SM_NZBridgePier_Hammerhead"), bh, "Civil_BridgePier_Hammerhead", 300000.0, True, True, folder="Civil/Bridges", kind="structure")
    _log(f"bridges: {n} structure pieces, {np_} grounded piers")
