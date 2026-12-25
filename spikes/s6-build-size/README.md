# How much does building Blood cost as a program grows?

`gen.py` writes a program shaped like a decompiler: enums with many variants and
large matches, structs, lists and maps of its own types, generics, services,
constant tables, calls across modules and unit tests. All of it is reachable from
`main`. `measure.py` times `blood check`, `build --dev`, `build --release` and
`test` on it and adds up the resident memory of every process they start.

    ./check.sh                  the whole table (30 to 60 minutes)
    ./check.sh --quick          a small version, and checks that the alarm works
    ./check.sh --limit-gb 0.5   with the alarm moved down, this must fail

It needs Linux, Python 3 and Blood. Results also go to `out/`. A run above 10 GB
is stopped. The alarm is 8 GB.

## Results

Blood 0.0.23, x86-64 (AMD Zen 4, 16 threads, 30 GB), 8 compiler workers, on a
machine that was busy with other work, so times are rough.

One package, clean builds:

| lines | `check` | debug | release | `test` |
|---|---|---|---|---|
| 101,000 | 1.5 s, 0.5 GB | 6.5 s, 0.9 GB | 13 s, 1.0 GB | 9 s, 1.3 GB |
| 303,000 | 5.4 s, 0.9 GB | 20 s, 1.8 GB | 62 s, 2.5 GB | 22 s, 2.0 GB |

* Splitting into 10 or 30 packages changed neither memory nor clean build times.
* Generics cost by far the most. A program made only of generic code (every
  module pushes 12 new types through generic functions and containers) needs
  3.2 GB for a release build at 91,000 lines and **9.9 GB at 303,000 lines,
  above the alarm**, in 1, 10 or 30 packages and with 1 or 8 workers. Every
  other shape needed at most 1 GB for a release build at 91,000 lines. `check.sh` runs that
  shape only up to 90,000 lines; to see it at full size:
  `python3 measure.py --work DIR --lines 300000 --packages 1 --shapes generic --ops release --steps clean`
* Changing one function body rebuilds in seconds. Changing a type that every
  module uses can take longer than a clean build.
* One very long function costs far more time than the same code cut up. See
  `slowfn.py`: a release build takes 0.8 s at 190 lines, 2 s at 370, 8 s at 550
  and 26 s at 730, while a debug build stays at about 1 s.
* `build` and `test` accept a type error in a function that nothing calls.
  Only `blood check` reports it.

The exit status of `check.sh` judges the decompiler-shaped program and the
shapes at the sizes it runs. It does not fail for slow builds.

## Rules for code that has to build quickly

* Count new types used with generic functions and containers, not lines: each
  cost about 1 MB of compiler memory in the generic program. Prefer a `u32` id
  into a shared list, or an enum, over one new generic instantiation per type.
* Keep functions under about 100 lines. Above 300, expect slow release builds.
* Run `blood check` as well as `build` and `test`.
* While working, run `blood check`, then `blood test FILE` or `blood test -k NAME`.
* Do not split into packages to save memory. Split for the design.
