#!/usr/bin/env python3
"""Look for C that Syringe writes wrongly, with programs from Csmith.

usage: fuzz.py run [--seconds N] [--first SEED] [--programs N] [--jobs N] [--builds N] [--engine PATH] [--name NAME]
                   [--source csmith|shapes|walks|places]
       fuzz.py report [--name NAME] [--list KIND]
       fuzz.py again [--name NAME] [--jobs N] [--engine PATH]       the failures of a run once more, into NAME-again
       fuzz.py one SEED BUILD [--engine PATH]       one program in one build, e.g. one 7 gcc-O2-fixed-named

Every function of every program is replaced, one at a time, by the C that `syringe answer` writes for it; the program
is run and compared with the original. swap.py says how. Each program is built in a few of the 40 builds (two
compilers, five levels, position independent or not, with or without symbols), so that all are used evenly.
Results go to build/fuzz/NAME/results.jsonl, one line for each function in each build; a failure keeps its program in
build/fuzz/NAME/cases/. A run goes on where the last one with this name stopped. reduce.py makes a failure small."""
import argparse
import collections
import json
import pathlib
import pickle
import shutil
import sys
import tempfile
import time
import traceback
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait

import programs
import swap
from setup_tools import ROOT, STATE

MOST_CASES = 6      # kept of one program


def configs(seed, count):
    """count of the builds for this program; 11 has no divisor in common with 40, so consecutive seeds use them all."""
    return [swap.ALL_CONFIGS[(seed * count + k) * 11 % len(swap.ALL_CONFIGS)] for k in range(count)]


def one_build(folder, program, config, seed, engine, expected, called, arm, ways=None):
    """(results of the functions, the build), or a result that says why the build was not used."""
    build = swap.Build(folder, program, config, seed)
    if build.expected.status != 0:
        return [{"kind": "bad-original", "detail": f"status {build.expected.status}", "function": ""}], build
    if not build.expected.same(expected):
        return [{"kind": "bad-original", "detail": "differs from gcc -O0", "function": ""}], build
    answers = build.decompile(engine)
    results = swap.judge(build, answers, called, arm=arm, only=ways)
    for result in results:
        if result["kind"] not in ("right", "unreached", "refused"):
            result["answer"] = answers[result["function"]]
    return results, build


def one_program(seed, builds, engine, out, only=None, source=None, ways=None):
    """All results of one seed, as rows."""
    out = pathlib.Path(out)
    with tempfile.TemporaryDirectory(prefix=f"p{seed}-", dir=out / "tmp") as folder:
        folder = pathlib.Path(folder)
        try:
            program = programs.Program.generate(seed, source)
            if program.origin == "walks" and only is None:      # what they are for is the code without optimization
                only = [c for c in swap.ALL_CONFIGS if c.opt == "0"]
            called = swap.check_program(folder / "traced", program)
            first = swap.Build(folder / "reference", program, swap.Config("gcc", "0", False, False), seed)
            if first.expected.status != 0:
                return [{"seed": seed, "kind": "bad-program", "detail": f"status {first.expected.status}"}]
        except Exception as e:      # a program that Csmith cannot make or gcc cannot build is skipped, and counted
            return [{"seed": seed, "kind": "bad-program", "detail": f"{type(e).__name__}: {e}"[:600]}]
        rows, kept = [], 0
        for k, config in enumerate(only or configs(seed, builds)):
            try:
                results, build = one_build(folder / str(config), program, config, seed, engine, first.expected, called,
                                           arm=k == 0, ways=ways)
            except Exception as e:
                rows.append({"seed": seed, "build": str(config), "kind": "harness", "function": "",
                             "detail": f"{type(e).__name__}: {e}\n{traceback.format_exc()}"[:1500]})
                continue
            for result in results:
                answer = result.pop("answer", None)
                rows.append({"seed": seed, "build": str(config), "source": program.origin, "notes": program.notes,
                             **result})
                if answer and result["kind"] in ("wrong", "nobuild", "unlinked", "engine") and kept < MOST_CASES:
                    kept += 1
                    case = out / "cases" / f"{seed}-{config}-{result['function']}"
                    case.mkdir(parents=True, exist_ok=True)
                    (case / "program.pickle").write_bytes(pickle.dumps(program))
                    for name in ("program.c", "main.c", "stub.c"):
                        shutil.copyfile(build.folder / name, case / name)
                    (case / "answer.c").write_text(answer.get("code", ""))
                    (case / "case.json").write_text(json.dumps(
                        {"seed": seed, "build": str(config), "source": program.origin, **result,
                         "refs": answer.get("refs", {})}, indent=1))
        return rows


def silent(row):
    return row["kind"] == "wrong" and not row.get("warnings")


def read(out):
    path = out / "results.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.is_file() else []


def again(options, out):
    """Every program and build that had a failure, run once more, for example with a newer engine."""
    failed, sources = collections.defaultdict(set), {}
    for r in read(out):
        sources[r["seed"]] = r.get("source") or sources.get(r["seed"])
        if r["kind"] in ("wrong", "nobuild", "engine", "unlinked", "convention", "harness"):
            failed[r["seed"]].add(r["build"])
    into = out.parent / f"{out.name}-again"
    shutil.rmtree(into, ignore_errors=True)
    (into / "tmp").mkdir(parents=True)
    engine = into / "engine"
    shutil.copy2(options.engine, engine)
    with ProcessPoolExecutor(options.jobs) as pool, open(into / "results.jsonl", "a") as log:
        running = [pool.submit(one_program, seed, len(builds), str(engine), str(into),
                               [swap.Config.read(b) for b in sorted(builds)], sources.get(seed))
                   for seed, builds in sorted(failed.items())]
        for future in running:
            log.write("".join(json.dumps(r) + "\n" for r in future.result()))
            log.flush()
    for r in read(into):
        if r["kind"] not in ("right", "unreached", "refused"):
            print(r["seed"], r.get("build"), r.get("function"), "silent" if silent(r) else r["kind"],
                  r.get("detail", "")[:120])


