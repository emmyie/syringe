#!/usr/bin/env python3
"""Does the tool notice a mistake in the engine? Build copies of the engine with one mistake each, run each on the
same programs as the unchanged one, and count the functions that are right with that one and not with the copy.

usage: plant.py [--programs N] [--first SEED] [--only NAME]"""
import argparse
import os
import shutil
import subprocess
import sys

import fuzz
from setup_tools import HERE, ROOT, STATE, TOOLS

# Mistakes such as an engine could have: file under src/, the text, and what it becomes.
PLANTS = {
    "lift: movsx to 64 bits widens with zeros": (
        "x86/lift_data.blood", "let wide = if signed { b.sext(v, to) } else { b.zext(v, to) }",
        "let wide = if signed && to < 64 { b.sext(v, to) } else { b.zext(v, to) }"),
    "opt: the opposite of a signed less loses the equal": (
        "opt/compare.blood", ".LessSigned => .Some((.LessEqualSigned, b, a))",
        ".LessSigned => .Some((.LessSigned, b, a))"),
    "cgen: signed comparison without a sign": (
        "cgen/conditions.blood", "let sign = op == .LessSigned || op == .LessEqualSigned", "let sign = false"),
    "cgen: cast to a signed type dropped": (
        "cgen/maker.blood", "if natural(w) { return cast(mut m, e, signed(w)) }", "if natural(w) { return e }"),
    "cgen: else left out": (
        "cgen/structure.blood", "if otherwise is .Some(o) { kids.push(made[o.index()]) }", "let _ = otherwise"),
    "opt: a negative divisor loses its sign": (
        "opt/divide.blood", "let by = if v.negative { negate_at(d, v.n) } else { d }", "let by = d"),
}


def build(name):
    """An engine with this mistake."""
    tree = STATE / "plant-tree"
    shutil.rmtree(tree / "src", ignore_errors=True)
    shutil.copytree(ROOT / "src", tree / "src")
    (tree / "tools").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "tools" / "build.py", tree / "tools" / "build.py")
    if not (tree / ".tools").exists():
        (tree / ".tools").symlink_to(TOOLS.resolve())
    file, old, new = PLANTS[name]
    path = tree / "src" / file
    text = path.read_text()
    if text.count(old) != 1:
        sys.exit(f"{name}: the text to replace is there {text.count(old)} times")
    path.write_text(text.replace(old, new))
    subprocess.run([sys.executable, tree / "tools" / "build.py", "build", "syringe"], check=True,
                   env=dict(os.environ, TMPDIR=str(tree)), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    out = STATE / "planted" / name.split(":")[0]
    out.parent.mkdir(exist_ok=True)
    shutil.copy2(tree / "build" / "bin" / "syringe", STATE / "planted" / str(list(PLANTS).index(name)))
    return STATE / "planted" / str(list(PLANTS).index(name))


def results(engine, name, options):
    """{(seed, build, function): kind} of a run on the chosen programs."""
    shutil.rmtree(STATE / name, ignore_errors=True)
    subprocess.run([sys.executable, HERE / "fuzz.py", "run", "--name", name, "--engine", engine, "--first",
                    str(options.first), "--programs", str(options.programs)], check=True, stdout=subprocess.DEVNULL)
    return {(r["seed"], r.get("build"), r.get("function")): r["kind"] for r in fuzz.read(STATE / name)}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--programs", type=int, default=3)
    p.add_argument("--first", type=int, default=7000)
    p.add_argument("--only", type=int)
    options = p.parse_args()
    clean = results(ROOT / "build" / "bin" / "syringe", "plant-clean", options)
    good = {key for key, kind in clean.items() if kind == "right"}
    print(f"unchanged engine: {len(good)} of {len(clean)} right")
    missed = 0
    for k, name in enumerate(PLANTS):
        if options.only is not None and k != options.only:
            continue
        found = results(build(name), "plant", options)
        seen = {key: found[key] for key in good if found.get(key, "right") in ("wrong", "nobuild")}
        missed += not seen
        print(f"{'noticed' if seen else 'MISSED '}  {name}: {len(seen)} functions", flush=True)
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
