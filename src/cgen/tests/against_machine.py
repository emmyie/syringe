#!/usr/bin/env python3
"""Holds the C that cgen writes against the interpreter.

usage: against_machine.py [--first N] [--count N] [--inputs N] [--batch N] [--ways LIST] [--keep]
       against_machine.py --show N        the function with this number, and its C
       against_machine.py --plant all     break cgen in each of the ways of PLANTS and see whether the runs notice
       against_machine.py --file FILE     a function in the text form of core.parse, run like the random ones

Random functions become C twice, with gotos only and with ifs and loops. Both are compiled by gcc and clang and run
on random and boundary inputs beside a stand-in for everything they call. Every call with its arguments and the
memory that its callee can see, the result, the memory left behind and faults have to be what core.Machine saw.

What the generator writes: #M and one line of memory for each of 16 pictures of it; #N ID REASON for a function that
was refused; #T ID 0, then S NAME ADDRESS for each name in its C, then runs; #A ID N the same with the N variables of the
function far apart, if they can be moved, and W OFFSET VALUE for words of the constants that lead to them; L N for the inputs that were left out,
because what happens depends on something that nobody has said; #C ID WAY and C. A run is
  R PICTURE WORD*12                                      registers, then the stack
  C CALLEE (A PLACE BITS VALUE | P PLACE COUNT BYTES)* H MEMORY (X | V RESULT (W PLACE COUNT VALUE)* M OFFSET VALUE)
  Z (r|s|f) BITS VALUE H MEMORY                          returned, stopped, fault
"""
import argparse
import collections
import contextlib
import io
import os
import pathlib
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
WORKSPACE = ROOT / "build" / "ws"
OUT = ROOT / "build" / "against_machine"
NAME = "against_machine"
CLANG = os.environ.get("SYRINGE_CLANG", str(ROOT / ".tools" / "cc"))
FLAGS = ["-std=gnu17", "-fno-pie", "-mcmodel=small", "-Wall", "-Wextra", "-c"]
TRAPS = ["-fsanitize=undefined", "-fsanitize-trap=undefined"]
WAYS = {
    "gcc-O0": ["gcc", "-O0"], "gcc-O2": ["gcc", "-O2"], "clang-O0": [CLANG, "-O0"], "clang-O2": [CLANG, "-O2"],
    "gcc-ubsan": ["gcc", "-O1", *TRAPS], "clang-ubsan": [CLANG, "-O1", *TRAPS],
}
PRELUDE = """#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <string.h>
"""
# Every function that needs it brings it along, and a file may have it only once.
PAIR = "struct pair { uint64_t first, second; };\n"
CHUNKS = 2
# Where the variables are: as in the program, and each on its own page, with something else in every old place.
LAYOUTS = {"T": "", "A": " apart"}
# Mistakes to put into cgen: what kind, then file, old text and new text. Each has to be noticed.
PLANTS = {
    "a part of an address taken for all of it": ("conditions.blood", "if w == 64 && is_pointer(x.ty)", "if is_pointer(x.ty)"),
    "constants copied whose address counts": ("tables.blood", "    if g.write {\n        for t in g.touches", "    g.write = false\n    if g.write {\n        for t in g.touches"),
    "a table of structures ends at its first text": ("tables.blood", "list = list && touches[t.to_u64()].listed", "list = list || touches[t.to_u64()].listed"),
    "the end of one list taken for the end of the next": ("tables.blood", ">= g.start + run { run = 0 } }", ">= g.start + run { run = run + 0 } }",
        # Else such a function is refused.
        "tables.blood", "&& (x.at >= end || x.home >= end)", "&& false"),
    "a list of texts ends where the program refers to one of them": ("tables.blood", "                if all > MOST_BYTES {\n", "                if all > MOST_BYTES || (run > 0 && next_place(places, x.home, end) < end) {\n"),
    "a table with texts of its own though their address counts": ("cells.blood", "let free = !address_counts(m, of, groups, n, texts)", "let free = true"),
    "copied and declared at once": ("tables.blood", "if at.wrapping_sub(g.start) <= g.data.len() { return true }", "if at.wrapping_sub(g.start) <= g.data.len() { return false }"),
    "a text in a table that is declared somewhere else": ("tables.blood", "if at.wrapping_sub(to) <= size { return true }", "if at.wrapping_sub(to) <= size { return false }"),
    "the place behind an index that may be negative taken for the same object": ("objects.blood", "let claims = !t.moving || t.extent is .Bytes { .. } || t.extent is .Forward { sure: true }", "let claims = true"),
    "two variables are one if they are near": ("objects.blood", "&& s.start < until))", "&& s.start < until + 8))"),
    "an address that the pointer can lead to taken for an end": ("objects.blood", "if from.len() > 0 && !leads_there && moves(f, other)", "if from.len() > 0"),
    "constants copied that are calculated with": ("objects.blood", """                    for x in from { if place_of(f.ops[x.to_u64()].kind) != at { return false } }
                }
                _ => return false""", """                    for x in from { if place_of(f.ops[x.to_u64()].kind) != at { return false } }
                }
                _ => {}"""),
    "a nameless variable is as large as what is used of it": ("objects.blood", "(reach.write > size || (write && reach.read > size))", "false"),
    "a nameless variable is as large as what is written to it": ("objects.blood", "(write && reach.read > size)", "false"),
    "a word of a table leads to the start of its object": ("cells.blood", "off: to.wrapping_sub(groups[object].start).to_i64() }", "off: 0 }"),
    "a table leads to the copy of a constant": ("cells.blood", "{ fail refuse(\"$where, which is copied here too\") }\n        if groups[n].start", "{ return n }\n        if groups[n].start"),
    "signed comparison without a sign": ("conditions.blood", "let sign = op == .LessSigned || op == .LessEqualSigned", "let sign = false"),
    "cast to a signed type dropped": ("maker.blood", "if natural(w) { return cast(mut m, e, signed(w)) }", "if natural(w) { return e }"),
    "cast to an unsigned type dropped": ("maker.blood", "if natural(w) { return cast(mut m, e, unsigned(w)) }", "if natural(w) { return e }"),
    "neighbouring stores swapped": ("structure.blood", "            for x in items { before.push(x) }", """            let order = move items
            for n in 1..order.len() {
                let a = t[order[n - 1].to_u64()]
                let b = t[order[n].to_u64()]
                if a.kind is .Set { .. } && b.kind is .Set { .. } && a.sets == NONE && b.sets == NONE { order.swap(n - 1, n); break }
            }
            for x in order { before.push(x) }"""),
    "shift by the width taken as in range": ("fold.blood", "(1u32 << high) <= bits.to_u32()", "(1u32 << high) <= 2 * bits.to_u32()"),
    "else left out": ("structure.blood", "if otherwise is .Some(o) { kids.push(made[o.index()]) }", "let _ = otherwise"),
    "signed overflow": ("compute.blood", "!(bits >= w && (on_bits || !is_signed(ty)))", "!(bits >= w)"),
    "product of small numbers as int": ("compute.blood", "reach: a.reach + b.reach + (if a.below && b.below { 1 } else { 0 })", "reach: std.num.min(a.reach + b.reach, 31)"),
    "signed shift by the width": ("express.blood", "let last = literal(mut m, (w - 1).to_u64(), false)", "let last = literal(mut m, w.to_u64(), false)"),
    "smallest number by -1 in int": ("fold.blood", "k.spread[op.args[0].index()] >= op.bits - 1", "false"),
    "comparison of mixed signs": ("compute.blood", "if is_signed(common(a.ty, b.ty)) || (!a.below && !b.below) { return (a, b) }", "if a.reach < 1000 { return (a, b) }"),
    "load moved over a store": ("fold.blood", "p.barrier[id.to_u64()] >= k.place[m] && ", ""),
    "phis one after the other": ("merge.blood", "if (readers.lookup(m.to) ?? 0) > 0 { waiting.push(m); continue }", ""),
    "leading zeros of 0": ("express.blood", "let some = compared(mut m, .NotEqual, x, zero)", "let some = compared(mut m, .GreaterEqual, x, zero)"),
    "left shift of a negative number": ("compute.blood", "let exact = !e.below && holds(ty, false, e.reach + most) && most < ty_bits(ty)", "let exact = most < ty_bits(ty) && is_signed(ty)"),
    "ordinary types for all memory": ("address.blood", "loose: bits > 8, kept }", "loose: false, kept }"),
    "wide division that does not stop": ("statements.blood", "    out.push(trap_if(mut m, mut t, when))\n    let v = m.h.of[i]", "    let _ = when\n    let v = m.h.of[i]"),
    "constants of more than 64 bits not read": ("express.blood", "        let c = constant(m.f, b.raw) ?? std.u64.MAX\n", "        let c = if w > 64 { std.u64.MAX } else { constant(m.f, b.raw) ?? std.u64.MAX }\n"),
    "symbols say where an index stays": ("objects.blood", "if j == n || b.stack || b.data.len() > 0 {", "if j == n || b.stack || b.data.len() > 0 || (a.symbol != NONE && b.symbol != NONE) {"),
    "table with a wrong byte": ("tables.blood", "out.push(v.to_u8())\n    }\n    g.data = out", "out.push(if n == 1 { v.to_u8() ^ 1 } else { v.to_u8() })\n    }\n    g.data = out"),
    "table too short": ("tables.blood", ".Bytes { count: c } => count = std.num.max(count, from.wrapping_add(c))", ".Bytes { count: c } => count = std.num.max(count, std.num.min(from.wrapping_add(c), 16))"),
    "call moved behind what follows it": ("fold.blood", "    if near && may_move(", "    if (near || !near) && may_move("),
    "step of the pointer": ("print.blood", "part(mut p, m, to, if step { 15 } else { 14 }, false, 0)?", "part(mut p, m, to, 14, false, 0)?"),
    "a signed type that is too small": ("compute.blood", "while bits < 128 && !holds(signed(bits), e.below, e.reach) { bits = bits * 2 }", ""),
    "a place outside its object taken as inside": ("objects.blood", "{ groups[n].loose = true }", "{}"),
    "constants whose address is a number": ("objects.blood", "&& !stays_address(m.f, m.k, m.p, touch.op) { g.write = true }", "&& false { g.write = true }"),
    "zeros behind a text left out": ("tables.blood", "let literal = ends && (gap == 0 ||", "let literal = ends && (gap >= 0 ||"),
    "more texts behind a text left out": ("tables.blood", "    if more < next {\n", "    if more < next && size > 1 { return Stretch { count: size, literal: true, why: \"\" } }\n    if more < next {\n"),
    "a pair the wrong way round": ("structure.blood", "add(mut m, .Pair, [parts[0], parts[1]])", "add(mut m, .Pair, [parts[1], parts[0]])"),
    "the second part of a result is the first": ("express.blood", ".Part { second: from >= 64 }", ".Part { second: false }"),
    "a second part that nobody compares": ("structure.blood", "if !(x.form is .Part { second: false }) || !(y.form is .Part { second: true }) { return .None }", "if !(x.form is .Part { .. }) || !(y.form is .Part { .. }) { return .None }"),
    "a function of the library gets the address of a variable that may overlap another": ("calls.blood", "if m.library[index.to_u64()] != NONE {", "if false {"),
    "an address that goes to the library reaches no other variable": ("objects.blood", "g.loose = g.loose || !(named || told)", "g.loose = g.loose"),
    "memcpy into a variable that may overlap another": ("statements.blood", "if may_share(m, args[0]) { return shared_bytes(", "if false { return shared_bytes("),
    "zeros cut off by a number": ("tables.blood", "far - at < MOST_BYTES && im", "places.find(core.Addr.at(far)).is_none() && im"),
    "zeros behind an address in the same field left out": ("tables.blood", "let ends = next == end || ", "let ends = true || "),
    "a case that its type does not have": ("structure.blood", "if !fits { e =", "if false { e ="),
    "a foreign object takes an ordinary type": ("objects.blood", "loose: !own && size > 1", "loose: false"),
    "a distance on the stack leads into another slot": ("objects.blood", "home: if stack && slot_at(f, at).is_none() { there } else { at }", "home: if stack { there } else { at }"),
    "lives that overlap": ("live.blood", "j += 1 } else { return true }", "j += 1 } else { return false }"),
}


