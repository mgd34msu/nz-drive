#!/usr/bin/env bash
# Run a light lots job with a resident-memory ceiling (default 1.6 GB): the job is killed if it goes above.
# Heavier jobs must go through scripts/ue_lock.sh instead (GOAL.md section 10).
LIMIT_KB=$(awk -v g="${NZ_LOTS_RSS_GB:-1.6}" 'BEGIN{printf "%d", g*1048576}')
"$@" &
pid=$!
peak=0
while kill -0 $pid 2>/dev/null; do
  rss=$(awk '/^VmRSS:/{print $2}' /proc/$pid/status 2>/dev/null || echo 0)
  (( rss > peak )) && peak=$rss
  if (( rss > LIMIT_KB )); then echo "[light.sh] RSS ${rss} kB > ${LIMIT_KB} kB: killing $pid" >&2; kill -9 $pid; fi
  sleep 0.5
done
wait $pid; rc=$?
echo "[light.sh] peak RSS $(( peak / 1024 )) MB rc=$rc" >&2
exit $rc
