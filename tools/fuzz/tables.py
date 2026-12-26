"""Dense switches that return constants, which GCC and Clang turn into tables, with constants before and after them:
the C must read the table and not what lies where the table's folded base points.

usage: tables.py [--programs N] [--first SEED] [--jobs N] [--engine PATH] [--name NAME]

Every variable of constants and every table is judged once as linked and once on a page of its own."""
import argparse
import collections
import concurrent.futures
import json
import pathlib
import random
import re
import subprocess
import tempfile

import swap
from setup_tools import HERE

ROOT = HERE.parents[1]
TYPES = [f"{u}int{w}_t" for w in (8, 16, 32, 64) for u in ("", "u")]
CONFIGS = [(c, o, pie, strip) for c in ("gcc", "clang") for o in ("-O1", "-O2", "-Os") for pie in (False, True)
           for strip in (False, True)]
PRELUDE = "#include <stdint.h>\n#include <stddef.h>\n#include <stdbool.h>\n"
FUNCTIONS = 21


def constants(r, stem):
    """A file of constants: arrays of several widths and texts, to lie beside the tables."""
    out = []
    for n in range(r.randint(1, 4)):
        kind = r.choice(["array", "array", "text"])
        if kind == "text":
            size = r.choice([8, 16, 32, 40])
            out.append(f'const char {stem}{n}[{size}] = "{"abcdefgh"[:r.randint(1, 7)] * r.randint(1, size // 8)}";')
        else:
            t, length = r.choice(TYPES), r.choice([1, 2, 4, 4, 8, 16])
            out.append(f"const {t} {stem}{n}[{length}] = {{{', '.join(str(r.randint(1, 120)) for _ in range(length))}}};")
    return out


def function(r, n):
    """(the text, [arguments main() gives it], what there is to say about it)"""
    t, argument = r.choice(TYPES), r.choice(["int", "int", "long", "short"])
    bits = int(t.split("int")[1].split("_")[0])
    low = r.randint(-20, 20)
    count = r.randint(5, 14)
    cases = list(range(low, low + count))
    if r.random() < 0.25:       # holes, which the table has to fill
        for hole in r.sample(cases[1:-1], 2):
            cases.remove(hole)
    other = r.choice(["constant", "constant", "computed", "none"])
    value = lambda: r.getrandbits(bits) if r.random() < 0.7 else r.randint(0, 120)
    lines = [f"    case {k}: return ({t}){value()}UL;" for k in cases]
    after = {"constant": f"    default: return ({t}){value()}UL;\n    }}\n",
             "computed": f"    }}\n    return ({t})(x * 7 + 3);\n",
             "none": "    default: __builtin_unreachable();\n    }\n"}[other]
    text = f"__attribute__((noinline)) {t} f_{n}({argument} x) {{\n    switch (x) {{\n" + "\n".join(lines) + "\n" + after + "}\n"
    calls = cases if other == "none" else [low - 30, low - 3, low - 2, low - 1, *range(low, low + count + 3), low + count + 40]
    return text, calls, {"type": t, "argument": argument, "low": low, "default": other, "holes": len(cases) < count}, t


def sources(seed):
    r = random.Random(f"tables {seed}")
    made = [function(r, n) for n in range(FUNCTIONS)]
    head = "#include <stdint.h>\n"
    front, back = constants(r, "front"), constants(r, "back")
    between = []
    code = head
    for n, (text, *_) in enumerate(made):
        if r.random() < 0.3:        # constants of the same file, among the tables
            own = constants(r, f"mid{n}_")
            between += own
            code += "\n".join(own) + "\n"
        code += text
    declared = lambda lines: [x.split(" = ")[0] for x in lines]
    everything = declared(front) + declared(back) + declared(between)
    main = head + "#include <stdio.h>\n#include <stdlib.h>\n" + "".join(f"extern {d};\n" for d in everything) \
        + "".join(f"{t} f_{n}({about['argument']});\n" for n, (_, _, about, t) in enumerate(made))
    main += "int main(int argc, char **argv) {\n    uint64_t sum = 0;\n    volatile long keep = 0;\n"
    main += "".join(f"    keep += *(const char *)&{d.split()[-1].split('[')[0]};\n" for d in everything)
    main += "    switch (atoi(argv[1])) {\n"
    for n, (_, calls, _, _) in enumerate(made):
        main += f"    case {n}:\n" + "".join(f"        sum = sum * 1000003 + (uint64_t)f_{n}({k});\n" for k in calls) \
            + "        break;\n"
    main += '    }\n    printf("%lu\\n", sum);\n    return 0;\n}\n'
    return {"front.c": head + "\n".join(front) + "\n", "code.c": code, "back.c": head + "\n".join(back) + "\n",
            "main.c": main}, [about for _, _, about, _ in made], everything


