#!/usr/bin/env bash
# Small-area scratch build + capture (NZ_STREAMING.md section 11). Run ONLY through the lock:
#
#   scripts/ue_lock.sh scripts/nz_scratch.sh <agent>_<name> <area | x0,y0,x1,y1> [kinds] [batch.json | auto]
#
#   <agent>_<name>  scratch level name -> /Game/Scratch/<agent>_<name> (the main level is never touched)
#   <area>          a named 1 x 1 km test area from map_manifest.json streaming.test_areas:
#                   qt_centre qt_hill frankton_roundabout kawarau_bridge arrowtown rural_speargrass crown_zigzag arthurs_point
#                   or explicit bounds in Unreal cm: x0,y0,x1,y1
#   [kinds]         comma list of content kinds to include: road,structure,building,vegetation,prop,water
#                   (terrain, far terrain and lighting are always included; default: none)
#   [batch]         -NZBatchShots file for the capture; "auto" (default) = the area's 3 road cameras x
#                   (chase, cockpit) = 6 Showcase shots to screenshots/wip/<agent>_<name>_<camera>.png;
#                   "none" = build only
# Env: NZ_HOOKS="+hook,-hook" (force hooks in/out by name), NZ_QUALITY=Showcase|Playable (auto batch),
#      NZ_TIME=16.55 (auto batch), NZ_CAR=0, NZ_SCRATCH_STEPS="build capture", NZ_TERRAIN_MARGIN_CM=50000,
#      NZ_SCRATCH_BUILD_TIMEOUT=600 (s, whole build), NZ_CAPTURE_ON_FAILURE=1 (capture even if a requested hook failed),
#      NZ_GEO_MANIFEST=<file in Content/NZData or a path> (checked before Unreal starts)
# Exit codes: 4 build aborted/not saved (terrain failure, timeout, crash), 6 bad manifest override, 7 requested hook failed
set -uo pipefail
if [[ $# -lt 2 ]]; then sed -n 2,20p "$0"; exit 2; fi
NAME=$1; AREA=$2; KINDS=${3:-}; BATCH=${4:-auto}
R=/home/buzzkill/Projects/nz-drive
UE=/home/buzzkill/UnrealEngine-5.9
PROJ=$R/ue5/NZDrive/NZDrive.uproject
SCRIPT=$R/ue5/NZDrive/Content/Python/setup_nz_world.py
SAFE=$(echo "$NAME" | tr -c 'A-Za-z0-9_\n' '_')
MAP=/Game/Scratch/$SAFE
OUT=$R/data/work/streaming/scratch/$SAFE
mkdir -p "$OUT" "$R/screenshots/wip"
STEPS="${NZ_SCRATCH_STEPS:-build capture}"
[[ "$BATCH" == "none" ]] && STEPS="${STEPS/capture/}"
if [[ "$BATCH" != "auto" && "$BATCH" != "none" ]]; then BATCH=$(realpath -m "$BATCH"); fi   # the game needs an absolute path
if [[ "$AREA" == *,* ]]; then export NZ_BOUNDS="$AREA"; AREA_NAME=custom; else export NZ_AREA="$AREA"; AREA_NAME=$AREA; fi
export NZ_SCRATCH="$SAFE" NZ_ONLY="$KINDS"
# manifest overrides: resolve a bare file name against Content/NZData, and fail before launching Unreal if missing
for v in NZ_GEO_MANIFEST; do
  val="${!v:-}"
  [[ -z "$val" ]] && continue
  if [[ "$val" != /* && ! -e "$val" ]]; then val="$R/ue5/NZDrive/Content/NZData/$val"; fi
  if [[ ! -f "$val" ]]; then echo "ERROR: $v='${!v}' not found (also tried $val); nothing launched"; exit 6; fi
  export $v="$(realpath "$val")"
done
T0=$(date +%s)
# Cancelling this script (TERM/INT/HUP) kills the Unreal process it started and everything under it.
# (`timeout --foreground` keeps Unreal in this script's process group, so ue_lock.sh can kill the whole job.)
P=""; S=""
killtree() { local p=$1; for c in $(pgrep -P "$p" 2>/dev/null); do killtree "$c"; done; kill -TERM "$p" 2>/dev/null; }
on_cancel() {
  echo "[nz_scratch] cancelled $(date +%T); stopping Unreal" >&2
  [[ -n "$P" ]] && killtree "$P"
  sleep 3
  [[ -n "$P" ]] && { for c in $(pgrep -P "$P" 2>/dev/null); do kill -KILL "$c" 2>/dev/null; done; kill -KILL "$P" 2>/dev/null; }
  [[ -n "$S" ]] && kill "$S" 2>/dev/null
  exit 143
}
trap on_cancel TERM INT HUP
ts() { echo "$(date +%T) +$(( $(date +%s) - T0 ))s"; }

peakmem() {  # peakmem <pid> <csv>: 1 Hz RSS + amdgpu GTT/VRAM of one process
  "$R/data/work/streaming/memsample.sh" "$1" "$2"
}
report_mem() {
  python3 -c "import csv,sys;r=list(csv.DictReader(open(sys.argv[1])));print('  peak: rss %.1f GB + gpu %.1f GB = %.1f GB' % (max(float(x['rss_mb']) for x in r)/1024, max(float(x['gtt_mb'])+float(x['vram_mb']) for x in r)/1024, max(float(x['total_mb']) for x in r)/1024)) if r else None" "$1"
}

if [[ " $STEPS " == *" build "* ]]; then
  echo "[$(ts)] scratch build $MAP area=$AREA kinds='${KINDS}' hooks='${NZ_HOOKS:-}'"
  # NullRHI: no GPU memory and no shader compiles; start on the engine's empty map, never the 190 MB main level
  NZ_NULL_RHI=1 NZ_BUILD_PHASE=level timeout --foreground "${NZ_SCRATCH_BUILD_TIMEOUT:-600}" "$UE/Engine/Binaries/Linux/UnrealEditor-Cmd" "$PROJ" /Engine/Maps/Entry \
    -ExecutePythonScript="$SCRIPT" -NullRHI -unattended -nop4 -nosplash -stdout -FullStdOutLogOutput > "$OUT/build.log" 2>&1 &
  P=$!; peakmem $P "$OUT/build.mem.csv" & S=$!
  wait $P; wait $S 2>/dev/null
  grep -E "\[NZAssembly\]|\[NZStreaming\]|LogNZStreaming|LogPython: Error|Fatal error" "$OUT/build.log" | grep -v "^\s*$" | tail -n 40
  report_mem "$OUT/build.mem.csv"
  if grep -q "SCRATCH ABORTED" "$OUT/build.log"; then grep "SCRATCH ABORTED" "$OUT/build.log" | tail -1; echo "SCRATCH BUILD ABORTED (terrain failed); no capture"; exit 4; fi
  grep -q "SCRATCH SAVED $MAP ok=True" "$OUT/build.log" || { echo "SCRATCH BUILD DID NOT SAVE $MAP (timeout ${NZ_SCRATCH_BUILD_TIMEOUT:-600} s or crash; see $OUT/build.log)"; exit 4; }
  if [[ " $STEPS " == *" capture "* ]] && grep -q "REQUESTED KIND FAILED" "$OUT/build.log" && [[ "${NZ_CAPTURE_ON_FAILURE:-0}" != "1" ]]; then
    grep "FAILED HOOKS" "$OUT/build.log" | tail -1
    echo "A hook of a kind you asked for failed; capture skipped (NZ_CAPTURE_ON_FAILURE=1 to capture anyway)"; exit 7
  fi
fi

if [[ " $STEPS " == *" capture "* ]]; then
  if [[ "$BATCH" == "auto" ]]; then
    BATCH="$OUT/batch.json"
    python3 - "$AREA_NAME" "$SAFE" "$BATCH" <<'PY'
import json, os, sys
area, name, out = sys.argv[1:4]
m = json.load(open("/home/buzzkill/Projects/nz-drive/ue5/NZDrive/Content/NZData/map_manifest.json"))
A = m["streaming"]["test_areas"].get(area)
if not A:
    sys.exit("auto batch needs a named area (custom bounds: pass a batch file)")
q = os.environ.get("NZ_QUALITY", "Showcase"); t = float(os.environ.get("NZ_TIME", "16.55")); car = int(os.environ.get("NZ_CAR", "0"))
shots = []
for i, c in enumerate(A["cameras"]):
    for cam, tag in ((0, "chase"), (4, "cockpit")):
        shots.append({"teleport": c["teleport"], "lane_offset": 110, "cam": cam, "car": car, "time": t, "quality": q,
                      "output": f"/home/buzzkill/Projects/nz-drive/screenshots/wip/{name}_{i + 1}_{tag}.png"})
json.dump(shots, open(out, "w"), indent=1)
print(f"  auto batch: {len(shots)} shots -> screenshots/wip/{name}_<n>_<chase|cockpit>.png")
PY
    [[ -f "$BATCH" ]] || exit 5
  fi
  echo "[$(ts)] capture $MAP batch=$BATCH"
  timeout --foreground 900 "$UE/Engine/Binaries/Linux/UnrealEditor" "$PROJ" "$MAP" -game -RenderOffscreen -ResX=1920 -ResY=1080 -vulkan -NoSound \
    -NZBatchShots="$BATCH" -stdout -FullStdOutLogOutput > "$OUT/capture.log" 2>&1 &
  P=$!; peakmem $P "$OUT/capture.mem.csv" & S=$!
  wait $P; wait $S 2>/dev/null
  grep -iE "Quality Preset|PERF BENCHMARK|Batch complete|BATCH (FAILED|SHOT TIMEOUT)|Error:|VK_ERROR|\[NZStreaming\] (HOLD|FIRST)" "$OUT/capture.log" | tail -n 24
  report_mem "$OUT/capture.mem.csv"
fi
echo "[$(ts)] scratch done"
