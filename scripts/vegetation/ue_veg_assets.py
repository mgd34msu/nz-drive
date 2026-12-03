"""Vegetation asset step (editor, NullRHI): build every asset nz_vegetation needs. Never run inside a level hook."""
import os, sys, unreal
PY = os.path.join(unreal.Paths.project_dir(), "Content", "Python")
sys.path.insert(0, PY)
import nz_vegetation as V
V.build_assets(force_models=os.environ.get("NZ_VEG_FORCE", "0") == "1")
V.log("assets step done")