def one(seed, engine, folder):
    compiler, level, pie, strip = CONFIGS[seed % len(CONFIGS)]
    cc = str(swap.GCC if compiler == "gcc" else swap.CLANG)
    texts, about, declared = sources(seed)
    defined = {d.split()[-1].split("[")[0] for d in declared}
    with tempfile.TemporaryDirectory(dir=folder) as d:
        d = pathlib.Path(d)
        for name, text in texts.items():
            (d / name).write_text(text)
        run = lambda c, check=True: swap.run(c, d, check=check, timeout=120)
        flags = ["-fpie" if pie else "-fno-pie", "-w", "-fdata-sections", "-fno-merge-all-constants"]
        extra = ["-ftree-switch-conversion"] if compiler == "gcc" else []
        sections = {}       # object: [(section, symbol put at its start, size)]
        for part in ("front", "code", "back", "main"):
            run([cc, level, *flags, *extra, "-c", f"{part}.c", "-o", f"{part}.o"])
            if part == "main":
                continue
            listed = run(["objdump", "-h", "-w", f"{part}.o"]).stdout.decode()
            found = re.findall(r"^ *\d+ (\.(?:rodata|data\.rel\.ro)\S*) +([0-9a-f]+)", listed, re.M)
            sections[part] = [(s, f"at_{part}_{i}", int(size, 16)) for i, (s, size) in enumerate(found) if int(size, 16)]
            if sections[part]:
                run(["objcopy", *[f"--add-symbol={label}={s}:0,global" for s, label, _ in sections[part]], f"{part}.o"])
        link = ["-pie" if pie else "-no-pie"]
        lld = [str(swap.CLANG), f"--ld-path={swap.LLVM_BIN}/ld.lld", *link, "-Wl,-O0"]    # as swap.py does
        run([*lld, "front.o", "code.o", "back.o", "main.o", "-o", "original"])
        table = swap.symbols("original", d)
        address = {n: a for a, _, _, n in table}
        places = sorted((address[label], size, label) for part in sections.values() for _, label, size in part
                        if label in address)
        (d / "input").write_bytes((d / "original").read_bytes())
        if strip:
            run(["strip", "--strip-all", "input"])
        (d / "request.json").write_text(json.dumps({"protocol": 1, "program": str(d / "input"),
                                                    "functions": [f"{address[f'f_{n}']:#x}" for n in range(FUNCTIONS)]}))
        answers = json.loads(run([engine, "answer", "request.json"]).stdout)["results"]
        run(["objcopy", *[f"--weaken-symbol=f_{n}" for n in range(FUNCTIONS)], "code.o", "weak.o"])
        results, objects, trapped, links, good = [], [], [], set(), []
        for n, answer in enumerate(answers):
            row = {"seed": seed, "build": f"{compiler}{level}{'-pie' if pie else ''}{'-stripped' if strip else ''}",
                   "function": f"f_{n}", "kind": "right", "warnings": answer.get("warnings", []), **about[n]}
            results.append(row)
            if answer["status"] != "ok":
                row.update(kind="refused", detail=answer.get("reason", answer["status"])[:160])
                continue
            here, lost = [], []
            for name, where in answer.get("refs", {}).items():
                if name in defined or name == answer["name"] or name in ("__builtin_unreachable",):
                    continue
                at = int(where, 16)
                below = [p for p in places if p[0] <= at]
                start, _, label = below[-1] if below else places[0]
                here.append(f"-Wl,--defsym={name}={label}{at - start:+}")
            (d / f"c{n}.c").write_text(PRELUDE + answer["code"])
            rename = [] if answer["name"] == f"f_{n}" else [f"-D{answer['name']}=f_{n}"]
            for words, out_file in (([str(swap.GCC), "-O2"], f"c{n}.o"), (swap.TRAPS, f"t{n}.o")):
                built = run([*words, "-w", "-std=gnu17", "-fpie" if pie else "-fno-pie", *rename, "-c", f"c{n}.c",
                             "-o", out_file], check=False)
                if built.returncode:
                    break
            if built.returncode:
                row.update(kind="nobuild", detail=built.stderr.decode()[:200])
                continue
            objects.append(f"c{n}.o")
            trapped.append(f"t{n}.o")
            links.update(here)
            good.append(n)
        for part in ("front", "back", "weak"):
            own = sections["code" if part == "weak" else part]
            run(["objcopy", *[f"--set-section-alignment={s}=65536" for s, _, _ in own], f"{part}.o", f"{part}-apart.o"])
        linked = ["front.o", "weak.o", "back.o"]
        layouts = {"linked": (linked, objects), "apart": (["front-apart.o", "weak-apart.o", "back-apart.o"], objects),
                   "traps": (linked, trapped)}       # our C stops where its behaviour is undefined
        for layout, (parts, ours) in layouts.items():
            done = run([*lld, *parts, "main.o", *ours, *sorted(links), "-o", layout], check=False)
            if done.returncode:
                for n in good:
                    results[n].update(kind="unlinked", detail=done.stderr.decode(errors="replace")[:300])
                return results
        outcome = lambda binary, n: subprocess.run([str(d / binary), str(n)], capture_output=True, timeout=5)
        for n in good:
            want = outcome("original", n)
            for layout in layouts:
                try:
                    got = outcome(layout, n)
                    same = (got.returncode, got.stdout) == (want.returncode, want.stdout)
                except subprocess.TimeoutExpired:
                    same = False
                if not same:
                    results[n].update(kind="wrong", detail=layout)
                    break
        return results


