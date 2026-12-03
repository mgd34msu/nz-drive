"""NZ-Drive vegetation and ground cover (owner: vegetation agent).

Offline products (scripts/vegetation/*.py; see data/work/vegetation/README.md):
  NZData/Vegetation/veg_instances.bin + veg_index.json   every measured tree / shrub and every hedge module, by cell
  NZData/Vegetation/ground_{a,b,c}.png                    ground-cover control maps (4 m) for the landscape material
  NZData/Vegetation/hedge_lines.geojson                   hedge and shelterbelt lines (published for the lots agent)
This module (editor Python):
  build_assets()          own asset step (scripts/vegetation/ue_veg_assets.py): static Nanite trees (Megaplants
                          converted to static assemblies, Poly Haven models, procedural plants), far proxies, grass
                          meshes, materials, landscape grass types, the ground material M_NZ_Ground
  spawn_all(world)        level hook 'nzveg' (only with NZ_VEG=1): ground material on the landscape, trees, shrubs
                          and hedges per 200 m cell through nz_streaming.spawn_instances (kind 'vegetation')
"""
import json
import math
import os
import struct
import sys
import time

import unreal

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
PROJECT = os.path.normpath(os.path.join(HERE, "..", ".."))
REPO = os.path.normpath(os.path.join(PROJECT, "..", ".."))
NZDATA = os.path.join(PROJECT, "Content", "NZData")
VEGDATA = os.path.join(NZDATA, "Vegetation")
ASSETS = os.path.join(REPO, "data", "assets")
VEG_ASSETS = os.path.join(ASSETS, "vegetation")

PKG = "/Game/Vegetation"
PKG_TREES = PKG + "/Trees"
PKG_MESH = PKG + "/Meshes"
PKG_PH = PKG + "/PH"
PKG_MAT = PKG + "/Materials"
PKG_TEX = PKG + "/Textures"
PKG_GRASS = PKG + "/Grass"
GROUND_MAT = PKG_MAT + "/M_NZ_Ground"

EAL = unreal.EditorAssetLibrary
MEL = unreal.MaterialEditingLibrary
HX, HY = 944692.56, 612257.184


def log(msg):
    unreal.log(f"[NZVegetation] {msg}")


def warn(msg):
    unreal.log_warning(f"[NZVegetation] {msg}")


def lib():
    return unreal.NZVegetationLibrary


def enabled():
    """The new vegetation only runs in the vegetation agent's own cycles until the coordinator enables it."""
    return os.environ.get("NZ_VEG", "0") == "1"


# =============================================================================================== models
MP = "/Game/Megaplant_Library"
MEGAPLANTS = {
    "spruce": ("Tree_Norway_Spruce/Tree_Norway_Spruce_01", "Tree_Norway_Spruce_01", "ABCD"),
    "cedar": ("Tree_Himalayan_Cedar/Tree_Himalayan_Cedar_01", "Tree_Himalayan_Cedar_01", "ABCDEFGH"),
    "poplar": ("Tree_Black_Poplar/Tree_Black_Poplar_01", "Tree_Black_Poplar_01", "ABCD"),
    "birch": ("Tree_Silver_Birch/Tree_Silver_Birch_01", "Tree_Silver_Birch_01", "ABCD"),
    "rowan": ("Tree_Rowan/Tree_Rowan_01", "Tree_Rowan_01", "ABCDEFG"),
    "heather": ("Shrub_Heather/Shrub_Heather_01", "Shrub_Heather_01", "ABCDEF"),
    "bracken": ("Plant_Bracken_Fern/Plant_Bracken_Fern_01", "Plant_Bracken_Fern_01", "ABCD"),
}
POLYHAVEN = ["pine_tree_01", "fir_tree_01", "fir_sapling_medium", "fir_sapling", "pine_sapling_medium", "pine_sapling_small",
             "searsia_lucida", "searsia_burchellii", "wild_rooibos_bush", "island_tree_01", "island_tree_02", "island_tree_03",
             "jacaranda_tree", "tree_small_02"]
PROCEDURAL = ["SM_VG_Flax_A", "SM_VG_Flax_B", "SM_VG_Cabbage_A", "SM_VG_Cabbage_B", "SM_VG_HedgeCore", "SM_VG_LombardyTrunk", "SM_VG_ShrubCore"]
GRASS_MESHES = ["SM_VG_Pasture_A", "SM_VG_Pasture_B", "SM_VG_Lawn_A", "SM_VG_Rank_A", "SM_VG_Rank_B",
                "SM_VG_SnowTussock_A", "SM_VG_SnowTussock_B", "SM_VG_Fescue_A"]
PROXIES = ["cone", "pine", "column", "round", "oval", "blob", "palm", "tuft", "box"]

# archetype -> model sources: ("mp", key) Megaplant static copies, ("ph", id) Poly Haven, ("proc", name) procedural
ARCH_MODELS = {
    # ("mpv", "key:variants"): Megaplants static copies (3-4 variants per species, base <= ~300k triangles);
    # ("fol", id): Poly Haven models already imported under /Game/Foliage (light ones only; pine_tree_01 and
    # fir_tree_01 are 211-511 MB imports and are not used); ("proc", name): made here (OBJ, or assemblies of Megaplant parts)
    "DFIR": [("mpv", "spruce:ABC")],
    "WILD_YOUNG": [("fol", "fir_sapling_medium"), ("fol", "fir_sapling"), ("mpv", "cedar:GH"), ("mpv", "spruce:D")],
    "PINE": [("mpv", "cedar:ACE")],
    "MACRO": [("mpv", "cedar:BDF")],
    "LOMBARDY": [("proc", "SM_VG_Lombardy_A"), ("proc", "SM_VG_Lombardy_B"), ("mpv", "poplar:A")],
    "POPLAR": [("mpv", "poplar:AD")],
    "BIG_DECID": [("mpv", "poplar:AD"), ("fol", "island_tree_02")],
    "WILLOW": [("fol", "island_tree_02"), ("mpv", "poplar:A")],
    "BIRCH": [("mpv", "birch:ABC")],
    "SMALL_DECID": [("mpv", "rowan:CDF"), ("fol", "tree_small_02")],
    "BEECH": [("mpv", "rowan:CD")],
    "CABBAGE": [("proc", "SM_VG_Cabbage_A"), ("proc", "SM_VG_Cabbage_B")],
    "FLAX": [("proc", "SM_VG_Flax_A"), ("proc", "SM_VG_Flax_B")],
    "SHRUB_GREEN": [("proc", "SM_VG_Shrub_Broom_A"), ("proc", "SM_VG_Shrub_Broom_B"), ("proc", "SM_VG_Shrub_Garden_A"), ("mpv", "rowan:EG")],
    "SHRUB_GREY": [("proc", "SM_VG_Shrub_Matagouri_A"), ("proc", "SM_VG_Shrub_Matagouri_B"), ("fol", "wild_rooibos_bush")],
    "FERN": [("mpv", "bracken:AB")],
    "HEDGE_CLIPPED": [("proc", "SM_VG_Hedge_Clipped"), ("proc", "SM_VG_HedgeCore")],
    "HEDGE_NATURAL": [("proc", "SM_VG_Hedge_Natural"), ("proc", "SM_VG_HedgeCore")],
}
MAX_TRIS = 300000        # Nanite source budget per tree model; larger ones are trimmed with keep_percent_triangles
MAX_TRIS_SMALL = 120000  # shrubs, hedge modules, flax, ferns (many instances)
# far stand-in shape and its colour (linear) per archetype
ARCH_PROXY = {
    "DFIR": ("cone", (0.018, 0.030, 0.016)), "WILD_YOUNG": ("cone", (0.025, 0.040, 0.020)),
    "PINE": ("pine", (0.022, 0.036, 0.018)), "MACRO": ("pine", (0.020, 0.034, 0.016)),
    "LOMBARDY": ("column", (0.060, 0.095, 0.030)), "POPLAR": ("round", (0.050, 0.085, 0.028)),
    "BIG_DECID": ("round", (0.045, 0.075, 0.025)), "WILLOW": ("round", (0.065, 0.100, 0.040)),
    "BIRCH": ("oval", (0.070, 0.100, 0.035)), "SMALL_DECID": ("round", (0.050, 0.075, 0.028)),
    "BEECH": ("round", (0.030, 0.048, 0.020)), "CABBAGE": ("palm", (0.070, 0.090, 0.030)),
    "FLAX": ("tuft", (0.040, 0.055, 0.020)), "SHRUB_GREEN": ("blob", (0.035, 0.050, 0.018)),
    "SHRUB_GREY": ("blob", (0.060, 0.060, 0.040)), "FERN": ("tuft", (0.060, 0.080, 0.025)),
    "HEDGE_CLIPPED": ("box", (0.020, 0.036, 0.016)), "HEDGE_NATURAL": ("box", (0.035, 0.050, 0.020)),
}
FULL_CULL_CM = {"tree": 40000.0, "shrub": 22000.0, "hedge": 35000.0}
PROXY_MIN_CM = {"tree": 36000.0, "shrub": 19000.0, "hedge": 31000.0}


# =============================================================================================== small helpers
def _import_texture(path, dest, name, normal=False, linear=False, clamp=False, gray=False, mips=True):
    full = f"{dest}/{name}"
    if not EAL.does_asset_exist(full):
        t = unreal.AssetImportTask()
        t.filename = path
        t.destination_path = dest
        t.destination_name = name
        t.replace_existing = True
        t.automated = True
        t.save = True
        unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([t])
    tex = EAL.load_asset(full)
    if not isinstance(tex, unreal.Texture2D):
        warn(f"texture import failed {path}")
        return None
    if normal:
        tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
        tex.set_editor_property("srgb", False)
    elif gray:
        tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_GRAYSCALE)
        tex.set_editor_property("srgb", False)
    elif linear:
        tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_DEFAULT)
        tex.set_editor_property("srgb", False)
    if clamp:
        tex.set_editor_property("address_x", unreal.TextureAddress.TA_CLAMP)
        tex.set_editor_property("address_y", unreal.TextureAddress.TA_CLAMP)
    if not mips:
        tex.set_editor_property("mip_gen_settings", unreal.TextureMipGenSettings.TMGS_NO_MIPMAPS)
    try:
        tex.set_editor_property("never_stream", False)
    except Exception:
        pass
    EAL.save_loaded_asset(tex, False)
    return tex


