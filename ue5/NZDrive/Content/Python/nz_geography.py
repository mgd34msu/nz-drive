"""NZ-Drive geography (v55): real terrain import, water bodies, far-terrain proxy. Owner: geography agent.

Called from setup_nz_world.py with minimal hooks:
  nz_geography.landscape_uv01(mat, mel, x, y)                        -> [0..1] landscape UV expression (any grid size)
  nz_geography.import_landscape(world_ctx, manifest, mat_landscape)  -> ALandscape (2 m LiDAR terrain when the
                                                                       manifest describes it), partitioned for streaming
  nz_geography.build_water_materials(import_texture, tex_ripple_nor) -> (M_NZ_AlpineWater untouched) + M_NZ_RiverWater
  nz_geography.place_water(import_obj_mesh, mat_lake, mat_river)     -> water surface actors (kind 'water'), real levels
  nz_geography.place_far_terrain(import_obj_mesh, mat_water)         -> far-terrain proxy + far lake (kind 'far')
Data: scripts/real_data/build_terrain.py, scripts/geography/build_water.py, scripts/geography/build_far_terrain.py.
"""
import json
import os

import unreal

PROJECT_DIR = unreal.Paths.project_dir()
REPO_ROOT = os.path.abspath(os.path.join(PROJECT_DIR, "..", ".."))
NZDATA_DIR = os.path.join(PROJECT_DIR, "Content", "NZData")
GEO_WORK = os.path.join(REPO_ROOT, "data", "work", "geography")
WATER_DIR = os.path.join(GEO_WORK, "water_meshes")
FAR_DIR = os.path.join(GEO_WORK, "far_meshes")
CLIFF_DIR = os.path.join(GEO_WORK, "cliff_meshes")
TEX2K = os.path.join(REPO_ROOT, "data", "assets", "textures_2k")


def _log(msg):
    unreal.log(f"[NZGeography] {msg}")


def _manifest():
    """map_manifest.json, or the file named by NZ_GEO_MANIFEST (geography test levels use map_manifest_terrain2m.json)."""
    p = os.environ.get("NZ_GEO_MANIFEST") or os.path.join(NZDATA_DIR, "map_manifest.json")
    with open(p) as f:
        return json.load(f)


def _streaming():
    try:
        import nz_streaming
        return nz_streaming
    except Exception as ex:  # noqa
        _log(f"nz_streaming unavailable ({ex}); spawning without streaming registration")
        return None


def _grid_dims(m):
    w = int(m.get("heightmap_width", m.get("heightmap_size", 2017)))
    h = int(m.get("heightmap_height", m.get("heightmap_size", 2017)))
    return w, h


# ----------------------------------------------------------------------------------------------- landscape
def landscape_uv01(mat, mel, x=520, y=640):
    """[0..1] UV over the whole map extent from world position: U = (X + HX) / 2HX, V = (Y + HY) / 2HY.
    Identical to LandscapeLayerCoords(MappingScale=2016) on the v54 2017 grid and correct on any other grid
    (the 2 m terrain, scratch crops), so masks such as road_mask.png never repeat."""
    m = _manifest()
    ext = (m.get("streaming") or {}).get("map_extent_cm") or [-m["world_width_m"] * 50.0, -m["world_depth_m"] * 50.0]
    HX, HY = -float(ext[0]), -float(ext[1])
    wp = mel.create_material_expression(mat, unreal.MaterialExpressionWorldPosition, x - 480, y)
    xy = mel.create_material_expression(mat, unreal.MaterialExpressionComponentMask, x - 340, y)
    xy.set_editor_property("r", True); xy.set_editor_property("g", True); xy.set_editor_property("b", False)
    mel.connect_material_expressions(wp, "", xy, "")
    off = mel.create_material_expression(mat, unreal.MaterialExpressionConstant2Vector, x - 340, y + 80)
    off.set_editor_property("r", HX); off.set_editor_property("g", HY)
    add = mel.create_material_expression(mat, unreal.MaterialExpressionAdd, x - 200, y)
    mel.connect_material_expressions(xy, "", add, "A"); mel.connect_material_expressions(off, "", add, "B")
    k = mel.create_material_expression(mat, unreal.MaterialExpressionConstant2Vector, x - 200, y + 80)
    k.set_editor_property("r", 1.0 / (2 * HX)); k.set_editor_property("g", 1.0 / (2 * HY))
    mul = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, x, y)
    mel.connect_material_expressions(add, "", mul, "A"); mel.connect_material_expressions(k, "", mul, "B")
    return mul


def _maybe_nanite(land):
    """NZ_GEO_NANITE=1: Nanite landscape (simplification error bounded in pixels, so distant LODs cannot rise through
    road cuts). Experimental; measured on scratch levels before it is proposed for the integration build."""
    if os.environ.get("NZ_GEO_NANITE") != "1" or not land:
        return land
    try:
        land.set_editor_property("enable_nanite", True)
        sub = unreal.get_editor_subsystem(unreal.LandscapeSubsystem) if hasattr(unreal, "LandscapeSubsystem") else None
        for fn in ("build_nanite", "build_all"):
            if sub is not None and hasattr(sub, fn):
                getattr(sub, fn)()
                break
        _log("Nanite landscape enabled")
    except Exception as ex:  # noqa
        _log(f"Nanite landscape not enabled: {ex}")
    return land


def import_landscape(world_ctx, manifest, mat_landscape):
    land = _import_landscape(world_ctx, manifest, mat_landscape)
    return _maybe_nanite(land)


def _import_landscape(world_ctx, manifest, mat_landscape):
    if os.environ.get("NZ_GEO_MANIFEST"):  # geography tests: the 2 m LiDAR terrain before the main manifest switches
        manifest = _manifest()
    try:  # world streaming: scratch levels import only the area under test (nz_assembly.py, NZ_STREAMING.md section 11)
        import nz_assembly as _asm
        if _asm.scratch_name():
            return _asm.import_landscape_scratch(world_ctx, manifest, mat_landscape)
    except ImportError:
        pass
    path = os.path.join(NZDATA_DIR, manifest["heightmap_file"])
    loc = unreal.Vector(0.0, 0.0, manifest["landscape_origin_z_cm"])
    scale = unreal.Vector(manifest["landscape_scale_x"], manifest["landscape_scale_y"], manifest["landscape_scale_z"])
    w, h = _grid_dims(manifest)
    if (w - 1) % 254 == 0 and (h - 1) % 254 == 0:
        land = unreal.NZLandscapeBuilder.import_heightmap16_bit_ex(
            world_ctx, path, loc, scale, mat_landscape, 127, 2, 0, False, 0.5, 1.25)
    else:
        land = unreal.NZLandscapeBuilder.import_heightmap16_bit(world_ctx, path, loc, scale, mat_landscape)
    if not land:
        _log(f"LANDSCAPE IMPORT FAILED {path}")
        return None
    org, ext = land.get_actor_bounds(False)
    _log(f"landscape {w}x{h} scale={land.get_actor_scale3d()} bounds ext={ext}")
    S = _streaming()
    if S is not None and (w - 1) % 254 == 0:
        try:
            S.partition_landscape(land, 2)
        except Exception as ex:  # noqa
            _log(f"partition_landscape skipped: {ex}")
    return land


