"""Geography asset step (Unreal editor, -NullRHI): materials and static meshes for water, far terrain and cliffs.
Env: NZ_GEO_PARTS (default materials,water,far,cliff), NZ_GEO_BUDGET_S (stop importing after N s; rerun resumes).
Run: NZ_LOCK_PRIORITY=3 scripts/ue_lock.sh data/work/geography/geo_assets.sh"""
import os
import sys

import unreal

PY = os.path.join(unreal.Paths.project_dir(), "Content", "Python")
if PY not in sys.path:
    sys.path.insert(0, PY)
import setup_nz_world as W  # noqa: E402  (helpers only)
import nz_geography as G  # noqa: E402

parts = tuple(p for p in os.environ.get("NZ_GEO_PARTS", "materials,water,far,cliff").split(",") if p)
if "lakemat" in parts:
    tex_n = W.import_texture(os.path.join(W.ASSETS_TEX4K_DIR, "snow_02_4k_nor.jpg"), "/Game/Textures/Terrain4K", is_normal=True)
    W.build_lake_water_material(tex_n)
st = G.build_assets(W.import_obj_mesh, W.import_texture, parts)
unreal.log(f"[NZGeography] ASSET STEP DONE {st}")