def build(plant=None):
    """The generator, from generate.blood.txt and the packages of the workspace, with or without a mistake in cgen."""
    OUT.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, TMPDIR=os.environ.get("TMPDIR") or str(OUT))
    subprocess.run([sys.executable, str(ROOT / "tools" / "build.py"), "assemble"], check=True, env=env)
    package, workspace, binary = WORKSPACE / NAME, WORKSPACE / "workspace.blood", OUT / "generate"
    listed = workspace.read_text()
    if plant:
        # The workspace is made anew from src/ every time.
        for name, old, new in zip(*[iter(PLANTS[plant])] * 3):
            source = WORKSPACE / "cgen" / name
            text = source.read_text()
            if text.count(old) != 1:
                sys.exit(f"{plant}: the text to replace is there {text.count(old)} times")
            source.write_text(text.replace(old, new))
        binary = OUT / "generate-broken"
    try:
        package.mkdir(exist_ok=True)
        (package / "package.blood").write_text(
            f'Package {{\n    name: "{NAME}"\n    entry: "{NAME}.main"\n    deps: [Dep {{ name: "core" }}, Dep {{ name: "cgen" }}]\n}}\n')
        (package / "main.blood").write_text((HERE / "generate.blood.txt").read_text())
        workspace.write_text(listed.replace("members: [", f'members: ["{NAME}", '))
        subprocess.run(["sh", "-c", '. "$1"; cd "$2"; exec blood build --release "$3" -o "$4"', "sh",
                        str(ROOT / ".tools" / "env.sh"), str(WORKSPACE), NAME, str(binary)], check=True, env=env)
    finally:
        workspace.write_text(listed)
        for f in package.glob("*"):
            if f.is_file():
                f.unlink()
        if package.is_dir() and not any(package.iterdir()):
            package.rmdir()
    return binary