# ----------------------------------------------------------------------------------------------- materials
def _save(mat):
    unreal.MaterialEditingLibrary.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)


def _new_material(path, name):
    full = f"{path}/{name}"
    if unreal.EditorAssetLibrary.does_asset_exist(full):
        unreal.EditorAssetLibrary.delete_asset(full)
    at = unreal.AssetToolsHelpers.get_asset_tools()
    return at.create_asset(name, path, unreal.Material, unreal.MaterialFactoryNew())


def _c(mat, cls, x, y, **props):
    e = unreal.MaterialEditingLibrary.create_material_expression(mat, cls, x, y)
    for k, v in props.items():
        e.set_editor_property(k, v)
    return e


def _wire(a, b, pin=""):
    unreal.MaterialEditingLibrary.connect_material_expressions(a, "", b, pin)


def _sample(mat, tex, uv, x, y, stype):
    s = _c(mat, unreal.MaterialExpressionTextureSample, x, y)
    s.texture = tex
    s.set_editor_property("sampler_type", stype)
    _wire(uv, s, "UVs")
    return s


def build_river_water_material(import_texture, tex_ripple_nor):
    """M_NZ_RiverWater: translucent water that flows along the real river courses.
    Flow direction/speed and white water come from NZData/water_flow_4m.png (world-mapped over the extent); the
    normal map is advected with the classic two-phase flow-map scheme; depth colour from scene depth."""
    m = _manifest()
    HX = (m["world_width_m"] * 100.0) / 2.0 if "world_width_m" in m else 944692.56
    HY = (m["world_depth_m"] * 100.0) / 2.0 if "world_depth_m" in m else 612257.18
    tex_flow = import_texture(os.path.join(NZDATA_DIR, "water_flow_4m.png"), "/Game/Geography/Water", "T_NZ_WaterFlow4m",
                              is_linear=True)
    if tex_flow:
        tex_flow.set_editor_property("srgb", False)
        tex_flow.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_VECTOR_DISPLACEMENTMAP)
        tex_flow.set_editor_property("filter", unreal.TextureFilter.TF_BILINEAR)
        unreal.EditorAssetLibrary.save_loaded_asset(tex_flow)
    mel = unreal.MaterialEditingLibrary
    mat = _new_material("/Game/Geography/Water", "M_NZ_RiverWater")
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
    mat.set_editor_property("translucency_lighting_mode", unreal.TranslucencyLightingMode.TLM_SURFACE_PER_PIXEL_LIGHTING)
    for p in ("screen_space_reflections", "b_screen_space_reflections"):
        try:
            mat.set_editor_property(p, True)
            break
        except Exception:
            pass
    wp = _c(mat, unreal.MaterialExpressionWorldPosition, -2000, 0)
    wpxy = _c(mat, unreal.MaterialExpressionComponentMask, -1850, 0, r=True, g=True, b=False, a=False)
    _wire(wp, wpxy)
    # flow texture UV
    off = _c(mat, unreal.MaterialExpressionConstant2Vector, -1850, 120, r=HX, g=HY)
    add = _c(mat, unreal.MaterialExpressionAdd, -1700, 60); _wire(wpxy, add, "A"); _wire(off, add, "B")
    inv = _c(mat, unreal.MaterialExpressionConstant2Vector, -1700, 160, r=1.0 / (2 * HX), g=1.0 / (2 * HY))
    uvf = _c(mat, unreal.MaterialExpressionMultiply, -1560, 60); _wire(add, uvf, "A"); _wire(inv, uvf, "B")
    sf = _sample(mat, tex_flow, uvf, -1400, 60, unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR)
    rg = _c(mat, unreal.MaterialExpressionComponentMask, -1200, 0, r=True, g=True, b=False, a=False)
    unreal.MaterialEditingLibrary.connect_material_expressions(sf, "RGB", rg, "")
    f2 = _c(mat, unreal.MaterialExpressionMultiply, -1060, 0, const_b=2.0); _wire(rg, f2, "A")
    flow = _c(mat, unreal.MaterialExpressionSubtract, -940, 0, const_b=1.0); _wire(f2, flow, "A")
    # two-phase advection
    t = _c(mat, unreal.MaterialExpressionTime, -1200, 300)
    ts = _c(mat, unreal.MaterialExpressionMultiply, -1060, 300, const_b=0.35); _wire(t, ts, "A")
    ph0 = _c(mat, unreal.MaterialExpressionFrac, -940, 300); _wire(ts, ph0)
    tsh = _c(mat, unreal.MaterialExpressionAdd, -940, 380, const_b=0.5); _wire(ts, tsh, "A")
    ph1 = _c(mat, unreal.MaterialExpressionFrac, -820, 380); _wire(tsh, ph1)
    base = _c(mat, unreal.MaterialExpressionMultiply, -1060, 200, const_b=1.0 / 380.0); _wire(wpxy, base, "A")
    k = 0.55
    def adv(ph, y, shift):
        fm = _c(mat, unreal.MaterialExpressionMultiply, -760, y); _wire(flow, fm, "A"); _wire(ph, fm, "B")
        fk = _c(mat, unreal.MaterialExpressionMultiply, -640, y, const_b=k); _wire(fm, fk, "A")
        uv = _c(mat, unreal.MaterialExpressionSubtract, -520, y); _wire(base, uv, "A"); _wire(fk, uv, "B")
        if shift:
            uv2 = _c(mat, unreal.MaterialExpressionAdd, -420, y, const_b=0.5); _wire(uv, uv2, "A"); uv = uv2
        return _sample(mat, tex_ripple_nor, uv, -300, y, unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL)
    nA = adv(ph0, 300, False)
    nB = adv(ph1, 460, True)
    w2 = _c(mat, unreal.MaterialExpressionMultiply, -760, 600, const_b=2.0); _wire(ph0, w2, "A")
    w3 = _c(mat, unreal.MaterialExpressionSubtract, -640, 600, const_b=1.0); _wire(w2, w3, "A")
    wab = _c(mat, unreal.MaterialExpressionAbs, -520, 600); _wire(w3, wab)
    nmix = _c(mat, unreal.MaterialExpressionLinearInterpolate, -100, 380); _wire(nA, nmix, "A"); _wire(nB, nmix, "B"); _wire(wab, nmix, "Alpha")
    flat = _c(mat, unreal.MaterialExpressionConstant3Vector, -100, 520, constant=unreal.LinearColor(0, 0, 1, 1))
    nfin = _c(mat, unreal.MaterialExpressionLinearInterpolate, 80, 420, const_alpha=0.55); _wire(flat, nfin, "A"); _wire(nmix, nfin, "B")
    mel.connect_material_property(nfin, "", unreal.MaterialProperty.MP_NORMAL)
    # depth colour (scene depth behind the surface)
    sd = _c(mat, unreal.MaterialExpressionSceneDepth, -1200, -400)
    pd = _c(mat, unreal.MaterialExpressionPixelDepth, -1200, -320)
    dd = _c(mat, unreal.MaterialExpressionSubtract, -1060, -380); _wire(sd, dd, "A"); _wire(pd, dd, "B")
    dn = _c(mat, unreal.MaterialExpressionDivide, -940, -380, const_b=160.0); _wire(dd, dn, "A")
    dcl = _c(mat, unreal.MaterialExpressionClamp, -820, -380); _wire(dn, dcl)
    cs = _c(mat, unreal.MaterialExpressionConstant3Vector, -820, -260, constant=unreal.LinearColor(0.05, 0.24, 0.22, 1))  # turquoise (style guide)
    cd = _c(mat, unreal.MaterialExpressionConstant3Vector, -820, -180, constant=unreal.LinearColor(0.012, 0.10, 0.11, 1))
    col = _c(mat, unreal.MaterialExpressionLinearInterpolate, -640, -260); _wire(cs, col, "A"); _wire(cd, col, "B"); _wire(dcl, col, "Alpha")
    # white water: B channel x advected normal noise
    wb = _c(mat, unreal.MaterialExpressionComponentMask, -1200, -100, r=False, g=False, b=True, a=False)
    unreal.MaterialEditingLibrary.connect_material_expressions(sf, "RGB", wb, "")
    nx = _c(mat, unreal.MaterialExpressionComponentMask, -100, 200, r=True, g=False, b=False, a=False); _wire(nmix, nx)
    nx2 = _c(mat, unreal.MaterialExpressionMultiply, 20, 200, const_b=1.6); _wire(nx, nx2, "A")
    nx3 = _c(mat, unreal.MaterialExpressionAdd, 140, 200, const_b=0.55); _wire(nx2, nx3, "A")
    fo = _c(mat, unreal.MaterialExpressionMultiply, -500, -100, const_b=2.2); _wire(wb, fo, "A")
    fo2 = _c(mat, unreal.MaterialExpressionMultiply, 260, -100); _wire(fo, fo2, "A"); _wire(nx3, fo2, "B")
    foam = _c(mat, unreal.MaterialExpressionClamp, 380, -100); _wire(fo2, foam)
    fcol = _c(mat, unreal.MaterialExpressionConstant3Vector, 380, -220, constant=unreal.LinearColor(0.75, 0.80, 0.80, 1))
    bc = _c(mat, unreal.MaterialExpressionLinearInterpolate, 560, -240); _wire(col, bc, "A"); _wire(fcol, bc, "B"); _wire(foam, bc, "Alpha")
    mel.connect_material_property(bc, "", unreal.MaterialProperty.MP_BASE_COLOR)
    # opacity: feathered at the bank, solid in deep water and in white water
    ed = _c(mat, unreal.MaterialExpressionMultiply, -640, -440, const_b=6.0); _wire(dcl, ed, "A")
    edc = _c(mat, unreal.MaterialExpressionClamp, -520, -440); _wire(ed, edc)
    op0 = _c(mat, unreal.MaterialExpressionLinearInterpolate, -400, -440, const_a=0.35, const_b=0.92); _wire(dcl, op0, "Alpha")
    op1 = _c(mat, unreal.MaterialExpressionMax, 560, -400); _wire(op0, op1, "A"); _wire(foam, op1, "B")
    op2 = _c(mat, unreal.MaterialExpressionMultiply, 700, -400); _wire(op1, op2, "A"); _wire(edc, op2, "B")
    mel.connect_material_property(op2, "", unreal.MaterialProperty.MP_OPACITY)
    r = _c(mat, unreal.MaterialExpressionLinearInterpolate, 560, 0, const_a=0.03, const_b=0.55); _wire(foam, r, "Alpha")
    mel.connect_material_property(r, "", unreal.MaterialProperty.MP_ROUGHNESS)
    sp = _c(mat, unreal.MaterialExpressionConstant, 560, 100, r=0.8)
    mel.connect_material_property(sp, "", unreal.MaterialProperty.MP_SPECULAR)
    _save(mat)
    return mat


