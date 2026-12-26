#!/bin/sh
# Check that the judge judges. Exit 0 only if every fake engine and every broken judge is judged as it should be.
#
#   gate/check.sh           everything: also the hand-written mistakes, whole gate runs in a scratch repository
#                           and a sweep over new programs
#   gate/check.sh --quick   the same kinds of checks on a small input set, within two minutes
#   -j N                    at most N threads, 1 to 4 (4 if not given)
#
# The parts run side by side (tests/check.py). Every one runs to its end, and a line for each says how it went and
# how long it took. Needs tools/setup.py to have run, and bubblewrap. Fetches the pinned emulator once.
# The line below makes tools/deps.py run this check by itself: the quick mode has a time budget to keep.
# measures time
set -eu
cd "$(dirname "$0")"
python3 -I -B fetch.py
exec python3 -I -B tests/check.py "$@"
