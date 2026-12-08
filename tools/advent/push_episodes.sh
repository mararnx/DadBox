#!/bin/sh
# Copy finished episodes (<date>.m4a, never the takes or scripts) to S1, which sends them at 07:01.
set -eu
cd "$(dirname "$0")/episodes"
set -- $(ls 2026-12-[0-9][0-9].m4a 2>/dev/null || true)
if [ $# -eq 0 ]; then echo "no finished episode to push"; exit 0; fi
rsync -t "$@" s1:dadbox-advent/tools/advent/episodes/
ssh s1 'ls -l dadbox-advent/tools/advent/episodes/'
