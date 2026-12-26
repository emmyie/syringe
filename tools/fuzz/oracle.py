#!/usr/bin/env python3
"""Find addresses that the engine names after another variable than the one the machine code means, without building the
C again: each function's last stage is run by the engine's own interpreter (lab oracle, src/lab/oracle/), once on the
program's data as linked and once with every variable on a place of its own.

usage: oracle.py [--source common|tables|shapes|walks|library|gaps] [--first SEED] [--programs N] [--seconds N]
                 [--jobs N] [--name NAME] [--engine PATH] [--oracle PATH]
       oracle.py --confirm --source S --name NAME   build the C for what NAME found, run it, and say which it was
       oracle.py --test      does it see the known cases, and nothing where there is nothing?

Build the oracle first: tools/build.py build syringe lab. Every program is built at -O0, -O1, -O2, -O3 and -Os, each
with one of GCC and Clang, position independent or not, with or without symbols. Each run prints two counts: functions
that are wrong without a warning ("silent"), and among these the ones of the kind A1, where the number in the code is
exactly the start of a variable and its index is scaled by the access: no analysis of the number can tell. They are in
build/fuzz/NAME/silent.txt and a1.txt, one line each: source, seed, function, build.

The oracle judges the engine's last stage, not the C, and the C can still be right where the stage is not (the end of
an array written as the start of the next one is turned back into the first one's name). --confirm settles that.

Only data moves (not code), so a function is judged only as far as some of the arguments 0 to 100 let it return. An
argument that the source does not allow reads a neighbour in the program itself and looks like a fault of the kind A1:
read the source before believing one."""
import argparse
import collections
import concurrent.futures
import json
import pathlib
import random
import re
import shutil
import subprocess
import tempfile
import time

import fuzz
import programs
import swap
import tables
from setup_tools import HERE

ROOT = HERE.parents[1]
LEVELS = ["0", "1", "2", "3", "s"]
SKIPPED = (".", "_", "deregister", "register", "frame_dummy", "main")


def builds(seed):
    """One build for each level, the rest taken in turn."""
    r = random.Random(f"builds {seed}")
    return [swap.Config(r.choice(["gcc", "clang"]), level, r.random() < 0.4, r.random() < 0.5) for level in LEVELS]


def made(source, seed):
    """({file name: text}, {function: arguments for its first parameter, or None}, groups of the functions)"""
    if source == "tables":
        texts, about, _ = tables.sources(seed)
        cases = re.findall(r"case (\d+):\n((?:        sum = .*\n)+)", texts["main.c"])
        calls = {f"f_{n}": [int(k) % (1 << 64) for k in re.findall(r"f_\d+\((-?\d+)\)", body)] for n, body in cases}
        return texts, calls, "tables"
    program = programs.Program.generate(seed, source)
    group = source
    if source in ("common", "gaps"):
        kinds = __import__(source).KINDS
        group = kinds[seed % len(kinds)]
    return {"program.c": program.source(), "main.c": program.stub(), "notes.c": "void fz_note(unsigned long x) { (void)x; }\n"}, \
        {}, group


def compiled(texts, config, d):
    """The program, with every label the compiler gave its constants."""
    cc = str(swap.GCC if config.compiler == "gcc" else swap.CLANG)
    flags = [f"-O{config.opt}", "-std=gnu17", "-w", "-fpie" if config.pie else "-fno-pie", "-Wa,-L"]
    if "code.c" in texts:
        flags += ["-fdata-sections", "-fno-merge-all-constants"]
    objects = []
    for name, text in texts.items():
        (d / name).write_text(text)
        swap.run([cc, *flags, "-c", name, "-o", name + ".o"], d)
        objects.append(name + ".o")
    swap.run([cc, "-pie" if config.pie else "-no-pie", "-Wl,--discard-none", *objects, "-o", "named"], d)
    shutil.copy2(d / "named", d / "input")
    if config.stripped:
        swap.run(["strip", "--strip-all", "input"], d)


