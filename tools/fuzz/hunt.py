#!/usr/bin/env python3
"""Run by itself, for hours if need be, and say what is new: each group of failures once, with its smallest program.

usage: hunt.py [--seconds N] [--functions N] [--first SEED] [--jobs N] [--engine PATH] [--name NAME] [--reduce SECONDS]
               [--source csmith|shapes|walks]

Stops after that many seconds or function results, whichever comes first (one hour if neither is given). What it knows
is in build/fuzz/NAME/groups.json, so a later run with the same name goes on: it first runs the kept programs of the
open groups with the engine as it is now, closes those of which none fails, and reports only what is in no group.

A group is what can be seen from outside, not the cause in the engine, and it is coarse, so that no cause is counted
twice:
  no build, engine fault, not linkable   the message without its numbers and names
  wrong with a warning                   the warnings that are left in the smallest program
  wrong without a warning                how it shows: only with another data layout, a crash or hang, another value
So two causes can hide in one group. For that the first few further programs of a group are made small and printed
too, for a person to compare; and a group stays open while any program kept for it still fails."""
import argparse
import collections
import json
import pathlib
import pickle
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait

import fuzz
import swap
from setup_tools import HERE, ROOT, STATE

KEPT = 30           # programs kept of one group
SHOWN = 3           # of these, made small and printed
WAITING = 8         # most programs that wait to be made small; what comes on top is only counted
FAILURES = ("wrong", "nobuild", "engine", "unlinked")


def plain(text):
    """A message without what differs from program to program."""
    text = re.sub(r"\b(data|fn)_[0-9a-f]+", r"\1_N", text)
    return re.sub(r"0x[0-9a-f]+|\b\d+\b|'[^']*'|‘[^’]*’", "N", text)


def warnings_of(row):
    return sorted({plain(w.split(": ", 1)[-1]) for w in row.get("warnings", [])})


def key_of(row):
    """The group of a failure."""
    if row["kind"] == "nobuild":
        return f"no build: {plain(row['detail'].split('error', 1)[-1])[:160]}"
    if row["kind"] == "engine":
        return f"engine fault: {plain(row['detail'].split(': ', 1)[-1])[:160]}"
    if row["kind"] == "unlinked":
        return "a name in the C that stands for no place in the program"
    if row.get("warnings"):
        return f"wrong, warns: {' | '.join(warnings_of(row))}"
    how = "only with another data layout" if set(row["ways"]) <= {"reordered", "apart"} else \
          "a crash or hang" if "status " in row["detail"] else "another value"
    return f"wrong without a warning, {how}"


def still_fails(case, engine, program="small.pickle"):
    """The row of the function if the kept program still fails with this engine, else nothing."""
    case = pathlib.Path(case)
    about = json.loads((case / "case.json").read_text())
    path = case / program if (case / program).is_file() else case / "program.pickle"
    made = pickle.loads(path.read_bytes())
    with tempfile.TemporaryDirectory(dir=STATE) as folder:
        try:
            build = swap.Build(pathlib.Path(folder), made, swap.Config.read(about["build"]), about["seed"])
            build.names = [about["function"]]
            [result] = swap.judge(build, build.decompile(engine), {about["function"]})
        except (swap.Failed, subprocess.TimeoutExpired, KeyError):
            return None
    return {**about, **result} if result["kind"] in FAILURES else None


def shrink(case, engine, seconds):
    """Make the program of a case small. In a process of its own."""
    case = pathlib.Path(case)
    # A warning that is not needed for the fault goes away with the rest, and the case joins those without one.
    subprocess.run([sys.executable, HERE / "reduce.py", case, "--engine", engine, "--seconds", str(seconds),
                    "--any-warning"], capture_output=True, timeout=seconds + 300)
    return str(case), still_fails(case, engine)


def lines_of(case):
    """The smallest program of a case, as it is printed."""
    case = pathlib.Path(case)
    text = (case / "small.c") if (case / "small.c").is_file() else case / "program.c"
    answer = (case / "small-answer.c") if (case / "small-answer.c").is_file() else case / "answer.c"
    out = [x for x in text.read_text().splitlines() if x and not x.startswith("typedef")][:80]
    out += ["--- the decompiler's C:"]
    out += [x for x in answer.read_text().splitlines() if x and not x.startswith(("typedef", "extern"))][:60]
    return "\n".join("    " + x for x in out)


def size_of(case):
    case = pathlib.Path(case)
    path = (case / "small.c") if (case / "small.c").is_file() else case / "program.c"
    return len(path.read_text().splitlines())


