#!/usr/bin/env bash
# Last-resort memory guard for this machine, independent of ue_lock.sh.
# If MemAvailable stays below the threshold, kill the heavy project jobs
# (Unreal, its shader workers, Blender) however they were started, so the
# GPU driver, terminal and compositor survive. Logs to data/logs/memguard.log.
#
# Start (transient user unit, gone after reboot):
#   systemd-run --user --unit nz-memguard --collect scripts/mem_guard.sh
# Stop:
#   systemctl --user stop nz-memguard
set -u
THRESH_GB="${NZ_GUARD_AVAIL_GB:-1.2}"
LOG="/home/buzzkill/Projects/nz-drive/data/logs/memguard.log"
mkdir -p "$(dirname "$LOG")"
thresh_kb=$(awk -v g="$THRESH_GB" 'BEGIN{printf "%d", g*1024*1024}')
echo "$(date '+%F %T') memguard started, threshold ${THRESH_GB} GB" >> "$LOG"
low=0
while true; do
  a=$(awk '/^MemAvailable:/{print $2}' /proc/meminfo)
  if (( a < thresh_kb )); then low=$(( low + 1 )); else low=0; fi
  if (( low >= 3 )); then
    echo "$(date '+%F %T') MemAvailable $(( a / 1024 )) MB: killing UnrealEditor, ShaderCompileWorker, blender" >> "$LOG"
    ps -eo rss,pid,comm --sort=-rss | head -6 >> "$LOG"
    pkill -KILL -f 'Binaries/Linux/UnrealEditor' 2>/dev/null
    pkill -KILL -x ShaderCompileWo 2>/dev/null
    pkill -KILL -x blender 2>/dev/null
    low=0
    sleep 10
  fi
  sleep 1
done