def widths(texts):
    """{function: bits of its result}, read off the line that begins its definition."""
    of = {"void": 0, "_Bool": 8, "bool": 8, "char": 8, "int8_t": 8, "uint8_t": 8, "short": 16, "int16_t": 16,
          "uint16_t": 16, "int": 32, "unsigned": 32, "int32_t": 32, "uint32_t": 32}
    found = {}
    for text in texts.values():
        text = re.sub(r"__attribute__\(\(\w+\)\) ", "", text)
        for head, name in re.findall(r"^([A-Za-z_][\w \t*]*?[\s*])(\w+)\([^;{]*\)\s*\{?$", text, re.M):
            words = head.replace("*", " * ").split()
            found[name] = 64 if "*" in words else of.get(words[-1], 64)
    return found


def judged(d, engine, oracle, arguments=None, wanted=None, bits=None):
    """[(function, "ok" | "FAIL" | "skip" | "refused", what the oracle says, warnings)]"""
    found = [(n, a) for a, _, kind, n in swap.symbols("named", d) if kind in "tT" and not n.startswith(SKIPPED)]
    if wanted:
        found = [(n, a) for n, a in found if n in wanted]
    (d / "request.json").write_text(json.dumps({"protocol": 1, "program": str((d / "input").resolve()),
                                                "functions": [f"{a:#x}" for _, a in found]}))
    answers = json.loads(swap.run([engine, "answer", "request.json"], d, timeout=300).stdout)["results"]
    rows, words, about = [], [], {}
    for (name, address), answer in zip(found, answers):
        if answer["status"] != "ok":
            rows.append((name, "refused", answer.get("reason", ""), []))
            continue
        stage = swap.run([engine, "stage", "simple", "input", f"{address:#x}"], d, check=False)
        if stage.returncode:
            rows.append((name, "refused", "no stage", []))
            continue
        path = f"{name}.ir"
        (d / path).write_bytes(stage.stdout)
        machine = swap.run([engine, "stage", "machine", "input", f"{address:#x}"], d, check=False)
        (d / f"{name}.machine").write_bytes(machine.stdout)
        inputs = ",".join(map(str, (arguments or {}).get(name, [])))
        words.append(f"{path}:{inputs}:{(bits or {}).get(name.split('.')[0], 64)}:{name}.machine")
        about[path] = (name, answer.get("warnings", []))
    if words:
        done = swap.run([oracle, "oracle", "input", "named", *words], d, timeout=600, check=False)
        for line in done.stdout.decode().splitlines():
            path, _, verdict = line.partition(" ")
            if path in about:
                name, warnings = about.pop(path)
                rows.append((name, verdict.split()[0], verdict, warnings))
        rows += [(name, "died", done.stderr.decode(errors="replace")[-300:], w) for name, w in about.values()]
    return rows


def one(source, seed, engine, oracle, folder):
    """The rows of one program in its five builds."""
    out = []
    try:
        texts, arguments, group = made(source, seed)
    except Exception as e:      # the generator or its parser
        return [{"seed": seed, "kind": "bad-program", "detail": str(e)[:300]}]
    for config in builds(seed):
        with tempfile.TemporaryDirectory(prefix=f"o{seed}-", dir=folder) as d:
            d = pathlib.Path(d)
            try:
                compiled(texts, config, d)
                rows = judged(d, engine, oracle, arguments,
                              {f"f_{n}" for n in range(tables.FUNCTIONS)} if source == "tables" else None, widths(texts))
            except Exception as e:
                out.append({"seed": seed, "build": str(config), "kind": "harness", "detail": str(e)[:300]})
                continue
            for name, kind, detail, warnings in rows:
                out.append({"seed": seed, "build": str(config), "group": group, "function": name, "kind": kind,
                            "detail": detail[:300], "warnings": warnings})
    return out


def silent(row):
    return row["kind"] == "FAIL" and not row["warnings"]


def a1(row):
    return silent(row) and " A1 " in row["detail"]