def _reimport_texture(path, dest, name, **kw):
    full = f"{dest}/{name}"
    if EAL.does_asset_exist(full):
        EAL.delete_asset(full)
    return _import_texture(path, dest, name, **kw)


def _new_material(path, name):
    full = f"{path}/{name}"
    m = EAL.load_asset(full)
    if m is None:
        m = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, path, unreal.Material, unreal.MaterialFactoryNew())
    MEL.delete_all_material_expressions(m)
    return m


def _c(mat, cls, x, y, **props):
    e = MEL.create_material_expression(mat, cls, x, y)
    for k, v in props.items():
        e.set_editor_property(k, v)
    return e


def _custom(mat, x, y, code, inputs, out_type, extra_outputs=()):
    cu = _c(mat, unreal.MaterialExpressionCustom, x, y)
    cu.set_editor_property("code", code)
    cu.set_editor_property("output_type", out_type)
    ins = []
    for nm in inputs:
        ci = unreal.CustomInput()
        ci.set_editor_property("input_name", nm)
        ins.append(ci)
    cu.set_editor_property("inputs", ins)
    outs = []
    for nm, t in extra_outputs:
        co = unreal.CustomOutput()
        co.set_editor_property("output_name", nm)
        co.set_editor_property("output_type", t)
        outs.append(co)
    cu.set_editor_property("additional_outputs", outs)
    return cu


F1 = unreal.CustomMaterialOutputType.CMOT_FLOAT1
F3 = unreal.CustomMaterialOutputType.CMOT_FLOAT3


def _texobj(mat, tex, x, y):
    return _c(mat, unreal.MaterialExpressionTextureObject, x, y, texture=tex)


def _vparam(mat, name, rgb, x, y):
    return _c(mat, unreal.MaterialExpressionVectorParameter, x, y, parameter_name=name,
              default_value=unreal.LinearColor(rgb[0], rgb[1], rgb[2], 1.0))


def _sparam(mat, name, v, x, y):
    return _c(mat, unreal.MaterialExpressionScalarParameter, x, y, parameter_name=name, default_value=float(v))


def _wire(src, dst, pin="", out=""):
    MEL.connect_material_expressions(src, out, dst, pin)


def _finish_material(mat):
    try:
        if os.environ.get("NZ_NULL_RHI", "0") != "1":
            MEL.recompile_material(mat)
        else:
            mat.post_edit_change()
    except Exception:
        try:
            mat.post_edit_change()     # NullRHI editor: shaders compile when the game loads the material
        except Exception:
            pass
    EAL.save_loaded_asset(mat, False)


def _mi(parent, path, name, vectors=None, scalars=None):
    full = f"{path}/{name}"
    mi = EAL.load_asset(full)
    if mi is None:
        mi = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, path, unreal.MaterialInstanceConstant,
                                                                     unreal.MaterialInstanceConstantFactoryNew())
    MEL.set_material_instance_parent(mi, parent)
    for k, v in (vectors or {}).items():
        MEL.set_material_instance_vector_parameter_value(mi, k, unreal.LinearColor(v[0], v[1], v[2], 1.0))
    for k, v in (scalars or {}).items():
        MEL.set_material_instance_scalar_parameter_value(mi, k, float(v))
    MEL.update_material_instance(mi)
    EAL.save_loaded_asset(mi, False)
    return mi


def srgb_lin(c):
    return tuple(((v / 255.0 + 0.055) / 1.055) ** 2.4 if v / 255.0 > 0.04045 else v / 255.0 / 12.92 for v in c)


# =============================================================================================== meshes
MP_VARIANTS = {"spruce": 4, "cedar": 4, "poplar": 4, "birch": 3, "rowan": 3, "heather": 2, "bracken": 2}


def megaplant_static_path(key, v):
    folder, stem, _ = MEGAPLANTS[key]
    return f"{PKG_TREES}/MP/SM_{stem}_{v}"


def build_megaplant_statics(force=False, only=None):
    """Static Nanite-assembly copies of every Megaplant variant (reference pose)."""
    out = {}
    for key, (folder, stem, variants) in MEGAPLANTS.items():
        if only and key not in only:
            continue
        for v in variants[:MP_VARIANTS.get(key, 2)]:
            dst = megaplant_static_path(key, v)
            if EAL.does_asset_exist(dst) and not force:
                out[(key, v)] = EAL.load_asset(dst)
                continue
            if budget_left() < 60:
                log(f"budget reached before {key} {v}; resumes next batch")
                return out
            src = EAL.load_asset(f"{MP}/{folder}/{stem}_{v}")
            if not isinstance(src, unreal.SkeletalMesh):
                warn(f"megaplant {stem}_{v} missing")
                continue
            sm, rep = lib().make_static_from_skeletal_assembly(src, f"{PKG_TREES}/MP", f"SM_{stem}_{v}")
            log(f"megaplant static: {rep}")
            if sm:
                ensure_usage(sm)
                EAL.save_loaded_asset(sm, False)
                out[(key, v)] = sm
            _gc()
    return out


def _set_nanite(sm, on, keep_tris=0.0):
    sub = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    try:
        ns = sub.get_nanite_settings(sm)
        ns.set_editor_property("enabled", bool(on))
        sub.set_nanite_settings(sm, ns, apply_changes=True)
    except Exception as ex:
        warn(f"nanite settings {sm.get_name()}: {ex}")


def ensure_usage(mesh):
    """Every material of an instanced foliage mesh must allow instanced static meshes and Nanite in its base material
    (a cooked or -game run cannot add usage flags). Base materials outside /Game are duplicated into /Game first."""
    changed = 0
    for i, smat in enumerate(mesh.get_editor_property("static_materials")):
        mi = smat.material_interface
        if mi is None:
            continue
        base = mi.get_base_material()
        if base is None:
            continue
        bpath = base.get_path_name().split(".")[0]
        if not bpath.startswith("/Game/"):
            dup_path = f"{PKG_MAT}/Base/{base.get_name()}"
            dup = EAL.load_asset(dup_path) if EAL.does_asset_exist(dup_path) else EAL.duplicate_asset(bpath, dup_path)
            if dup is None:
                warn(f"cannot duplicate {bpath}")
                continue
            # re-parent the instance chain onto the /Game copy
            cur = mi
            while isinstance(cur, unreal.MaterialInstance):
                par = cur.get_editor_property("parent")
                if par is not None and par.get_path_name().split(".")[0] == bpath:
                    MEL.set_material_instance_parent(cur, dup)
                    EAL.save_loaded_asset(cur, False)
                    break
                cur = par
            if not isinstance(mi, unreal.MaterialInstance):
                mesh.set_material(i, dup)
            base = dup
        need = False
        for flag in ("used_with_instanced_static_meshes", "used_with_nanite"):
            try:
                if not base.get_editor_property(flag):
                    base.set_editor_property(flag, True)
                    need = True
            except Exception:
                pass
        if need:
            EAL.save_loaded_asset(base, False)
            changed += 1
    return changed


def import_polyhaven(force=False):
    out = {}
    for aid in POLYHAVEN:
        if budget_left() < 60 and not EAL.does_directory_exist(f"{PKG_PH}/{aid}"):
            log(f"budget reached before Poly Haven {aid}; resumes next batch")
            break
        d = os.path.join(VEG_ASSETS, "polyhaven", aid)
        gl = [f for f in os.listdir(d) if f.endswith(".gltf")] if os.path.isdir(d) else []
        if not gl:
            warn(f"Poly Haven {aid} not downloaded (scripts/vegetation/fetch_polyhaven.py)")
            continue
        dest = f"{PKG_PH}/{aid}"
        if force and EAL.does_directory_exist(dest):
            EAL.delete_directory(dest)
        if not EAL.does_directory_exist(dest) or not EAL.list_assets(dest, recursive=True):
            t = unreal.AssetImportTask()
            t.filename = os.path.join(d, gl[0])
            t.destination_path = dest
            t.replace_existing = True
            t.automated = True
            t.save = True
            unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([t])
        meshes = []
        for ap in sorted(EAL.list_assets(dest, recursive=True)):
            a = EAL.load_asset(ap)
            if isinstance(a, unreal.StaticMesh):
                meshes.append(a)
        for sm in meshes:
            _set_nanite(sm, True)
            ensure_usage(sm)
            try:
                sub = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
                sub.remove_collisions(sm)
            except Exception:
                pass
            EAL.save_loaded_asset(sm, False)
        out[aid] = meshes
        log(f"Poly Haven {aid}: {len(meshes)} meshes " + ", ".join(f"{m.get_name()} {mesh_dims(m)[0]:.0f}x{mesh_dims(m)[1]:.0f}cm" for m in meshes))
    return out


def import_procedural(names, nanite=True, dest=PKG_MESH):
    import setup_nz_world as W
    out = {}
    for nm in names:
        src = os.path.join(VEG_ASSETS, "meshes", nm + ".obj")
        if not os.path.exists(src):
            warn(f"missing {src} (scripts/vegetation/generate_meshes.py)")
            continue
        stamp_p = os.path.join(VEGDATA, "imported_obj.json")
        stamps = json.load(open(stamp_p)) if os.path.exists(stamp_p) else {}
        key = f"{dest}/{nm}"
        if EAL.does_asset_exist(key) and stamps.get(key) == os.path.getmtime(src):
            out[nm] = EAL.load_asset(key)
            continue
        sm = W.import_obj_mesh(src, dest, nm, disable_nanite=not nanite, gen_collision=False)
        if sm:
            out[nm] = sm
            stamps[key] = os.path.getmtime(src)
            with open(stamp_p, "w") as f:
                json.dump(stamps, f, indent=0)
    return out


