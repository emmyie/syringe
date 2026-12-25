#!/bin/sh
# How much do building and testing cost as a program grows?
#
#   check.sh                    the whole table (about an hour)
#   check.sh --quick            a small version and the checks of the alarm (two minutes)
#   check.sh --limit-gb N        move the alarm (default 8); with a low N it must fail
#
# Exits with 1 if a normal build goes above the limit or does not succeed.
# S6_WORK chooses the scratch folder (default: a new one under TMPDIR); the cache
# is kept there, so clean builds are clean, and it is deleted at the end.
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
quick= limit=8
while [ $# -gt 0 ]; do
    case $1 in
        --quick) quick=1 ;;
        --limit-gb) limit=$2; shift ;;
        *) echo "usage: check.sh [--quick] [--limit-gb N]" >&2; exit 2 ;;
    esac
    shift
done

if [ -f "$here/../../.tools/env.sh" ]; then
    . "$here/../../.tools/env.sh"
fi
command -v blood >/dev/null || { echo "blood is not on PATH; run tools/setup.py first" >&2; exit 2; }
export PYTHONDONTWRITEBYTECODE=1

work=${S6_WORK:-}
[ -n "$work" ] || work=$(mktemp -d "${TMPDIR:-/tmp}/s6.XXXXXX")
mkdir -p "$work" "$here/out"
trap 'rm -rf "$work/cache" "$work/project" "$work/program" "$work"/src-*; rmdir "$work" 2>/dev/null || true' EXIT
trap 'exit 130' INT TERM HUP

measure() {
    python3 "$here/measure.py" --work "$work" "$@"
}

blood --version
echo "shape    lines packages  operation  after          time (spread)                   peak memory"

status=0
if [ -n "$quick" ]; then
    measure --json "$here/out/quick.json" --limit-gb "$limit" \
        --lines 6000 --packages 1,3 --ops check,debug,release,test --repeat 1 || status=1

    # The checks of the checker: each of these has to fail.
    must_fail() {
        want=$1
        shift
        if out=$(measure --lines 1000 --packages 1 --ops debug --steps clean --repeat 1 "$@" 2>&1); then
            echo "NOT CAUGHT: $* passed"
            status=1
        elif ! printf '%s\n' "$out" | grep -q -- "$want"; then
            echo "NOT CAUGHT: $* failed for another reason:"
            printf '%s\n' "$out"
            status=1
        else
            echo "caught, as it should be ($*): $(printf '%s\n' "$out" | grep -- "$want" | tail -n 1)"
        fi
    }
    must_fail "ALARM: .* is above 0.1 GB" --limit-gb 0.1
    must_fail "stopped, over 0.1 GB" --hard-gb 0.1
    must_fail "FAILED: mixed" --plant-type-error
else
    echo "== size and packages"
    measure --json "$here/out/size.json" --limit-gb "$limit" || status=1
    echo "== code shapes, clean builds"
    measure --json "$here/out/shapes.json" --limit-gb "$limit" \
        --lines 30000,90000 --packages 1 --steps clean --ops check,debug,release,test \
        --shapes enum,bigenum,small,medium,huge,generic,data,tables,tests,layers,threaded || status=1
    echo "== one long function"
    measure --json "$here/out/long-function.json" --limit-gb "$limit" --slow-function 30,60,90,120 || status=1
fi

if [ "$status" -eq 0 ]; then
    echo "PASS: every build measured here stayed under $limit GB"
    [ -n "$quick" ] || echo "Not measured here: generic code at 300,000 lines, which needs 9.9 GB. See README.md."
else
    echo "FAIL"
fi
exit "$status"
