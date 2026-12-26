#!/usr/bin/env python3
"""Hold what reach claims of each parameter against what the function does, in our own interpreter.

The programs are those of the fuzzer (programs.py) and functions that keep their addresses in the frame (places.py),
each built by both compilers at every level. The check itself is src/reach_oracle. Build it first:

    python3 tools/build.py build reach_oracle

    python3 tools/fuzz/reach_oracle.py --seeds 0:20 [--jobs 2] [--kinds common,walks]
"""
import argparse
import concurrent.futures
import pathlib
import random
import subprocess
import sys

import places
import programs
import swap

ROOT = pathlib.Path(__file__).resolve().parents[2]
ORACLE = ROOT / "build" / "bin" / "reach_oracle"
OUT = ROOT / "build" / "reach_oracle"
KINDS = ("common", "gaps", "shapes", "walks", "library", "places")
STUB = "void fz_note(unsigned long x) { (void)x; }\nint main(void) { return 0; }\n"


def builds(seed, kind):
    r = random.Random(f"builds {seed} {kind}")
    for compiler in ("gcc", "clang"):
        for level in swap.OPTS:
            yield compiler, level, r.random() < 0.5, r.random() < 0.3


def one(seed, kind):
    """The counts of every build of one program, and the claims that were broken."""
    if kind == "places":
        text, names = places.functions(seed)
        # With a canary in the frame, every call to the function that reports it would hide what is in question.
        more = ["-fno-stack-protector"]
    else:
        program = programs.Program.generate(seed, kind)
        text, names, more = program.source(), sorted(programs.functions(program.tree)), []
    folder = OUT / f"{kind}-{seed}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "program.c").write_text(text)
    (folder / "stub.c").write_text(STUB)
    counts, broken, failed = {}, [], []
    for compiler, level, pie, stripped in builds(seed, kind):
        config = f"{compiler}-O{level}-{'pie' if pie else 'nopie'}-{'stripped' if stripped else 'named'}"
        binary = folder / config
        cc = swap.GCC if compiler == "gcc" else str(swap.CLANG)
        flags = [f"-O{level}", "-std=gnu17", "-w", "-fpie" if pie else "-fno-pie", "-pie" if pie else "-no-pie", *more]
        swap.run([cc, *flags, "-o", binary, "program.c", "stub.c"], folder)
        where = {n: a for a, _, _, n in swap.symbols(binary, folder) if a is not None}
        if stripped:
            swap.run(["strip", binary], folder)
        wanted = [f"{n}:{where[n]}" for n in names if n in where]
        try:
            done = subprocess.run([ORACLE, binary, *wanted], capture_output=True, timeout=120)
        except subprocess.TimeoutExpired:
            failed.append(f"{folder.name}/{config}: took more than 120 s")
            continue
        lines = done.stderr.decode(errors="replace").splitlines()
        total = next((x for x in lines if x.startswith("functions ")), None)
        if done.returncode or total is None:
            failed.append(f"{folder.name}/{config}: status {done.returncode}: {' | '.join(lines[-3:])}")
            continue
        words = total.split(" ends")[0].split()
        for key, value in zip(words[::2], words[1::2]):
            counts[key] = counts.get(key, 0) + int(value)
        for part in total.split(" [")[1:]:
            why, n = part.rstrip("]").rsplit(" ", 1)
            counts["end " + why] = counts.get("end " + why, 0) + int(n)
        found = [f"{folder.name}/{config}: {x}" for x in lines if x.startswith("BROKEN")]
        broken += found
        if not found:
            binary.unlink()
    return counts, broken, failed


def main():
    ask = argparse.ArgumentParser()
    ask.add_argument("--seeds", default="0:4")
    ask.add_argument("--jobs", type=int, default=2)
    ask.add_argument("--kinds", default=",".join(KINDS))
    given = ask.parse_args()
    low, high = (int(x) for x in given.seeds.split(":"))
    work = [(seed, kind) for seed in range(low, high) for kind in given.kinds.split(",")]
    counts, broken, failed = {}, [], []
    with concurrent.futures.ProcessPoolExecutor(given.jobs) as pool:
        for got, found, bad in pool.map(one, *zip(*work)):
            for key, value in got.items():
                counts[key] = counts.get(key, 0) + value
            broken += found
            failed += bad
    for line in broken:
        print(line)
    for line in failed:
        print("FAILED", line)
    print(f"programs {len(work)} " + " ".join(f"[{k} {v}]" for k, v in sorted(counts.items())))
    print(f"claims broken {len(broken)}, builds that did not run {len(failed)}")
    return 1 if broken or failed else 0


if __name__ == "__main__":
    sys.exit(main())
