#!/usr/bin/env bash
# Import approved landmark GLBs into /Game/Landmarks (empty map, NullRHI: < 5 GB). Run ONLY via scripts/landmarks/lock.sh
set -uo pipefail
UE=/home/buzzkill/UnrealEngine-5.9
R=/home/buzzkill/Projects/nz-drive
L=$R/data/work/landmarks/logs/ue_import_$(date +%H%M%S).log
timeout 900 "$UE/Engine/Binaries/Linux/UnrealEditor-Cmd" "$R/ue5/NZDrive/NZDrive.uproject" /Engine/Maps/Entry \
  -ExecutePythonScript="$R/scripts/landmarks/ue_import.py" -NullRHI -unattended -nop4 -nosplash -stdout -FullStdOutLogOutput > "$L" 2>&1
grep -E "\[NZLandmarks\]|Traceback|LogPython: Error|Interchange.*Error" "$L" | head -40
grep -q "IMPORT DONE" "$L" || { echo "IMPORT FAILED ($L)"; exit 4; }