def _parts(folder, names):
    out = []
    for n in names:
        a = EAL.load_asset(f"{MP}/{folder}/Instances/{n}")
        if isinstance(a, unreal.StaticMesh):
            out.append(a)
    return out


def _cluster_nodes(parts, rnd, n, centre, radii, length_cm, outward=True, up_bias=0.35, shell=0.75):
    """n part instances on/in an ellipsoid shell, each pointing outward (twig tips out), scaled to length_cm."""
    nodes, xfs = [], []
    axes = [_part_axis(p) for p in parts]
    for i in range(n):
        k = rnd.randrange(len(parts))
        ax, plen = axes[k]
        while True:
            d = (rnd.uniform(-1, 1), rnd.uniform(-1, 1), rnd.uniform(-0.2, 1))
            r2 = d[0] ** 2 + d[1] ** 2 + d[2] ** 2
            if 0.05 < r2 <= 1.0:
                break
        r = math.sqrt(r2)
        rr = shell + (1 - shell) * r
        pos = (centre[0] + d[0] / r * radii[0] * rr * 0.75, centre[1] + d[1] / r * radii[1] * rr * 0.75, max(2.0, centre[2] + d[2] / r * radii[2] * rr * 0.75))
        outv = (d[0] / r, d[1] / r, d[2] / r + up_bias)
        nl = math.sqrt(sum(c * c for c in outv)) or 1.0
        outv = tuple(c / nl for c in outv)
        q = _quat_from_to((ax.x, ax.y, ax.z), outv)
        sc = length_cm * rnd.uniform(0.75, 1.25) / max(1.0, plen)
        nodes.append(k)
        xfs.append(unreal.Transform(unreal.Vector(*pos), q.rotator(), unreal.Vector(sc, sc, sc)))
    return nodes, xfs


def _assembly(name, base, parts, nodes, xfs):
    try:
        sm, rep = lib().build_static_assembly(PKG_MESH, name, base, parts, nodes, xfs, None)
        log(f"assembly: {rep}")
        if sm:
            ensure_usage(sm)
            EAL.save_loaded_asset(sm, False)
        _gc()
        return sm
    except Exception as ex:
        warn(f"assembly {name} failed: {ex}")
        return None


def build_hedge_assemblies(ph=None):
    """Hedge modules (200 x 100 x 100 cm, origin bottom centre) and shrubs as static Nanite assemblies of Megaplant parts:
    clipped hedge = dark core + dense Himalayan-cedar side twigs trimmed to the box; natural hedge = core + rowan twigs;
    broom / matagouri / garden shrubs = small core + heather (green or dead-grey) or rowan twigs in a dome."""
    import random
    core = EAL.load_asset(f"{PKG_MESH}/SM_VG_HedgeCore")
    score = EAL.load_asset(f"{PKG_MESH}/SM_VG_ShrubCore")
    cedar = _parts("Tree_Himalayan_Cedar", [f"Twig_Himalayan_Cedar_Side_0{i}" for i in range(1, 9)] + [f"SpurCluster_Himalayan_Cedar_0{i}" for i in range(1, 4)])
    rowan = _parts("Tree_Rowan", [f"Tree_Rowan_Twig_0{i}" for i in range(1, 7)])
    heather = _parts("Shrub_Heather", [f"Twig_Heather_0{i}" for i in range(1, 6)])
    heather_dead = _parts("Shrub_Heather", [f"Twig_Heather_Dead_{i:02d}" for i in range(1, 24, 2)])
    out = {}
    if core and cedar:
        rnd = random.Random(17)
        nodes, xfs = [], []
        for ix in range(9):           # box faces: two sides and the top, twigs pointing out of the face, tips at the surface
            for iz in range(4):
                for side in (-1, 1):
                    k = rnd.randrange(len(cedar)); ax, plen = _part_axis(cedar[k])
                    outv = (rnd.uniform(-0.25, 0.25), float(side), rnd.uniform(-0.1, 0.3))
                    nl = math.sqrt(sum(c * c for c in outv)); outv = tuple(c / nl for c in outv)
                    sc = rnd.uniform(28, 40) / max(1.0, plen)
                    pos = (-95 + ix * 23.75 + rnd.uniform(-6, 6), side * (50 * (1 - 0.12 * (iz + 0.5) / 4) - 30 * sc * plen / 40), 10 + iz * 22 + rnd.uniform(-6, 6))
                    nodes.append(k); xfs.append(unreal.Transform(unreal.Vector(*pos), _quat_from_to((ax.x, ax.y, ax.z), outv).rotator(), unreal.Vector(sc, sc, sc)))
            for iy in (-1, 0, 1):
                k = rnd.randrange(len(cedar)); ax, plen = _part_axis(cedar[k])
                outv = (rnd.uniform(-0.3, 0.3), iy * 0.4 + rnd.uniform(-0.2, 0.2), 1.0)
                nl = math.sqrt(sum(c * c for c in outv)); outv = tuple(c / nl for c in outv)
                sc = rnd.uniform(25, 35) / max(1.0, plen)
                nodes.append(k); xfs.append(unreal.Transform(unreal.Vector(-95 + ix * 23.75 + rnd.uniform(-6, 6), iy * 28, 100 - 28 * sc * plen / 35),
                                                             _quat_from_to((ax.x, ax.y, ax.z), outv).rotator(), unreal.Vector(sc, sc, sc)))
        out["Clipped"] = _assembly("SM_VG_Hedge_Clipped", core, cedar, nodes, xfs)
    if core and rowan:
        rnd = random.Random(23)
        nodes, xfs = [], []
        for c in range(4):
            n2, x2 = _cluster_nodes(rowan, rnd, 26, (-75 + c * 50, rnd.uniform(-8, 8), 55), (55, 55, 55), 45)
            nodes += n2; xfs += x2
        out["Natural"] = _assembly("SM_VG_Hedge_Natural", core, rowan, nodes, xfs)
    for nm, parts, seed, n, length in (("SM_VG_Shrub_Broom_A", heather, 31, 120, 55), ("SM_VG_Shrub_Broom_B", heather, 37, 90, 50),
                                       ("SM_VG_Shrub_Matagouri_A", heather_dead + heather[:2], 41, 110, 50),
                                       ("SM_VG_Shrub_Matagouri_B", heather_dead, 43, 90, 45), ("SM_VG_Shrub_Garden_A", rowan, 47, 40, 45)):
        if not parts or not score:
            continue
        rnd = random.Random(seed)
        nodes, xfs = _cluster_nodes(parts, rnd, n, (0, 0, 45), (55, 55, 50), length, up_bias=0.5)
        out[nm] = _assembly(nm, score, parts, nodes, xfs)
    return out


def _part_axis(sm):
    """Unit direction of a branch part's length (longest bounds axis, towards the far end) and its length (cm)."""
    bb = sm.get_bounding_box()
    mn, mx = bb.min, bb.max
    ext = [(abs(mx.x), abs(mn.x), "x"), (abs(mx.y), abs(mn.y), "y"), (abs(mx.z), abs(mn.z), "z")]
    best = max(ext, key=lambda e: max(e[0], e[1]))
    sign = 1.0 if best[0] >= best[1] else -1.0
    v = {"x": unreal.Vector(sign, 0, 0), "y": unreal.Vector(0, sign, 0), "z": unreal.Vector(0, 0, sign)}[best[2]]
    return v, max(best[0], best[1])


def _quat_from_to(a, b):
    """unreal.Quat rotating unit vector a onto unit vector b."""
    ax = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
    w = 1.0 + a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
    if w < 1e-6:   # opposite: any perpendicular axis
        ax, w = ((0.0, 0.0, 1.0) if abs(a[2]) < 0.9 else (1.0, 0.0, 0.0)), 0.0
    n = math.sqrt(ax[0] ** 2 + ax[1] ** 2 + ax[2] ** 2 + w * w)
    return unreal.Quat(ax[0] / n, ax[1] / n, ax[2] / n, w / n)


def build_lombardy():
    """Lombardy poplar (Populus nigra 'Italica') as a static Nanite assembly: a 21.5 m trunk carrying the Megaplants
    black-poplar upward branches (Black_Poplar_UP_Branch_*) held close to the stem, so the crown is a 3-4 m column."""
    import random
    trunk = EAL.load_asset(f"{PKG_MESH}/SM_VG_LombardyTrunk")
    parts = [EAL.load_asset(f"{MP}/Tree_Black_Poplar/Instances/Black_Poplar_UP_Branch_0{i}") for i in range(1, 5)]
    parts = [p for p in parts if isinstance(p, unreal.StaticMesh)]
    if not trunk or not parts:
        warn("Lombardy: trunk or Black_Poplar_UP_Branch parts missing")
        return []
    blade = EAL.load_asset(f"{PKG_MAT}/MI_VG_Cabbage")
    if blade:
        trunk.set_material(0, blade)
        EAL.save_loaded_asset(trunk, False)
    axes = [_part_axis(p) for p in parts]
    out = []
    for var, seed in (("A", 31), ("B", 47)):
        rnd = random.Random(seed)
        nodes, xfs = [], []
        z = 160.0
        while z < 2050.0:
            t = z / 2150.0
            for k in range(rnd.choice((2, 3))):
                pi = rnd.randrange(len(parts))
                ax, plen = axes[pi]
                want = (260.0 + 220.0 * math.sin(math.pi * min(1.0, t * 1.1))) * rnd.uniform(0.8, 1.15) * (1.0 - 0.45 * max(0.0, t - 0.8) / 0.2)
                sc = want / max(1.0, plen)
                tilt = rnd.uniform(8.0, 20.0)                  # degrees from vertical
                yaw = rnd.uniform(0, 360)
                # rotation taking the part axis to 'up, tilted outward'
                target = unreal.Vector(math.sin(math.radians(tilt)) * math.cos(math.radians(yaw)),
                                       math.sin(math.radians(tilt)) * math.sin(math.radians(yaw)), math.cos(math.radians(tilt)))
                q = _quat_from_to((ax.x, ax.y, ax.z), (target.x, target.y, target.z))
                r_off = 6.0 + 18.0 * (1 - t)
                loc = unreal.Vector(math.cos(math.radians(yaw)) * r_off, math.sin(math.radians(yaw)) * r_off, z)
                nodes.append(pi)
                xfs.append(unreal.Transform(loc, q.rotator(), unreal.Vector(sc, sc, sc)))
            z += rnd.uniform(45.0, 75.0)
        try:
            sm, rep = lib().build_static_assembly(PKG_MESH, f"SM_VG_Lombardy_{var}", trunk, parts, nodes, xfs, None)
            log(f"lombardy: {rep}")
            if sm:
                ensure_usage(sm)
                EAL.save_loaded_asset(sm, False)
                out.append(sm)
        except Exception as ex:
            warn(f"lombardy assembly failed: {ex}")
    return out


