#!/usr/bin/env bash
# Regenerate every lots data product from the data products in one command (light lane; < 1.2 GB):
#   NZ_LOCK_CLASS=light scripts/ue_lock.sh scripts/lots/build_all.sh [previews]
# Outputs: NZData/lots/*.json, NZData/lot_grading.json, NZData/lots_planting.geojson, NZData/lots_access_points.json,
#          data/work/lots/plan/*, and (with 'previews') data/work/lots/preview/plan_*.jpg
set -euo pipefail
R=/home/buzzkill/Projects/nz-drive
cd $R
PY=$R/.venv/bin/python
mkdir -p data/work/lots/logs
scripts/lots/light.sh $PY scripts/lots/build_lot_plan.py > data/work/lots/logs/build_plan.log 2>&1
scripts/lots/light.sh $PY scripts/lots/build_street_parking.py > data/work/lots/logs/build_parking.log 2>&1
scripts/lots/light.sh $PY scripts/lots/build_street_dressing.py > data/work/lots/logs/build_dressing.log 2>&1
$PY scripts/lots/cell_stats.py > data/work/lots/logs/cell_stats.log 2>&1
if [[ " $* " == *" previews "* ]]; then
  NZ_LOTS_PREVIEW_SC=4 NZ_LOTS_PREVIEW_HALF=80 scripts/lots/light.sh $PY scripts/lots/render_plan_preview.py > data/work/lots/logs/previews.log 2>&1
fi
tail -n 1 data/work/lots/logs/build_plan.log data/work/lots/logs/build_parking.log data/work/lots/logs/build_dressing.log data/work/lots/logs/cell_stats.log