def build_far_terrain_material(inner=False):
    """M_NZ_FarTerrain: opaque material for the far proxy, colour by slope / height / macro noise (Otago tussock,
    scrub, schist rock, high snow patches). No imagery.
    inner=True -> M_NZ_FarTerrainInner: same look, masked, dithered out closer than ~2.7 km (where the streamed 2 m
    landscape is loaded) so the 32 m inner tiles only draw the map beyond the Terrain loading range."""
    mel = unreal.MaterialEditingLibrary
    mat = _new_material("/Game/Geography/Far", "M_NZ_FarTerrainInner" if inner else "M_NZ_FarTerrain")
    if inner:
        mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
        pd = _c(mat, unreal.MaterialExpressionPixelDepth, -800, 1100)
        sb = _c(mat, unreal.MaterialExpressionSubtract, -650, 1100, const_b=float(os.environ.get("NZ_INNER_FADE_START_CM", "265000"))); _wire(pd, sb, "A")
        dv = _c(mat, unreal.MaterialExpressionDivide, -520, 1100, const_b=30000.0); _wire(sb, dv, "A")
        cl = _c(mat, unreal.MaterialExpressionClamp, -400, 1100); _wire(dv, cl)
        try:
            dt = _c(mat, unreal.MaterialExpressionDitherTemporalAA, -260, 1100); _wire(cl, dt, "Alpha Threshold")
            mel.connect_material_property(dt, "", unreal.MaterialProperty.MP_OPACITY_MASK)
        except Exception:
            mel.connect_material_property(cl, "", unreal.MaterialProperty.MP_OPACITY_MASK)
    wp = _c(mat, unreal.MaterialExpressionWorldPosition, -1600, 0)
    z = _c(mat, unreal.MaterialExpressionComponentMask, -1450, 0, r=False, g=False, b=True, a=False); _wire(wp, z)
    vn = _c(mat, unreal.MaterialExpressionVertexNormalWS, -1600, 200)
    nz = _c(mat, unreal.MaterialExpressionComponentMask, -1450, 200, r=False, g=False, b=True, a=False); _wire(vn, nz)

    def noise(scale_cm, x, y, levels=3):
        n = _c(mat, unreal.MaterialExpressionNoise, x, y, scale=1.0 / scale_cm, levels=levels, output_min=0.0, output_max=1.0)
        n.set_editor_property("noise_function", unreal.NoiseFunction.NOISEFUNCTION_GRADIENT_ALU)
        _wire(wp, n, "Position")
        return n
    n1 = noise(90000.0, -1450, 400)
    n2 = noise(14000.0, -1450, 520)
    tussock = _c(mat, unreal.MaterialExpressionConstant3Vector, -1100, -400, constant=unreal.LinearColor(0.20, 0.15, 0.085, 1))
    scrub = _c(mat, unreal.MaterialExpressionConstant3Vector, -1100, -320, constant=unreal.LinearColor(0.075, 0.085, 0.045, 1))
    pasture = _c(mat, unreal.MaterialExpressionConstant3Vector, -1100, -240, constant=unreal.LinearColor(0.085, 0.11, 0.045, 1))
    rock = _c(mat, unreal.MaterialExpressionConstant3Vector, -1100, -160, constant=unreal.LinearColor(0.13, 0.115, 0.10, 1))
    snow = _c(mat, unreal.MaterialExpressionConstant3Vector, -1100, -80, constant=unreal.LinearColor(0.78, 0.80, 0.84, 1))
    mixn = _c(mat, unreal.MaterialExpressionMultiply, -1250, 460); _wire(n1, mixn, "A"); _wire(n2, mixn, "B")
    mixs = _c(mat, unreal.MaterialExpressionMultiply, -1120, 460, const_b=2.2); _wire(mixn, mixs, "A")
    mixc = _c(mat, unreal.MaterialExpressionClamp, -1000, 460); _wire(mixs, mixc)
    c1 = _c(mat, unreal.MaterialExpressionLinearInterpolate, -900, -380); _wire(tussock, c1, "A"); _wire(scrub, c1, "B"); _wire(mixc, c1, "Alpha")
    # low ground (< ~550 m) greener
    lo = _c(mat, unreal.MaterialExpressionSubtract, -1300, 80, const_a=60000.0); _wire(z, lo, "B")
    lo2 = _c(mat, unreal.MaterialExpressionDivide, -1180, 80, const_b=15000.0); _wire(lo, lo2, "A")
    loc = _c(mat, unreal.MaterialExpressionClamp, -1060, 80); _wire(lo2, loc)
    c2 = _c(mat, unreal.MaterialExpressionLinearInterpolate, -760, -300); _wire(c1, c2, "A"); _wire(pasture, c2, "B"); _wire(loc, c2, "Alpha")
    # rock on steep faces
    st = _c(mat, unreal.MaterialExpressionSubtract, -1300, 200, const_a=0.90); _wire(nz, st, "B")
    st2 = _c(mat, unreal.MaterialExpressionMultiply, -1180, 200, const_b=7.0); _wire(st, st2, "A")
    stc = _c(mat, unreal.MaterialExpressionClamp, -1060, 200); _wire(st2, stc)
    c3 = _c(mat, unreal.MaterialExpressionLinearInterpolate, -620, -260); _wire(c2, c3, "A"); _wire(rock, c3, "B"); _wire(stc, c3, "Alpha")
    # snow above ~1900 m (+-200 m noise), only where not too steep
    sn = _c(mat, unreal.MaterialExpressionMultiply, -1250, 620, const_b=40000.0); _wire(n2, sn, "A")
    sz = _c(mat, unreal.MaterialExpressionAdd, -1120, 620); _wire(z, sz, "A"); _wire(sn, sz, "B")
    sz2 = _c(mat, unreal.MaterialExpressionSubtract, -1000, 620, const_b=222000.0); _wire(sz, sz2, "A")
    sz3 = _c(mat, unreal.MaterialExpressionDivide, -880, 620, const_b=8000.0); _wire(sz2, sz3, "A")
    szc = _c(mat, unreal.MaterialExpressionClamp, -760, 620); _wire(sz3, szc)
    flat = _c(mat, unreal.MaterialExpressionSubtract, -880, 740, const_b=0.55); _wire(nz, flat, "A")
    flat2 = _c(mat, unreal.MaterialExpressionMultiply, -760, 740, const_b=5.0); _wire(flat, flat2, "A")
    flc = _c(mat, unreal.MaterialExpressionClamp, -640, 740); _wire(flat2, flc)
    snm = _c(mat, unreal.MaterialExpressionMultiply, -520, 680); _wire(szc, snm, "A"); _wire(flc, snm, "B")
    c4 = _c(mat, unreal.MaterialExpressionLinearInterpolate, -400, -200); _wire(c3, c4, "A"); _wire(snow, c4, "B"); _wire(snm, c4, "Alpha")
    # triplanar schist texture detail (same rock texture as the landscape), world scale 25 m
    rt = unreal.EditorAssetLibrary.load_asset("/Game/Textures/Terrain2K/rock_face_04_2k_diff")
    if rt:
        scw = _c(mat, unreal.MaterialExpressionMultiply, -1300, 1200, const_b=1.0 / 2500.0); _wire(wp, scw, "A")
        def tri(r, g, b, yy):
            m_ = _c(mat, unreal.MaterialExpressionComponentMask, -1150, yy, r=r, g=g, b=b, a=False); _wire(scw, m_)
            return _sample(mat, rt, m_, -1000, yy, unreal.MaterialSamplerType.SAMPLERTYPE_COLOR)
        sx_, sy_, sz_ = tri(False, True, True, 1150), tri(True, False, True, 1300), tri(True, True, False, 1450)
        na = _c(mat, unreal.MaterialExpressionAbs, -1150, 1600); _wire(vn, na)
        wy_ = _c(mat, unreal.MaterialExpressionComponentMask, -1000, 1600, r=False, g=True, b=False, a=False); _wire(na, wy_)
        wz_ = _c(mat, unreal.MaterialExpressionComponentMask, -1000, 1680, r=False, g=False, b=True, a=False); _wire(na, wz_)
        l1_ = _c(mat, unreal.MaterialExpressionLinearInterpolate, -850, 1250); _wire(sx_, l1_, "A"); _wire(sy_, l1_, "B"); _wire(wy_, l1_, "Alpha")
        l2_ = _c(mat, unreal.MaterialExpressionLinearInterpolate, -700, 1300); _wire(l1_, l2_, "A"); _wire(sz_, l2_, "B"); _wire(wz_, l2_, "Alpha")
        ds_ = _c(mat, unreal.MaterialExpressionDesaturation, -560, 1300); _wire(l2_, ds_)
        dm_ = _c(mat, unreal.MaterialExpressionMultiply, -420, 1300, const_b=2.4); _wire(ds_, dm_, "A")
        detail = _c(mat, unreal.MaterialExpressionLinearInterpolate, -300, 1300, const_a=1.0, const_alpha=0.65); _wire(dm_, detail, "B")
    else:
        detail = None
    n3 = noise(2600.0, -1450, 900, levels=4)
    tv = _c(mat, unreal.MaterialExpressionLinearInterpolate, -250, -120, const_a=0.72, const_b=1.18); _wire(n3, tv, "Alpha")
    c5 = _c(mat, unreal.MaterialExpressionMultiply, -100, -200); _wire(c4, c5, "A"); _wire(tv, c5, "B")
    if detail is not None:
        c6 = _c(mat, unreal.MaterialExpressionMultiply, 40, -200); _wire(c5, c6, "A"); _wire(detail, c6, "B")
        c5 = c6
    mel.connect_material_property(c5, "", unreal.MaterialProperty.MP_BASE_COLOR)
    if os.environ.get("NZ_GEO_CURVATURE", "0") == "1":
        # Earth curvature with standard refraction (k = 0.13): z -= d^2 / (2 R_eff), R_eff = 6371 km / 0.87 = 7323 km,
        # d = horizontal distance from the camera (27 m at 20 km, 109 m at 40 km); camera-relative, so right everywhere.
        cam = _c(mat, unreal.MaterialExpressionCameraPositionWS, -1600, 1800)
        dlt = _c(mat, unreal.MaterialExpressionSubtract, -1450, 1800); _wire(wp, dlt, "A"); _wire(cam, dlt, "B")
        dxy = _c(mat, unreal.MaterialExpressionComponentMask, -1320, 1800, r=True, g=True, b=False, a=False); _wire(dlt, dxy)
        d2 = _c(mat, unreal.MaterialExpressionDotProduct, -1180, 1800); _wire(dxy, d2, "A"); _wire(dxy, d2, "B")
        dz = _c(mat, unreal.MaterialExpressionDivide, -1050, 1800, const_b=-2.0 * 732300000.0); _wire(d2, dz, "A")
        z0 = _c(mat, unreal.MaterialExpressionConstant2Vector, -1050, 1900, r=0.0, g=0.0)
        wpo = _c(mat, unreal.MaterialExpressionAppendVector, -900, 1850); _wire(z0, wpo, "A"); _wire(dz, wpo, "B")
        mel.connect_material_property(wpo, "", unreal.MaterialProperty.MP_WORLD_POSITION_OFFSET)
    rr = _c(mat, unreal.MaterialExpressionLinearInterpolate, -400, 0, const_a=0.92, const_b=0.5); _wire(snm, rr, "Alpha")
    mel.connect_material_property(rr, "", unreal.MaterialProperty.MP_ROUGHNESS)
    _save(mat)
    return mat


