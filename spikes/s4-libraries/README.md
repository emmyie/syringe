# C libraries from Blood

Can Zydis (an x86-64 decoder) and SQLite be built, linked statically and called from
Blood without trouble? Both sit behind a small C shim with our own types, so nothing
from either library reaches the Blood side.

## Run it

Set up the tools first (see the top-level README). You also need `objdump`, and `strace`
for one step of the full run.

```sh
./check.sh --quick   # one to two minutes on a busy 16-thread PC, builds included
./check.sh           # everything; about twenty minutes on the same PC
```

`check.sh` exits 0 only if every test passes and every planted fault is caught.
Downloads are pinned in `deps.json` and checked against their SHA-256.
`SYRINGE_CHECK_CACHE=DIR` points the builds at another cache, to time them from nothing.

## What is in here

| Path | What it is |
|---|---|
| `zydis/zx.h`, `zx.c` | The decoder shim: a flat 288-byte instruction record |
| `zydis/ops.txt` | Our operation ids: the line number of the name. Only ever appended to |
| `zydis/*.blood` | The binding, a small checked ELF reader and the tests |
| `zydis/known.txt` | Encodings with the records they must give |
| `sqlite/sx.h`, `sx.c` | The database shim: handles are numbers, everything bound is copied |
| `sqlite/*.blood` | The binding, behaviour tests, writer and damaged-file test |
| `c/` | The same work in plain C, to compare with |
| `objdump_compare.py` | Instruction lengths against `objdump`, with a rule for each difference |
| `kill.py` | Kills writing processes and checks what they left |
| `faults.py` | Plants faults and requires each to be caught |
| `silent/` | Wrong bindings that build without a word, and what they do |

## What came out

- Both libraries build from source through Blood's `c_sources` and work, with the
  compiler flags Blood allows.
- Field positions agree in both directions. Sizes are checked at compile time on both
  sides. Offsets are checked at compile time in C only: Blood has no `offset_of`.
- Debug, optimised and sanitizer builds give identical records.
- No wrong declaration in `silent/` is reported by any build. Tests that pass values a
  wrong declaration would damage are the only defence.

## Limits

- The shims are for one thread.
- A killed process is tested. Loss of power is not.
- 64-bit x86 Linux only. The 32-bit decoding mode has one encoding test and random input.
- The comparison with `objdump` covers instruction lengths, not operands or flags.
