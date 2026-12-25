#!/bin/sh
# libdwarf (LGPL-2.1) as a shared library of its own. Usage: build_libdwarf.sh PREFIX [C flags]
set -eu
here=$(cd "$(dirname "$0")" && pwd)
prefix=$1
shift
cmake -S "$here/out/src/libdwarf" -B "$prefix/build" -DCMAKE_BUILD_TYPE=RelWithDebInfo -DCMAKE_INSTALL_PREFIX="$prefix" \
    -DCMAKE_INSTALL_LIBDIR=lib -DBUILD_SHARED=ON -DBUILD_NON_SHARED=OFF -DBUILD_DWARFDUMP=OFF -DBUILD_DWARFEXAMPLE=OFF \
    ${1:+-DCMAKE_C_FLAGS="$*"} >"$prefix.log" 2>&1
cmake --build "$prefix/build" -j 4 >>"$prefix.log" 2>&1
cmake --install "$prefix/build" >>"$prefix.log" 2>&1