# ----------------------------------------------------------------------------------------------- placement
def _spawn(mesh, loc_cm, kind, name, mat, collision=False, cast_shadow=False):
    S = _streaming()
    xf = unreal.Transform(location=unreal.Vector(*loc_cm), rotation=unreal.Rotator(0.0, 0.0, 0.0), scale=unreal.Vector(1.0, 1.0, 1.0))
    if S is not None:
        try:
            return S.spawn_static_mesh(mesh, xf, kind=kind, name=name, materials=[mat], collision=collision, cast_shadow=cast_shadow)
        except Exception as ex:  # noqa
            _log(f"streaming spawn failed for {name}: {ex}; plain spawn")
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    a = eas.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(*loc_cm), unreal.Rotator(0.0, 0.0, 0.0))
    smc = a.static_mesh_component
    smc.set_static_mesh(mesh)
    smc.set_material(0, mat)
    smc.set_cast_shadow(bool(cast_shadow))
    if not collision:
        smc.set_collision_profile_name("NoCollision")
        smc.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
    a.set_actor_label(name)
    return a


def _uasset_file(folder, name):
    return os.path.join(PROJECT_DIR, "Content", folder[len("/Game/"):], name + ".uasset")


def _load(folder, name):
    """Load an existing asset without logging errors for missing ones."""
    if not os.path.exists(_uasset_file(folder, name)):
        return None
    return unreal.EditorAssetLibrary.load_asset(f"{folder}/{name}")


