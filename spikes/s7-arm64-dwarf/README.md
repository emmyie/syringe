# exarmo and libdwarf from Blood

Two libraries a decompiler written in Blood could use:

- **exarmo** (Apache-2.0): decodes ARM64 instructions.
- **libdwarf** (LGPL-2.1, built as a shared library): reads debug information.

Each is called through a small C shim that hands Blood flat records (`arm/shim.h`,
`dwarf/shim.h`). This folder checks whether what comes out is right.

## Run it

    ./check.sh --quick    # about two minutes once built, a few more the first time
    ./check.sh            # everything, including all 2^32 instruction words; about 15 minutes

Needs `blood` 0.0.23, `cargo`, `cmake`, `gcc`, `zstd`, `readelf`, `python3` 3.11 or newer and
`podman` (no root). Downloads are pinned by hash in `deps.json` and `corpus.json` and land in
`out/`, several GB with the build output. The first run also builds exarmo, libdwarf and the
test programs. Debian removes superseded package files from its mirrors; if a download is gone,
point `S7_MIRROR` at a folder that has it (files are named as in `out/dl`).

## Pass mark

exarmo:
- on at least a million real ARM64 instructions, no difference from LLVM that speaks against
  exarmo is left unexplained (Arm's published instruction data decides);
- the flat record holds enough to print exarmo's own text for every word compared;
- every instruction Arm lists is accepted for at least one sample word;
- no internal failure on any 32-bit word (full run).

libdwarf:
- every test program gives the same functions, ranges, variables, locations, types and line
  table as `llvm-dwarfdump`, apart from the file names libdwarf cannot give for GCC's split
  units (see below);
- damaged files never crash it, hang it or set off AddressSanitizer or UBSan.

Both: record layouts are checked at compile time and at run time, and each planted fault (swapped
struct fields in C and in Blood, a changed operand, a shortened address range) is caught.

## What is compared

- Real code: the code sections of nine Debian ARM64 packages, 9.8 million instructions, about a
  million distinct words. Also random words, and samples of each of the 4485 instructions in
  Arm's 2026-12 data. LLVM 23 is the reference, GNU objdump a third opinion.
- Debug information: GCC 14 and Clang 23, x86-64 and ARM64, DWARF 4 and 5, `-O0` and `-O2`,
  split (`.dwo`, `.dwp`), zlib and zstd compressed sections, and Debian's debug files for bash.

What the debug information comparison does not check:
- only functions, inlined calls, parameters, variables, members, enumerators, structs, unions,
  classes, enums and typedefs are compared, and a type is followed only up to the first named one;
- the operand of `DW_OP_convert` is compared as zero or not zero;
- expressions `llvm-dwarfdump` cannot decode are cut off where it stops;
- `llvm-dwarfdump` cannot resolve ranges or file names in a `.dwo`, so those come from the same
  program built without splitting;
- damaged files are checked for survival, not for what is read from them.

## Result

Both pass. What a user of these has to know:

exarmo
- Real code: no errors. One wrong name found outside real code: a system register
  (`trcseqevr3`) that Arm does not define.
- Some register lists of four come back as two ends only; the shim fills them in.
- It does not say which operands an instruction reads or writes.

libdwarf 2.3.4 (the shim works round the first four)
- A `.dwp` unit found by its signature cannot resolve addresses; the shim walks the units.
- Range offsets in Clang's split units are not applied to the unit's base address.
- A damaged split unit can make the list of units repeat for ever; the shim checks it advances.
- A damaged file can make a tree walk loop; the shim bounds it by the unit's size.
- The file table of GCC's split units (`.debug_line.dwo`) is not read, so those declarations
  have a line number and no file name.
- Files processed by `dwz` point into a second file. That is not read; the shim reports it.

Not tested: DWARF 4 type units (`-fdebug-types-section`), DWARF 2 and 3, Mach-O and PE files,
64-bit DWARF, big-endian programs.
