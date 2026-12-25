#!/bin/sh
# check.sh [--quick]: fetch, build and test both libraries. Exit 0 only if everything
# passes and every planted fault is caught. --quick takes under two minutes once the
# downloads are there; the full run adds bigger inputs, every sanitizer build, the C
# comparisons, cold build times and a count of the disk flushes.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
quick=0
case ${1-} in
--quick) quick=1 ;;
'') ;;
*) echo "usage: check.sh [--quick]" >&2; exit 2 ;;
esac
. "$here/../../.tools/env.sh"
out=${here:?}/out
# Blood refuses a cache inside the checkout, so the one env.sh names is used, unless
# SYRINGE_CHECK_CACHE names another (an empty one gives the time from nothing).
if [ -n "${SYRINGE_CHECK_CACHE-}" ]; then export BLOOD_CACHE_DIR="$SYRINGE_CHECK_CACHE"; fi
rm -rf "${out:?}/work" "${out:?}/bin" "${out:?}/pkg"
mkdir -p "$out/work" "$out/bin"
started=$(date +%s)
step() { printf '\n== %s (at %ss)\n' "$*" "$(($(date +%s) - started))"; }
fail() { echo "FAIL: $*"; exit 1; }
since() { echo "$(date +%s.%N) $1" | awk '{printf "%.1f", $1 - $2}'; }

step "dependencies"
python3 -I "$here/fetch.py" "$out/deps"
sh "$here/assemble.sh" zydis "$out/pkg/zx" "$out/deps"
sh "$here/assemble.sh" sqlite "$out/pkg/sx" "$out/deps"

# build NAME FLAGS...: start both programs, bin/zx.NAME and bin/sx.NAME, in the background
jobs=
build() {
    name=$1
    shift
    for p in zx sx; do
        (
            t0=$(date +%s.%N)
            cd "$out/pkg/$p"
            blood build "$@" -o "$out/bin/$p.$name" >"$out/work/build.$p.$name" 2>&1 ||
                { cat "$out/work/build.$p.$name"; echo "FAIL: build $p $name"; exit 1; }
            echo "built $p $name in $(since "$t0")s"
        ) &
        jobs="$jobs $!"
    done
}
# Two builds of one package cannot run at once: the second takes the store from the first.
finish() {
    for j in $jobs; do wait "$j" || fail "a build failed"; done
    jobs=
}

step "builds"
if [ $quick = 1 ]; then
    # SQLite under a sanitizer takes too long to build for the quick run.
    kinds="release asan"
    build release --release
    finish
    (cd "$out/pkg/zx" && blood build --release --asan -o "$out/bin/zx.asan") >"$out/work/build.log" 2>&1 ||
        { cat "$out/work/build.log"; fail "build zx asan"; }
else
    kinds="release dev asan ubsan devasan"
    build release --release
    finish
    build dev --dev
    finish
    build asan --release --asan
    finish
    build ubsan --release --ubsan
    finish
    build devasan --dev --asan
    finish
fi

# Real programs found on this machine.
programs=
for f in /usr/bin/bash /usr/lib/libc.so.6 /usr/lib/x86_64-linux-gnu/libc.so.6 /usr/bin/git \
    /usr/lib/libcrypto.so.3 /usr/lib/libsqlite3.so.0 /usr/lib/libpython3.14.so.1.0 \
    /usr/lib/libavcodec.so.60 "$(command -v blood)"; do
    if [ -f "$f" ]; then programs="$programs $f"; fi
done
if [ $quick = 1 ]; then
    set -- $programs
    programs="$1 $2"
    hostile=20000 elf=300 kills=10 damage=60 bench=200 passes=1
else
    hostile=500000 elf=3000 kills=300 damage=1000 bench=3000 passes=5
fi
[ "$(echo $programs | wc -w)" -ge 2 ] || fail "fewer than two real programs found"

# Each build runs the same tests; the lines with results must be identical.
for k in $kinds; do
    step "tests: $k build"
    zx=$out/bin/zx.$k sx=$out/bin/sx.$k w=$out/work/$k
    mkdir -p "$w/db" "$w/damaged"
    n=$passes
    [ $k = release ] || n=1
    # quick: the sanitized build reads one program only
    "$zx" fields
    "$zx" known "$here/zydis/known.txt"
    set -- $programs
    if [ $quick = 1 ] && [ $k != release ]; then set -- "$1"; fi
    "$zx" code $n "$@" >"$w/code" || { cat "$w/code"; fail "decode $k"; }
    cat "$w/code"
    "$zx" hostile 1 $hostile /usr/bin/bash $elf
    sed -E 's/ (single|batch)_ns=[0-9]+//g' "$w/code" >"$w/code.same"
    head -n "$#" "$out/work/release/code.same" | cmp -s - "$w/code.same" || fail "$k and release disagree"
    [ -x "$sx" ] || continue
    "$sx" fields
    "$sx" basic "$w/db"
    "$sx" sample "$w/db/sample.db" 60
    "$sx" damage "$w/db/sample.db" "$w/damaged" 1 $damage
done
echo "all builds agree on every decoded record"

step "lengths against objdump"
python3 -I "$here/objdump_compare.py" "$out/bin/zx.release" "$out/work" $programs

