"""Geography scratch levels for measurement and captures (NOT the game level).

Run inside UnrealEditor-Cmd via -ExecutePythonScript, env:
  NZ_GEO_TEST = "2m"  -> /Game/Geography/Test/GeoScratch_2m : 2 m LiDAR landscape + real water + far terrain
  NZ_GEO_TEST = "9m"  -> /Game/Geography/Test/GeoScratch_9m : v54 2017x2017 landscape + v54 water planes (baseline)
Lighting / sky / fog / post process are copied verbatim from setup_nz_world.py so both match the game.
No roads, buildings or vegetation: these levels isolate the cost and look of terrain + water.
"""
import json
import os
import sys

import unreal

PY = os.path.join(unreal.Paths.project_dir(), "Content", "Python")
if PY not in sys.path:
    sys.path.insert(0, PY)
import setup_nz_world as W  # noqa: E402  (module import only defines helpers; main() is not run)
import nz_geography as G  # noqa: E402

MODE = os.environ.get("NZ_GEO_TEST", "2m")
LEVEL = f"/Game/Geography/Test/GeoScratch_{MODE}"
NZDATA = W.NZDATA_DIR


def log(m):
    unreal.log(f"[NZGeoTest] {m}")


def main():
    man_main = json.load(open(os.path.join(NZDATA, "map_manifest.json")))
    man = json.load(open(os.path.join(NZDATA, "map_manifest_terrain2m.json"))) if MODE == "2m" else man_main
    if MODE == "2m":
        os.environ["NZ_GEO_MANIFEST"] = os.path.join(NZDATA, "map_manifest_terrain2m.json")
    # materials needed by the geography pieces (water phase materials only; landscape material reused)
    tex_n = W.import_texture(os.path.join(W.ASSETS_TEX4K_DIR, "snow_02_4k_nor.jpg"), "/Game/Textures/Terrain4K", is_normal=True)
    if MODE == "2m":
        parts = tuple(os.environ.get("NZ_GEO_PARTS", "materials,water,far,cliff").split(","))
        G.build_assets(W.import_obj_mesh, W.import_texture, parts)   # geography asset step (stale-only imports)
    # level
    unreal.EditorLoadingAndSavingUtils.new_blank_map(False)
    actor_sys = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    src = open(os.path.join(PY, "setup_nz_world.py")).read()
    a = src.index("    # 4. Forza Horizon Crisp Golden-Alpine Cross-Lighting")
    b = src.index("    # 5. Import Exact")
    block = "\n".join(l[4:] if l.startswith("    ") else l for l in src[a:b].split("\n"))
    exec(block, {**vars(W), "unreal": unreal, "actor_sys": actor_sys, "manifest": man_main})
    log("lighting copied from setup_nz_world.py")
    world_ctx = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    mat_landscape = unreal.EditorAssetLibrary.load_asset("/Game/Materials/M_NZ_Landscape")
    mat_water = unreal.EditorAssetLibrary.load_asset("/Game/Materials/M_NZ_AlpineWater")
    if MODE == "2m":
        land = G.import_landscape(world_ctx, man, mat_landscape)
        mat_river = unreal.EditorAssetLibrary.load_asset("/Game/Geography/Water/M_NZ_RiverWater") or mat_water
        G.place_water(W.import_obj_mesh, mat_water, mat_river)
        G.place_far_terrain(W.import_obj_mesh, mat_water)
        G.place_cliffs(W.import_obj_mesh, W.import_texture)
    else:
        # same importer and LOD settings as the 2 m level, so the comparison isolates resolution (v54 used 63-quad sections)
        land = unreal.NZLandscapeBuilder.import_heightmap16_bit_ex(
            world_ctx, os.path.join(NZDATA, man["heightmap_file"]), unreal.Vector(0.0, 0.0, man["landscape_origin_z_cm"]),
            unreal.Vector(man["landscape_scale_x"], man["landscape_scale_y"], man["landscape_scale_z"]), mat_landscape, 63, 2, 0, False, 0.5, 1.25)
        plane = unreal.EditorAssetLibrary.load_asset("/Engine/BasicShapes/Plane.Plane")
        for lbl, loc, sc in (("Lake_Wakatipu_Water", (-520000.0, 380000.0, man["lake_wakatipu_z_cm"]), (8400.0, 4400.0, 1.0)),
                             ("Lake_Hayes_Water", (305000.0, -110000.0, man.get("lake_hayes_z_cm", 33000.0)), (2200.0, 3600.0, 1.0))):
            p = actor_sys.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(*loc))
            p.set_actor_label(lbl); p.set_actor_scale3d(unreal.Vector(*sc))
            p.static_mesh_component.set_static_mesh(plane); p.static_mesh_component.set_material(0, mat_water)
            p.static_mesh_component.set_cast_shadow(False)
            p.static_mesh_component.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
    hero = man_main["spawn_points"][0]
    ps = actor_sys.spawn_actor_from_class(unreal.PlayerStart, unreal.Vector(*hero["location_cm"]), unreal.Rotator(roll=0.0, pitch=0.0, yaw=hero["yaw_deg"]))
    ps.set_actor_label("PlayerStart_Geo")
    ok = unreal.EditorLoadingAndSavingUtils.save_map(world_ctx, LEVEL)
    log(f"saved {LEVEL} ok={ok} landscape={bool(land)}")


main()
