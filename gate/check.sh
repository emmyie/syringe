#!/bin/sh
# Check that the judge judges. Exit 0 only if every fake engine and every broken judge is judged as it should be.
#
#   gate/check.sh           everything, including a sweep over new programs (20 minutes on a busy PC)
#   gate/check.sh --quick   the same kinds of checks on a small input set, within two minutes
#
# Uses at most 4 threads. Needs tools/setup.py to have run, and bubblewrap.
# The line below makes tools/deps.py run this check by itself: the quick mode has a time budget to keep.
# measures time
set -eu
cd "$(dirname "$0")"

case "${1:-}" in
    "") quick= ;;
    --quick) quick=--quick ;;
    *) echo "usage: check.sh [--quick]" >&2; exit 2 ;;
esac

echo "== unit tests"
python3 -I -B tests/test_judge.py
echo "== fake engines, broken judges and bar rules"
python3 -I -B tests/selfcheck.py $quick
if [ -z "$quick" ]; then
    echo "== new programs for this commit"
    python3 -I -B tests/sweep.py
fi
echo "gate check passed"
