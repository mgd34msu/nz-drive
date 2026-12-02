#!/usr/bin/env bash
set -euo pipefail

VER="${1:-v14}"
PHASES="${2:-props landscape water level}"
RUN_GEN_ASSETS="${3:-0}"
RUN_PHYSICS="${4:-1}"

UE=/home/buzzkill/UnrealEngine-5.9
PROJ=/home/buzzkill/Projects/nz-drive/ue5/NZDrive/NZDrive.uproject
SCRIPT=/home/buzzkill/Projects/nz-drive/ue5/NZDrive/Content/Python/setup_nz_world.py
SHOTS=/home/buzzkill/Projects/nz-drive/screenshots
VENV_PY=/home/buzzkill/Projects/nz-drive/.venv/bin/python3
mkdir -p "$SHOTS"

if [[ "$RUN_GEN_ASSETS" == "1" ]]; then
  echo "=== [0] Regenerating Procedural AAA Assets ($VER) ==="
  "$VENV_PY" /home/buzzkill/Projects/nz-drive/scripts/generate_aaa_assets.py
fi

echo "=== [1] Compiling NZDrive C++ ($VER) ==="
"$UE/Engine/Build/BatchFiles/Linux/Build.sh" NZDriveEditor Linux Development -Project="$PROJ" -WaitMutex -FromMsBuild | tail -n 12

for ph in $PHASES; do
  LOG="/tmp/nz_${VER}_${ph}.log"
  if [[ "$ph" == "level" ]]; then
    echo "=== [2] Phase: $ph ($VER, Vulkan Offscreen -> bakes GPU LandscapeGrass!) ==="
    NZ_NULL_RHI=0 NZ_BUILD_PHASE="$ph" "$UE/Engine/Binaries/Linux/UnrealEditor-Cmd" "$PROJ" \
      -ExecutePythonScript="$SCRIPT" -RenderOffscreen -unattended -nop4 -nosplash -stdout >"$LOG" 2>&1 || true
  else
    echo "=== [2] Phase: $ph ($VER, -NullRHI -> 0 MB VRAM!) ==="
    NZ_NULL_RHI=1 NZ_BUILD_PHASE="$ph" "$UE/Engine/Binaries/Linux/UnrealEditor-Cmd" "$PROJ" \
      -ExecutePythonScript="$SCRIPT" -NullRHI -unattended -nop4 -nosplash -stdout >"$LOG" 2>&1 || true
  fi
  grep -E "\[NZDrive\]|\[NZLandscapeBuilder\]|Traceback|Error:|vkQueueSubmit|Exception|AttributeError|NameError" "$LOG" | tail -n 30 || true
  if grep -qE "Traceback \(most recent call last\)|vkQueueSubmit.*failed|VK_ERROR_DEVICE_LOST|LogPython: Error:" "$LOG"; then
    echo "!!! FAILURE DETECTED IN PHASE $ph — dumping error context !!!"
    grep -n -C 5 -E "Traceback \(most recent call last\)|vkQueueSubmit.*failed|VK_ERROR_DEVICE_LOST|LogPython: Error:" "$LOG" | tail -n 40
    exit 1
  fi
done

ls -lh /home/buzzkill/Projects/nz-drive/ue5/NZDrive/Content/Maps/Queenstown_CrownRange.umap

echo "=== [3] Capturing 4 $VER Scenic Screenshots (1920x1080 Offscreen Vulkan) ==="
for spec in \
  "0:0:ue5_${VER}_frankton_lake.png" \
  "1:0:ue5_${VER}_crown_range.png" \
  "2:0:ue5_${VER}_mcdonnell_alps.png" \
  "2:3:ue5_${VER}_showcase_34.png"; do
  IFS=':' read -r sp cam fname <<< "$spec"
  SLOG="/tmp/nz_${VER}_shot_${sp}_${cam}.log"
  "$UE/Engine/Binaries/Linux/UnrealEditor" "$PROJ" /Game/Maps/Queenstown_CrownRange \
    -game -RenderOffscreen -ResX=1920 -ResY=1080 -vulkan -NoSound \
    -NZScreenshot="$SHOTS/$fname" -NZSpawn="$sp" -NZCam="$cam" -stdout >"$SLOG" 2>&1 || true
  grep -iE "PERF BENCHMARK|Tracing Screenshot|Error:|vkQueueSubmit" "$SLOG" | tail -n 8 || true
done

echo "=== [3b] Capturing 5 $VER Civil-Engineering & Real-City Verification Shots (1920x1080) ==="
for tspec in \
  "-327500/253300/35520/-6.0:110:ue5_${VER}_frankton_ysplit.png" \
  "-322400/252500/35540/-12.0:-155:ue5_${VER}_frankton_roundabout.png" \
  "-300820/389600/32120/89.0:110:ue5_${VER}_kawarau_bridge.png" \
  "-812292/452037/34588/-50.3:110:ue5_${VER}_queenstown_city.png" \
  "533244/-535760/40733/-102.7:110:ue5_${VER}_arrowtown_village.png"; do
  IFS=':' read -r tp loff fname <<< "$tspec"
  SLOG="/tmp/nz_${VER}_${fname%.png}.log"
  "$UE/Engine/Binaries/Linux/UnrealEditor" "$PROJ" /Game/Maps/Queenstown_CrownRange \
    -game -RenderOffscreen -ResX=1920 -ResY=1080 -vulkan -NoSound \
    -NZScreenshot="$SHOTS/$fname" -NZTeleport="$tp" -NZLaneOffset="$loff" -NZCam=0 -stdout >"$SLOG" 2>&1 || true
  grep -iE "PERF BENCHMARK|Tracing Screenshot|Error:|vkQueueSubmit" "$SLOG" | tail -n 6 || true
done

if [[ "$RUN_PHYSICS" == "1" ]]; then
  echo "=== [4] Running Live -NZPhysicsTest + Lake Wakatipu Submersion Shot ($VER, 1920x1080) ==="
  PLOG="/tmp/nz_${VER}_physics.log"
  "$UE/Engine/Binaries/Linux/UnrealEditor" "$PROJ" /Game/Maps/Queenstown_CrownRange \
    -game -RenderOffscreen -ResX=1920 -ResY=1080 -vulkan -NoSound \
    -NZPhysicsTest -NZWaterShot="$SHOTS/ue5_${VER}_lake_water_physics.png" -stdout >"$PLOG" 2>&1 || true
  grep -iE "NZPhysics|PHYSICS|WATER|PeakSpeed|PERF BENCHMARK|Tracing Screenshot|Error:|vkQueueSubmit" "$PLOG" | tail -n 20 || true
fi

echo "=== $VER BUILD & VERIFICATION COMPLETE ==="
ls -lh "$SHOTS"/ue5_${VER}_*.png 2>/dev/null || true
