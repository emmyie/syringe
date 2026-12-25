#!/bin/sh
# measures time
# Build the S3 process experiment and test it. Exit status 0 only if every check
# passes and every planted fault is caught.
#   ./check.sh           full run (10,000 worker deaths, 1,000 host kills)
#   ./check.sh --quick   the same checks with smaller numbers
set -eu
cd "$(dirname "$0")"
if [ -f ../../.tools/env.sh ]; then . ../../.tools/env.sh; fi
command -v strace >/dev/null || { echo "check.sh needs strace"; exit 1; }
mkdir -p out
# leftovers of earlier runs (sockets) do not belong in the package Blood reads
rm -rf out/run
blood --version
blood build --release -o out/s3
exec python3 -I harness/check.py "$@"