def _import_if_stale(import_obj_mesh, obj, folder, name, nanite, force=False):
    ua = _uasset_file(folder, name)
    if not force and os.path.exists(ua) and os.path.getmtime(ua) >= os.path.getmtime(obj):
        try:  # validate: a package half-written by a killed run must not be kept
            sm = unreal.EditorAssetLibrary.load_asset(f"{folder}/{name}")
            if isinstance(sm, unreal.StaticMesh) and sm.get_num_vertices(0) > 0:
                return "kept"
        except Exception:
            pass
        _log(f"asset {folder}/{name} invalid; re-importing")
    sm = _geo_import(obj, folder, name, nanite)
    return "imported" if sm else "FAILED"


def _geo_import(obj, folder, name, nanite, distance_field=False):
    """Import one geography OBJ: no collision, Nanite as asked, NO mesh distance field (it was 15 of the 18 s per far
    tile: three distance-field builds of a 9 km terrain tile that Lumen does not need), one save."""
    full = f"{folder}/{name}"
    if unreal.EditorAssetLibrary.does_asset_exist(full):
        unreal.EditorAssetLibrary.delete_asset(full)
    task = unreal.AssetImportTask()
    task.filename = obj
    task.destination_path = folder
    task.destination_name = name
    task.replace_existing = True
    task.automated = True
    task.save = False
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
    if not isinstance(sm, unreal.StaticMesh):
        return None
    sub = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    try:
        if not distance_field:
            bs = sub.get_lod_build_settings(sm, 0)
            bs.set_editor_property("distance_field_resolution_scale", 0.0)
            sub.set_lod_build_settings(sm, 0, bs)
    except Exception as ex:  # noqa
        _log(f"distance-field setting skipped for {name}: {ex}")
    try:
        ns = sub.get_nanite_settings(sm)
        ns.set_editor_property("enabled", bool(nanite))
        sub.set_nanite_settings(sm, ns, apply_changes=True)
    except Exception:
        pass
    try:
        sub.remove_collisions(sm)
    except Exception:
        pass
    unreal.EditorAssetLibrary.save_loaded_asset(sm)
    return sm