def mesh_dims(mesh):
    """(height_cm, crown_width_cm, min_z_cm) from the mesh bounds."""
    bb = mesh.get_bounding_box()
    mn, mx = bb.min, bb.max
    return (float(mx.z - mn.z), float(max(mx.x - mn.x, mx.y - mn.y)), float(mn.z))


# =============================================================================================== materials
BLADE_HLSL = r"""
float u = UV.x; float v = saturate(FlipV > 0.5 ? 1.0 - UV.y : UV.y);
float rnd = frac(u * 7.31 + 0.13);
float3 live = lerp(RootCol.rgb, TipCol.rgb, v) * (0.80 + 0.40 * rnd);
float tone = 0;
if (UseTone > 0.5) {
  float2 H = float2(944692.56, 612257.184);
  float4 c = Texture2DSample(CC, View.MaterialTextureBilinearClampedSampler, (WP.xy + H) / (2.0 * H));
  tone = saturate((c.g - 0.45) * 2.2) * (1.0 - c.a);
}
float3 straw = lerp(StrawRoot.rgb, StrawTip.rgb, v) * (0.85 + 0.3 * rnd);
live = lerp(live, straw, tone);
float3 col = live;
if (u >= 0.8) col = BarkCol.rgb * (0.85 + 0.3 * rnd);
else if (u >= 0.5) col = DeadCol.rgb * (0.75 + 0.45 * rnd) * (0.7 + 0.3 * v);
Sss = col * SssScale;
return col;
"""

PROXY_HLSL = r"""
float u = UV.x; float v = saturate(1.0 - UV.y);
float3 col = Foliage.rgb * (0.70 + 0.6 * Rnd) * (0.55 + 0.45 * v);
if (u >= 0.8) col = Bark.rgb;
return col;
"""

HEDGE_HLSL = r"""
float3 n = abs(normalize(NW)); n = n * n * n; n /= (n.x + n.y + n.z);
float3 a = Texture2DSample(Leaf, View.MaterialTextureBilinearWrapedSampler, WP.yz / 90.0).rgb;
float3 b = Texture2DSample(Leaf, View.MaterialTextureBilinearWrapedSampler, WP.xz / 90.0).rgb;
float3 c = Texture2DSample(Leaf, View.MaterialTextureBilinearWrapedSampler, WP.xy / 90.0).rgb;
float3 t = a * n.x + b * n.y + c * n.z;
float l = dot(t, float3(0.3, 0.59, 0.11)) / 0.16;
float m = Texture2DSample(Leaf, View.MaterialTextureBilinearWrapedSampler, WP.xy / 2300.0 + WP.z / 3100.0).g;
return HedgeCol.rgb * lerp(0.55, 1.35, saturate(l * 0.6)) * (0.85 + 0.3 * m) * (0.75 + 0.5 * Rnd);
"""

GROUND_HLSL = r"""
float2 H = float2(944692.56, 612257.184);
float2 uvc = (WP.xy + H) / (2.0 * H);
float4 a = Texture2DSample(CA, View.MaterialTextureBilinearClampedSampler, uvc);
float4 b = Texture2DSample(CB, View.MaterialTextureBilinearClampedSampler, uvc);
float4 c = Texture2DSample(CC, View.MaterialTextureBilinearClampedSampler, uvc);
float2 uvg = ((WP.xy + H) / GSpacing + 0.5) / GDims;
float growth = Texture2DSample(GM, View.MaterialTextureBilinearClampedSampler, uvg).r;
float2 p = WP.xy;
float n1 = Texture2DSample(DD, View.MaterialTextureBilinearWrapedSampler, p / 4100.0 + 0.11).g;
float n2 = Texture2DSample(GD, View.MaterialTextureBilinearWrapedSampler, p / 13300.0 + 0.37).r;
float nm = saturate((n1 + n2) * 1.4 - 0.75);
float2 pr = float2(p.x * 0.8 - p.y * 0.6, p.x * 0.6 + p.y * 0.8);
float k = 0.3 + 0.4 * nm;
float3 LW = float3(0.2126, 0.7152, 0.0722);
// --- layer samples: one scale everywhere, a second rotated scale and tri-planar rock at high material quality ---
float3 gC = Texture2DSample(GD, View.MaterialTextureBilinearWrapedSampler, p / 260.0).rgb; float4 gNs = Texture2DSample(GN, View.MaterialTextureBilinearWrapedSampler, p / 260.0);
float3 dC = Texture2DSample(DD, View.MaterialTextureBilinearWrapedSampler, p / 300.0).rgb; float4 dNs = Texture2DSample(DN, View.MaterialTextureBilinearWrapedSampler, p / 300.0);
float3 sC = Texture2DSample(SD, View.MaterialTextureBilinearWrapedSampler, p / 330.0).rgb; float4 sNs = Texture2DSample(SN, View.MaterialTextureBilinearWrapedSampler, p / 330.0);
float3 fC = Texture2DSample(FD, View.MaterialTextureBilinearWrapedSampler, p / 280.0).rgb; float4 fNs = Texture2DSample(FN, View.MaterialTextureBilinearWrapedSampler, p / 280.0);
float3 vC = Texture2DSample(VD, View.MaterialTextureBilinearWrapedSampler, p / 360.0).rgb; float4 vNs = Texture2DSample(VN, View.MaterialTextureBilinearWrapedSampler, p / 360.0);
float3 rC = Texture2DSample(RD, View.MaterialTextureBilinearWrapedSampler, p / 520.0).rgb; float4 rNs = Texture2DSample(RN, View.MaterialTextureBilinearWrapedSampler, p / 520.0);
float3 an = abs(normalize(NW)); float3 tw = an * an * an * an; tw /= (tw.x + tw.y + tw.z);
if (HQ > 0.5) {
  gC = lerp(gC, Texture2DSample(GD, View.MaterialTextureBilinearWrapedSampler, pr / 610.0).rgb, k); gNs = lerp(gNs, Texture2DSample(GN, View.MaterialTextureBilinearWrapedSampler, pr / 610.0), k);
  dC = lerp(dC, Texture2DSample(DD, View.MaterialTextureBilinearWrapedSampler, pr / 700.0).rgb, k); dNs = lerp(dNs, Texture2DSample(DN, View.MaterialTextureBilinearWrapedSampler, pr / 700.0), k);
  sC = lerp(sC, Texture2DSample(SD, View.MaterialTextureBilinearWrapedSampler, pr / 760.0).rgb, k); sNs = lerp(sNs, Texture2DSample(SN, View.MaterialTextureBilinearWrapedSampler, pr / 760.0), k);
  fC = lerp(fC, Texture2DSample(FD, View.MaterialTextureBilinearWrapedSampler, pr / 640.0).rgb, k); fNs = lerp(fNs, Texture2DSample(FN, View.MaterialTextureBilinearWrapedSampler, pr / 640.0), k);
  vC = lerp(vC, Texture2DSample(VD, View.MaterialTextureBilinearWrapedSampler, pr / 820.0).rgb, k); vNs = lerp(vNs, Texture2DSample(VN, View.MaterialTextureBilinearWrapedSampler, pr / 820.0), k);
  rC = Texture2DSample(RD, View.MaterialTextureBilinearWrapedSampler, WP.yz / 520.0).rgb * tw.x + Texture2DSample(RD, View.MaterialTextureBilinearWrapedSampler, WP.xz / 520.0).rgb * tw.y + rC * tw.z;
}
// --- tints: texture normalised to its mean, then the measured target colour ---
float3 gM = float3(0.315, 0.2317, 0.1028), dM = float3(0.4188, 0.2976, 0.1955), sM = float3(0.3061, 0.1776, 0.0801);
float3 fM = float3(0.2314, 0.1214, 0.0497), rM = float3(0.2309, 0.1442, 0.0828), vM = float3(0.1387, 0.0943, 0.0704);
float gh = dot(gC, LW) / dot(gM, LW), dh = dot(dC, LW) / dot(dM, LW), sh = dot(sC, LW) / dot(sM, LW);
float fh = dot(fC, LW) / dot(fM, LW), rh = dot(rC, LW) / dot(rM, LW), vh = dot(vC, LW) / dot(vM, LW);
gh = pow(gh, 1.6); dh = pow(dh, 1.8); sh = pow(sh, 1.5);
float3 gT = lerp(gh.xxx, gC / gM, 0.35), dT = lerp(dh.xxx, dC / dM, 0.45), sT = lerp(sh.xxx, sC / sM, 0.35);
float3 fT = lerp(fh.xxx, fC / fM, 0.35), rT = lerp(rh.xxx, rC / rM, 0.25), vT = lerp(vh.xxx, vC / vM, 0.25);
float dryness = saturate((c.g - 0.45) * 2.2 + (nm - 0.5) * 0.25) * (1.0 - c.a);
float3 pastureCol = lerp(Lush.rgb * (0.88 + 0.24 * c.g) * (0.9 + 0.2 * nm), Straw.rgb, dryness);
float wg = a.r + a.g;
float3 grassCol = lerp(pastureCol, Lawn.rgb, saturate(a.g / max(wg, 1e-3)));
float3 scrubCol = lerp(Scrub.rgb, Bare.rgb, saturate(b.a / max(a.a + b.a, 1e-3)));
// --- weights with height blend + steep rock ---
float steep = saturate((0.80 - normalize(NW).z) * 4.0) * (1.0 - b.r);
float w0 = wg * (1 - steep), w1 = a.b * (1 - steep), w2 = (a.a + b.a) * (1 - steep), w3 = b.r, w4 = b.g + steep * (wg + a.b + a.a + b.a), w5 = b.b * (1 - steep * 0.5);
w0 = max(w0 * (0.4 + gh * gh) - 0.03, 0); w1 = max(w1 * (0.4 + dh * dh) - 0.03, 0); w2 = max(w2 * (0.4 + sh * sh) - 0.03, 0);
w3 = max(w3 * (0.4 + fh * fh) - 0.03, 0); w4 = max(w4 * (0.4 + rh * rh) - 0.03, 0); w5 = max(w5 * (0.4 + vh * vh) - 0.03, 0);
w0 *= w0; w1 *= w1; w2 *= w2; w3 *= w3; w4 *= w4; w5 *= w5;
float ws = w0 + w1 + w2 + w3 + w4 + w5 + 1e-5;
w0 /= ws; w1 /= ws; w2 /= ws; w3 /= ws; w4 /= ws; w5 /= ws;
float n3 = Texture2DSample(GD, View.MaterialTextureBilinearWrapedSampler, p / 1900.0 + 0.71).g;
float hillVar = lerp(0.62, 1.18, saturate(n1 * 1.3 - 0.1)) * lerp(0.85, 1.1, n3);
// north-facing (sunny, dry) faces tawny; south-facing and shaded faces stay olive-green grass (+Y is south)
float3 nn = normalize(NW);
float northness = saturate(0.5 - nn.y * 2.5 + (nm - 0.5) * 0.4);
float3 dryCol = lerp(HillGreen.rgb, Dry.rgb, northness) * hillVar;
dryCol = lerp(dryCol, Scrub.rgb * 0.9, saturate((0.45 - nm) * 1.4) * 0.5);
float3 col = w0 * gT * grassCol + w1 * dT * dryCol + w2 * sT * scrubCol + w3 * fT * Forest.rgb + w4 * rT * Rock.rgb + w5 * vT * Gravel.rgb;
col *= (1.0 - 0.35 * c.b);                          // shade and litter under canopy
col = lerp(col, col * float3(0.85, 1.0, 0.8), c.a * 0.4 * (w0 + w1));   // wet margins greener
float3 gN = float3(gNs.xy * 2 - 1, 0), dN = float3(dNs.xy * 2 - 1, 0), sN = float3(sNs.xy * 2 - 1, 0);
float3 fN = float3(fNs.xy * 2 - 1, 0), rN = float3(rNs.xy * 2 - 1, 0), vN = float3(vNs.xy * 2 - 1, 0);
float2 nxy = (w0 * gN.xy * 1.1 + w1 * dN.xy * 1.4 + w2 * sN.xy + w3 * fN.xy + w4 * rN.xy * 1.2 + w5 * vN.xy) * NormalStrength;
Nrm = float3(nxy, sqrt(saturate(1.0 - dot(nxy, nxy))));
Rough = w0 * 0.88 + w1 * 0.92 + w2 * 0.9 + w3 * 0.93 + w4 * 0.78 + w5 * 0.8;
// --- landscape grass densities ---
float d = c.r * 16.0;
float verge = smoothstep(0.1, 0.5, d) * (1.0 - smoothstep(3.2 + 3.0 * nm, 5.5 + 3.5 * nm, d));
float notTown = saturate(1.0 - a.g * 1.6);
DRank = verge * saturate(a.r + a.b + a.a) * notTown * growth * (1.0 - steep);
DPasture = a.r * growth * (1.0 - 0.65 * c.b) * (1.0 - steep) * (1.0 - 0.8 * DRank);
DLawn = a.g * growth * (1.0 - 0.5 * c.b) * (1.0 - steep);
float alt = WP.z / 100.0;
float ts = saturate((alt - 820.0) / 180.0);
float drift = saturate(nm * 1.6 + 0.15);
DTussock = a.b * ts * drift * growth * (1.0 - 0.7 * steep);
DFescue = a.b * (1.0 - ts) * saturate(0.3 + nm) * growth * (1.0 - 0.7 * steep) * (1.0 - 0.5 * verge);
DRocks = saturate(b.g * 0.5 + b.b * 0.35 * (1.0 - c.a) + a.b * 0.04 + steep * 0.2) * growth * (1.0 - b.r);
return col;
"""

