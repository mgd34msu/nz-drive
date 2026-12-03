#!/usr/bin/env bash
# Import approved landmark GLBs into /Game/Landmarks. Run ONLY as: scripts/ue_lock.sh scripts/landmarks/ue_import.sh
set -uo pipefail
UE=/home/buzzkill/UnrealEngine-5.9
R=/home/buzzkill/Projects/nz-drive
L=$R/data/work/landmarks/logs/ue_import_$(date +%H%M%S).log
timeout 900 "$UE/Engine/Binaries/Linux/UnrealEditor-Cmd" "$R/ue5/NZDrive/NZDrive.uproject" \
  -ExecutePythonScript="$R/scripts/landmarks/ue_import.py" -RenderOffscreen -unattended -nop4 -nosplash -stdout > "$L" 2>&1
grep -E "\[NZLandmarks\]|Traceback|LogPython: Error|Interchange.*Error" "$L" | head -40
grep -q "IMPORT DONE" "$L" || { echo "IMPORT FAILED ($L)"; exit 4; }
