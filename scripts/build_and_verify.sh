#!/usr/bin/env bash
set -euo pipefail

VER="${1:-v53}"
PHASES="${2:-props landscape water level}"
RUN_GEN_ASSETS="${3:-0}"
INCLUDE_PLAYABLE="${4:-1}"

UE=/home/buzzkill/UnrealEngine-5.9
PROJ=/home/buzzkill/Projects/nz-drive/ue5/NZDrive/NZDrive.uproject
SCRIPT=/home/buzzkill/Projects/nz-drive/ue5/NZDrive/Content/Python/setup_nz_world.py
SHOTS=/home/buzzkill/Projects/nz-drive/screenshots/versions/$VER   # version capture sets live in screenshots/versions/vNN/ (screenshots/README.md)
VENV_PY=/home/buzzkill/Projects/nz-drive/.venv/bin/python3
BATCH_DIR="/tmp/nz_${VER}_batches"
mkdir -p "$SHOTS" "$BATCH_DIR"

if [[ "$RUN_GEN_ASSETS" == "1" ]]; then
  echo "=== [0] Regenerating Meshes & Vehicle Exports ($VER) ==="
  "$VENV_PY" /home/buzzkill/Projects/nz-drive/scripts/generate_aaa_assets.py
  "$VENV_PY" /home/buzzkill/Projects/nz-drive/scripts/export_ferrari_458_ue5.py
  "$VENV_PY" /home/buzzkill/Projects/nz-drive/scripts/export_aventador_ue5.py
fi

echo "=== [1] Compiling NZDrive C++ ($VER) ==="
"$UE/Engine/Build/BatchFiles/Linux/Build.sh" NZDriveEditor Linux Development -Project="$PROJ" -WaitMutex -FromMsBuild | tail -n 15

# World streaming (World Partition): NZ_WORLD_PARTITION=1 builds the level as a partitioned world and the
# "hlod" phase (added automatically after "level") builds the HLOD stand-ins. See Content/Python/NZ_STREAMING.md.
NZ_WORLD_PARTITION="${NZ_WORLD_PARTITION:-0}"
export NZ_WORLD_PARTITION
export NZ_INTEGRATION=1   # deliberate main-level assembly (nz_assembly.py refuses it otherwise once required)
MAP_PATH="${NZ_LEVEL_PATH:-/Game/Maps/Queenstown_CrownRange}"
export NZ_LEVEL_PATH="$MAP_PATH"
if [[ "$NZ_WORLD_PARTITION" == "1" && " $PHASES " == *" level "* && " $PHASES " != *" hlod "* ]]; then
  PHASES="$PHASES hlod"
fi

for ph in $PHASES; do
  LOG="/tmp/nz_${VER}_${ph}.log"
  if [[ "$ph" == "hlod" ]]; then
    echo "=== [2] Phase: hlod ($VER, World Partition HLOD builder, offscreen rendering for texture baking) ==="
    "$UE/Engine/Binaries/Linux/UnrealEditor-Cmd" "$PROJ" "$MAP_PATH" -run=WorldPartitionBuilderCommandlet \
      -Builder=WorldPartitionHLODsBuilder -AllowCommandletRendering -RenderOffscreen -SCCProvider=None \
      -unattended -nop4 -nosplash -stdout >"$LOG" 2>&1 || true
    grep -E "LogWorldPartitionHLODsBuilder|Error:" "$LOG" | tail -n 20 || true
    continue
  elif [[ "$ph" == "level" ]]; then
    echo "=== [2] Phase: $ph ($VER, Vulkan Offscreen -> bakes GPU LandscapeGrass + ReflectionCaptures) ==="
    NZ_NULL_RHI=0 NZ_BUILD_PHASE="$ph" "$UE/Engine/Binaries/Linux/UnrealEditor-Cmd" "$PROJ" \
      -ExecutePythonScript="$SCRIPT" -RenderOffscreen -unattended -nop4 -nosplash -stdout >"$LOG" 2>&1 || true
  else
    echo "=== [2] Phase: $ph ($VER, -NullRHI -> 0 MB VRAM) ==="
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

ls -lh /home/buzzkill/Projects/nz-drive/ue5/NZDrive/Content/Maps/*.umap

echo "=== [3] Generating Section 3 (a-g) Capture Batches ($VER) ==="
PLAY_FLAG=""
if [[ "$INCLUDE_PLAYABLE" == "1" ]]; then
  PLAY_FLAG="--include-playable"
fi
"$VENV_PY" /home/buzzkill/Projects/nz-drive/scripts/generate_capture_batches.py \
  --version "$VER" --out-dir "$BATCH_DIR" --shots-dir "$SHOTS" $PLAY_FLAG

echo "=== [4] Running Real-Time -game Capture Batches (1920x1080 Vulkan Offscreen) ==="
for bfile in "$BATCH_DIR"/batch*.json; do
  bname="$(basename "$bfile" .json)"
  BLOG="/tmp/nz_${VER}_${bname}.log"
  echo "--- Running $bname ---"
  "$UE/Engine/Binaries/Linux/UnrealEditor" "$PROJ" "$MAP_PATH" \
    -game -RenderOffscreen -ResX=1920 -ResY=1080 -vulkan -NoSound \
    -NZBatchShots="$bfile" -stdout >"$BLOG" 2>&1 || true
  sync
  grep -iE "Quality Preset|PERF BENCHMARK|Tracing Screenshot|Batch complete|Error:|vkQueueSubmit|VK_ERROR_DEVICE_LOST" "$BLOG" | tail -n 30 || true
done

echo "=== $VER BUILD & FULL SECTION 3 CAPTURE COMPLETE ==="
ls -lh "$SHOTS"/ue5_${VER}_*.png 2>/dev/null | wc -l
ls -lh "$SHOTS"/ue5_${VER}_*.png 2>/dev/null | tail -n 20 || true
