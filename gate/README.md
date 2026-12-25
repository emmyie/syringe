# The judge

This decides whether a stage of Syringe has passed. It is written in Python with the standard library only, and not in Blood, so that it does not depend on the compiler it judges. There is no engine yet: everything here has been tried against fake engines.

It needs Python 3.12 or newer, GCC, binutils, bubblewrap, Clang 19 or newer with its AArch64 code generator, `lld`, and its sanitizer and coverage runtimes (`SYRINGE_CLANG` picks one), and `tools/setup.py` to have run. It also needs `qemu-aarch64`, a static build pinned by hash in `deps.json`: `gate/fetch.py` downloads it once into `gate/out/`, and `check.sh` does that first. Nothing is installed system-wide, and no ARM64 system files are needed.

## Commands

```sh
gate/check.sh --quick                                  # does the judge still judge? under two minutes
gate/check.sh                                          # everything, plus a sweep over new programs: 25 minutes
python3 gate/fetch.py                                  # get the pinned emulator (check.sh does it too)
python3 gate/run.py run GATE.json --engine ENGINE.json # run a gate
python3 gate/run.py status GATE.json                   # what is the last result worth today?
python3 gate/run.py bars GATE.json                     # the hash of the gate's bars
python3 gate/run.py restore GATE.json                  # make the two copies of the gate's record whole
```

`run` exits 0 for a pass, 1 for a fail, 2 if the gate could not be judged, and 3 for a pass that is **not a gate result** (seed, ledger or decisions file chosen by hand; a gate or decisions file that Git does not track; any file of the judge that is not byte for byte what the commit holds, ignored files included, `gate/out/` and `gate/ledger/` excepted; a ledger that lacks lines its second copy has, or the other way round; or a repository that is shallow or borrows objects from another). Reports go to `gate/out/`.

The quick check leaves these to the full one: the fakes `warn`, `crash`, `omit`, `wrong_warned` and `byname_old`, the broken judges `forgets_return`, `forgets_globals`, `deaf_to_calls`, `always_wrong` and `dull_inputs`, the whole runs about moved bars, the hand-written mistakes and the whole runs in a scratch repository.

## What a run does

`run.py run` first copies the judge's files to a private folder and works from there, so a file that is changed while it runs, even one that is changed back before the end, is not what judges. A run started any other way is not official. Git is asked with its variables cleared, without the user's and the machine's configuration, and with replace refs and grafts off.

1. Draws a random number (the salt), writes it to the ledger, and makes C programs from a seed of the commit id and that number, so the programs of a run cannot be known or tried beforehand. It compiles them with GCC and Clang, in the variants the gate names: plain, renamed, stripped, reordered, rebased, position-independent.
2. Takes the truth (function ranges, parameters, variables, types, lines) from the symbol table and debug info, before stripping. That truth is silent or approximate about variables optimised away, inlined code and line numbers; `judge/truth.py` lists the limits.
3. Looks for inputs that reach something new: one build of each program reports the edges it takes and the values it compares, and inputs are drawn and varied until up to 128 per function are kept (`runtime/guide.c`). This is done on the original alone, before any engine is asked. A run of 2048 inputs starts with the kept ones and changed copies of them (at most 256 together); the rest are drawn.
4. Proves the programs themselves: the same behaviour in every build, on x86-64 and on ARM64, and under AddressSanitizer and UndefinedBehaviorSanitizer, and measures how many of their branches the inputs reach.
5. Asks the engine, twice, in different orders.
6. For each answer: compiles the C, links it into the otherwise original program in place of the original function (whose machine code is overwritten), runs both on the same inputs, and compares the return value, all globals, the memory behind pointers with guard zones, and every outside call with its arguments, the globals and that memory at that moment. Then it does the same again **for ARM64**, built from the original source and the same answer, under the emulator. Every case that passes on x86-64 is checked there; nothing is sampled. Machine code copied out of the x86-64 program cannot run there, however the answer carries it. Plain `char` is signed on both. There the globals lie in another order and far apart (`judge/layout.py`): an answer that reaches one through the name of another is right only by the luck of the linker, and is wrong there. The original source is built with `-O3` there, so that it reads no argument that a Clang original never sets and an answer can only fill with anything.

   The answer is called less politely than the original: the bits of an argument register that hold nothing are filled with anything. Which those are depends on the compiler of the **original**. GCC's functions assume nothing above a parameter's width, so for a program that GCC built a parameter declared too wide is noticed. Clang's assume that the low 32 bits hold the widened value: `int f(int8_t a)` and `int f(int a)` can be the same bytes, so for a program that Clang built only the bits above 32 are filled, and a parameter declared as wide as `int` passes. (An answer that Clang compiles is called that way too, whoever built the original.) A parameter declared narrower is noticed in both cases when an input does not fit. A return type declared narrower than the original's is cut to its width, as a caller of the C would see it, also where the machine code is the same; a return type declared too wide cannot be noticed.

   A fourth of the drawn inputs are made of boundary values: the constants of the function and their neighbours, the edges of each width, and values drawn just before. What the outside functions hand back depends on their argument, the call and the input; all 32 bits vary, and one in four is a value code is likely to single out.

   Whatever goes wrong while an answer is read, compiled, linked or run is a result for that answer (did not build, or wrong). Only a fault of the judge or of an original program stops a run.