def split(text):
    """Memory, {layout: {id: runs}}, {(id, way): C}, {layout: names}, refusals. T: the variables are where they were, A:
    each has a page of its own."""
    memory, runs, code, names, refused, left_out = "", {"T": {}, "A": {}}, {}, {"T": {}, "A": {}}, {}, 0
    for part in re.split(r"^#", text, flags=re.M)[1:]:
        head, _, body = part.partition("\n")
        kind, _, rest = head.partition(" ")
        if kind == "M":
            memory = body
        elif kind == "N":
            number, _, why = rest.partition(" ")
            refused[int(number)] = why
        elif kind == "C":
            number, way = rest.split()
            code[int(number), way] = body
        else:
            lines = body.splitlines()
            names[kind] |= {l.split()[1]: l.split()[2] for l in lines if l.startswith("S ")}
            left_out += sum(int(l.split()[1]) for l in lines if l.startswith("L "))
            runs[kind][int(rest.split()[0])] = f"T {rest}\n" + "".join(l + "\n" for l in lines if l[0] in "WRCZ")
    return memory, runs, code, names, refused, left_out


NARROW = {"bool": "b", "uint8_t": "b", "int8_t": "B", "uint16_t": "w", "int16_t": "W"}


def narrow(code, name):
    """One letter for each parameter: how a caller widens it. Clang counts on that, although no document says so."""
    head = re.search(rf"^\S.*\b{name}\((.*)\) \{{$", code, re.M)[1]
    return "".join("-" if "*" in p else NARROW.get(p.rsplit(" ", 1)[0], "-") for p in head.split(", "))


