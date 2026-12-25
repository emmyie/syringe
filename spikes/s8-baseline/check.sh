#!/bin/sh
# Prove that the comparison and cross-building tools work, that the baseline is the stored one,
# and that a changed result is noticed.
#
#   ./check.sh          everything; about half an hour
#   ./check.sh --quick  three programs, one configuration; under two minutes
#
# The first run also downloads the pinned files and builds the tool image, which takes longer.
set -eu
cd "$(dirname "$0")"
quick=${1:-}
case $quick in '' | --quick) ;; *) echo "usage: $0 [--quick]" >&2; exit 2 ;; esac
export PYTHONDONTWRITEBYTECODE=1
mkdir -p out/check
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
trap 'exit 130' INT TERM
touch "$tmp/start"

echo "== one program, three targets"
# Also plants a program whose result depends on the target, which must be reported.
python3 cross.py --check

echo "== baseline"
# shellcheck disable=SC2086
python3 baseline.py $quick --work out/check/corpus --out out/check/new.json
python3 baseline.py --compare baseline.json out/check/new.json ${quick:+--subset}
if [ -z "$quick" ]; then
    echo "== the same program several times"
    python3 repeat.py out/check/corpus/gcc-O2/cjson out/check/corpus/gcc-O2/zlib out/check/corpus/gcc-O2/lua \
        out/check/corpus/gcc-O2-nounwind/sds \
        --runs 3 --cpus 1 4
fi

echo "== planted faults"
python3 selftest.py out/check/corpus out/check/new.json

# Ghidra must not have written into the home folder or its shared folder in /var/tmp.
for d in "$HOME/.ghidra" "$HOME/.config/ghidra" "$HOME/.cache/ghidra" "$HOME/.java" /var/tmp/"$(id -un)"-ghidra; do
    [ -e "$d" ] || continue
    if [ -n "$(find "$d" -newer "$tmp/start" -print -quit)" ]; then
        echo "FAIL: something wrote to $d during this check"; exit 1
    fi
done
echo "PASS"