7. Plants faults and checks that each is caught.
8. Writes the report and a ledger line.

Every case is counted once, as one of: passed, wrong and silent, wrong and marked, refused, did not build, crashed, timed out, skipped, missing. The total comes from the programs that were made, never from what the engine answered. Nothing is retried.

## A gate file

See `gates/phase1.json`. Every key is required and unknown keys are refused; there are no defaults. The bars have limits of their own (`judge/gatefile.py`): at most 2% silently wrong, at most 10% wrong, at least half handled and passed, and so on. A gate is only accepted as passed if `bar-changes.md` has a line for its bars. It declares the input set, the judge's compilations of the answers, time and memory limits, groups of cases with their minimum count and shares, the floor for branch coverage, the planted faults and any exclusions (each with a reason and a date; excluded cases stay in the total).

Planted faults run in every gate:

* changes to a correct answer that are certain to change behaviour (return value, a global, the memory behind a pointer, a write past it, an extra call), each of which must be judged wrong while the unchanged answer passes;
* many one-token changes, of which a declared share must be noticed. Some of them change nothing, and some sit in code that no input reaches, so this share is the measured sensitivity of the gate and is well below 1;
* made-up results (refuse everything, all silently wrong, warnings everywhere, one result missing) that the bars of every group must turn down, so that a gate that checks nothing fails;
* optionally other engines with a bug planted by someone else, with the reasons the gate must then give.

A gate that failed officially cannot be passed by running it again on the same code with the same bars and judge: the ledger remembers. A run that was stopped before it had a result is made up for under the same salt, until a run with that salt finishes. The same code then gets the same programs, so rewording a commit brings no others; changed code gets programs that also depend on a fresh random number, because the ledger gives the old ones away. Two runs with one salt that stop at the same step (building, proving, first run, second run, planting) are recorded as a failure.

The ledger is kept twice: in `ledger/`, to be committed, and in the folder Git keeps to itself (`git rev-parse --git-common-dir`, under `gate-ledger/`), which `git stash`, `checkout` and `clean` leave alone. Lines in either copy count. While one holds a line that the other lacks, no run is official, and the message says to run `restore`; a fresh clone needs that once. What this does not stop: deleting both, or working in a second clone that never saw a run. Changing a byte of code gets past `failed before`, so `run` and `status` also print how many runs of this gate id are on record, how many failed and how many never finished.

A gate also fails on any engine crash or timeout, on a difference between the two runs, when variants of a program are judged differently, when the bars differ from those of earlier results, or were never decided on, in the decisions file (`bar-changes.md`), and when the installed Blood compiler is not the pinned one.

## Results go out of date

A result records the commit, every pin in every `deps.json`, the versions of the other tools, the judge's own hash and the bar hash. `status` says `passed` only while all of these are still the same. Ledger lines are in `ledger/`; commit them.

## Writing an engine adapter

An engine file:

```json
{"name": "mine", "argv": ["{spec_dir}/engine", "decompile", "{request}"], "read_only": ["{spec_dir}"]}
```

The engine reads the request (`{"protocol": 1, "program": "/in/NAME", "functions": ["0x401136"]}`) and prints:

```json
{"protocol": 1, "results": [
  {"address": "0x401136", "status": "ok", "name": "FUN_401136", "code": "...", "refs": {"DAT_404040": "0x404040"}, "warnings": []},
  {"address": "0x401180", "status": "refused", "reason": "unsupported instruction"}]}
```

