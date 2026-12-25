#!/bin/sh
# Runs in the container. /llvm: the pinned LLVM; /src: these sources; /libdwarf: its sources and
# configured headers; /out: results. Builds each program for every compiler, processor and DWARF version.
set -eu
cd /out
jobs=4
cat > one.sh <<'ONE'
#!/bin/sh
# name compiler arch dwarf opt extra...
set -eu
name=$1 comp=$2 arch=$3 ver=$4 opt=$5
shift 5
dir=$name-$comp-$arch-dwarf$ver-$opt
mkdir -p "/out/$dir" && cd "/out/$dir"
case $comp-$arch in
    gcc-x86_64) cc=gcc cxx=g++ ;;
    gcc-arm64) cc=aarch64-linux-gnu-gcc cxx=aarch64-linux-gnu-g++ ;;
    clang-x86_64) cc="/llvm/bin/clang --target=x86_64-linux-gnu" ;;
    clang-arm64) cc="/llvm/bin/clang --target=aarch64-linux-gnu" ;;
esac
[ $comp = clang ] && cxx="$cc --driver-mode=g++"
# Two builds differ only in the 8-byte id that GCC gives each split C++ unit. Neither -frandom-seed
# nor a fixed memory layout changes that.
flags="-gdwarf-$ver -$opt -fdebug-prefix-map=/src=. -ffile-prefix-map=/libdwarf=libdwarf $*"
$cc $flags -c /src/types.c -o types.o
$cc $flags types.o -o types
$cxx $flags -std=c++17 -c /src/shapes.cpp -o shapes.o
$cxx $flags shapes.o -o shapes
ONE
cat > big.sh <<'ONE'
#!/bin/sh
# libdwarf itself as a real C program: name compiler arch dwarf
set -eu
comp=$2 arch=$3 ver=$4
dir=$1-$comp-$arch-dwarf$ver-O2
mkdir -p "/out/$dir" && cd "/out/$dir"
case $comp-$arch in
    gcc-x86_64) cc=gcc ;;
    gcc-arm64) cc=aarch64-linux-gnu-gcc ;;
    clang-x86_64) cc="/llvm/bin/clang --target=x86_64-linux-gnu" ;;
    clang-arm64) cc="/llvm/bin/clang --target=aarch64-linux-gnu" ;;
esac
shift 4
# zstd is left out: there is no arm64 copy of it here.
sed '/HAVE_ZSTD/d;/HAVE_ZLIB/d' /libdwarf/config.h > config.h
for f in /libdwarf/src/lib/libdwarf/*.c; do
    echo "$f"
done | xargs -P 1 -I{} sh -c '$0 -gdwarf-'$ver' -O2 -fPIC -w -DHAVE_CONFIG_H -I. -I/libdwarf/src/lib/libdwarf -ffile-prefix-map=/libdwarf=libdwarf -c {} -o $(basename {} .c).o' "$cc"
$cc -shared *.o -o libdwarf-fixture.so
rm -f *.o
ONE
chmod +x one.sh big.sh
{
    for comp in gcc clang; do for arch in x86_64 arm64; do for ver in 4 5; do
        for opt in O0 O2; do echo "./one.sh base $comp $arch $ver $opt"; done
        echo "./one.sh split $comp $arch $ver O2 -gsplit-dwarf"
        echo "./one.sh zlib $comp $arch $ver O2 -gz=zlib"
        echo "./big.sh big $comp $arch $ver"
    done; done; done
    # zstd-compressed sections need a linker that supports them.
    echo "./one.sh zstd clang x86_64 5 O2 -gz=zstd -fuse-ld=lld"
    echo "./one.sh zstd clang arm64 5 O2 -gz=zstd -fuse-ld=lld"
} > jobs
xargs -P $jobs -I{} sh -c '{} >log.$$ 2>&1 || { echo "FAILED: {}"; cat log.$$; exit 255; }; rm log.$$' < jobs
# Split units packed into one .dwp, and two programs sharing one dwz file.
for d in split-*; do
    for p in types shapes; do /llvm/bin/llvm-dwp -e $d/$p -o $d/$p.dwp 2>$d/$p.dwp.log || echo "dwp failed: $d/$p"; done
done
mkdir -p dwz && cp base-gcc-x86_64-dwarf5-O2/shapes dwz/a && cp base-gcc-x86_64-dwarf5-O0/shapes dwz/b
(cd dwz && dwz -m common a b) || echo "dwz failed"
rm -f one.sh big.sh jobs */*.o
# .dwo files are written beside the object file: keep them.
gcc --version | head -1; aarch64-linux-gnu-gcc --version | head -1; /llvm/bin/clang --version | head -1
