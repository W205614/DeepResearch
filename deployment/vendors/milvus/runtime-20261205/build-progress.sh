#!/usr/bin/env bash
# Avoid drowning out the first failed Ninja command with verbose concurrent Cargo output.
set -uo pipefail
stage=$1
shift
echo "Starting $stage"
"$@" 2>&1 | awk -v stage="$stage" '
    BEGIN { last = systime() }
    {
        line = substr($0, 1, 500)
        tail[NR % 20] = line
        if (!failed && /FAILED:|fatal error:|: error:|[Kk]illed|No space left on device|CMake Error|^ERROR:/) {
            failed = NR
        }
        if ((failed && NR < failed + 25) || systime() - last >= 60 || /^\[[0-9]+\/[0-9]+\] .*tantivy binding/) {
            print stage, NR, line
            fflush()
            last = systime()
        }
    }
    END {
        for (i = (NR > 20 ? NR - 19 : 1); i <= NR; i++) print stage, i, tail[i % 20]
    }
'