GROUND_TINTS = {   # linear albedo targets (from the style guide's sampled colours; see report)
    "Lush": srgb_lin((96, 122, 44)), "Straw": srgb_lin((158, 144, 82)), "Lawn": srgb_lin((104, 126, 58)),
    "Dry": srgb_lin((156, 134, 88)), "HillGreen": srgb_lin((104, 114, 58)), "Scrub": srgb_lin((100, 92, 62)), "Bare": srgb_lin((96, 94, 90)),
    "Forest": srgb_lin((50, 42, 30)), "Rock": srgb_lin((138, 135, 124)), "Gravel": srgb_lin((172, 170, 160)),
}


def ground_textures(force=False):
    imp = _reimport_texture if force else _import_texture
    T = os.path.join(ASSETS, "textures_2k")
    VT = os.path.join(VEG_ASSETS, "textures")
    out = {}
    out["GD"] = imp(os.path.join(T, "leafy_grass_2k_diff.jpg"), PKG_TEX, "T_VG_Grass_D")
    out["GN"] = imp(os.path.join(T, "leafy_grass_2k_nor.jpg"), PKG_TEX, "T_VG_Grass_N", normal=True)
    out["DD"] = imp(os.path.join(T, "withered_grass_2k_diff.jpg"), PKG_TEX, "T_VG_Dry_D")
    out["DN"] = imp(os.path.join(T, "withered_grass_2k_nor.jpg"), PKG_TEX, "T_VG_Dry_N", normal=True)
    out["SD"] = imp(os.path.join(VT, "dry_ground_rocks_2k_diff.jpg"), PKG_TEX, "T_VG_Scrub_D")
    out["SN"] = imp(os.path.join(VT, "dry_ground_rocks_2k_nor_dx.jpg"), PKG_TEX, "T_VG_Scrub_N", normal=True)
    out["FD"] = imp(os.path.join(VT, "forest_leaves_04_2k_diff.jpg"), PKG_TEX, "T_VG_Forest_D")
    out["FN"] = imp(os.path.join(VT, "forest_leaves_04_2k_nor_dx.jpg"), PKG_TEX, "T_VG_Forest_N", normal=True)
    out["RD"] = imp(os.path.join(VT, "rock_face_03_2k_diff.jpg"), PKG_TEX, "T_VG_Rock_D")
    out["RN"] = imp(os.path.join(VT, "rock_face_03_2k_nor_dx.jpg"), PKG_TEX, "T_VG_Rock_N", normal=True)
    out["VD"] = imp(os.path.join(VT, "dry_riverbed_rock_2k_diff.jpg"), PKG_TEX, "T_VG_Gravel_D")
    out["VN"] = imp(os.path.join(VT, "dry_riverbed_rock_2k_nor_dx.jpg"), PKG_TEX, "T_VG_Gravel_N", normal=True)
    # control maps are data: always re-import (they are rebuilt offline)
    out["CA"] = _reimport_texture(os.path.join(VEGDATA, "ground_a.png"), PKG_TEX, "T_VG_GroundA", linear=True, clamp=True)
    out["CB"] = _reimport_texture(os.path.join(VEGDATA, "ground_b.png"), PKG_TEX, "T_VG_GroundB", linear=True, clamp=True)
    out["CC"] = _reimport_texture(os.path.join(VEGDATA, "ground_c.png"), PKG_TEX, "T_VG_GroundC", linear=True, clamp=True)
    out["GM"] = _reimport_texture(os.path.join(NZDATA, "road_grass_mask_2m.png"), PKG_TEX, "T_VG_GrowthMask", gray=True, clamp=True)
    return out


