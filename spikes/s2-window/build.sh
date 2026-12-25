#!/bin/sh
# Build the window in a workspace of its own:
#   1. ../s2b-ui-patch/make-ui.sh makes a copy of Blood's UI package with our shared
#      patches and puts our app beside it;
#   2. we add the frame log, which only this measurement needs, and compile.
#
#   ./build.sh            -> out/s2
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH= cd -- "$here/../.." && pwd)
out=$here/out
ws=$out/ws

fail() { echo "build: $*" >&2; exit 1; }

[ -f "$root/.tools/env.sh" ] || fail "run tools/setup.py first"
. "$root/.tools/env.sh"

mkdir -p "$out"

# A fresh workspace every time: what is built is exactly pinned source + patches + app.
rm -rf "$ws"
sh "$here/../s2b-ui-patch/make-ui.sh" "$ws" "$here/app" >"$out/make-ui.log" 2>&1 ||
    { cat "$out/make-ui.log"; fail "make-ui.sh failed"; }
for p in "$here"/patches/*.patch; do
    patch -d "$ws" -p1 --fuzz=0 --forward --batch --no-backup-if-mismatch -r - <"$p" >/dev/null ||
        fail "patch does not apply: ${p##*/}"
done

(cd "$ws" && blood build app -o "$out/s2") >"$out/build.log" 2>&1 || { cat "$out/build.log"; fail "the build failed"; }
echo "built out/s2"
