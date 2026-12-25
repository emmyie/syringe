#!/bin/sh
# Build the same program in debug and optimised form and compare its results with the known ones.
# Run it on this machine, and again in a clean container with container.sh.
set -eu
cd "$(dirname "$0")/pipe"
want='blocks=5961 insts=114626 phis=14581 uses=69631 folded=595 forwarded=6262 removed=19062 sum=10114457575263734163'
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
blood --version
blood build --dev -o "$out/debug"
blood build --release -o "$out/release"
for kind in debug release; do
    got=$("$out/$kind" 100000 | grep '^blocks=')
    if [ "$got" != "$want" ]; then
        echo "FAIL $kind"; echo "  want $want"; echo "  got  $got"; exit 1
    fi
    echo "PASS $kind"
done
