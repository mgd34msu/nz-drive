"""NZ-Drive landmarks: individually modelled buildings (Eichardt's, PAK'nSAVE, ...) from scripts/landmarks/.

Data: NZData/landmarks_place.json (written by scripts/landmarks/publish.py, only for landmarks whose comparison
sheet was approved):
  {"frame": "<game frame version>", "landmarks": [{"key", "name", "glb", "origin_ue_cm": [X, Y], "z0_cm",
                  "yaw_deg", "replaces": [building ids], "approved": true}]}
Models are true-scale in each landmark's own frame (scripts/landmarks/lmframe.py); only origin/yaw/z0 depend on
the game frame and are regenerated when it changes (GOAL.md section 3, scale rule).
NZData/landmark_buildings.json lists the replaced building ids; scripts/generate_nz_buildings.py skips them.

  build_assets()        asset phase (never inside the level phase): imports each approved GLB as one Nanite
                        static mesh with its glTF PBR materials into /Game/Landmarks/<Key>/
  spawn(world_ctx)      level phase: one StaticMeshActor per landmark, kind 'building', through nz_streaming
                        (cell = bounds centre; every landmark fits one 200 m cell)

Frames: the GLB is in the landmark's local metres (Blender x east, y north, z up; exported Y-up), so UE gets
X east, Y south, Z up relative to origin_ue_cm / z0_cm (same convention as scripts/nzbld/mesh.py).
The hook in setup_nz_world.py does nothing unless NZ_LANDMARKS=1.
"""
import json
import os

import unreal

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
NZDATA = os.path.join(HERE, "..", "NZData")
PLACE = os.path.join(NZDATA, "landmarks_place.json")
PKG = "/Game/Landmarks"
LOG = "[NZLandmarks]"


def _log(msg):
    unreal.log(f"{LOG} {msg}")


def _place():
    if not os.path.exists(PLACE):
        return []
    with open(PLACE) as f:
        d = json.load(f)
    return [x for x in d.get("landmarks", []) if x.get("approved")]


def _pipeline():
    pipe = unreal.InterchangeGenericAssetsPipeline()

    def sp(obj, prop, val):
        try:
            obj.set_editor_property(prop, val)
        except Exception as ex:  # noqa
            unreal.log_warning(f"{LOG} pipeline property {prop}: {ex}")
    try:
        cm = pipe.get_editor_property("common_meshes_properties")
        sp(cm, "recompute_normals", False)
        sp(cm, "recompute_tangents", True)
        sp(cm, "use_mikk_t_space", True)
        sp(cm, "remove_degenerates", True)
        sp(cm, "use_full_precision_u_vs", True)
        sp(cm, "keep_sections_separate", False)
    except Exception as ex:  # noqa
        unreal.log_warning(f"{LOG} common mesh props: {ex}")
    try:
        msh = pipe.get_editor_property("mesh_pipeline")
        sp(msh, "build_nanite", True)
        sp(msh, "import_static_meshes", True)
        sp(msh, "import_skeletal_meshes", False)
        sp(msh, "collision", True)
        sp(msh, "generate_lightmap_u_vs", False)
    except Exception as ex:  # noqa
        unreal.log_warning(f"{LOG} mesh pipeline: {ex}")
    return pipe


def build_assets(only=None):
    """Import approved landmark GLBs (asset phase, under scripts/ue_lock.sh)."""
    n = 0
    for L in _place():
        key = L["key"]
        if only and key not in only:
            continue
        glb = os.path.join(REPO, L["glb"])
        if not os.path.exists(glb):
            unreal.log_warning(f"{LOG} missing {glb}")
            continue
        dest = f"{PKG}/{key}"
        if unreal.EditorAssetLibrary.does_directory_exist(dest):
            unreal.EditorAssetLibrary.delete_directory(dest)
        task = unreal.AssetImportTask()
        task.filename = glb
        task.destination_path = dest
        task.replace_existing = True
        task.automated = True
        task.save = True
        ov = unreal.InterchangePipelineStackOverride()
        ov.add_pipeline(_pipeline())
        task.options = ov
        unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
        _fix_masked(dest)
        sm = _find_sm(dest)
        if not sm:
            unreal.log_warning(f"{LOG} {key}: no StaticMesh under {dest} after import")
        if sm:
            try:
                ns = sm.get_editor_property("nanite_settings")
                ns.enabled = True
                sm.set_editor_property("nanite_settings", ns)
            except Exception as ex:  # noqa
                unreal.log_warning(f"{LOG} nanite {key}: {ex}")
            unreal.EditorAssetLibrary.save_loaded_asset(sm)
            n += 1
            unreal.log_warning(f"{LOG} imported {key} -> {sm.get_path_name()}")
    unreal.EditorAssetLibrary.save_directory(PKG, only_if_is_dirty=True, recursive=True)
    return n


def _fix_masked(folder):
    """glTF alphaMode MASK is not carried by Interchange's default material function ("Invalid input AlphaMode"):
    set the masked blend mode on the lace (cast-iron) material instances explicitly."""
    for ap in unreal.EditorAssetLibrary.list_assets(folder, recursive=True):
        obj = unreal.EditorAssetLibrary.load_asset(ap)
        if isinstance(obj, unreal.MaterialInstanceConstant) and "lace" in obj.get_name().lower():
            try:
                ov = obj.get_editor_property("base_property_overrides")
                ov.set_editor_property("override_blend_mode", True)
                ov.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
                ov.set_editor_property("override_two_sided", True)
                ov.set_editor_property("two_sided", True)
                obj.set_editor_property("base_property_overrides", ov)
                unreal.MaterialEditingLibrary.update_material_instance(obj)
                unreal.EditorAssetLibrary.save_loaded_asset(obj)
                unreal.log_warning(f"{LOG} masked blend set on {obj.get_path_name()}")
            except Exception as ex:  # noqa
                unreal.log_warning(f"{LOG} could not set masked blend on {ap}: {ex}")


def _find_sm(folder):
    if not unreal.EditorAssetLibrary.does_directory_exist(folder):
        return None
    for ap in sorted(unreal.EditorAssetLibrary.list_assets(folder, recursive=True)):
        obj = unreal.EditorAssetLibrary.load_asset(ap)
        if isinstance(obj, unreal.StaticMesh):
            return obj
    return None


def spawn(world_ctx=None):
    """Level phase: place every approved landmark. Never imports or generates assets."""
    import nz_streaming as S
    n = 0
    for L in _place():
        key = L["key"]
        sm = _find_sm(f"{PKG}/{key}")
        if not sm:
            unreal.log_warning(f"{LOG} {key}: no mesh under {PKG}/{key} (run build_assets first)")
            continue
        x, y = L["origin_ue_cm"]
        z = L["z0_cm"]
        rot = unreal.Rotator(roll=0.0, pitch=0.0, yaw=float(L.get("yaw_deg", 0.0)))
        xf = unreal.Transform(unreal.Vector(x, y, z), rot, unreal.Vector(1, 1, 1))
        a = S.spawn_static_mesh(sm, xf, kind="building", name=f"Landmark_{key}", collision=True)
        if a:
            n += 1
    _log(f"spawned {n} landmarks")
    return n