def build_blade_material(tex_cc):
    mat = _new_material(PKG_MAT, "M_VG_Blade")
    mat.set_editor_property("two_sided", True)
    mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_TWO_SIDED_FOLIAGE)
    for flag in ("used_with_instanced_static_meshes", "used_with_nanite"):
        try:
            mat.set_editor_property(flag, True)
        except Exception:
            pass
    ins = ["UV", "WP", "CC", "RootCol", "TipCol", "StrawRoot", "StrawTip", "DeadCol", "BarkCol", "UseTone", "SssScale", "FlipV"]
    cu = _custom(mat, -300, 0, BLADE_HLSL, ins, F3, [("Sss", F3)])
    _wire(_c(mat, unreal.MaterialExpressionTextureCoordinate, -700, -300), cu, "UV")
    _wire(_c(mat, unreal.MaterialExpressionWorldPosition, -700, -240), cu, "WP")
    _wire(_texobj(mat, tex_cc, -700, -180), cu, "CC")
    defaults = {"RootCol": srgb_lin((52, 70, 24)), "TipCol": srgb_lin((112, 138, 50)), "StrawRoot": srgb_lin((120, 110, 60)),
                "StrawTip": srgb_lin((196, 176, 108)), "DeadCol": srgb_lin((170, 150, 105)), "BarkCol": srgb_lin((70, 60, 48))}
    y = -120
    for k, v in defaults.items():
        _wire(_vparam(mat, k, v, -700, y), cu, k)
        y += 60
    _wire(_sparam(mat, "UseTone", 1.0, -700, y), cu, "UseTone")
    _wire(_sparam(mat, "SssScale", 0.45, -700, y + 60), cu, "SssScale")
    _wire(_sparam(mat, "FlipV", 1.0, -700, y + 120), cu, "FlipV")   # the FBX/OBJ importer flips V
    MEL.connect_material_property(cu, "", unreal.MaterialProperty.MP_BASE_COLOR)
    MEL.connect_material_property(cu, "Sss", unreal.MaterialProperty.MP_SUBSURFACE_COLOR)
    MEL.connect_material_property(_c(mat, unreal.MaterialExpressionConstant, 0, 200, r=0.78), "", unreal.MaterialProperty.MP_ROUGHNESS)
    MEL.connect_material_property(_c(mat, unreal.MaterialExpressionConstant, 0, 260, r=0.35), "", unreal.MaterialProperty.MP_SPECULAR)
    _finish_material(mat)
    return mat


def build_proxy_material():
    mat = _new_material(PKG_MAT, "M_VG_Proxy")
    for flag in ("used_with_instanced_static_meshes", "used_with_nanite"):
        try:
            mat.set_editor_property(flag, True)
        except Exception:
            pass
    cu = _custom(mat, -300, 0, PROXY_HLSL, ["UV", "Rnd", "Foliage", "Bark"], F3)
    _wire(_c(mat, unreal.MaterialExpressionTextureCoordinate, -700, -200), cu, "UV")
    _wire(_c(mat, unreal.MaterialExpressionPerInstanceRandom, -700, -140), cu, "Rnd")
    _wire(_vparam(mat, "Foliage", (0.03, 0.05, 0.02), -700, -80), cu, "Foliage")
    _wire(_vparam(mat, "Bark", (0.05, 0.04, 0.03), -700, -20), cu, "Bark")
    MEL.connect_material_property(cu, "", unreal.MaterialProperty.MP_BASE_COLOR)
    MEL.connect_material_property(_c(mat, unreal.MaterialExpressionConstant, 0, 200, r=0.92), "", unreal.MaterialProperty.MP_ROUGHNESS)
    MEL.connect_material_property(_c(mat, unreal.MaterialExpressionConstant, 0, 260, r=0.3), "", unreal.MaterialProperty.MP_SPECULAR)
    _finish_material(mat)
    return mat


def build_hedge_material(tex_leaf):
    mat = _new_material(PKG_MAT, "M_VG_HedgeCore")
    for flag in ("used_with_instanced_static_meshes", "used_with_nanite"):
        try:
            mat.set_editor_property(flag, True)
        except Exception:
            pass
    cu = _custom(mat, -300, 0, HEDGE_HLSL, ["WP", "NW", "Leaf", "HedgeCol", "Rnd"], F3)
    _wire(_c(mat, unreal.MaterialExpressionWorldPosition, -700, -200), cu, "WP")
    _wire(_c(mat, unreal.MaterialExpressionVertexNormalWS, -700, -140), cu, "NW")
    _wire(_texobj(mat, tex_leaf, -700, -80), cu, "Leaf")
    _wire(_vparam(mat, "HedgeCol", srgb_lin((42, 58, 28)), -700, -20), cu, "HedgeCol")
    _wire(_c(mat, unreal.MaterialExpressionPerInstanceRandom, -700, 40), cu, "Rnd")
    MEL.connect_material_property(cu, "", unreal.MaterialProperty.MP_BASE_COLOR)
    MEL.connect_material_property(_c(mat, unreal.MaterialExpressionConstant, 0, 200, r=0.9), "", unreal.MaterialProperty.MP_ROUGHNESS)
    _finish_material(mat)
    return mat


GRASS_TYPES = {
    # name: (meshes, density per 10 m2 at weight 1, start cull, end cull, scale xy, scale z, shadow)
    "Pasture": (["SM_VG_Pasture_A", "SM_VG_Pasture_B"], 34.0, 2800, 4500, (0.9, 1.25), (0.8, 1.3), False),
    "Lawn": (["SM_VG_Lawn_A"], 40.0, 2500, 4000, (0.9, 1.2), (0.8, 1.2), False),
    "Rank": (["SM_VG_Rank_A", "SM_VG_Rank_B"], 26.0, 5500, 8000, (0.8, 1.3), (0.7, 1.35), True),
    "Tussock": (["SM_VG_SnowTussock_A", "SM_VG_SnowTussock_B"], 7.0, 12000, 16000, (0.75, 1.3), (0.7, 1.3), True),
    "Fescue": (["SM_VG_Fescue_A"], 14.0, 6000, 9000, (0.8, 1.4), (0.7, 1.4), False),
    "Rocks": (["/Game/Foliage/boulder_01", "/Game/Foliage/namaqualand_boulder_02"], 3.0, 9000, 13000, (0.12, 0.55), (0.08, 0.45), True),
}
GRASS_MI = {   # material instance params per grass mesh family
    "Pasture": {"RootCol": srgb_lin((46, 66, 20)), "TipCol": srgb_lin((104, 134, 44))},
    "Lawn": {"RootCol": srgb_lin((50, 70, 26)), "TipCol": srgb_lin((112, 136, 60))},
    "Rank": {"RootCol": srgb_lin((60, 74, 30)), "TipCol": srgb_lin((134, 138, 70)), "DeadCol": srgb_lin((178, 160, 110))},
    "Tussock": {"RootCol": srgb_lin((110, 96, 52)), "TipCol": srgb_lin((196, 168, 108)), "DeadCol": srgb_lin((160, 140, 100)), "UseTone": 0.0},
    "Fescue": {"RootCol": srgb_lin((96, 98, 70)), "TipCol": srgb_lin((172, 160, 116)), "DeadCol": srgb_lin((150, 132, 96)), "UseTone": 0.0},
    "Flax": {"RootCol": srgb_lin((40, 50, 24)), "TipCol": srgb_lin((72, 84, 36)), "DeadCol": srgb_lin((120, 96, 60)), "UseTone": 0.0, "SssScale": 0.2},
    "Cabbage": {"RootCol": srgb_lin((70, 92, 34)), "TipCol": srgb_lin((132, 150, 60)), "DeadCol": srgb_lin((150, 126, 84)),
                "BarkCol": srgb_lin((78, 70, 60)), "UseTone": 0.0, "SssScale": 0.25},
}


def build_grass(blade_mat, meshes):
    gts = {}
    mis = {}
    for fam, params in GRASS_MI.items():
        vec = {k: v for k, v in params.items() if isinstance(v, tuple)}
        sca = {k: v for k, v in params.items() if not isinstance(v, tuple)}
        mis[fam] = _mi(blade_mat, PKG_MAT, f"MI_VG_{fam}", vec, sca)
    for nm, sm in meshes.items():
        fam = next((f for f in GRASS_MI if f.lower() in nm.lower() or (f == "Tussock" and "Tussock" in nm)), None)
        if "Fescue" in nm:
            fam = "Fescue"
        if fam and sm:
            sm.set_material(0, mis[fam])
            EAL.save_loaded_asset(sm, False)
    for gname, (mnames, dens, c0, c1, sxy, sz, shadow) in GRASS_TYPES.items():
        path = f"{PKG_GRASS}/GT_VG_{gname}"
        gt = EAL.load_asset(path)
        if gt is None:
            gt = unreal.AssetToolsHelpers.get_asset_tools().create_asset(f"GT_VG_{gname}", PKG_GRASS, unreal.LandscapeGrassType,
                                                                        unreal.LandscapeGrassTypeFactory())
        specs = []
        for mn in mnames:
            msh = meshes.get(mn)
            if mn.startswith("/Game/") and EAL.does_directory_exist(mn):
                msh = next((EAL.load_asset(ap) for ap in sorted(EAL.list_assets(mn, recursive=True))
                            if isinstance(EAL.load_asset(ap), unreal.StaticMesh)), None)
                if msh:
                    ensure_usage(msh)
            if msh is None:
                continue
            s = unreal.NZGrassVarietySpec()
            s.set_editor_property("mesh", msh)
            s.set_editor_property("density", dens / len(mnames))
            s.set_editor_property("start_cull_cm", c0)
            s.set_editor_property("end_cull_cm", c1)
            s.set_editor_property("min_scale_xy", sxy[0]); s.set_editor_property("max_scale_xy", sxy[1])
            s.set_editor_property("min_scale_z", sz[0]); s.set_editor_property("max_scale_z", sz[1])
            s.set_editor_property("cast_shadow", shadow)
            s.set_editor_property("allowed_density_min", 0.0)
            s.set_editor_property("allowed_density_max", 1.0)
            specs.append(s)
        lib().configure_grass_type(gt, specs)
        EAL.save_loaded_asset(gt, False)
        gts[gname] = gt
    return gts, mis


