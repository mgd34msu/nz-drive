#!/usr/bin/env bash
# Runs inside scripts/ue_lock.sh. Executes the landmarks job prepared at data/work/landmarks/next_job.sh
# (renamed to .running so it runs once), logging to data/work/landmarks/logs/. Exits at once if none is ready.
R=/home/buzzkill/Projects/nz-drive
J=$R/data/work/landmarks/next_job.sh
mkdir -p $R/data/work/landmarks/logs
if [[ ! -f $J ]]; then echo "[landmarks] no job ready"; exit 0; fi
TS=$(date +%Y%m%d_%H%M%S)
mv $J $R/data/work/landmarks/logs/job_$TS.sh
echo "[landmarks] running job_$TS"
timeout ${LM_JOB_TIMEOUT:-720} bash $R/data/work/landmarks/logs/job_$TS.sh > $R/data/work/landmarks/logs/job_$TS.log 2>&1
rc=$?
echo "[landmarks] job_$TS rc=$rc"
echo "rc=$rc" >> $R/data/work/landmarks/logs/job_$TS.log
exit $rc
