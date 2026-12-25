#!/bin/sh
# Test programs with debug information, built in a container (needs podman, no root).
# Kept in out/fixtures; delete that folder to build them again.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$here/out
[ -f "$out/fixtures/.done" ] && exit 0
rm -rf "$out/fixtures"
mkdir -p "$out/fixtures"
podman build -q -t syringe-s7-fixtures -f "$here/dwarf/fixtures/Containerfile" "$here/dwarf/fixtures" >/dev/null
[ -f "$out/libdwarf/build/config.h" ] || "$here/build_libdwarf.sh" "$out/libdwarf"
mkdir -p "$out/fixtures-src/src/lib"
rm -rf "$out/fixtures-src/src/lib/libdwarf"
cp -r "$out/src/libdwarf/src/lib/libdwarf" "$out/fixtures-src/src/lib/"
cp "$out/libdwarf/build/config.h" "$out/fixtures-src/"
cp "$out/libdwarf/build/src/lib/libdwarf/libdwarf.h" "$out/fixtures-src/src/lib/libdwarf/" 2>/dev/null \
    || cp "$out/libdwarf/include/libdwarf.h" "$out/fixtures-src/src/lib/libdwarf/"
podman run --rm --network=none \
    -v "$out/llvm:/llvm:ro,z" -v "$here/dwarf/fixtures:/src:ro,z" -v "$out/fixtures-src:/libdwarf:ro,z" \
    -v "$out/fixtures:/out:rw,z" syringe-s7-fixtures sh /src/build.sh
touch "$out/fixtures/.done"