def build_ground_material(tex, grass_types):
    mat = _new_material(PKG_MAT, "M_NZ_Ground")
    tex_names = ["CA", "CB", "CC", "GM", "GD", "GN", "DD", "DN", "SD", "SN", "FD", "FN", "RD", "RN", "VD", "VN"]
    ins = ["WP", "NW", "GSpacing", "GDims", "NormalStrength", "HQ"] + tex_names + list(GROUND_TINTS.keys())
    outs = [("Nrm", F3), ("Rough", F1), ("DPasture", F1), ("DLawn", F1), ("DRank", F1), ("DTussock", F1), ("DFescue", F1), ("DRocks", F1)]
    cu = _custom(mat, -400, 0, GROUND_HLSL, ins, F3, outs)
    _wire(_c(mat, unreal.MaterialExpressionWorldPosition, -1200, -900), cu, "WP")
    _wire(_c(mat, unreal.MaterialExpressionVertexNormalWS, -1200, -840), cu, "NW")
    # growth mask vertex grid (landscape resolution)
    gm = tex.get("GM")
    gw, gh = 9399, 6097
    try:
        gw = int(gm.blueprint_get_size_x()); gh = int(gm.blueprint_get_size_y())
    except Exception:
        pass
    _wire(_c(mat, unreal.MaterialExpressionConstant2Vector, -1200, -780, r=2 * HX / (gw - 1), g=2 * HY / (gh - 1)), cu, "GSpacing")
    _wire(_c(mat, unreal.MaterialExpressionConstant2Vector, -1200, -720, r=float(gw), g=float(gh)), cu, "GDims")
    _wire(_sparam(mat, "NormalStrength", 0.9, -1200, -660), cu, "NormalStrength")
    qs = _c(mat, unreal.MaterialExpressionQualitySwitch, -1350, -960)       # Playable can drop to low material quality
    _wire(_c(mat, unreal.MaterialExpressionConstant, -1500, -1000, r=1.0), qs, "Default")
    _wire(_c(mat, unreal.MaterialExpressionConstant, -1500, -940, r=0.0), qs, "Low")
    _wire(qs, cu, "HQ")
    y = -600
    for nm in tex_names:
        _wire(_texobj(mat, tex[nm], -1200, y), cu, nm)
        y += 60
    for nm, rgb in GROUND_TINTS.items():
        _wire(_vparam(mat, nm, rgb, -1500, y), cu, nm)
        y += 60
    MEL.connect_material_property(cu, "", unreal.MaterialProperty.MP_BASE_COLOR)
    MEL.connect_material_property(cu, "Nrm", unreal.MaterialProperty.MP_NORMAL)
    MEL.connect_material_property(cu, "Rough", unreal.MaterialProperty.MP_ROUGHNESS)
    MEL.connect_material_property(_c(mat, unreal.MaterialExpressionConstant, 0, 300, r=0.3), "", unreal.MaterialProperty.MP_SPECULAR)
    # landscape grass: one output per grass type (pass-through nodes give each its own expression)
    go = _c(mat, unreal.MaterialExpressionLandscapeGrassOutput, 400, 400)
    names, types, exprs = [], [], []
    for k, (gname, pin) in enumerate((("Pasture", "DPasture"), ("Lawn", "DLawn"), ("Rank", "DRank"), ("Tussock", "DTussock"), ("Fescue", "DFescue"), ("Rocks", "DRocks"))):
        if gname not in grass_types:
            continue
        pt = _c(mat, unreal.MaterialExpressionMultiply, 100, 400 + 60 * k)
        pt.set_editor_property("const_b", 1.0)
        _wire(cu, pt, "A", pin)
        names.append(unreal.Name(gname)); types.append(grass_types[gname]); exprs.append(pt)
    ok = lib().set_grass_outputs(go, names, types, exprs)
    log(f"ground material grass outputs set={ok} ({len(names)})")
    _finish_material(mat)
    return mat


# =============================================================================================== build_assets
_T0 = [time.time()]


def budget_left():
    """Seconds left of this asset batch (NZ_VEG_BUDGET_S, default 480): long loops stop early and resume next batch."""
    return float(os.environ.get("NZ_VEG_BUDGET_S", "480")) - (time.time() - _T0[0])


def _step(name, fn, *args, **kw):
    import traceback
    t = time.time()
    try:
        r = fn(*args, **kw)
        log(f"step {name} ok ({time.time() - t:.0f}s)")
        return r
    except Exception:
        warn(f"step {name} FAILED:\n{traceback.format_exc()}")
        return None


def build_assets(force_models=False):
    """Resumable batches: NZ_VEG_STEPS (comma list; default all) and NZ_VEG_BUDGET_S (default 480 s)."""
    t0 = time.time()
    _T0[0] = t0
    want = {t.strip() for t in os.environ.get("NZ_VEG_STEPS", "").split(",") if t.strip()}

    def on(nm):
        return not want or nm in want
    core = on("core")
    tex = (_step("ground_textures", ground_textures) or {}) if core else {}
    blade = _step("blade_material", build_blade_material, tex.get("CC")) if core else EAL.load_asset(f"{PKG_MAT}/M_VG_Blade")
    proxy_mat = _step("proxy_material", build_proxy_material) if core else EAL.load_asset(f"{PKG_MAT}/M_VG_Proxy")
    hedge_mat = _step("hedge_material", build_hedge_material, tex.get("GD")) if core else EAL.load_asset(f"{PKG_MAT}/M_VG_HedgeCore")
    if core:
        grass_meshes = _step("grass_meshes", import_procedural, GRASS_MESHES, nanite=True, dest=PKG_GRASS) or {}
        gts, mis = _step("grass_types", build_grass, blade, grass_meshes) or ({}, {})
    else:
        mis = {f: EAL.load_asset(f"{PKG_MAT}/MI_VG_{f}") for f in GRASS_MI}

    def procedural():
        procs = import_procedural(PROCEDURAL, nanite=True)
        for nm, sm in procs.items():
            if "Flax" in nm and mis.get("Flax"):
                sm.set_material(0, mis["Flax"])
            elif "Cabbage" in nm and mis.get("Cabbage"):
                sm.set_material(0, mis["Cabbage"])
            elif ("Hedge" in nm or "ShrubCore" in nm) and hedge_mat:
                sm.set_material(0, hedge_mat)
            ensure_usage(sm)
            EAL.save_loaded_asset(sm, False)

    def proxies():
        prox = import_procedural([f"SM_VG_Proxy_{s}" for s in PROXIES], nanite=True, dest=PKG_MESH + "/Proxy")
        for arch, (shape, col) in ARCH_PROXY.items():
            _mi(proxy_mat, PKG_MAT + "/Proxy", f"MI_VG_Proxy_{arch}", {"Foliage": col})
        for nm, sm in prox.items():
            sm.set_material(0, proxy_mat)
            EAL.save_loaded_asset(sm, False)
    if core:
        _step("procedural_plants", procedural)
        _step("proxies", proxies)
        _step("ground_material", build_ground_material, tex, gts)
    ph = {}
    if on("models"):
        _step("megaplant_statics", build_megaplant_statics, force=force_models)
        _step("foliage_usage", lambda: [ensure_usage(EAL.load_asset(ap)) for fid in ("fir_sapling_medium", "fir_sapling",
                                         "island_tree_02", "tree_small_02", "wild_rooibos_bush") for ap in EAL.list_assets(f"/Game/Foliage/{fid}", recursive=True)
                                         if isinstance(EAL.load_asset(ap), unreal.StaticMesh)])
    if on("assemblies"):
        _step("hedge_and_shrub_assemblies", build_hedge_assemblies)
        _step("lombardy", build_lombardy)
    if on("reduce"):
        _step("reduce", reduce_models)
    reg = model_registry()
    with open(os.path.join(VEGDATA, "models_ue.json"), "w") as f:
        json.dump(reg, f, indent=1)
    log(f"assets built in {time.time() - t0:.0f}s; registry: " + ", ".join(f"{k}={len(v)}" for k, v in reg.items()))


def _gc():
    try:
        unreal.SystemLibrary.collect_garbage()
    except Exception:
        pass


def reduce_models():
    """Trim Nanite source triangles of the models in use to MAX_TRIS (keep_percent_triangles), one at a time with GC."""
    import re
    sub = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    done = []
    for arch, lst in model_registry().items():
        for m in lst:
            if budget_left() < 90:
                log("reduce: budget reached; resumes next batch")
                return done
            tris = m.get("nanite_tris", -1)
            small = arch.startswith(("SHRUB", "HEDGE", "FLAX", "FERN", "CABBAGE"))
            cap = MAX_TRIS_SMALL if small else MAX_TRIS
            if tris <= cap or m["path"] in done:
                continue
            sm = EAL.load_asset(m["path"])
            ns = sub.get_nanite_settings(sm)
            if not ns.get_editor_property("enabled"):
                continue
            keep = max(0.02, cap / float(tris))
            cur = ns.get_editor_property("keep_percent_triangles")
            if cur <= keep + 1e-3:
                continue
            ns.set_editor_property("keep_percent_triangles", keep)
            sub.set_nanite_settings(sm, ns, apply_changes=True)
            EAL.save_loaded_asset(sm, False)
            log(f"reduce: {m['path']} {tris} -> keep {keep:.2f}")
            done.append(m["path"])
            _gc()
    return done


def model_registry():
    """archetype -> [{path, h_cm, w_cm, min_z_cm}] of the full-detail models available now."""
    reg = {}
    for arch, sources in ARCH_MODELS.items():
        lst = []
        for kind, key in sources:
            paths = []
            if kind == "mp":
                folder, stem, variants = MEGAPLANTS[key]
                paths = [megaplant_static_path(key, v) for v in variants]
            elif kind == "mpv":
                k_, vs = key.split(":")
                paths = [megaplant_static_path(k_, v) for v in vs]
            elif kind in ("ph", "fol"):
                d = f"{PKG_PH}/{key}" if kind == "ph" else f"/Game/Foliage/{key}"
                if EAL.does_directory_exist(d):
                    paths = [ap.split(".")[0] for ap in sorted(EAL.list_assets(d, recursive=True))
                             if isinstance(EAL.load_asset(ap), unreal.StaticMesh)]
            else:
                paths = [f"{PKG_MESH}/{key}"]
            for p in paths:
                sm = EAL.load_asset(p)
                if isinstance(sm, unreal.StaticMesh):
                    h, w, mz = mesh_dims(sm)
                    tris, nodes = -1, 0
                    try:
                        import re
                        dsc = lib().describe_mesh(sm)
                        m1 = re.search(r"nanite_input_tris=(\d+)", dsc)
                        m2 = re.search(r"nodes=(\d+)", dsc)
                        tris = int(m1.group(1)) if m1 else -1
                        nodes = int(m2.group(1)) if m2 else 0
                    except Exception:
                        pass
                    if h > 10:
                        lst.append({"path": p, "h_cm": h, "w_cm": w, "min_z_cm": mz, "src": kind, "nanite_tris": tris, "assembly_nodes": nodes})
        reg[arch] = lst
    return reg


