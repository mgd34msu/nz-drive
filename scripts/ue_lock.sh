#!/usr/bin/env bash
# Machine-wide lock for HEAVY jobs on this laptop (31 GB RAM shared with the
# integrated GPU). One Showcase Unreal instance alone uses about 25 GB of
# system plus GPU memory, so nothing else heavy may run beside it.
#
# Use for: every Unreal compile, editor run and game launch, every Blender
# run, and any other job that may use more than about 2 GB of RAM (large
# raster or mesh processing).
#
#   scripts/ue_lock.sh <command> [args...]
#
# Wrap a whole build-and-capture cycle in one call (a small script), so another
# agent's build cannot land between your compile and your capture.
#
# Behaviour:
#   - waits for the lock (one heavy job at a time, machine-wide);
#   - waits until MemAvailable >= NZ_MIN_AVAIL_GB (default 18; set lower, e.g.
#     6, for a Blender or raster job that needs less than Unreal does);
#   - runs the command in its own process group and watches memory; if
#     MemAvailable stays below NZ_KILL_AVAIL_GB (default 1.5) the whole group
#     is killed and the script exits 137. On 2026-12-02 memory exhaustion made
#     the GPU driver fail, which crashed the terminal and the compositor and
#     cost nine hours; a killed job is far cheaper than that;
#   - kills the job and exits 124 if it holds the lock longer than
#     NZ_MAX_HOLD_S (default 2400 s), so a hung run cannot block the queue.
set -uo pipefail
# Two classes of job:
#   heavy (default): anything that starts Unreal (compile, editor, game). One
#     at a time.
#   light (NZ_LOCK_CLASS=light): Blender and Python jobs that stay under 4 GB
#     and never start Unreal. One at a time among themselves, and allowed to
#     run beside one heavy job. A light job starts only with 10 GB available
#     and is killed first (below 4 GB available), long before the heavy job's
#     own watchdog, so it can never be what exhausts memory.
CLASS="${NZ_LOCK_CLASS:-heavy}"
if [[ "$CLASS" == "light" ]]; then
  LOCK="${NZ_UE_LOCK:-/tmp/nz-drive-light.lock}"
  MIN_GB="${NZ_MIN_AVAIL_GB:-10}"
  (( $(awk -v m="$MIN_GB" 'BEGIN{print (m<10)}') )) && MIN_GB=10
  KILL_GB="${NZ_KILL_AVAIL_GB:-4}"
  (( $(awk -v k="$KILL_GB" 'BEGIN{print (k<4)}') )) && KILL_GB=4
  for a in "$@"; do
    case "$a" in *UnrealEditor*|*Build.sh*|*nz_scratch.sh*|*build_and_verify.sh*)
      echo "[ue_lock] light class may not start Unreal ($a); use the default class." >&2; exit 2;; esac
  done
else
  LOCK="${NZ_UE_LOCK:-/tmp/nz-drive-ue.lock}"
  MIN_GB="${NZ_MIN_AVAIL_GB:-18}"
  KILL_GB="${NZ_KILL_AVAIL_GB:-1.5}"