def silent(row):
    return row["kind"] == "wrong" and not row["warnings"]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--programs", type=int, default=96)
    p.add_argument("--first", type=int, default=0)
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--engine", default=str(ROOT / "build" / "bin" / "syringe"))
    p.add_argument("--name", default="tables")
    options = p.parse_args()
    out = ROOT / "build" / "fuzz" / options.name
    (out / "tmp").mkdir(parents=True, exist_ok=True)
    rows = []
    with concurrent.futures.ThreadPoolExecutor(options.jobs) as pool:
        waiting = {pool.submit(one, seed, options.engine, out / "tmp"): seed
                   for seed in range(options.first, options.first + options.programs)}
        for future in concurrent.futures.as_completed(waiting):
            try:
                rows += future.result()
            except Exception as e:      # a compiler or the engine failing for a whole program
                print(f"seed {waiting[future]} failed: {str(e)[:500]}", flush=True)
    (out / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    kinds = collections.Counter("silent" if silent(r) else r["kind"] for r in rows)
    print(f"{len(rows)} function results: {dict(kinds)}")
    for field in ("build", "default", "type", "argument", "low"):
        counted = collections.defaultdict(collections.Counter)
        for r in rows:
            key = r[field]
            if field == "low":
                key = "below 0" if key < 0 else "0" if key == 0 else "1 to 2" if key < 3 else "3 and more"
            counted[key]["silent" if silent(r) else r["kind"]] += 1
        print(f"by {field}:", "; ".join(f"{k}: {dict(v)}" for k, v in sorted(counted.items(), key=str)))


if __name__ == "__main__":
    main()
