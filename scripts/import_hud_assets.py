"""
Import the baked HUD minimap texture into the project (run inside the Unreal editor).

  scripts/ue_lock.sh /home/buzzkill/UnrealEngine-5.9/Engine/Binaries/Linux/UnrealEditor-Cmd \
      /home/buzzkill/Projects/nz-drive/ue5/NZDrive/NZDrive.uproject \
      -ExecutePythonScript=/home/buzzkill/Projects/nz-drive/scripts/import_hud_assets.py \
      -NullRHI -unattended -nop4 -nosplash -stdout

Set NZ_HUD_REIMPORT=1 to replace an existing asset after re-baking.
Creates /Game/HUD/T_HUDMap_Base from data/assets/hud/T_HUDMap_Base.png (scripts/generate_hud_map.py):
BC7, sRGB, full mip chain, trilinear, clamped, never streamed (so the first frame of a
capture already has the full-resolution map), UI texture group (not reduced by the
texture-quality scalability setting).
"""
import os

import unreal

ROOT = "/home/buzzkill/Projects/nz-drive"
SRC = os.path.join(ROOT, "data", "assets", "hud", "T_HUDMap_Base.png")
DEST_DIR = "/Game/HUD"
NAME = "T_HUDMap_Base"


def main():
    if not os.path.exists(SRC):
        unreal.log_error(f"[NZHUD] missing {SRC}; run scripts/generate_hud_map.py first")
        return
    path = f"{DEST_DIR}/{NAME}"
    reimport = os.environ.get("NZ_HUD_REIMPORT", "0") == "1"
    if reimport and unreal.EditorAssetLibrary.does_asset_exist(path):
        unreal.EditorAssetLibrary.delete_asset(path)
    if not unreal.EditorAssetLibrary.does_asset_exist(path):
        _import(path)
    tex = unreal.EditorAssetLibrary.load_asset(path)
    if not isinstance(tex, unreal.Texture2D):
        unreal.log_warning(f"[NZHUD] ERROR: {path} not found after import")
        return
    configure(tex, path)


def _import(path):
    task = unreal.AssetImportTask()
    task.filename = SRC
    task.destination_path = DEST_DIR
    task.destination_name = NAME
    task.replace_existing = True
    task.automated = True
    task.save = False
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    unreal.log_warning(f"[NZHUD] imported {SRC} -> {path}")


def configure(tex, path):
    tex.set_editor_property("srgb", True)
    tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_BC7)
    tex.set_editor_property("lod_group", unreal.TextureGroup.TEXTUREGROUP_UI)
    tex.set_editor_property("mip_gen_settings", unreal.TextureMipGenSettings.TMGS_SIMPLE_AVERAGE)
    tex.set_editor_property("filter", unreal.TextureFilter.TF_TRILINEAR)
    tex.set_editor_property("address_x", unreal.TextureAddress.TA_CLAMP)
    tex.set_editor_property("address_y", unreal.TextureAddress.TA_CLAMP)
    tex.set_editor_property("never_stream", True)
    unreal.EditorAssetLibrary.save_loaded_asset(tex, only_if_is_dirty=False)
    for prop in ("compression_settings", "lod_group", "mip_gen_settings", "filter", "address_x", "never_stream", "srgb"):
        unreal.log_warning(f"[NZHUD] {path}.{prop} = {tex.get_editor_property(prop)}")
    unreal.log_warning(f"[NZHUD] configured {path} {tex.blueprint_get_size_x()}x{tex.blueprint_get_size_y()}")


main()
