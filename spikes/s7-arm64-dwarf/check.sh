#!/bin/sh
# Spike S7: does exarmo (ARM64 decoder) and does libdwarf (debug information reader) work from Blood?
# Usage: check.sh [--quick]. Exits 0 only if the pass mark in README.md is met.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
cd "$here"
quick=
case "${1:-}" in
    --quick) quick=1 ;;
    "") ;;
    *) echo "usage: check.sh [--quick]" >&2; exit 2 ;;
esac
[ -f ../../.tools/env.sh ] && . ../../.tools/env.sh
for tool in blood cargo cmake gcc zstd python3 podman readelf; do
    command -v "$tool" >/dev/null || { echo "check: $tool is missing" >&2; exit 1; }
done
export PYTHONDONTWRITEBYTECODE=1
out=$here/out
step() { printf '\n== %s\n' "$*"; }
fail() { echo "check: FAIL: $*" >&2; exit 1; }

step "download, verify and unpack"
python3 fetch.py
export ASAN_SYMBOLIZER_PATH="$out/llvm/bin/llvm-symbolizer"

step "build"
./build_arm.sh "$out/arm" >"$out/build-arm.log" 2>&1 || fail "ARM64 build, see out/build-arm.log"
./build_dwarf.sh "$out/dw" >"$out/build-dw.log" 2>&1 || fail "libdwarf build, see out/build-dw.log"
./build_fixtures.sh >"$out/build-fixtures.log" 2>&1 || fail "test programs, see out/build-fixtures.log"
export LD_LIBRARY_PATH="$out/dw/vendor/lib"

step "record layout, C against Blood"
"$out/arm/s7arm" layout
"$out/dw/s7dw" layout

step "exarmo against LLVM: real code"
if [ $quick ]; then
    python3 compare.py real --limit 100000 --show 1
    step "exarmo against LLVM: random words, and samples of every listed instruction"
    python3 compare.py random --count 100000 --show 0
    python3 compare.py leaves --show 0
else
    python3 compare.py real --show 1
    step "exarmo against LLVM: random words, and samples of every listed instruction"
    python3 compare.py random --show 1
    python3 compare.py leaves --show 1
fi

step "exarmo: speed, one thread"
python3 -c 'import words; words.write(words.OUT / "stream.bin", words.stream(120000))'
"$out/arm/s7arm" bench "$out/stream.bin"

step "exarmo and the shim on odd input, under AddressSanitizer and UBSan"
CC="$out/llvm/bin/clang" ./build_c.sh "$out/damaged" damaged.c -fsanitize=address,undefined -fno-sanitize-recover=undefined
"$out/damaged"

step "libdwarf against llvm-dwarfdump"
python3 run_dw.py ${quick:+--quick}

step "libdwarf: damaged files"
python3 dwarf/damage.py --cases "$([ $quick ] && echo 100 || echo 2500)" --seconds 60
step "libdwarf: damaged files, under AddressSanitizer and UBSan"
[ -f "$out/libdwarf-asan/lib/libdwarf.so" ] || CC="$out/llvm/bin/clang" ./build_libdwarf.sh "$out/libdwarf-asan" \
    -fsanitize=address,undefined -fno-omit-frame-pointer -fno-sanitize-recover=undefined
"$out/llvm/bin/clang" -g -O1 -Wall -Wextra -Wno-unused-parameter -Werror -fsanitize=address,undefined \
    -fno-sanitize-recover=undefined -fno-omit-frame-pointer -I"$out/libdwarf-asan/include" -o "$out/dump-asan" \
    dwarf/dump.c dwarf/shim.c -L"$out/libdwarf-asan/lib" -ldwarf
python3 dwarf/damage.py --binary "$out/dump-asan" --lib "$out/libdwarf-asan/lib" --work "$out/damage-asan" \
    --cases "$([ $quick ] && echo 50 || echo 2500)" --seconds 60