def the_run(options, out):
    (out / "tmp").mkdir(parents=True, exist_ok=True)
    # A copy, so that a rebuild of the engine does not change it in the middle.
    engine = out / "engine"
    shutil.copy2(options.engine, engine)
    done = {r["seed"] for r in read(out)}
    seed = options.first if options.first is not None else max(done, default=0) + 1
    end = time.monotonic() + options.seconds if options.seconds else None
    started, counts = 0, collections.Counter()
    with ProcessPoolExecutor(options.jobs) as pool, open(out / "results.jsonl", "a") as log:
        running = set()
        while True:
            while len(running) < options.jobs and (end is None or time.monotonic() < end) and (
                    options.programs is None or started < options.programs):
                running.add(pool.submit(one_program, seed, options.builds, str(engine), str(out), source=options.source,
                                        ways=options.ways.split(",") if options.ways else None))
                seed, started = seed + 1, started + 1
            if not running:
                break
            finished, running = wait(running, return_when=FIRST_COMPLETED)
            for future in finished:
                rows = future.result()
                log.write("".join(json.dumps(r) + "\n" for r in rows))
                log.flush()
                counts.update("wrong-silent" if silent(r) else r["kind"] for r in rows)
    print(f"{started} programs, seeds up to {seed - 1}: {dict(counts)}")


def report(options, out):
    rows = read(out)
    if options.list:
        for r in rows:
            if options.list == r["kind"] or (options.list == "silent" and silent(r)):
                print(r["seed"], r.get("build"), r.get("function"), r.get("detail", "")[:200])
        return
    kinds = ["right", "wrong-silent", "wrong-warned", "refused", "nobuild", "engine", "unlinked", "unreached",
             "convention"]
    table, reasons, other = collections.defaultdict(collections.Counter), collections.Counter(), collections.Counter()
    ways, arm = collections.Counter(), 0
    for r in rows:
        kind = r["kind"]
        if kind == "wrong":
            kind = "wrong-silent" if silent(r) else "wrong-warned"
            ways[",".join(r["ways"])] += 1
        if kind in kinds:
            compiler, level, *_ = r["build"].split("-")
            for key in ("all", f"{compiler}-{level}", r["build"].split("-")[2], r["build"].split("-")[3],
                        *([r["source"]] if r.get("source") else [])):
                table[key][kind] += 1
        else:
            other[kind + (": " + r["detail"].split("\n")[0][:60] if kind.startswith("bad") else "")] += 1
        if kind == "refused":
            reasons[swap.refusal(r["detail"])] += 1
        arm += bool(r.get("arm"))
    print(f"{len({r['seed'] for r in rows})} programs; functions also run on ARM64: {arm}")
    for source in sorted({r.get("source", "") for r in rows} - {""}):
        of = [r for r in rows if r.get("source") == source]
        print(f"{source}: {len({r['seed'] for r in of})} programs, "
              f"{len({(r['seed'], r['function']) for r in of})} functions, "
              f"{len({(r['seed'], r['build']) for r in of})} builds of a program")
    print(f"{'build':14}" + "".join(f"{k:>13}" for k in kinds) + f"{'all':>8}")
    for key in sorted(table):
        print(f"{key:14}" + "".join(f"{table[key][k]:13}" for k in kinds) + f"{sum(table[key].values()):8}")
    answered = [r for r in rows if r["kind"] not in ("refused", "engine", "bad-program", "harness") and r.get("function")]
    stopping = [r for r in answered if r.get("undefined")]
    print(f"\n{len(stopping)} of {len(answered)} answers stop at undefined behaviour")
    for kind, n in collections.Counter(swap.undefined_kind(r["undefined"]) for r in stopping).most_common():
        of = [r for r in stopping if swap.undefined_kind(r["undefined"]) == kind]
        first = of[0]
        print(f"{n:7}  {kind}: first {first['seed']} {first['build']} {first['function']}: "
              f"{swap.refusal(first['undefined'])[:120]}")
    for title, counter in (("wrong in", ways), ("refused", reasons), ("skipped or failed", other)):
        print(f"\n{title}:")
        for text, n in counter.most_common(20):
            print(f"{n:7}  {text}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=("run", "report", "again", "one"))
    p.add_argument("rest", nargs="*")
    p.add_argument("--seconds", type=int)
    p.add_argument("--first", type=int)
    p.add_argument("--programs", type=int)
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--builds", type=int, default=4)
    p.add_argument("--ways", help="only these ways of building the C, such as traps (see swap.py)")
    p.add_argument("--engine", default=str(ROOT / "build" / "bin" / "syringe"))
    p.add_argument("--name", default="run")
    p.add_argument("--list")
    p.add_argument("--source", choices=("csmith", "shapes", "walks", "library", "gaps", "common", "places"))
    options = p.parse_args()
    out = STATE / options.name
    if options.command == "report":
        report(options, out)
        return 0
    if options.command == "again":
        again(options, out)
        return 0
    if options.command == "one":
        (out / "tmp").mkdir(parents=True, exist_ok=True)
        rows = one_program(int(options.rest[0]), 1, str(pathlib.Path(options.engine).resolve()), str(out),
                           only=[swap.Config.read(options.rest[1])], source=options.source)
        for r in rows:
            print(r.get("function"), r["kind"], r.get("detail", "")[-900:], r.get("warnings") or "")
        return 0
    if options.seconds is None and options.programs is None:
        options.seconds = 60
    the_run(options, out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