def build_assets(import_obj_mesh, import_texture, parts=("materials", "water", "far", "cliff"), force=False):
    """Geography ASSET STEP: run only by the geography cycle (scripts/geography/ue_geo_assets.py) or the integration
    run, never inside other agents' level phases. Builds materials and imports the static meshes from
    data/work/geography/*_meshes, re-importing a mesh only when its OBJ is newer than the asset."""
    import time as _t
    t0 = _t.time()
    budget = float(os.environ.get("NZ_GEO_BUDGET_S", "1e9"))  # stop importing after this many seconds (resume next run)
    stats = {}
    if "materials" in parts:
        tex_n = import_texture(os.path.join(REPO_ROOT, "data", "assets", "textures_4k", "snow_02_4k_nor.jpg"),
                               "/Game/Textures/Terrain4K", is_normal=True)
        build_river_water_material(import_texture, tex_n)
        build_far_terrain_material()
        build_far_terrain_material(inner=True)
        build_cliff_material(import_texture)
    for part, d, folder, nanite in (("water", WATER_DIR, "/Game/Geography/Water", False), ("far", FAR_DIR, "/Game/Geography/Far", True),
                                    ("cliff", CLIFF_DIR, "/Game/Geography/Cliff", True)):
        if part not in parts:
            continue
        js = {"water": "water_meshes.json", "far": "far_terrain.json", "cliff": "cliff_meshes.json"}[part]
        if not os.path.exists(os.path.join(d, js)):
            continue
        with open(os.path.join(d, js)) as f:
            rec = json.load(f)
        names = [m["name"] for m in rec.get("meshes", rec.get("tiles", []))] + [w["name"] for w in rec.get("water", [])] + \
                [m["name"] for m in rec.get("inner", [])]
        pri = {"_R_": 0, "_A_": 1, "_I_": 2, "Water": 3, "_B_": 4}
        names.sort(key=lambda n: next((v for k, v in pri.items() if k in n), 2))
        flt = os.environ.get("NZ_GEO_NAME_FILTER")
        if flt:
            names = [n for n in names if any(f in n for f in flt.split(","))]
        st = {}
        for nm in names:
            if _t.time() - t0 > budget:
                st["deferred"] = st.get("deferred", 0) + 1
                continue
            r = _import_if_stale(import_obj_mesh, os.path.join(d, nm + ".obj"), folder, nm,
                                 nanite and not nm.startswith("SM_NZFarWater"), force)
            st[r] = st.get(r, 0) + 1
            if r == "imported" and st[r] % 8 == 0:  # keep the editor small: drop imported packages from memory
                unreal.SystemLibrary.collect_garbage()
        stats[part] = st
        _log(f"asset step {part}: {st}")
    return stats


def place_water(import_obj_mesh, mat_lake, mat_river):
    """Real lakes, ponds, rivers and streams. PLACES pre-built assets only (fast; see build_assets)."""
    js = os.path.join(WATER_DIR, "water_meshes.json")
    if not os.path.exists(js):
        _log("no water meshes; run scripts/geography/build_water.py")
        return 0
    with open(js) as f:
        meshes = json.load(f)["meshes"]
    n = miss = 0
    for m in meshes:
        sm = _load("/Game/Geography/Water", m["name"])
        if not sm:
            miss += 1
            continue
        mat = mat_river if m["kind"] in ("river", "stream") else mat_lake
        _spawn(sm, m["location_cm"], "water", m["name"], mat)
        n += 1
    _log(f"placed {n} water meshes; {miss} assets missing (run the geography asset step)")
    return n


def place_far_terrain(import_obj_mesh, mat_water):
    """Far-terrain proxy + far lake. PLACES pre-built assets only."""
    js = os.path.join(FAR_DIR, "far_terrain.json")
    if not os.path.exists(js):
        return 0
    with open(js) as f:
        rec = json.load(f)
    mat_far = _load("/Game/Geography/Far", "M_NZ_FarTerrain")
    n = miss = 0
    for t in rec["tiles"]:
        sm = _load("/Game/Geography/Far", t["name"])
        if not sm or not mat_far:
            miss += 1
            continue
        _spawn(sm, t["location_cm"], "far", t["name"], mat_far, cast_shadow=True)
        n += 1
    # inner tiles (32 m, sunk 1 m): integration builds draw the map beyond the 3 km landscape loading range with them
    # (dithered material); scratch builds place those outside the cropped scratch landscape (plain far material)
    try:
        import nz_assembly as _asm
        if not _asm.scratch_name():
            mat_in = _load("/Game/Geography/Far", "M_NZ_FarTerrainInner")
            for t in rec.get("inner", []):
                sm = _load("/Game/Geography/Far", t["name"])
                if sm and mat_in:
                    _spawn(sm, t["location_cm"], "far", t["name"], mat_in, cast_shadow=False)
                    n += 1
        if _asm.scratch_name():
            tb = _asm.terrain_bounds()
            for t in rec.get("inner", []):
                cx, cy = t["location_cm"][0], t["location_cm"][1]
                if tb[0] + 75000 < cx < tb[2] - 75000 and tb[1] + 75000 < cy < tb[3] - 75000:
                    continue  # wholly under the scratch landscape; partly covered tiles stay (they are sunk 12 m)
                sm = _load("/Game/Geography/Far", t["name"])
                if sm and mat_far:
                    _spawn(sm, t["location_cm"], "far", t["name"], mat_far, cast_shadow=True)
                    n += 1
    except ImportError:
        pass
    for w in rec.get("water", []):
        sm = _load("/Game/Geography/Far", w["name"])
        if sm:
            _spawn(sm, w["location_cm"], "far", w["name"], mat_water)
            n += 1
    _log(f"placed {n} far-terrain / far-water actors; {miss} missing")
    return n