def compile_way(way, folder, parts):
    """The runners with every function, {layout: program}, or None. Warnings are returned as text."""
    objects, said = [], ""
    for n in range(parts):
        out = folder / f"{way}-{n}.o"
        done = subprocess.run([*WAYS[way], *FLAGS, str(folder / f"part{n}.c"), "-o", str(out)], capture_output=True, text=True)
        said += done.stderr
        if done.returncode:
            return None, said
        objects.append(str(out))
    made = {}
    for layout in LAYOUTS:
        made[layout] = folder / f"{way}-{layout}"
        done = subprocess.run(["gcc", "-no-pie", "-Wl,-Ttext-segment=0x10000000", *objects, str(folder / "runner.o"), str(folder / "table.o"),
                               str(folder / f"names{layout}.o"), "-o", str(made[layout])], capture_output=True, text=True)
        if done.returncode:
            return None, said + done.stderr
    return made, said


def told(code, line):
    """Whether the C of the function in this line warns that these very constants may not be all."""
    found = re.match(r"(\d+)([ab]) input \d+: constant behind the argument ([0-9a-f]+)", line)
    if not found:
        return False
    text, at = code[int(found[1]), found[2]], int(found[3], 16)
    if not text.startswith("// open"):
        return False
    warned = {int(a, 16) for a in re.findall(r"^// (?:open )?\w*?_([0-9a-f]+):", text, re.M)}
    # Of all constants in the text the last one that begins in front of the address.
    begins = [int(a, 16) for a in re.findall(rf"^static [^=;]*?\b\w+_([0-9a-f]{{6}})_{found[1]}{found[2]}\[", text, re.M)]
    return max((a for a in begins if a <= at), default=0) in warned


