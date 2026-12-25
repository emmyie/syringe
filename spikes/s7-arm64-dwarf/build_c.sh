#!/bin/sh
# Build a C test program against the shim and exarmo. Usage: build_c.sh OUTPUT SOURCE [C flags]
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$1 src=$2
shift 2
"${CC:-gcc}" -g -O2 -Wall -Wextra -Wno-unused-parameter -Werror "$@" -I"$here/arm" \
    -I"$here/out/src/exarmo/aarch64-capi/include" -o "$out" "$here/arm/$src" "$here/arm/shim.c" \
    "$here/out/exarmo-target/release/libexarmo_aarch64_capi.a" -lgcc_s -lutil -lrt -lpthread -lm -ldl
