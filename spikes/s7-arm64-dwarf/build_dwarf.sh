#!/bin/sh
# Build our Blood program with its C shim against the shared libdwarf.
# Usage: build_dwarf.sh OUTDIR [LIBDWARF_PREFIX] [blood build flags]
set -eu
here=$(cd "$(dirname "$0")" && pwd)
dest=$1
prefix=${2:-$here/out/libdwarf}
[ $# -ge 2 ] && shift 2 || shift 1
[ -f "$prefix/lib/libdwarf.so" ] || "$here/build_libdwarf.sh" "$prefix"
rm -rf "$dest"
mkdir -p "$dest/vendor/lib" "$dest/vendor/include"
cp "$here/dwarf/package.blood" "$here/dwarf/main.blood" "$here/dwarf/shim.c" "$here/dwarf/shim.h" "$dest/"
cp "$prefix/include/"*.h "$dest/vendor/include/"
cp -L "$prefix/lib/libdwarf.so" "$dest/vendor/lib/"
# The library is found at run time through LD_LIBRARY_PATH: Blood allows no relative rpath on Linux.
(cd "$dest" && blood build --release "$@" -o "$dest/s7dw")
cp -L "$prefix/lib/libdwarf.so.2" "$dest/vendor/lib/"