# =============================================================================================== spawning
REC_FMT = "<ffffffffBBBB"   # x y z z2 yaw h cd (pad?) -- see _rec_layout()


def _rec_layout(index):
    """Field order/format from veg_index.json 'format' string."""
    fmt = index["format"].split("records of ", 1)[1]
    fields = []
    for part in fmt.split(", "):
        nm, t = part.split(":")
        fields.append((nm, {"<f4": "f", "|u1": "B", "u1": "B"}.get(t, "f")))
    return fields, "<" + "".join(t for _, t in fields)


def _read_cells(index, cells):
    fields, fmt = _rec_layout(index)
    size = struct.calcsize(fmt)
    assert size == index["record_bytes"], (size, index["record_bytes"])
    names = [n for n, _ in fields]
    out = []
    mod_len = None
    ml_path = os.path.join(VEGDATA, index.get("module_len_file") or "veg_module_len.bin")
    with open(os.path.join(VEGDATA, "veg_instances.bin"), "rb") as f, \
            (open(ml_path, "rb") if index.get("module_len_file") and os.path.exists(ml_path) else open(os.devnull, "rb")) as fl:
        for key in cells:
            off, cnt = index["cells"][key]
            f.seek(off * size)
            buf = f.read(cnt * size)
            lens = None
            if index.get("module_len_file"):
                fl.seek(off * 4)
                lens = struct.unpack(f"<{cnt}f", fl.read(cnt * 4))
            for i, rec in enumerate(struct.iter_unpack(fmt, buf)):
                d = dict(zip(names, rec))
                d["len"] = lens[i] if lens else 0.0
                out.append(d)
    return out


def _z_column(index):
    m = json.load(open(os.path.join(NZDATA, "map_manifest.json")))
    hf = m.get("heightmap_file")
    hw = int(m.get("heightmap_width", m.get("heightmap_size", 0)))
    t = index.get("terrain", {})
    for col in ("z", "z2"):
        e = t.get(col) or {}
        if e.get("file") == hf and int(e.get("width", -1)) == hw:
            return col
    warn(f"placement Z was computed for {t}; the level uses {hf} ({hw}); using terrain_base heights (z2) - re-run "
         "scripts/vegetation/build_placements.py after a terrain change")
    return "z2"


def _set_landscape_material(mat):
    n = 0
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    for a in eas.get_all_level_actors():
        if isinstance(a, unreal.LandscapeProxy):
            try:
                a.set_editor_property("landscape_material", mat)
                n += 1
            except Exception as ex:
                warn(f"landscape material on {a.get_actor_label()}: {ex}")
    log(f"ground material on {n} landscape actors")
    return n


def spawn_all(world_ctx=None):
    """Level hook 'nzveg'. No-op unless NZ_VEG=1."""
    if not enabled():
        return 0
    t0 = time.time()
    import nz_streaming as S
    try:
        import nz_assembly as A
        bounds = A.scratch_bounds()
    except Exception:
        bounds = None
    mat = EAL.load_asset(GROUND_MAT)
    if mat:
        _set_landscape_material(mat)
    with open(os.path.join(VEGDATA, "veg_index.json")) as f:
        index = json.load(f)
    with open(os.path.join(VEGDATA, "models_ue.json")) as f:
        reg = json.load(f)
    zcol = _z_column(index)
    archs = {int(k): v for k, v in index["archetypes"].items()}
    margin = float(os.environ.get("NZ_VEG_MARGIN_CM", "30000"))
    cells = []
    for key in index["cells"]:
        ix, iy = (int(t) for t in key.split(","))
        x0, y0 = ix * 20000.0, iy * 20000.0
        if bounds and (x0 + 20000 < bounds[0] - margin or x0 > bounds[2] + margin or y0 + 20000 < bounds[1] - margin or y0 > bounds[3] + margin):
            continue
        cells.append(key)
    recs = _read_cells(index, cells)
    log(f"{len(recs)} records in {len(cells)} cells (bounds {bounds}), Z column {zcol}")

    meshes = {}
    def load(p):
        if p not in meshes:
            meshes[p] = EAL.load_asset(p)
        return meshes[p]

    full = {}    # mesh path -> [Transform]
    prox = {}    # (arch) -> [Transform]
    counts = {}
    for r in recs:
        arch = archs.get(r["arch"], "")
        models = reg.get(arch) or []
        if not models:
            continue
        h_cm = max(30.0, r["h"] * 100.0)
        if arch.startswith("HEDGE"):
            m = models[0]
            sx = max(0.3, r["len"] * 100.0 / max(1.0, m["w_cm"]) * 1.04)
            sy = max(0.3, r["cd"] * 100.0 / 100.0)
            sz = h_cm / max(1.0, m["h_cm"])
            loc = unreal.Vector(r["x"], r["y"], r[zcol] - m["min_z_cm"] * sz)
            xf = unreal.Transform(loc, unreal.Rotator(roll=0.0, pitch=0.0, yaw=r["yaw"]), unreal.Vector(sx, sy, sz))
            full.setdefault(m["path"], []).append(xf)
            prox.setdefault(arch, []).append(xf)
            counts[arch] = counts.get(arch, 0) + 1
            continue
        # choose a model of a natural size near the measured one, deterministic by seed
        fit = [m for m in models if 0.4 * h_cm <= m["h_cm"] <= 2.5 * h_cm] or models
        m = fit[r["seed"] % len(fit)]
        sz = h_cm / max(1.0, m["h_cm"])
        k = (r["cd"] * 100.0 / max(1.0, m["w_cm"])) / sz
        lo, hi = (0.12, 1.0) if arch == "LOMBARDY" else (0.65, 1.5)
        k = min(hi, max(lo, k))
        sxy = sz * k
        loc = unreal.Vector(r["x"], r["y"], r[zcol] - m["min_z_cm"] * sz)
        xf = unreal.Transform(loc, unreal.Rotator(roll=0.0, pitch=0.0, yaw=r["yaw"]), unreal.Vector(sxy, sxy, sz))
        full.setdefault(m["path"], []).append(xf)
        counts[arch] = counts.get(arch, 0) + 1
        if h_cm >= 250.0:
            shape = ARCH_PROXY[arch][0]
            pm = {"cone": 1000.0, "pine": 1000.0, "column": 1000.0, "round": 1000.0, "oval": 1000.0, "blob": 1000.0, "palm": 1000.0, "tuft": 1000.0}[shape]
            pw = {"cone": 356.0, "pine": 635.0, "column": 185.0, "round": 936.0, "oval": 530.0, "blob": 1000.0, "palm": 360.0, "tuft": 1000.0}[shape]
            psz = h_cm / pm
            pxy = max(0.15 * psz, min(2.0 * psz, r["cd"] * 100.0 * 0.85 / pw))
            prox.setdefault(arch, []).append(unreal.Transform(unreal.Vector(r["x"], r["y"], r[zcol]),
                                                              unreal.Rotator(roll=0.0, pitch=0.0, yaw=r["yaw"]), unreal.Vector(pxy, pxy, psz)))
    n_act = 0
    for path, xfs in full.items():
        sm = load(path)
        if not sm:
            continue
        h = mesh_dims(sm)[0]
        cls = "hedge" if "Hedge" in path else ("shrub" if h < 450 and any(t in path for t in ("Shrub_", "rooibos", "Heather", "Flax", "Bracken", "Rowan_01_E", "Rowan_01_G")) else "tree")
        try:
            acts = S.spawn_instances(sm, xfs, kind="vegetation", name=f"Veg_{sm.get_name()}", collision=False, cast_shadow=True,
                                     cull_distance_cm=FULL_CULL_CM[cls])
        except Exception as ex:
            warn(f"spawn {path} failed: {ex}")
            continue
        for a in acts or []:
            if a is None:
                continue
            n_act += 1
            for c in a.get_components_by_class(unreal.InstancedStaticMeshComponent):
                c.set_editor_property("enable_auto_lod_generation", False)   # far stand-in = proxies, not these
    for arch, xfs in prox.items():
        shape = ARCH_PROXY[arch][0]
        sm = load(f"{PKG_MESH}/Proxy/SM_VG_Proxy_{shape}")
        mi = load(f"{PKG_MAT}/Proxy/MI_VG_Proxy_{arch}")
        if not sm:
            continue
        cls = "hedge" if shape == "box" else ("shrub" if shape in ("blob", "tuft") else "tree")
        try:
            acts = S.spawn_instances(sm, xfs, kind="vegetation", name=f"VegFar_{arch}", materials=[mi], collision=False, cast_shadow=False)
        except Exception as ex:
            warn(f"spawn proxies {arch} failed: {ex}")
            continue
        for a in acts or []:
            if a is None:
                continue
            n_act += 1
            for c in a.get_components_by_class(unreal.InstancedStaticMeshComponent):
                c.set_editor_property("instance_min_draw_distance", int(PROXY_MIN_CM[cls]))
    log(f"spawned {sum(len(v) for v in full.values())} full-detail instances ({len(full)} meshes), "
        f"{sum(len(v) for v in prox.values())} far stand-ins, {n_act} actors in {time.time() - t0:.0f}s; by archetype {counts}")
    return n_act
