#!/usr/bin/env bash
# Run scripts/ue_lock.sh with its CURRENT contents read into memory first, so an edit to the shared lock script
# while this job waits in the queue cannot break it (bash reads scripts incrementally). Same arguments and env.
exec bash -c "$(cat /home/buzzkill/Projects/nz-drive/scripts/ue_lock.sh)" scripts/ue_lock.sh "$@"
