# Comparison and cross-building tools

Tools that Syringe's tests stand on: a pinned Ghidra to compare with, builds for three targets,
and first numbers for what Ghidra does on stripped programs.

## Run it

    ./check.sh --quick    # under two minutes once everything is downloaded
    ./check.sh            # everything, about half an hour

Needs: x86-64 Linux, Python 3.12, podman (rootless), Wine, about 3 GB of disk. The first run
downloads Ghidra and its JDK (`deps.json`) and the sample programs (`corpus.json`), and builds
the tool image from `images.json`.
Temporary files go under `$TMPDIR`.

## What is here

| File | Does |
|---|---|
| `ghidra.py PROGRAM -o OUT.json` | Ghidra without a window on an ELF or PE program |
| `ghidra/Export.java` | What it writes: functions, instructions, switch targets, prototypes, decompiled C |
| `repeat.py PROGRAM...` | Runs Ghidra several times and shows where the results differ |
| `cross.py [FILE.c \| --check]` | Builds one C program for x86-64, ARM64 and Windows, runs all, compares |
| `build.py OUTDIR` | Builds the programs of `corpus.json`, stripped, with the truth beside them |
| `truth.py` | The truth: symbol table and DWARF (pyelftools), instruction boundaries (binutils) |
| `baseline.py` | Builds, runs Ghidra, scores, compares with `baseline.json` |
| `flags.py` | Checks that the baseline does not hang on our compiler flags |
| `selftest.py` | Plants faults and fails if one is not noticed |
| `fetch.py` | Downloads and checks the pins |

## Ghidra runs

Each run gets a new folder for the project, home, settings, caches and temporary files, and
deletes it. Limits: one CPU core for analysis, 2 GB Java heap, 6 GB for all processes together
(watched from outside), 900 s for analysis, 60 s to decompile one function, 1500 s in all.
A decompiler process over 2 GB is killed: the function it was on fails, and the
kill is counted. The settings, the versions and Ghidra's analyzer options are written into every result.
Addresses in the output are the file's own, not Ghidra's load addresses.

Ghidra 12.2 needs Java 25, so a JDK is pinned too.

`--prototypes FILE` gives Ghidra known prototypes after its analysis, for comparisons of the
decompiled C that should not turn on guessed signatures. It creates a function where Ghidra had
none, so results in this mode say nothing about finding functions. Thunks are left alone. The
file is the `prototypes` object of a `*.truth.json`.

## Comparing results

Ghidra is not fully repeatable, even with one analysis CPU and the same file. In two full runs of
156 measurements, 4 differed: the text of the C (casts, variable types and numbering), and in
repeated runs of one of them also which addresses belong to a function. Fixing Java's identity
hash codes reduced it but did not end it. So:

- **Must be the same:** functions found and their names, noreturn and prototypes, whether each was
  decompiled and its error, instructions, switch targets, and every count in the score.
- **Reported, not a failure:** differences in the C text and in function ranges.

A comparison that runs Ghidra's C (does it compile, does it behave) should therefore run it
several times, or keep one output and reuse it, and say which it did.

`settings` and `run` (time and memory) are not compared. The decompile limit is wall-clock time,
so on a loaded machine a slow function can fail that otherwise passes. That shows as an `error`
of `timed out` and counts as a difference.

## What cannot be covered here

- Microsoft's compiler, and so the code shapes of most real Windows programs, its exception
  handling and its PDB files. MinGW-w64 is not a stand-in.
- Real Windows. Wine is another implementation.
- Real ARM64 hardware. QEMU does not show weak memory ordering, and is no authority on
  instruction behaviour.

## Programs measured

`corpus.json` lists them with their licences and pins them. Unlike the tools, they stay at one
version on purpose, so that results of different days can be compared. Their sources and builds
are downloaded and made on demand and are not part of this repository. Some are GPL-2.0
(the command-line tools of lz4 and xxHash). They are programs anyone may look at, so they can
never serve as a held-back set.

## Results

Stored in `baseline.json`, from Ghidra 12.2 with default analyzers on 26 programs (x86-64 ELF,
stripped). "Found" and "false" compare with the symbol table and binutils.

| Build | Functions | Starts found | False starts | Instructions found | False | Decompiled without error |
|---|---|---|---|---|---|---|
| gcc -O0 | 6147 | 88.29% | 0 | 94.16% | 0 | 88.24% |
| gcc -O2 | 4184 | 54.13% | 79 | 94.34% | 0 | 54.09% |
| gcc -Os | 4499 | 62.73% | 0 | 96.05% | 0 | 62.68% |
| clang -O2 | 3993 | 50.94% | 0 | 95.82% | 0 | 50.91% |
| gcc -O2, no unwind tables | 4184 | 57.10% | 84 | 85.59% | 1 | 57.05% |
| gcc -O2, known prototypes | 4184 | | | 94.34% | 0 | 95.65% |

"Decompiled without error" is a share of the functions that really exist, so a function Ghidra
did not find counts against it. It says nothing about whether the C is correct.

Function recall is low because Ghidra, as it runs here, disassembles the code of many functions
that nothing calls directly but makes no function there. Five of the programs are libraries with
an empty `main`, which makes this worse: 37% found at -O2 for them, 65% for the other 21. Compare
with the second number, not with the sum. In Ghidra 12.2 the unwind tables do not create functions
either: its analyzer for them only disassembles.

The flags are not the reason. `flags.py` builds some of the programs the way many distributions do
(`-fcf-protection=full`) and at fixed addresses. On six programs at -O2 (1,448 functions) Ghidra
found 65.8% with plain flags, 66.0% with entry markers, and 65.5% at fixed addresses. These
are results for this corpus and these build settings, not a general statement about Ghidra.
