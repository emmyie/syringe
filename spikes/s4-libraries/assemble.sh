#!/bin/sh
# assemble.sh NAME OUT DEPS: copy one package and the sources it compiles into OUT.
# Blood only compiles C files that are inside the package, and refuses symbolic links.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
name=$1 out=$2 deps=$3
rm -rf "${out:?}"
mkdir -p "$out/vendor"
cp "$here/$name"/*.blood "$here/$name"/*.c "$here/$name"/*.h "$out/"
case $name in
zydis)
    mkdir -p "$out/vendor/zydis" "$out/vendor/zycore"
    cp -r "$deps/zydis/include" "$deps/zydis/src" "$out/vendor/zydis/"
    cp -r "$deps/zycore/include" "$out/vendor/zycore/"
    python3 -I "$here/zydis/gen_ops.py" "$deps/zydis/include/Zydis/Generated/EnumMnemonic.h" \
        "$here/zydis/ops.txt" "$out/opmap.inc"
    ;;
sqlite)
    mkdir -p "$out/vendor/sqlite"
    cp "$deps/sqlite/sqlite3.c" "$deps/sqlite/sqlite3.h" "$out/vendor/sqlite/"
    ;;
esac