`code` must define exactly the function `name`, in C that means the same on x86-64 and ARM64. It must compile without the errors that GCC 14 and Clang give by default: no call of an undeclared function, no pointer passed or assigned as a pointer of another type, no conversion between pointer and integer without a cast, no `return;` in a function that returns a value. Loops may be written as loops; the judge keeps the compilers from turning them into calls of `strlen`. It gets no system headers: the fixed-width types, their limits and `printf` macros and `memcpy`, `memmove`, `memset`, `memcmp` are provided, and `<stdint.h>`, `<stddef.h>`, `<stdbool.h>`, `<limits.h>`, `<inttypes.h>` and `<string.h>` may be named. No inline assembly, no pragmas, no raw string literals, only the attributes and builtins listed in `judge/compare.py`, and no executable code outside `.text`. Names that can be read from the program may be used as they are; every other name needs its address in `refs`. A non-empty `warnings` list marks an answer as doubtful; a comment in the code does not. Each warning needs at least one letter or digit, or the whole response is bad.

`{jobs}` in `argv` becomes the number of workers the engine may use.

## The walls around untrusted code

The engine, the compilation of its answers and the programs that contain them (also the emulator that runs the ARM64 ones) run under bubblewrap: no network, a read-only view of `/usr` and of what is listed, nothing of the home folder, one writable temporary folder, and limits on CPU time, memory, processes and file size. Without bubblewrap nothing runs.

What remains possible: reading anything world-readable under `/usr`; using any system call an ordinary program has (there is no seccomp filter, so a kernel bug is reachable); using up to the limits of CPU and memory, per process, so several processes together can use a multiple; and, for code compiled from an answer, tampering with the recording inside its own process by deliberate memory corruption. It does not have the original's results to forge, but it is not prevented from trying.

## What the judge cannot prove

**It cannot prove that an engine decompiles.** It proves that the C behaves like the original on the inputs tried. An x86 interpreter written in C, carrying the original bytes as data, behaves like the original on both processors; so does a translator from x86 to C or to something else that runs on both, and so does a copy of this generator that rebuilds the source. **A claim that a stage has passed also needs someone to read the engine's source and a sample of its output.** The ARM64 check only makes the cheap ways useless.

Also not seen:

* A difference that no tried input shows. Inputs are a sample, and do not reach every branch.
* Behaviour on inputs the driver never makes: pointer arguments are never null, and a global pointer only ever points into the first eight elements of an array.
* Anything that is not recorded: reads, stray writes that hit nothing watched and do not crash, timing, stack use, flags, `errno`.
* A return type declared wider than the original's, and for a program that Clang built a parameter declared wider, up to `int`.
* An engine that works on programs like these and not on others. These programs have no floating point, structs, unions, function pointers, recursion, threads or exceptions.
* Non-determinism that does not show in two runs.
* Unreadable output, or wrong names and types that do not change behaviour.
* Calls between functions of one program: only their effects are compared.
* Undefined behaviour in an answer that happens to give the right result in the compilations tried.
* An engine binary that was not built from the commit being judged. Its hash is recorded; nothing checks where it came from.
* Changes to the judge, a gate file, the decisions file or the ledger by someone who can write to the repository and commit, or to the folder Git keeps to itself. Hashes make committed changes visible to a reader; nothing on one shared machine prevents them.

## What came out

On one busy PC, 2026-12-25, 4 threads:

| Check | Result |
|---|---|
| `check.sh --quick` | 22 unit tests, the fast tests of `test_holes.py`, 14 of 14 end-to-end checks as expected: 94 s at load 3 |
| `check.sh` | passed in 22 minutes at load 4; in it 29 of 29 fake engines, broken judges and bar rules |
| sweep of 500 new programs | no disagreement between builds or with sanitizers, none of 400 correct answers turned down, 92% of branches reached, 216 s |
| hand-written mistakes, first set | 84 of 86 noticed |
| hand-written mistakes, second set | 86 of 89 noticed |
| one-token changes | 440 to 470 of 600 noticed with 2048 inputs, by seed and programs |

The first full sweep of this judge found a real compiler fault: GCC 14.2 at `-O3` splits a do-while loop wrongly and runs it ten times instead of once. The judge builds its `-O3` originals with `-fno-split-loops` (`judge/build.py`); `tests/data/gcc_split_loops.c` shows the fault.

No engine exists, so nothing here says anything about Syringe itself.

## Layout

| Path | What |
|---|---|
| `run.py` | the commands |
| `fetch.py`, `deps.json` | the pinned emulator |
| `judge/` | generator, builder, truth, comparison, adapter, sandbox, scoring, ledger, runner |
| `runtime/` | C code inside the test programs: inputs, recording, outside functions; `free/` is a small C library for the ARM64 builds |
| `gates/` | `phase1.json` and the self-test gates |
| `fakes/` | fake engines: one right, the others wrong in one way each |
| `tests/` | unit tests; `test_holes.py`, one test for every way the judge was fooled before; the self-check, the sweep, and the judge broken on purpose |