class Groups:
    def __init__(self, path):
        self.path = path
        self.all = json.loads(path.read_text()) if path.is_file() else {}

    def save(self):
        self.path.write_text(json.dumps(self.all, indent=1))

    def find(self, key):
        """The open group that a failure with this key belongs to: the same, or for warnings one that needs fewer."""
        if self.all.get(key, {}).get("status") == "open":
            return key
        if key.startswith("wrong, warns: "):
            have = set(key.removeprefix("wrong, warns: ").split(" | "))
            for other, group in self.all.items():
                if group["status"] == "open" and other.startswith("wrong, warns: ") and \
                        set(other.removeprefix("wrong, warns: ").split(" | ")) <= have:
                    return other
        return None

    def count(self, key, case):
        group = self.all[key]
        group["count"] += 1
        if len(group["cases"]) < KEPT:
            group["cases"].append(case)
        self.save()

    def report(self, case, row):
        """A program that has been made small: a new group, or one more program of a group."""
        key = self.find(key_of(row))
        if key is None:
            key = key_of(row)
            old = self.all.get(key)
            number = old["number"] if old else len(self.all) + 1
            self.all[key] = {"number": number, "status": "open", "count": 1, "cases": [case], "shown": [case]}
            title = f"NEW GROUP {number}{' (again)' if old else ''}: {key}"
        else:
            group = self.all[key]
            if case not in group["cases"]:
                group["count"] += 1
                group["cases"] = (group["cases"] + [case])[:KEPT]
            if case in group["shown"] or len(group["shown"]) >= SHOWN + 1:
                return self.save()
            group["shown"].append(case)
            title = f"another program of group {group['number']}, perhaps of the same cause: {key}"
        self.save()
        print(f"\n{title}\n  {row['build']}, seed {row['seed']}, {row['function']} ({row.get('source', '?')}): "
              f"{row.get('detail', '')[:200]}\n  kept in {case}\n{lines_of(case)}", flush=True)

    def recheck(self, engine, pool):
        """Close the groups of which no kept program fails any more. Gives back programs to make small again: of
        a group whose printed programs all pass while others still fail."""
        open_ = {key: g for key, g in self.all.items() if g["status"] == "open"}
        found = {key: [pool.submit(still_fails, case, engine) for case in g["cases"]] for key, g in open_.items()}
        again = []
        for key, futures in found.items():
            group = open_[key]
            left = [c for c, f in zip(group["cases"], futures) if f.result()]
            if not left:
                group["status"] = "fixed"
                print(f"group {group['number']} FIXED: {key}", flush=True)
                continue
            print(f"group {group['number']} still there, {len(left)} of {len(group['cases'])} programs: {key}", flush=True)
            group["cases"] = left
            if not set(group["shown"]) & set(left):
                group["shown"] = []
                again.append(left[0])
        self.save()
        return again


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--seconds", type=int)
    p.add_argument("--functions", type=int)
    p.add_argument("--first", type=int, help="the first program's seed, if this name has no results yet")
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--engine", default=str(ROOT / "build" / "bin" / "syringe"))
    p.add_argument("--name", default="hunt")
    p.add_argument("--reduce", type=int, default=180, help="seconds to make one program small")
    p.add_argument("--source", choices=("csmith", "shapes", "walks", "library", "gaps", "common"), help="only programs of one kind")
    options = p.parse_args()
    if options.seconds is None and options.functions is None:
        options.seconds = 3600
    out = STATE / options.name
    for folder in (out / "tmp", out / "cases"):
        folder.mkdir(parents=True, exist_ok=True)
    engine = out / "engine"
    shutil.copy2(options.engine, engine)
    engine = str(engine)
    groups = Groups(out / "groups.json")
    seed = max((r["seed"] for r in fuzz.read(out)), default=(options.first or 1) - 1) + 1
    counts, functions, said = collections.Counter(), 0, time.monotonic()
    with ProcessPoolExecutor(options.jobs) as pool, open(out / "results.jsonl", "a") as log:
        waiting = collections.deque(groups.recheck(engine, pool))
        sorting = collections.Counter()         # programs waiting or being made small, by group
        end = time.monotonic() + options.seconds if options.seconds else float("inf")
        running = {}        # future -> the key of the program that is made small, or nothing for a new program
        while True:
            more = time.monotonic() < end and (options.functions is None or functions < options.functions)
            while len(running) < options.jobs:
                # One job makes programs small while there is something to shrink.
                if waiting and (not any(running.values()) or not more):
                    item = waiting.popleft()
                    case, key = item if isinstance(item, tuple) else (item, "again")
                    running[pool.submit(shrink, case, engine, options.reduce)] = key
                elif more:
                    running[pool.submit(fuzz.one_program, seed, 4, engine, str(out), source=options.source)] = None
                    seed += 1
                else:
                    break
            if not running:
                break
            finished, _ = wait(running, return_when=FIRST_COMPLETED)
            for future in finished:
                key = running.pop(future)
                if key is not None:
                    case, row = future.result()
                    sorting[key] -= 1
                    if row is None:
                        print(f"not seen a second time, kept for a look: {case}", flush=True)
                        counts["not repeatable"] += 1
                    else:
                        groups.report(case, row)
                    continue
                rows = future.result()
                log.write("".join(json.dumps(r) + "\n" for r in rows))
                log.flush()
                for row in rows:
                    functions += bool(row.get("function"))
                    counts["wrong without a warning" if fuzz.silent(row) else row["kind"]] += 1
                    case = out / "cases" / f"{row['seed']}-{row.get('build')}-{row.get('function')}"
                    if row["kind"] not in FAILURES or not case.is_dir():
                        continue
                    key = key_of(row)
                    known = groups.find(key)
                    have = len(groups.all[known]["shown"]) if known else 0
                    # A few programs of each group are made small; the others are only counted.
                    if have + sorting[key] <= SHOWN and len(waiting) < WAITING and not (known is None and sorting[key]):
                        waiting.append((str(case), key))
                        sorting[key] += 1
                    elif known:
                        groups.count(known, str(case))
                    else:
                        counts["failures not sorted"] += 1
            if time.monotonic() - said > 600:
                said = time.monotonic()
                print(f"... {functions} function results, {dict(counts)}", flush=True)
    print(f"\n{functions} function results: {dict(counts)}")
    for key, g in sorted(groups.all.items(), key=lambda x: x[1]["number"]):
        smallest = min(g["shown"] or g["cases"], key=size_of)
        print(f"  group {g['number']:3} {g['status']:6} {g['count']:5} x  {key}\n{'':28}{smallest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