def build_cliff_material(import_texture):
    """M_NZ_CliffRock: triplanar schist rock for the 1 m LiDAR cliff meshes (same rock textures as the landscape)."""
    mel = unreal.MaterialEditingLibrary
    td = import_texture(os.path.join(TEX2K, "rock_face_04_2k_diff.jpg"), "/Game/Textures/Terrain2K")
    tn = import_texture(os.path.join(TEX2K, "rock_face_04_2k_nor.jpg"), "/Game/Textures/Terrain2K", is_normal=True)
    mat = _new_material("/Game/Geography/Cliff", "M_NZ_CliffRock")
    wp = _c(mat, unreal.MaterialExpressionWorldPosition, -1400, 0)
    vn = _c(mat, unreal.MaterialExpressionVertexNormalWS, -1400, 300)
    nabs = _c(mat, unreal.MaterialExpressionAbs, -1250, 300); _wire(vn, nabs)
    sc = _c(mat, unreal.MaterialExpressionMultiply, -1250, 0, const_b=1.0 / 600.0); _wire(wp, sc, "A")
    def mask(r, g, b, x, y):
        m = _c(mat, unreal.MaterialExpressionComponentMask, x, y, r=r, g=g, b=b, a=False); _wire(sc, m); return m
    uv_yz = mask(False, True, True, -1100, -150)
    uv_xz_a = _c(mat, unreal.MaterialExpressionComponentMask, -1100, 0, r=True, g=False, b=True, a=False); _wire(sc, uv_xz_a)
    uv_xy = mask(True, True, False, -1100, 150)
    def samp(uv, y, tex, st):
        return _sample(mat, tex, uv, -900, y, st)
    C = unreal.MaterialSamplerType.SAMPLERTYPE_COLOR
    Nn = unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL
    cx, cy, cz = samp(uv_yz, -300, td, C), samp(uv_xz_a, -100, td, C), samp(uv_xy, 100, td, C)
    nx_, ny_, nz_ = samp(uv_yz, 300, tn, Nn), samp(uv_xz_a, 500, tn, Nn), samp(uv_xy, 700, tn, Nn)
    wx = _c(mat, unreal.MaterialExpressionComponentMask, -1100, 300, r=True, g=False, b=False, a=False); _wire(nabs, wx)
    wy = _c(mat, unreal.MaterialExpressionComponentMask, -1100, 380, r=False, g=True, b=False, a=False); _wire(nabs, wy)
    wz = _c(mat, unreal.MaterialExpressionComponentMask, -1100, 460, r=False, g=False, b=True, a=False); _wire(nabs, wz)
    def blend(a, b, c, x, y):
        l1 = _c(mat, unreal.MaterialExpressionLinearInterpolate, x, y); _wire(a, l1, "A"); _wire(b, l1, "B"); _wire(wy, l1, "Alpha")
        l2 = _c(mat, unreal.MaterialExpressionLinearInterpolate, x + 150, y); _wire(l1, l2, "A"); _wire(c, l2, "B"); _wire(wz, l2, "Alpha")
        return l2
    col = blend(cx, cy, cz, -600, -100)
    tint = _c(mat, unreal.MaterialExpressionMultiply, -300, -100); _wire(col, tint, "A")
    tc = _c(mat, unreal.MaterialExpressionConstant3Vector, -450, -220, constant=unreal.LinearColor(0.95, 0.92, 0.86, 1)); _wire(tc, tint, "B")
    mel.connect_material_property(tint, "", unreal.MaterialProperty.MP_BASE_COLOR)
    nrm = blend(nx_, ny_, nz_, -600, 400)
    mel.connect_material_property(nrm, "", unreal.MaterialProperty.MP_NORMAL)
    r = _c(mat, unreal.MaterialExpressionConstant, -300, 100, r=0.86)
    mel.connect_material_property(r, "", unreal.MaterialProperty.MP_ROUGHNESS)
    _save(mat)
    return mat


def place_cliffs(import_obj_mesh, import_texture):
    """Real 1 m LiDAR cliff faces near roads, Nanite, kind 'terrain'. PLACES pre-built assets only."""
    js = os.path.join(CLIFF_DIR, "cliff_meshes.json")
    if not os.path.exists(js):
        return 0
    with open(js) as f:
        meshes = json.load(f)["meshes"]
    mat = _load("/Game/Geography/Cliff", "M_NZ_CliffRock")
    n = miss = 0
    for m in meshes:
        sm = _load("/Game/Geography/Cliff", m["name"])
        if not sm or not mat:
            miss += 1
            continue
        _spawn(sm, m["location_cm"], "terrain", m["name"], mat, collision=False, cast_shadow=True)
        n += 1
    _log(f"placed {n} cliff meshes; {miss} missing")
    return n