def left(code, line):
    """Whether the function gives the address of a copy of constants away, as its C says, where this input shows it: in
    memory or in the result."""
    found = re.match(r"(\d+)([ab]) input \d+: (memory|result|second result|argument)\b", line)
    return bool(found) and "goes to other parts of the program" in code[int(found[1]), found[2]]


def frame_matters(command, text, code, line, layout):
    """Whether this input depends on where the stack lies, which no program decides: asked of the machine, at 400 places."""
    found = re.match(r"(\d+)([ab]) input (\d+): ", line)
    if not found or command[1] != "run" or int(found[1]) % 5:
        return False
    bits = "any" if "whose lowest 4 bits are always the same" in code[int(found[1]), found[2]] else "16"
    kept = re.findall(r"^I (\d+)$", re.search(rf"^#{layout} {found[1]} \d+\n(.*?)^#", text, re.M | re.S)[1], re.M)
    said = subprocess.run([str(command[0]), "frame", found[1], kept[int(found[3]) - 1], layout, bits], check=True, capture_output=True, text=True).stdout
    return said == "matters\n"


def batch(command, ways, totals, folder, without=frozenset()):
    folder.mkdir(parents=True, exist_ok=True)
    done = subprocess.run([str(c) for c in command], capture_output=True, text=True)
    if done.returncode:
        sys.exit(f"the generator ended with {done.returncode}: {done.stderr}")
    text = done.stdout
    memory, runs, code, names, refused, left_out = split(text)
    runs = {k: {i: r for i, r in all.items() if i not in without} for k, all in runs.items()}
    code = {k: c for k, c in code.items() if k[0] not in without}
    names = {k: {n: a for n, a in all.items() if int(re.search(r"_(\d+)[ab]$", n)[1]) not in without} for k, all in names.items()}
    before = totals.copy()
    totals["functions"] += len(runs["T"])
    totals["functions with every variable on its own"] += len(runs["A"])
    totals["left out"] += left_out
    count = {k: sum(r.count("\nR ") for r in all.values()) for k, all in runs.items()}
    totals["runs"] += sum(count.values())
    for i, why in refused.items():
        if "fault in Syringe" in why:
            print(f"{i}: {why}")
            totals["refused by mistake"] += 1
        totals["refused: " + re.sub(r"( at)? 0x[0-9a-f]+|\d+", "", why)] += 1
    keys = sorted(code)
    if not keys:
        return False
    parts = [keys[n::CHUNKS] for n in range(CHUNKS)]
    for n, part in enumerate(parts):
        (folder / f"part{n}.c").write_text(PRELUDE + PAIR + "\n".join(code[k].replace(PAIR, "") for k in part))
    own = [f"fn_401000_{i}{w}" for i, w in keys]
    (folder / "table.c").write_text("".join(f"extern char {n}[];\n" for n in own) + "char *const table[] = {"
                                    + ",".join(own) + "};\nconst char *const narrow[] = {"
                                    + ",".join(f'"{narrow(code[k], n)}"' for k, n in zip(keys, own)) + "};\n")
    # A function whose variables cannot be moved is in both programs, but runs only in one of them.
    names["A"] = names["T"] | names["A"]
    for layout, n, a in [(k, n, a) for k in LAYOUTS for n, a in names[k].items()]:
        # The second array of each pair of neighbours lies elsewhere: see runner.c.
        i = int(a, 16) - 0x620000
        if 0 <= i < 0x100 and i % 64 // (4 << i // 64) == 1:
            names[layout][n] = f"{0x630000 + i:x}"
    for k in LAYOUTS:
        (folder / f"names{k}.s").write_text("".join(f".globl {n}\n.set {n}, 0x{a}\n" for n, a in names[k].items() if n not in set(own))
                                            + '.section .note.GNU-stack,"",@progbits\n')
    # The table of the runner has every function, so the order and the number of the cases have to be the same.
    for k in LAYOUTS:
        (folder / f"cases{k}.txt").write_text(memory + "".join(runs[k].get(i, f"T {i} 0\n") for i in sorted(runs["T"])))
    for source in [HERE / "runner.c", folder / "table.c", *(folder / f"names{k}.s" for k in LAYOUTS)]:
        subprocess.run(["gcc", "-O1", "-fno-pie", "-c", str(source), "-o", str(folder / (source.stem + ".o"))], check=True)
    failed = False
    with ThreadPoolExecutor(2) as pool:
        for way, (binary, said) in zip(ways, pool.map(lambda w: compile_way(w, folder, len(parts)), ways)):
            for w in re.findall(r"\[(-W[a-z0-9=+-]+)\]", said):
                totals[f"warning {way.split('-')[0]} {w}"] += 1
            far = {int(i) for i in re.findall(r"relocation truncated to fit.* against symbol `\w+_(\d+)[ab]'", said)}
            if binary is None and far and not without:
                # Compilers make one address of &x - 0x80000000, which is too far away for the code. Loud, and not the C's fault.
                print(f"{way}: an address too far away for this compiler in {sorted(far)}: left out")
                totals.clear()
                totals.update(before)
                totals["an address too far for the compiler"] += len(far)
                return batch(command, ways, totals, folder, frozenset(far))
            if binary is None:
                print(f"{way} does not compile:\n" + "\n".join(l for l in said.splitlines() if "error" in l or "undefined" in l)[:3000])
                failed = True
                continue
            for layout in LAYOUTS:
                done = subprocess.run([str(binary[layout]), str(folder / f"cases{layout}.txt"), "ubsan" if "ubsan" in way else "O0" if way == "gcc-O0" else "O2"], capture_output=True, text=True)
                ran = [int(l.split()[1]) for l in done.stdout.splitlines() if l.startswith("ran ")]
                if ran != [2 * count[layout]]:
                    print(f"{way}{LAYOUTS[layout]}: {ran} runs, not {2 * count[layout]}")
                    failed = True
                wrong = 0
                for line in done.stdout.splitlines():
                    if line.startswith("ran "):
                        totals[f"runs of C, {way}"] += int(line.split()[1])
                        continue
                    if line.startswith("skipped "):
                        totals[f"faults not compared, {way}"] += int(line.split()[1])
                    elif told(code, line):
                        totals["constants go on, as the text says"] += 1
                    elif left(code, line):
                        totals["the address of constants is given away, as the text says"] += 1
                    elif frame_matters(command, text, code, line, layout):
                        print(f"{way} {line.split(':')[0]}: depends on where the stack lies: not compared")
                        totals["depends on where the stack lies"] += 1
                    else:
                        wrong += 1
                        if wrong <= 12:
                            print(f"{way}{LAYOUTS[layout]}", line)
                        failed = True
                if wrong > 12:
                    print(f"{way}{LAYOUTS[layout]}: {wrong} times wrong")
                if done.returncode not in (0, 1):
                    print(f"{way}: the runner ended with {done.returncode} {done.stderr[-500:]}")
                    failed = True
    return failed


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--first", type=int, default=0)
    p.add_argument("--count", type=int, default=1000)
    p.add_argument("--inputs", type=int, default=20)
    p.add_argument("--batch", type=int, default=1000)
    p.add_argument("--ways", default=",".join(WAYS))
    p.add_argument("--show", type=int)
    p.add_argument("--file")
    p.add_argument("--plant")
    p.add_argument("--no-build", action="store_true")
    p.add_argument("--no-warnings", action="store_true", help="compile without -Wall -Wextra, which take gcc most of its time")
    o = p.parse_args()
    if o.no_warnings:
        FLAGS[:] = [f for f in FLAGS if f not in ("-Wall", "-Wextra")] + ["-w"]
    if o.plant:
        missed = 0
        for name in PLANTS if o.plant == "all" else [o.plant]:
            totals, seen = collections.Counter(), io.StringIO()
            with contextlib.redirect_stdout(seen):
                noticed = batch([build(name), "run", o.first, o.count, o.inputs], o.ways.split(","), totals, OUT / "plant")
            lines = [l for l in seen.getvalue().splitlines() if " input " in l or "are wrong" in l or "fault in" in l or "compile" in l]
            print(f"{'noticed' if noticed else 'MISSED '}  {name}: {lines[0][:150] if lines else ''} ({totals['functions']} functions)", flush=True)
            missed += not noticed
        return 1 if missed else 0
    generate = OUT / "generate" if o.no_build else build()
    if o.show is not None:
        subprocess.run([str(generate), "show", str(o.show)], check=True)
        text = subprocess.run([str(generate), "run", str(o.show), "1", str(o.inputs)], check=True, capture_output=True, text=True).stdout
        for way, c in split(text)[2].items():
            print(f"// {way[1]}\n{c}")
        return 0
    totals, bad, ways = collections.Counter(), 0, o.ways.split(",")
    if o.file:
        command = [generate, "text", pathlib.Path(o.file).read_text(), "plain", o.inputs]
        text = subprocess.run([str(c) for c in command], check=True, capture_output=True, text=True).stdout
        for (_, way), c in split(text)[2].items():
            print(f"// {way}\n{c}")
        bad = batch(command, ways, totals, OUT / "file")
        o.count = 0
    for first in range(o.first, o.first + o.count, o.batch):
        bad += batch([generate, "run", first, min(o.batch, o.first + o.count - first), o.inputs], ways, totals, OUT / "batch")
        print(f"up to {min(first + o.batch, o.first + o.count)}: {totals['functions']} functions, {totals['runs']} runs, "
              f"{bad} batches with something wrong", flush=True)
        if bad >= 3:
            break
    for name, n in sorted(totals.items()):
        print(f"{n:10} {name}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