step "libdwarf: speed and memory"
python3 measure.py

step "planted faults: each one must be caught"
p=$out/plant
rm -rf "$p"
mkdir -p "$p"
# caught NAME PATTERN COMMAND...: the command must fail, and say why.
caught() {
    name=$1 why=$2
    shift 2
    if "$@" >"$p/$name.log" 2>&1; then fail "the planted fault '$name' was not caught"; fi
    grep -q -- "$why" "$p/$name.log" || fail "'$name' failed for another reason, see out/plant/$name.log"
    echo "caught: $name"
}
# copy DIR FILE FROM TO: a copy of the sources with one line changed, which must have been there.
change() {
    grep -q -- "$3" "$1/$2" || fail "plant: '$3' is not in $2"
    sed -i "s/$3/$4/" "$1/$2"
}

cp arm/shim.h arm/shim.c "$p/"
change "$p" shim.h "reg_class, reg_num;" "reg_num, reg_class;"
caught c-field-order-arm "static assertion" gcc -c -I"$out/src/exarmo/aarch64-capi/include" -I"$p" -o "$p/a.o" "$p/shim.c"
rm "$p/shim.h" "$p/shim.c"
cp dwarf/shim.h dwarf/shim.c "$p/"
change "$p" shim.h "uint32_t kind, tag," "uint32_t tag, kind,"
caught c-field-order-dwarf "static assertion" gcc -c -I"$out/libdwarf/include" -I"$p" -o "$p/d.o" "$p/shim.c"

cp -r "$out/dw" "$p/blood-order"
change "$p/blood-order" main.blood "kind: u32, tag: u32," "tag: u32, kind: u32,"
(cd "$p/blood-order" && blood build --release -o "$p/blood-order/s7dw" >"$p/blood-order.build" 2>&1) || fail "plant build"
caught blood-field-order "layout WRONG" "$p/blood-order/s7dw" layout

cp -r "$out/arm" "$p/operand"
sed -i '1i #define S7_PLANT_OPERAND 1' "$p/operand/shim.c"
(cd "$p/operand" && blood build --release -o "$p/operand/s7arm" >"$p/operand.build" 2>&1) || fail "plant build"
caught decoder-operand "compare: FAIL" python3 compare.py real --limit 100000 --binary "$p/operand/s7arm"

cp -r "$out/dw" "$p/range"
sed -i '1i #define S7_PLANT_RANGE 1' "$p/range/shim.c"
(cd "$p/range" && blood build --release -o "$p/range/s7dw" >"$p/range.build" 2>&1) || fail "plant build"
caught debug-range "DIFFERS" python3 run_dw.py --only base-gcc-x86_64-dwarf5-O2 --binary "$p/range/s7dw" --show 0

if [ ! $quick ]; then
    step "exarmo: all 2^32 words through the shim"
    ./build_c.sh "$out/sweep" sweep.c
    "$out/sweep"
    step "Blood's own sanitizers on the ARM64 program"
    head -c 40000 "$out/stream.bin" >"$out/short.bin"
    "$out/arm/s7arm" dump "$out/short.bin" >"$out/dump-release.txt"
    for san in asan ubsan; do
        (cd "$out/arm" && blood build "--$san" -o "$out/s7arm-$san" >"$out/build-$san.log" 2>&1) || fail "$san build"
        "$out/s7arm-$san" layout
        "$out/s7arm-$san" dump "$out/short.bin" | cmp - "$out/dump-release.txt" || fail "$san output differs"
        # beside s7dw, so that it finds the same libdwarf
        (cd "$out/dw" && blood build "--$san" -o "$out/dw/s7dw-$san" >"$out/build-dw-$san.log" 2>&1) || fail "$san build"
        python3 run_dw.py --quick --binary "$out/dw/s7dw-$san"
    done
fi

printf '\ncheck: PASS (%s)\n' "$([ $quick ] && echo quick || echo full)"
