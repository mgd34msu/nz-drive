"""Probe (editor, NullRHI): convert Megaplants to static Nanite assemblies and describe candidate meshes."""
import os, sys, unreal
PY = os.path.join(unreal.Paths.project_dir(), "Content", "Python")
sys.path.insert(0, PY)
import nz_vegetation as V
V.log("probe start; library=" + str(hasattr(unreal, "NZVegetationLibrary")))
for key, (folder, stem, variants) in V.MEGAPLANTS.items():
    src = unreal.EditorAssetLibrary.load_asset(f"{V.MP}/{folder}/{stem}_A")
    if src:
        V.log("SRC " + unreal.NZVegetationLibrary.describe_mesh(src))
stat = V.build_megaplant_statics(force=True)
for k, sm in stat.items():
    V.log(f"STATIC {k} dims={V.mesh_dims(sm)} :: " + unreal.NZVegetationLibrary.describe_mesh(sm).split(chr(10))[0])
for d in ("/Game/Megaplant_Library/Tree_Himalayan_Cedar/Instances", "/Game/Megaplant_Library/Tree_Rowan/Instances",
          "/Game/Megaplant_Library/Shrub_Heather/Instances", "/Game/Foliage"):
    for ap in sorted(unreal.EditorAssetLibrary.list_assets(d, recursive=True)):
        a = unreal.EditorAssetLibrary.load_asset(ap)
        if isinstance(a, unreal.StaticMesh):
            bb = a.get_bounding_box()
            V.log(f"SM {ap} min=({bb.min.x:.0f},{bb.min.y:.0f},{bb.min.z:.0f}) max=({bb.max.x:.0f},{bb.max.y:.0f},{bb.max.z:.0f}) mats={[str(m.material_slot_name) for m in a.static_materials]}")
V.log("probe done")
