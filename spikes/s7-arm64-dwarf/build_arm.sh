#!/bin/sh
# Build exarmo and our Blood program with its C shim.
# Usage: build_arm.sh OUTDIR [C flags]     (flags reach the C shim, for planted faults)
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$here/out
dest=$1
shift
if [ ! -f "$out/exarmo-target/release/libexarmo_aarch64_capi.a" ]; then
    (cd "$out/src/exarmo" && RUSTUP_TOOLCHAIN=${RUSTUP_TOOLCHAIN:-stable} CARGO_TARGET_DIR="$out/exarmo-target" \
        cargo build --release --locked -j 4 -p exarmo-aarch64-capi)
fi
rm -rf "$dest"
mkdir -p "$dest/vendor/lib" "$dest/vendor/include"
cp "$here/arm/package.blood" "$here/arm/main.blood" "$here/arm/shim.c" "$here/arm/shim.h" "$dest/"
cp -r "$out/src/exarmo/aarch64-capi/include/exarmo" "$dest/vendor/include/"
cp "$out/exarmo-target/release/libexarmo_aarch64_capi.a" "$dest/vendor/lib/"
if [ $# -gt 0 ]; then
    flags=$(printf '"%s", ' "$@")
    sed -i "s|c_sources: \[\"shim.c\"\],|c_sources: [\"shim.c\"], c_flags: [${flags%, }],|" "$dest/package.blood"
fi
(cd "$dest" && blood build --release -o "$dest/s7arm")
