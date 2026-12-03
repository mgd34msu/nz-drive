"""Unreal editor Python job: import the approved landmark GLBs (nz_landmarks.build_assets). Asset phase only.
Run through scripts/landmarks/ue_import.sh (default lock lane). Env LM_ONLY=key,key limits the set."""
import os
import sys

import unreal

sys.path.insert(0, "/home/buzzkill/Projects/nz-drive/ue5/NZDrive/Content/Python")
import nz_landmarks  # noqa: E402

only = [k for k in os.environ.get("LM_ONLY", "").split(",") if k] or None
n = nz_landmarks.build_assets(only)
unreal.log_warning(f"[NZLandmarks] IMPORT DONE {n}")