def interim_ground_tint(mat, mel, base_expr, rock_expr=None, snow_expr=None, x=1200, y=-140):
    """Interim landscape colour (until the vegetation agent's material lands): desaturate the v54 lime-green ground and
    re-tint it towards the style guide's basin pasture (104,132,41) / straw (195,173,78) patchwork, with tussock gold
    (166,140,101) above ~600 m, varied by large-scale world noise. Rock and snow are left as they are."""
    wp = mel.create_material_expression(mat, unreal.MaterialExpressionWorldPosition, x - 900, y + 300)
    de = mel.create_material_expression(mat, unreal.MaterialExpressionDesaturation, x - 300, y)
    mel.connect_material_expressions(base_expr, "", de, "")
    frac = mel.create_material_expression(mat, unreal.MaterialExpressionConstant, x - 450, y + 60)
    frac.set_editor_property("r", 0.45)
    mel.connect_material_expressions(frac, "", de, "Fraction")

    def noise(scale_cm, yy):
        n = mel.create_material_expression(mat, unreal.MaterialExpressionNoise, x - 750, yy)
        n.set_editor_property("noise_function", unreal.NoiseFunction.NOISEFUNCTION_GRADIENT_ALU)
        n.set_editor_property("scale", 1.0 / scale_cm)
        n.set_editor_property("levels", 2)
        n.set_editor_property("output_min", 0.0)
        n.set_editor_property("output_max", 1.0)
        mel.connect_material_expressions(wp, "", n, "Position")
        return n
    n1, n2 = noise(36000.0, y + 300), noise(7000.0, y + 420)
    nl = mel.create_material_expression(mat, unreal.MaterialExpressionLinearInterpolate, x - 600, y + 360)
    nl.set_editor_property("const_alpha", 0.3)
    mel.connect_material_expressions(n1, "", nl, "A"); mel.connect_material_expressions(n2, "", nl, "B")
    ns = mel.create_material_expression(mat, unreal.MaterialExpressionSubtract, x - 480, y + 360)
    ns.set_editor_property("const_b", 0.42)
    mel.connect_material_expressions(nl, "", ns, "A")
    nm = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, x - 380, y + 360)
    nm.set_editor_property("const_b", 3.0)
    mel.connect_material_expressions(ns, "", nm, "A")
    nc = mel.create_material_expression(mat, unreal.MaterialExpressionClamp, x - 280, y + 360)
    mel.connect_material_expressions(nm, "", nc, "")
    tA = mel.create_material_expression(mat, unreal.MaterialExpressionConstant3Vector, x - 450, y + 160)
    tA.set_editor_property("constant", unreal.LinearColor(0.92, 1.0, 0.55, 1))     # irrigated pasture
    tB = mel.create_material_expression(mat, unreal.MaterialExpressionConstant3Vector, x - 450, y + 230)
    tB.set_editor_property("constant", unreal.LinearColor(1.45, 1.12, 0.48, 1))    # late-summer straw paddocks
    tC = mel.create_material_expression(mat, unreal.MaterialExpressionConstant3Vector, x - 450, y + 500)
    tC.set_editor_property("constant", unreal.LinearColor(1.40, 1.02, 0.66, 1))    # tussock / dry hill faces
    t1 = mel.create_material_expression(mat, unreal.MaterialExpressionLinearInterpolate, x - 150, y + 200)
    mel.connect_material_expressions(tA, "", t1, "A"); mel.connect_material_expressions(tB, "", t1, "B")
    mel.connect_material_expressions(nc, "", t1, "Alpha")
    zc = mel.create_material_expression(mat, unreal.MaterialExpressionComponentMask, x - 750, y + 560)
    zc.set_editor_property("r", False); zc.set_editor_property("g", False); zc.set_editor_property("b", True)
    mel.connect_material_expressions(wp, "", zc, "")
    zs = mel.create_material_expression(mat, unreal.MaterialExpressionSubtract, x - 620, y + 560)
    zs.set_editor_property("const_b", 52000.0)
    mel.connect_material_expressions(zc, "", zs, "A")
    zd = mel.create_material_expression(mat, unreal.MaterialExpressionDivide, x - 500, y + 560)
    zd.set_editor_property("const_b", 25000.0)
    mel.connect_material_expressions(zs, "", zd, "A")
    zcl = mel.create_material_expression(mat, unreal.MaterialExpressionClamp, x - 380, y + 560)
    mel.connect_material_expressions(zd, "", zcl, "")
    t2 = mel.create_material_expression(mat, unreal.MaterialExpressionLinearInterpolate, x - 20, y + 300)
    mel.connect_material_expressions(t1, "", t2, "A"); mel.connect_material_expressions(tC, "", t2, "B")
    mel.connect_material_expressions(zcl, "", t2, "Alpha")
    rt = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, x + 100, y + 60)
    mel.connect_material_expressions(de, "", rt, "A"); mel.connect_material_expressions(t2, "", rt, "B")
    dim = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, x + 200, y + 60)
    dim.set_editor_property("const_b", 0.82)
    mel.connect_material_expressions(rt, "", dim, "A")
    w = None
    if rock_expr is not None:
        inv = mel.create_material_expression(mat, unreal.MaterialExpressionOneMinus, x, y - 120)
        mel.connect_material_expressions(rock_expr, "", inv, "")
        w = inv
    if snow_expr is not None:
        inv2 = mel.create_material_expression(mat, unreal.MaterialExpressionOneMinus, x, y - 60)
        mel.connect_material_expressions(snow_expr, "", inv2, "")
        if w is not None:
            m2 = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, x + 100, y - 90)
            mel.connect_material_expressions(w, "", m2, "A"); mel.connect_material_expressions(inv2, "", m2, "B")
            w = m2
        else:
            w = inv2
    out = mel.create_material_expression(mat, unreal.MaterialExpressionLinearInterpolate, x + 320, y)
    mel.connect_material_expressions(base_expr, "", out, "A"); mel.connect_material_expressions(dim, "", out, "B")
    if w is not None:
        mel.connect_material_expressions(w, "", out, "Alpha")
    else:
        out.set_editor_property("const_alpha", 1.0)
    return out


def interim_normal_fade(mat, mel, normal_expr, x=700, y=-2140):
    """Interim (until the vegetation agent's material lands): fade the tiled grass/rock detail normals to flat beyond
    ~15-60 m. Their tiling beats with the 2 m landscape at grazing angles into diagonal moire stripes."""
    pd = mel.create_material_expression(mat, unreal.MaterialExpressionPixelDepth, x - 500, y + 160)
    sb = mel.create_material_expression(mat, unreal.MaterialExpressionSubtract, x - 360, y + 160)
    sb.set_editor_property("const_b", 1500.0)
    mel.connect_material_expressions(pd, "", sb, "A")
    dv = mel.create_material_expression(mat, unreal.MaterialExpressionDivide, x - 240, y + 160)
    dv.set_editor_property("const_b", 4500.0)
    mel.connect_material_expressions(sb, "", dv, "A")
    cl = mel.create_material_expression(mat, unreal.MaterialExpressionClamp, x - 120, y + 160)
    mel.connect_material_expressions(dv, "", cl, "")
    flat = mel.create_material_expression(mat, unreal.MaterialExpressionConstant3Vector, x - 120, y + 240)
    flat.set_editor_property("constant", unreal.LinearColor(0.0, 0.0, 1.0, 1.0))
    lp = mel.create_material_expression(mat, unreal.MaterialExpressionLinearInterpolate, x, y)
    mel.connect_material_expressions(normal_expr, "", lp, "A"); mel.connect_material_expressions(flat, "", lp, "B")
    mel.connect_material_expressions(cl, "", lp, "Alpha")
    return lp
