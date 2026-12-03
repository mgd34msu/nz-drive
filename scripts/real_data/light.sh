#!/usr/bin/env bash
# Run a LIGHT real-data job (expected < 2 GB RAM) under a hard cgroup memory cap so it can never
# endanger an Unreal session. Heavy jobs must use scripts/ue_lock.sh instead (GOAL.md section 10).
#   scripts/real_data/light.sh <command...>        (cap: NZ_LIGHT_MAX, default 2G)
exec systemd-run --user --scope --quiet -p MemoryMax="${NZ_LIGHT_MAX:-2G}" -p MemorySwapMax=0 "$@"
