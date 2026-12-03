#!/usr/bin/env bash
# Regenerate every vegetation table from the data products (hedges -> placements -> ground maps -> previews).
# Light lane (no Unreal): NZ_LOCK_CLASS=light scripts/ue_lock.sh scripts/vegetation/rebuild_all.sh [base|game]
set -euo pipefail
R=/home/buzzkill/Projects/nz-drive
PY="$R/.venv/bin/python"
cd "$R/scripts/vegetation"
"$PY" build_hedges.py
"$PY" build_placements.py --terrain "${1:-base}"
"$PY" build_ground.py
"$PY" preview_plan.py
echo "rebuild_all done"