fi
WAIT_MAX_S="${NZ_MEM_WAIT_S:-1800}"
# Longest a job may hold the lock before it is killed (others are queued
# behind it). Default 40 min; raise only for a full world rebuild.
HOLD_MAX_S="${NZ_MAX_HOLD_S:-2400}"
if [[ $# -eq 0 ]]; then
  echo "usage: $0 <command> [args...]" >&2
  exit 2
fi
avail_kb() { awk '/^MemAvailable:/{print $2}' /proc/meminfo; }
gb_to_kb() { awk -v g="$1" 'BEGIN{printf "%d", g*1024*1024}'; }

# Fair queue: first come, first served, with NZ_LOCK_PRIORITY (default 5,
# lower runs sooner; reserved for the orchestrator to set) ahead of arrival
# time. Each waiter holds a ticket; only the waiter whose ticket sorts first
# among live waiters tries to take the lock.
QDIR="${LOCK}.queue"
mkdir -p "$QDIR"
PRIO="${NZ_LOCK_PRIORITY:-5}"
TICKET="$QDIR/${PRIO}-$(date +%s%N)-$$"
: > "$TICKET"
child=""
# Cancelling this wrapper (TERM, INT, HUP, or a normal exit) also ends the job: its whole process group, then any
# Unreal process still parented to it, so no editor is left running outside the lock.
descendants() { local p=$1; for c in $(pgrep -P "$p" 2>/dev/null); do echo "$c"; descendants "$c"; done; }
cleanup() {
  rm -f "$TICKET"
  local tree=""
  [[ -n "$child" ]] && tree=$(descendants "$child")   # includes processes that left the group or session
  if [[ -n "$child" ]] && kill -0 "$child" 2>/dev/null; then
    echo "[ue_lock] stopping job group $child ($(date +%H:%M:%S))" >&2
    kill -TERM -- "-$child" 2>/dev/null
    for _ in 1 2 3 4 5 6 7 8 9 10; do kill -0 "$child" 2>/dev/null || break; sleep 1; done
    kill -KILL -- "-$child" 2>/dev/null
  fi
  if [[ -n "$child" ]]; then  # stragglers that left the group (setsid / timeout): any process of this session
    for p in $(pgrep -s "$child" 2>/dev/null) $tree; do kill -KILL "$p" 2>/dev/null; done
  fi
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
trap 'exit 129' HUP
exec 9>"$LOCK"
echo "[ue_lock] queued for $LOCK (pid $$, priority $PRIO) ..." >&2
while true; do
  first=""
  for t in $(ls "$QDIR" 2>/dev/null | sort); do
    tp="${t##*-}"
    if kill -0 "$tp" 2>/dev/null; then first="$t"; break; else rm -f "$QDIR/$t"; fi
  done
  if [[ "$first" == "$(basename "$TICKET")" ]] && flock -n 9; then break; fi
  sleep 1
done
rm -f "$TICKET"
echo "[ue_lock] acquired $(date +%H:%M:%S)" >&2

need_kb=$(gb_to_kb "$MIN_GB")
waited=0
while (( $(avail_kb) < need_kb )); do
  if (( waited >= WAIT_MAX_S )); then
    echo "[ue_lock] MemAvailable $(( $(avail_kb) / 1048576 )) GB stayed below ${MIN_GB} GB for ${WAIT_MAX_S}s; not starting. Something heavy is running outside the lock." >&2
    exit 75
  fi
  (( waited % 60 == 0 )) && echo "[ue_lock] MemAvailable $(( $(avail_kb) / 1048576 )) GB < ${MIN_GB} GB, waiting ..." >&2
  sleep 5; waited=$(( waited + 5 ))
done

setsid "$@" 9>&- &
child=$!
kill_kb=$(gb_to_kb "$KILL_GB")
low=0
killed=0
held=0
while kill -0 "$child" 2>/dev/null; do
  held=$(( held + 1 ))
  if (( held >= HOLD_MAX_S )); then
    echo "[ue_lock] HOLD LIMIT: job held the lock for ${HOLD_MAX_S}s; killing job group $child at $(date +%H:%M:%S). Set NZ_MAX_HOLD_S for a longer job." >&2
    kill -KILL -- "-$child" 2>/dev/null
    killed=2
    break
  fi
  if (( $(avail_kb) < kill_kb )); then
    low=$(( low + 1 ))
  else
    low=0
  fi
  if (( low >= 2 )); then
    echo "[ue_lock] MEMORY WATCHDOG: MemAvailable below ${KILL_GB} GB; killing job group $child at $(date +%H:%M:%S)" >&2
    kill -KILL -- "-$child" 2>/dev/null
    killed=1
    break
  fi
  sleep 1
done
wait "$child" 2>/dev/null
rc=$?
(( killed == 1 )) && rc=137
(( killed == 2 )) && rc=124
echo "[ue_lock] released $(date +%H:%M:%S) rc=$rc" >&2
exit $rc
