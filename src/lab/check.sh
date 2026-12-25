#!/bin/sh
# check.sh [--quick]: every instruction form the lifter claims, and runs of 5 to 20 instructions, are run on this
# processor and in our interpreter, and the results are compared. Exit 0 only if nothing differs, nothing is refused
# that refused.txt does not list, the runner refuses what could harm, and every planted fault is noticed. --quick
# takes under two minutes; the full run adds more random states from two more seeds.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
quick=0
case ${1-} in
--quick) quick=1 ;;
'') ;;
*) echo "usage: check.sh [--quick]" >&2; exit 2 ;;
esac
work=$root/build/lab
mkdir -p "$work/tmp"
export TMPDIR="$work/tmp" PYTHONDONTWRITEBYTECODE=1

gcc -O2 -Wall -Wextra -Werror -static -fno-stack-protector -mfsgsbase -o "$work/nrun" "$here/nrun.c"
python3 "$root/tools/build.py" check lab
python3 "$root/tools/build.py" build lab

status=0
python3 "$here/guard.py" "$work/nrun" || status=1
compare() {
    python3 "$here/compare.py" --nrun "$work/nrun" --lab "$root/build/bin/lab" --work "$work" \
        --refused "$here/refused.txt" "$@" || status=1
}
clang=$root/.tools/llvm/usr/bin/clang-21
sequences() {
    python3 "$here/seq.py" --nrun "$work/nrun" --lab "$root/build/bin/lab" --work "$work/seq" --clang "$clang" \
        "$@" || status=1
}
compare --plants
sequences --plants
if [ "$quick" = 0 ]; then
    for seed in 2 3; do
        compare --seed "$seed" --scale 4 --report "$work/report.$seed.txt"
        sequences --seed "$seed" --scale 4 --report "$work/sequences.$seed.txt"
    done
fi
if [ "$status" = 0 ]; then echo "instruction check: passed"; else echo "instruction check: FAILED"; fi
exit $status
