#!/bin/sh
# Check the host: types, the tests in Blood, the fake host, and the host with the stand-in engine from the outside.
# Without --quick also: the long rounds, and faults planted on purpose that the tests must notice (about 8 minutes).
# usage: src/host/check.sh [--quick]
# measures time
set -eu
cd "$(dirname "$0")/../.."
quick=${1:-}
python3 -B tools/build.py check host proto standin
python3 -B tools/build.py test host proto
python3 -B tools/build.py build standin
python3 -B src/host/harness/try_standin.py build/bin/standin 2>/dev/null
python3 -B src/host/harness/run.py build/bin/standin $quick
if [ "$quick" != "--quick" ]; then
    python3 -B src/host/harness/plants.py
fi
echo "host: ok"