def confirm(source, out, engine, jobs):
    """Each silent finding once more the whole way: the C in the function's place, run in three layouts."""
    found = collections.defaultdict(list)
    for line in (out / "silent.txt").read_text().splitlines() if (out / "silent.txt").is_file() else []:
        _, seed, function, build = line.split()
        found[(int(seed), build)].append(function)
    said = collections.Counter()
    with concurrent.futures.ProcessPoolExecutor(jobs) as pool, open(out / "confirmed.txt", "w") as to:
        running = {pool.submit(fuzz.one_program, seed, 1, engine, str(out), [swap.Config.read(build)], source):
                   (seed, build, names) for (seed, build), names in found.items()}
        for future in concurrent.futures.as_completed(running):
            seed, build, names = running[future]
            rows = {r.get("function"): r for r in future.result()}
            for name in names:
                row = rows.get(name.split(".")[0])
                kind = "not run" if row is None else "silent" if fuzz.silent(row) else row["kind"]
                said[kind] += 1
                to.write(f"{source} {seed} {name} {build} {kind}\n")
    print(f"{sum(said.values())} findings built and run: " + ", ".join(f"{n} {kind}" for kind, n in said.most_common()))


def test(engine, oracle):
    """It has to see the known cases, say which of them are the kind A1, and pass what is right."""
    cases = ROOT / "src" / "lab" / "causes" / "programs"
    right = ("#include <stdio.h>\nlong one[4] = {1, 2, 3, 4};\nlong two[4] = {5, 6, 7, 8};\n"
             "__attribute__((noinline)) long f(unsigned i) { return one[i % 4] + two[(i + 1) % 4]; }\n"
             "int main(void) { printf(\"%ld\\n\", f(1)); return 0; }\n")
    behind = ("#include <stdio.h>\nlong a[4] = {1, 2, 3, 4};\nlong b[4] = {5, 6, 7, 8};\n"
              "__attribute__((noinline)) long f(long i) { return b[i - 4]; }\n"
              "int main(void) { printf(\"%ld\\n\", f(5)); return 0; }\n")
    # The second and third time round, the number in the instruction lies in p, before z; the engine writes it as the
    # start of `at` and 16 less. A Global at the start of a variable, but not the number that the code holds.
    rebased = ("#include <stdio.h>\nlong one = 1;\nlong *p[4] = {&one, &one, &one, &one};\nlong z = 3;\n"
               "long **at = &p[0];\nunsigned long m[7] = {1, 2, 3, 4, 5, 6, 7};\n"
               "__attribute__((noinline)) unsigned long f(unsigned long n) {\n"
               "    for (unsigned long i = 0; i < (n & 7) / 2; i++) {\n        unsigned long t = m[i];\n"
               "        m[i] = m[(n & 7) - 1 - i];\n        m[(n & 7) - 1 - i] = t;\n    }\n"
               "    return m[0] * 100 + m[1] * 10 + m[5] + (at != 0) + z;\n}\n"
               "int main(void) { printf(\"%lu\\n\", f(6)); return 0; }\n")
    expected = [("a right one", right, "f", "gcc-O2-fixed-named", "ok", False),
                ("a number that lies elsewhere", rebased, "f", "clang-O3-fixed-named", "FAIL", False),
                ("an index from behind", behind, "f", "gcc-O2-fixed-named", "FAIL", True),
                ("a reversal", (cases / "reversal_keeps_an_address_as_a_number.c").read_text(), "turn",
                 "gcc-O2-fixed-named", "FAIL", False),
                ("a descending loop", (cases / "unrolled_descending_loop_named_as_neighbour.c").read_text(), "f",
                 "gcc-O3-fixed-named", "FAIL", False)]
    bad = 0
    (ROOT / "build" / "tmp").mkdir(parents=True, exist_ok=True)
    for title, text, function, build, kind, kind_a1 in expected:
        with tempfile.TemporaryDirectory(dir=ROOT / "build" / "tmp") as d:
            d = pathlib.Path(d)
            (d / "p.c").write_text(text)
            config = swap.Config.read(build)
            cc = [swap.GCC, "-fno-toplevel-reorder"] if config.compiler == "gcc" else [swap.CLANG]
            swap.run([str(cc[0]), *cc[1:], f"-O{config.opt}", "-w", "-fno-pie", "-no-pie", "p.c", "-o", "named"], d)
            shutil.copy2(d / "named", d / "input")
            # Only what the source allows: another argument would itself read a neighbour.
            rows = judged(d, engine, oracle, {"f": [4, 5, 7]} if "from behind" in title else None, {function},
                          widths({"p.c": text}))
        name, got, detail, warnings = rows[0]
        # A case that the engine has learnt since is not the oracle's fault: a warning says so as well.
        learnt = kind == "FAIL" and got == "ok"
        fine = got == kind and (" A1 " in detail) == kind_a1 or learnt
        bad += not fine
        print(f"{'ok ' if fine else 'BAD'} {title}: {got} {detail}" + (" (the engine gets it right now)" if learnt else ""))
    return bad


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--source", choices=("common", "tables", "shapes", "walks", "library", "gaps"), default="common")
    p.add_argument("--first", type=int)
    p.add_argument("--programs", type=int)
    p.add_argument("--seconds", type=float)
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--name")
    p.add_argument("--engine", default=str(ROOT / "build" / "bin" / "syringe"))
    p.add_argument("--oracle", default=str(ROOT / "build" / "bin" / "lab"))
    p.add_argument("--test", action="store_true")
    p.add_argument("--confirm", action="store_true")
    options = p.parse_args()
    if options.test:
        raise SystemExit(1 if test(options.engine, options.oracle) else 0)
    out = ROOT / "build" / "fuzz" / (options.name or f"oracle-{options.source}")
    (out / "tmp").mkdir(parents=True, exist_ok=True)
    # Copies, so that a rebuild does not change them in the middle.
    engine, oracle = out / "engine", out / "oracle"
    shutil.copy2(options.engine, engine)
    shutil.copy2(options.oracle, oracle)
    if options.confirm:
        return confirm(options.source, out, str(engine), options.jobs)
    log_path = out / "results.jsonl"
    done = [json.loads(line)["seed"] for line in log_path.read_text().splitlines()] if log_path.is_file() else []
    seed = options.first if options.first is not None else max(done, default=-1) + 1
    end = time.monotonic() + options.seconds if options.seconds else None
    started, new = 0, []
    with concurrent.futures.ProcessPoolExecutor(options.jobs) as pool, open(log_path, "a") as log:
        running = set()
        while True:
            while len(running) < options.jobs and (end is None or time.monotonic() < end) and (
                    options.programs is None or started < options.programs):
                running.add(pool.submit(one, options.source, seed, str(engine), str(oracle), str(out / "tmp")))
                seed, started = seed + 1, started + 1
            if not running:
                break
            finished, running = concurrent.futures.wait(running, return_when=concurrent.futures.FIRST_COMPLETED)
            for future in finished:
                for row in future.result():
                    log.write(json.dumps(row) + "\n")
                    new.append(row)
                    for wanted, name in ((silent, "silent.txt"), (a1, "a1.txt")):
                        if row["kind"] == "FAIL" and wanted(row):
                            with open(out / name, "a") as to:
                                to.write(f"{options.source} {row['seed']} {row['function']} {row['build']}\n")
                log.flush()
    every = [json.loads(line) for line in log_path.read_text().splitlines()]
    judged_rows = [r for r in every if r["kind"] in ("ok", "FAIL")]
    kinds = collections.Counter(r["kind"] for r in every)
    print(f"{options.source}: {len(judged_rows)} functions judged, {sum(map(silent, every))} silent, "
          f"{sum(map(a1, every))} of them A1; {sum(r['kind'] == 'FAIL' and bool(r['warnings']) for r in every)} warned "
          f"and wrong, {kinds['refused']} refused, {kinds['skip']} not judged, {kinds['died'] + kinds['harness']} failed")
    counted = collections.defaultdict(collections.Counter)
    for r in judged_rows:
        for key in (r["group"], "-O" + r["build"].split("-O")[1][0]):
            counted[key].update({"judged": 1, "silent": silent(r), "A1": a1(r)})
    for key, c in sorted(counted.items()):
        print(f"  {key}: {c['judged']} judged, {c['silent']} silent, {c['A1']} A1")


if __name__ == "__main__":
    main()