step "killed writers"
python3 -I "$here/kill.py" "$out/bin/sx.release" "$out/work/kill" $kills 1
# the log a killed writer leaves behind is damaged too
[ -s "$out/work/kill/kept.db-wal" ] || fail "no killed writer left a log to damage"
mkdir -p "$out/work/damaged-log"
sxd=$out/bin/sx.asan
[ $quick = 0 ] || sxd=$out/bin/sx.release
"$sxd" damage "$out/work/kill/kept.db" "$out/work/damaged-log" 2 $damage

step "transactions per second, full durability"
"$out/bin/sx.release" bench "$out/work/bench.db" $bench
df -P "$out/work" | tail -1 | awk '{print "disk: " $1}'

if [ $quick = 0 ]; then
    step "plain C programs doing the same"
    cc() { "$BLOOD_CC" -O3 -march=x86-64-v3 -Wall -Wextra -Wno-unused-command-line-argument "$@"; }
    zydis_c="zx.c vendor/zydis/src/Decoder.c vendor/zydis/src/DecoderData.c
        vendor/zydis/src/Mnemonic.c vendor/zydis/src/Register.c vendor/zydis/src/SharedData.c
        vendor/zydis/src/Utils.c -I. -Ivendor/zydis/include -Ivendor/zydis/src
        -Ivendor/zycore/include -DZYDIS_STATIC_BUILD -DZYCORE_STATIC_BUILD"
    (cd "$out/pkg/zx" && cc "$here/c/cdecode.c" $zydis_c -o "$out/bin/cdecode")
    for f in $programs; do
        "$out/bin/zx.release" text "$f" "$out/work/text"
        "$out/bin/cdecode" bench $passes 0 "$out/work/text" >"$out/work/c.line" || fail "cdecode"
        sed "s|$out/work/text|$f|" "$out/work/c.line"
        # same instructions and same checksum as the Blood program
        c=$(grep -o 'insns=[0-9]* undecodable=[0-9]* sum=[0-9]*' "$out/work/c.line")
        grep -F "code $f " "$out/work/release/code" | sed 's/hash=[0-9]* //' | grep -qF "$c" ||
            fail "the C program and the Blood program disagree on $f"
    done
    cc "$here/c/csql.c" "$out/deps/sqlite/sqlite3.c" -I"$out/deps/sqlite" -DSQLITE_THREADSAFE=1 \
        -DSQLITE_OMIT_LOAD_EXTENSION -DSQLITE_OMIT_DEPRECATED -DSQLITE_DQS=0 \
        -DSQLITE_TRUSTED_SCHEMA=0 \
        -DHAVE_USLEEP=1 -DHAVE_FDATASYNC=1 -o "$out/bin/csql"
    for i in 1 2 3; do
        "$out/bin/sx.release" bench "$out/work/b$i.db" $bench | sed 's/^/blood /'
        "$out/bin/csql" "$out/work/c$i.db" $bench | sed 's/^/c     /'
    done

    step "hostile input with every buffer at its exact size, under both sanitizers"
    for s in address undefined; do
        (cd "$out/pkg/zx" && "$BLOOD_CC" -O1 -g -fsanitize=$s -fno-sanitize-recover=all \
            -Wno-unused-command-line-argument "$here/c/cdecode.c" $zydis_c -o "$out/bin/cdecode.$s")
        "$out/bin/cdecode.$s" hostile 1 1000000
    done

    step "disk flushes really happen"
    if command -v strace >/dev/null; then
        strace -f -c -e trace=fsync,fdatasync -o "$out/work/strace" \
            "$out/bin/sx.release" bench "$out/work/s.db" 500
        cat "$out/work/strace"
        flushes=$(awk '$NF == "fdatasync" || $NF == "fsync" {n += $4} END {print n + 0}' "$out/work/strace")
        echo "flushes=$flushes for 500 transactions"
        [ "$flushes" -ge 500 ] || fail "fewer flushes than transactions"
    else
        echo "NOT RUN: strace is missing"
    fi

    step "cold build times"
    for mode in release dev; do
        for p in zx sx; do
            cold=$(mktemp -d)
            t0=$(date +%s.%N)
            (cd "$out/pkg/$p" && BLOOD_CACHE_DIR="$cold" blood build --$mode -o "$out/work/cold.bin") >/dev/null
            echo "cold $p $mode $(since "$t0")s, load$(uptime | sed 's/.*load average//')"
            rm -rf "${cold:?}"
        done
    done
fi

step "wrong bindings that nothing reports"
for mode in dev release; do
    rm -rf "${out:?}/work/silentpkg"
    cp -r "$here/silent" "$out/work/silentpkg"
    (cd "$out/work/silentpkg" && blood build --$mode -o "$out/bin/silent") >"$out/work/build.log" 2>&1 ||
        { cat "$out/work/build.log"; fail "a wrong binding was refused: update the README"; }
    echo "-- $mode build: built without any diagnostic"
    "$out/bin/silent"
    "$out/bin/silent" crash || echo "value for pointer: the process died, exit $?"
done

step "planted faults"
# The faults are built where the sound packages were, so that the unchanged C objects
# come from the cache.
only=
[ $quick = 0 ] || only=--quick
python3 -I "$here/faults.py" "$here" "$out/deps" "$out/work/faults" "$out/pkg" $only
sh "$here/assemble.sh" zydis "$out/pkg/zx" "$out/deps"
sh "$here/assemble.sh" sqlite "$out/pkg/sx" "$out/deps"

step "PASS"
