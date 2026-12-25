#!/bin/sh
# Check that the judge judges. Exit 0 only if every fake engine and every broken judge is judged as it should be.
#
#   gate/check.sh           everything: also the hand-written mistakes, whole gate runs in a scratch repository
#                           and a sweep over new programs (25 minutes on a busy PC)
#   gate/check.sh --quick   the same kinds of checks on a small input set, within two minutes
#
# Uses at most 4 threads. Needs tools/setup.py to have run, and bubblewrap. Fetches the pinned emulator once.
# The line below makes tools/deps.py run this check by itself: the quick mode has a time budget to keep.
# measures time
set -eu
cd "$(dirname "$0")"

full=
case "${1:-}" in
    "") quick= full=--full ;;
    --quick) quick=--quick ;;
    *) echo "usage: check.sh [--quick]" >&2; exit 2 ;;
esac

python3 -I -B fetch.py
echo "== unit tests"
python3 -I -B tests/test_judge.py
echo "== every way the judge was fooled before"
python3 -I -B tests/test_holes.py $full
echo "== fake engines, broken judges and bar rules"
python3 -I -B tests/selfcheck.py $quick
if [ -z "$quick" ]; then
    echo "== new programs for this commit"
    python3 -I -B tests/sweep.py
fi
echo "gate check passed"
