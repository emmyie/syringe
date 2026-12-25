# The judge

This decides whether a stage of Syringe has passed. It is written in Python with the standard library only, and not in Blood, so that it does not depend on the compiler it judges. There is no engine yet: everything here has been tried against fake engines.

It needs Python 3.12 or newer, GCC, binutils, bubblewrap, Clang 19 or newer with its sanitizer and coverage runtimes (`SYRINGE_CLANG` picks one), and `tools/setup.py` to have run.

## Commands

```sh
gate/check.sh --quick                                  # does the judge still judge? under two minutes
gate/check.sh                                          # the same, larger, plus a sweep over new programs: 20 minutes
python3 gate/run.py run GATE.json --engine ENGINE.json # run a gate
python3 gate/run.py status GATE.json                   # what is the last result worth today?
python3 gate/run.py bars GATE.json                     # the hash of the gate's bars
```

`run` exits 0 for a pass, 1 for a fail, 2 if the gate could not be judged, and 3 for a pass that is **not a gate result** (seed, ledger or decisions file chosen by hand, or uncommitted files). Reports go to `gate/out/`.

## What a run does

1. Makes C programs from a seed derived from the commit id and compiles them with GCC and Clang, in the variants the gate names: plain, renamed, stripped, reordered, rebased, position-independent.
2. Takes the truth (function ranges, parameters, variables, types, lines) from the symbol table and debug info, before stripping. That truth is silent or approximate about variables optimised away, inlined code and line numbers; `judge/truth.py` lists the limits.
3. Proves the programs themselves: the same behaviour in every build and under AddressSanitizer and UndefinedBehaviorSanitizer, and measures how many of their branches the inputs reach.
4. Asks the engine, twice, in different orders.
5. For each answer: compiles the C, links it into the otherwise original program in place of the original function (whose machine code is overwritten), runs both on the same inputs, and compares the return value, all globals, the memory behind pointers with guard zones, and every outside call with its arguments and the globals at that moment.
6. Plants faults and checks that each is caught.
7. Writes the report and a ledger line.

Every case is counted once, as one of: passed, wrong and silent, wrong and marked, refused, did not build, crashed, timed out, skipped, missing. The total comes from the programs that were made, never from what the engine answered. Nothing is retried.

## A gate file

See `gates/phase1.json`. Every key is required and unknown keys are refused; there are no defaults. It declares the input set, the judge's compilations of the answers, time and memory limits, groups of cases with their minimum count and shares, the floor for branch coverage, the planted faults and any exclusions (each with a reason and a date; excluded cases stay in the total).

Planted faults run in every gate:

* changes to a correct answer that are certain to change behaviour (return value, a global, the memory behind a pointer, a write past it, an extra call), each of which must be judged wrong while the unchanged answer passes;
* many one-token changes, of which a declared share must be noticed. Some of them change nothing, and some sit in code that no input reaches, so this share is the measured sensitivity of the gate and is well below 1;
* made-up results (refuse everything, all silently wrong, warnings everywhere, one result missing) that the bars of every group must turn down, so that a gate that checks nothing fails;
* optionally other engines with a bug planted by someone else, with the reasons the gate must then give.

A gate that failed officially cannot be passed by running it again on the same code with the same bars and judge: the ledger remembers. A gate also fails on any engine crash or timeout, on a difference between the two runs, when variants of a program are judged differently, when the bars differ from those of earlier results without a line in the decisions file (`bar-changes.md`), and when the installed Blood compiler is not the pinned one.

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

`code` must define exactly the function `name`. It gets no system headers (the fixed-width types and `memcpy`, `memmove`, `memset`, `memcmp` are provided), no inline assembly and no pragmas. Names that can be read from the program may be used as they are; every other name needs its address in `refs`. A non-empty `warnings` list marks an answer as doubtful; a comment in the code does not.

`{jobs}` in `argv` becomes the number of workers the engine may use.

## The walls around untrusted code

The engine, the compilation of its answers and the programs that contain them run under bubblewrap: no network, a read-only view of `/usr` and of what is listed, nothing of the home folder, one writable temporary folder, and limits on CPU time, memory, processes and file size. Without bubblewrap nothing runs.

What remains possible: reading anything world-readable under `/usr`; using any system call an ordinary program has (there is no seccomp filter, so a kernel bug is reachable); using up to the limits of CPU and memory, per process, so several processes together can use a multiple; and, for code compiled from an answer, tampering with the recording inside its own process by deliberate memory corruption. It does not have the original's results to forge, but it is not prevented from trying.

## What the judge cannot detect

* A difference that no tried input shows. Inputs are a sample. In the self-test programs they reach 70 to 85% of branches.
* Anything that is not recorded: reads, stray writes that hit nothing watched and do not crash, timing, stack use, flags, `errno`.
* A dishonest engine that stays inside the rules, for example one that carries a copy of this generator and rebuilds the source, or an interpreter of the original instructions written in C.
* An engine that works on programs like these and not on others. These programs have no floating point, structs, unions, function pointers, recursion, threads or exceptions.
* Non-determinism that does not show in two runs.
* Unreadable output, or wrong names and types that do not change behaviour.
* Calls between functions of one program: only their effects are compared.
* Undefined behaviour in an answer that happens to give the right result in the compilations tried.
* An engine binary that was not built from the commit being judged. Its hash is recorded; nothing checks where it came from.
* Changes to the judge, a gate file, the decisions file or the ledger by someone who can write to the repository. Hashes make them visible to a reader; nothing on one shared machine prevents them.

## What came out

On one busy PC (load 23 to 35), 2026-12-25:

| Check | Result |
|---|---|
| `check.sh --quick` | 19 unit tests, 23 of 23 end-to-end checks as expected, 112 s |
| `check.sh` | 19 unit tests, 28 of 28 as expected (1001 s); sweep of 500 new programs: no disagreement between builds or with sanitizers, none of 400 correct answers turned down (205 s) |
| the right-answer engine on `gates/selftest.json` | 304 of 304 passed; certain planted faults 40 of 40; one-token changes 51 of 80; 83.6% of branches reached |

No engine exists, so nothing here says anything about Syringe itself.

## Layout

| Path | What |
|---|---|
| `run.py` | the commands |
| `judge/` | generator, builder, truth, comparison, adapter, sandbox, scoring, ledger, runner |
| `runtime/` | C code inside the test programs: inputs, recording, outside functions |
| `gates/` | `phase1.json` and the self-test gates |
| `fakes/` | fake engines: one right, the others wrong in one way each |
| `tests/` | unit tests, the self-check, the sweep, and the judge broken on purpose |
