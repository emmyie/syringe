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
import shutil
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
    "the end of one list taken for the end of the next": ("tables.blood", "&& (x.at >= end || x.home >= end)", "&& false"),
    "a reference into a list of texts taken for its end": ("tables.blood", "if !cut || !begins_here(im, end) { return .None }", "if !cut || next_place(places, x.home, end + 1) != end { return .None }"),
    "a zero with something else behind it taken for the empty text": ("tables.blood", "at + 1 < end && (text_size(im, at + 1) ?? 0) >= 4", "true"),
    "a variable taken for the end of a function": ("objects.blood", "if im.executable(start) || t.at > (section_end(im, start) ?? u64.MAX) { return false }", "",
        "address.blood", "if m.objects[o.to_u64()].code && at != m.objects[o.to_u64()].start { fail", "if false { fail"),
    "a quotient of two addresses is not in doubt": ("distances.blood", ".Binary { .. } | .DivideWide { .. } => {}", ".Binary { op: .Subtract } => {}"),
    "a sum of two addresses is not in doubt": ("distances.blood", ".Binary { .. } | .DivideWide { .. } => {}", ".Binary { op: .Add } => { return .None }\n        .Binary { .. } | .DivideWide { .. } => {}"),
    "a text though a short one follows it that may be a number": ("tables.blood", "(text_size(im, at) ?? 0) >= 4 || is_empty_text(im, at, end)\n}", "text_size(im, at) is .Some(_) || is_empty_text(im, at, end)\n}"),
    "a text though what follows it is read as a number": ("tables.blood", "if r.read > 1 { return false }", ""),
    "a text though a number follows it at once": ("tables.blood", "if gap == 0 && !apart {", "if false {", "tables.blood", "let literal = ends && apart && (", "let literal = ends && ("),
    "a list of texts ends at the first word that is none": ("tables.blood", "if !cut || !begins_here(im, end) { return .None }", "if !cut { return .None }"),
    "a table with texts of its own though their address counts": ("cells.blood", "let free = !address_counts(m, of, groups, n, texts)", "let free = true"),
    "copied and declared at once": ("tables.blood", "if at.wrapping_sub(g.start) <= g.data.len() { return true }", "if at.wrapping_sub(g.start) <= g.data.len() { return false }"),
    "a text in a table that is declared somewhere else": ("tables.blood", "if at.wrapping_sub(to) <= size { return true }", "if at.wrapping_sub(to) <= size { return false }"),
    "two variables are one if they are near": ("objects.blood", "&& s.start < until))", "&& s.start < until + 8))"),
    "an address that the pointer can lead to taken for an end": ("objects.blood", "if from.len() > 0 && !leads_there && moves(f, other)", "if from.len() > 0"),
    "constants copied that are calculated with": ("objects.blood", """                    for x in from { if place_of(f.ops[x.to_u64()].kind) != at { return false } }
                }
                _ => return false""", """                    for x in from { if place_of(f.ops[x.to_u64()].kind) != at { return false } }
                }
                _ => {}"""),
    "no pointer from elsewhere leads to a nameless variable": ("objects.blood", "used && (reach.write || (g.write && reach.read))", "false"),
    "a pointer that is read from never leads to a nameless variable": ("objects.blood", "(g.write && reach.read)", "false"),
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
    "an index in a signed type without a proof": ("address.blood", "if product || unknown > 1 || known > 1u64 << 62 { .Bare } else { .Signed }", ".Signed"),
    "an index that lost its upper bits": ("address.blood", "if size > 1 && (m.k.cut[id.to_u64()] || signed_length(by) > FAR) { return .Number }", ""),
    "a shortened number is not followed": ("facts.blood", "if through { k.cut[i] = true; work.push(u) }", "let _ = through"),
    "the other term is the pointer": ("types.blood", "if t.1 == 1 && (sorts[t.0.to_u64()] == .Address || sorts[t.0.to_u64()] == .Unclear)]", "if t.1 == 1 && !(sorts[t.0.to_u64()] == .Address)]"),
    "signed overflow": ("compute.blood", "!(bits >= w && (on_bits || !is_signed(ty)))", "!(bits >= w)"),
    "product of small numbers as int": ("compute.blood", "reach: a.reach + b.reach + (if a.below && b.below { 1 } else { 0 })", "reach: std.num.min(a.reach + b.reach, 31)"),
    "signed shift by the width": ("express.blood", "let last = literal(mut m, (w - 1).to_u64(), false)", "let last = literal(mut m, w.to_u64(), false)"),
    "smallest number by -1 in int": ("fold.blood", "k.spread[op.args[0].index()] >= op.bits - 1", "false"),
    "comparison of mixed signs": ("compute.blood", "if is_signed(common(a.ty, b.ty)) || (!a.below && !b.below) { return (a, b) }", "if a.reach < 1000 { return (a, b) }"),
    "load moved over a store": ("fold.blood", "p.barrier[id.to_u64()] >= k.place[m] && ", ""),
    "phis one after the other": ("merge.blood", "if (readers.lookup(m.to) ?? 0) > 0 { waiting.push(m); continue }", ""),
    "leading zeros of 0": ("express.blood", "let some = compared(mut m, .NotEqual, x, zero)", "let some = compared(mut m, .GreaterEqual, x, zero)"),
    "left shift of a negative number": ("compute.blood", "let exact = !e.below && holds(ty, false, e.reach + most) && most < ty_bits(ty)", "let exact = most < ty_bits(ty) && is_signed(ty)"),
    "ordinary types for all memory": ("address.blood", "loose: bits > 8, kept: false }", "loose: false, kept: false }"),
    "wide division that does not stop": ("statements.blood", "    out.push(trap_if(mut m, mut t, when))\n    let v = m.h.of[i]", "    let _ = when\n    let v = m.h.of[i]"),
    "constants of more than 64 bits not read": ("express.blood", "        let c = constant(m.f, b.raw) ?? std.u64.MAX\n", "        let c = if w > 64 { std.u64.MAX } else { constant(m.f, b.raw) ?? std.u64.MAX }\n"),
    "symbols say where an index stays": ("objects.blood", "if j == n || b.stack || b.data.len() > 0 {", "if j == n || b.stack || b.data.len() > 0 || (a.symbol != NONE && b.symbol != NONE) {"),
    "table with a wrong byte": ("tables.blood", "out.push(v.to_u8())\n    }\n    g.data = out", "out.push(if n == 1 { v.to_u8() ^ 1 } else { v.to_u8() })\n    }\n    g.data = out"),
    "table too short": ("tables.blood", ".Bytes { count: c } => count = std.num.max(count, from.wrapping_add(c))", ".Bytes { count: c } => count = std.num.max(count, std.num.min(from.wrapping_add(c), 16))"),
    "call moved behind what follows it": ("fold.blood", "    if near && may_move(", "    if (near || !near) && may_move("),
    "step of the pointer": ("print.blood", "part(mut p, m, to, if step { 15 } else { 14 }, false, 0)?", "part(mut p, m, to, 14, false, 0)?"),
    "a signed type that is too small": ("compute.blood", "while bits < 128 && !holds(signed(bits), e.below, e.reach) { bits = bits * 2 }", ""),
    "a place outside its object taken as inside": ("objects.blood", "{ groups[n].loose = true }", "{}"),
    "constants whose address is a number": ("objects.blood", "&& (!stays_address(m.f, m.k, m.p, touch.op) || is_counted(m, touch.op) || (g.symbol == NONE && gets_out(m, touch.op, false))) { g.write = true }", "&& false { g.write = true }"),
    "zeros behind a text left out": ("tables.blood", "let literal = ends && (gap == 0 ||", "let literal = ends && (gap >= 0 ||"),
    "more texts behind a text left out": ("tables.blood", "    if more < next {\n", "    if more < next && size > 1 { return Stretch { count: size, literal: true, why: \"\" } }\n    if more < next {\n"),
    "a pair the wrong way round": ("structure.blood", "add(mut m, .Pair, [parts[0], parts[1]])", "add(mut m, .Pair, [parts[1], parts[0]])"),
    "the second part of a result is the first": ("express.blood", ".Part { second: from >= 64 }", ".Part { second: false }"),
    "a second part that nobody compares": ("structure.blood", "if !(x.form is .Part { second: false }) || !(y.form is .Part { second: true }) { return .None }", "if !(x.form is .Part { .. }) || !(y.form is .Part { .. }) { return .None }"),
    "a pointer that compilers can follow": ("finish.blood", """    mark(mut p, "*")
    keyword(mut p, "volatile")
    space(mut p)
""", """    mark(mut p, "*")
"""),
    "constants that say where a shared variable lies": ("cells.blood", "secret = secret || m.objects[object.to_u64()].through != NONE", "secret = false"),
    "an address that goes to the library reaches no other variable": ("objects.blood", "g.loose = g.loose || !(named || told)", "g.loose = g.loose"),
    "zeros behind an address in the same field left out": ("tables.blood", "let ends = next == end || ", "let ends = true || "),
    "a case that its type does not have": ("structure.blood", "if !fits { e =", "if false { e ="),
    "a foreign object takes an ordinary type": ("objects.blood", "loose: !own && size > 1", "loose: false"),
    "a distance on the stack leads into another slot": ("objects.blood", "home: if stack && slot_at(f, at).is_none() { there } else { at }", "home: if stack { there } else { at }"),
    "lives that overlap": ("live.blood", "j += 1 } else { return true }", "j += 1 } else { return false }"),
}


# Mistakes in putting many functions into one text. They are run with --joined, and only if cgen can do that.
JOIN_PLANTS = {
    "joined: an argument is cut off for a function that is not there": ("join_uses.blood", "(!sure && size_of(is.params[k]) < size_of(from))", "false"),
    "joined: a result is cut off by the declaration": ("join_uses.blood", "if !sure && size_of(is.ty) < size_of(site.ty) { return .None }", ""),
    "joined: one caller says that a function never returns": ("join.blood", "stops = stops && x.stops", "stops = stops || x.stops"),
    "joined: arguments left out for a function that is not there": ("join_uses.blood", "if !sure { return .None }\n        for k in", "for k in"),
    "joined: zeros for a function that is not there": ("join_uses.blood", "if !sure { return .None }\n        plan.missing", "plan.missing"),
    "joined: a text says where another function's array ends": ("join.blood", "if constant || !open { continue }", "continue"),
    "joined: overlapping variables taken for two": ("join.blood", "open = open || x.array || overlaps(starts, at, (size_of(x.ty) / 8).to_u64())", "open = open || x.array"),
    "joined: a local variable hides what the file calls the same": ("join.blood", "while taken.contains(name) || is_hidden(local, users, name) {", "while taken.contains(name) {"),
    "joined: two tables of one name": ("join.blood", 'while all.taken.contains(free) { free = "${name}_$count"; count += 1 }', "if all.taken.contains(free) { continue }"),
    "joined: a result fills the register with its sign": ("join_uses.blood", "if y.0 > x.0 && x.1 {", "if false {"),
}
CAN_JOIN = (HERE.parent / "join.blood").exists() and (HERE / "joined.blood.txt").exists()
if CAN_JOIN:
    PLANTS.update(JOIN_PLANTS)


def put_in(plant, folder):
    """Put a mistake into the cgen there."""
    for name, old, new in zip(*[iter(PLANTS[plant])] * 3):
        source = folder / name
        text = source.read_text()
        if text.count(old) != 1:
            sys.exit(f"{plant}: the text to replace is there {text.count(old)} times")
        source.write_text(text.replace(old, new))


def package_test_that_notices(plant):
    """The first test of the package that fails with this mistake, or nothing."""
    tree = OUT / "tree"
    shutil.rmtree(tree, ignore_errors=True)
    for name in ("src", "tools"):
        shutil.copytree(ROOT / name, tree / name)
    (tree / ".tools").symlink_to((ROOT / ".tools").resolve())
    put_in(plant, tree / "src" / "cgen")
    done = subprocess.run([sys.executable, str(tree / "tools" / "build.py"), "test", "cgen"], capture_output=True, text=True)
    failed = re.search(r"assert failed in cgen:cgen\.(.*?)#", done.stdout + done.stderr)
    if done.returncode and not failed:
        sys.exit(f"{plant}: the tests of the package do not run\n{(done.stdout + done.stderr)[-2000:]}")
    return failed and failed.group(1)


# Whether cgen can put many functions into one text yet, and has the program that tries it.
NO_JOIN = "fn all_together(mut out: str, first: u64, count: u64, inputs: u64) needs { std.sys.Stdio } {}\n"


def build(plant=None):
    """The generator, from generate.blood.txt and the packages of the workspace, with or without a mistake in cgen."""
    OUT.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, TMPDIR=os.environ.get("TMPDIR") or str(OUT))
    subprocess.run([sys.executable, str(ROOT / "tools" / "build.py"), "assemble"], check=True, env=env)
    package, workspace, binary = WORKSPACE / NAME, WORKSPACE / "workspace.blood", OUT / "generate"
    listed = workspace.read_text()
    if plant:
        # The workspace is made anew from src/ every time.
        put_in(plant, WORKSPACE / "cgen")
        binary = OUT / "generate-broken"
    try:
        package.mkdir(exist_ok=True)
        (package / "package.blood").write_text(
            f'Package {{\n    name: "{NAME}"\n    entry: "{NAME}.main"\n    deps: [Dep {{ name: "core" }}, Dep {{ name: "cgen" }}]\n}}\n')
        (package / "main.blood").write_text((HERE / "generate.blood.txt").read_text())
        (package / "joined.blood").write_text((HERE / "joined.blood.txt").read_text() if CAN_JOIN else NO_JOIN)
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
    memory, runs, code, names, refused, left_out, heads = "", {"T": {}, "A": {}}, {}, {"T": {}, "A": {}}, {}, 0, {}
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
        elif kind == "H":
            number, way = rest.split()
            heads[int(number), way] = body
        elif kind == "S":
            names["T"] |= {l.split()[1]: l.split()[2] for l in body.splitlines()}
        else:
            lines = body.splitlines()
            names[kind] |= {l.split()[1]: l.split()[2] for l in lines if l.startswith("S ")}
            left_out += sum(int(l.split()[1]) for l in lines if l.startswith("L "))
            runs[kind][int(rest.split()[0])] = f"T {rest}\n" + "".join(l + "\n" for l in lines if l[0] in "WRCZ")
    return memory, runs, code, names, refused, left_out, heads


JOINED = 16      # as in the generator
# Breaking these makes no wrong C, so no run can notice it. They stay here so that nobody tries again.
NO_FAULT = {
    "zeros cut off by a number": "tables.blood, 'far - at < MOST_BYTES && im' with places.find(far).is_none(): constants whose end is less certain are declared, not copied",
}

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


def frame_matters(command, text, code, line, layout):
    """What about the stack this input depends on, though no program decides it: asked of the machine, at 400 places. Empty if
    it does not."""
    found = re.match(r"(\d+)([ab]) input (\d+): ", line)
    if not found or command[1] not in ("run", "joined") or int(found[1]) % 5:
        return ""
    bits = "any" if "whose lowest 4 bits are always the same" in code[int(found[1]), found[2]] else "16"
    order = "order" if "how its variables lie counts" in code[int(found[1]), found[2]] else "same"
    kept = re.findall(r"^I (\d+)$", re.search(rf"^#{layout} {found[1]} \d+\n(.*?)^#", text, re.M | re.S)[1], re.M)
    said = subprocess.run([str(command[0]), "frame", found[1], kept[int(found[3]) - 1], layout, bits, order], check=True, capture_output=True, text=True).stdout
    return said.strip()


def batch(command, ways, totals, folder, without=frozenset()):
    folder.mkdir(parents=True, exist_ok=True)
    done = subprocess.run([str(c) for c in command], capture_output=True, text=True)
    if done.returncode:
        sys.exit(f"the generator ended with {done.returncode}: {done.stderr}")
    text = done.stdout
    memory, runs, code, names, refused, left_out, heads = split(text)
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
    texts = ["\n".join(code[k] for k in part) for part in parts]
    if heads:
        # Functions in one text stay together, behind the declarations for all of them.
        groups = ["\n".join([heads[h]] + [code[k] for k in keys if (k[0] // JOINED * JOINED, k[1]) == h]) for h in sorted(heads)]
        texts = ["\n".join(groups[n::CHUNKS]) for n in range(CHUNKS)]
    for n, body in enumerate(texts):
        (folder / f"part{n}.c").write_text(PRELUDE + PAIR + body.replace(PAIR, ""))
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
                    elif excuse := frame_matters(command, text, code, line, layout):
                        print(f"{way} {line.split(':')[0]}: {excuse}: not compared")
                        totals[f"not compared: {excuse}"] += 1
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
    p.add_argument("--small", action="store_true", help="only the two small kinds of function, for a fault that shows in few of them")
    p.add_argument("--joined", action="store_true", help="16 functions at a time in one text, with one declaration for each name")
    p.add_argument("--count", type=int, default=1000)
    p.add_argument("--inputs", type=int, default=20)
    p.add_argument("--batch", type=int, default=1000)
    p.add_argument("--ways", default=",".join(WAYS))
    p.add_argument("--show", type=int)
    p.add_argument("--file")
    p.add_argument("--plant", nargs="+", metavar="NAME", help="these, or all: ends with an error if one is not noticed")
    p.add_argument("--share", default="1/1", help="with --plant all: only this part of them, as 2/3, each in a folder of its own")
    p.add_argument("--then", type=int, help="the first of --count other functions, for the plants that the first ones do not show")
    p.add_argument("--no-build", action="store_true")
    p.add_argument("--no-warnings", action="store_true", help="compile without -Wall -Wextra, which take gcc most of its time")
    o = p.parse_args()
    if o.small:
        o.first += 1 << 40
    if o.no_warnings:
        FLAGS[:] = [f for f in FLAGS if f not in ("-Wall", "-Wextra")] + ["-w"]
    if o.plant:
        share, of = map(int, o.share.split("/"))
        names, missed, by_package = list(PLANTS)[share - 1::of] if o.plant == ["all"] else o.plant, [], 0
        few = min(480, o.count)
        clean, plain = set(), build()
        for name in names:
            command, how = build(name), "joined" if name in JOIN_PLANTS else "run"
            # Most are noticed after a few functions.
            tries = [(o.first, few, o.ways), (o.first + few, o.count - few, o.ways)]
            if o.then is not None:
                tries += [(o.then, few, "gcc-O0,gcc-O2"), (o.then + few, o.count - few, "gcc-O0,gcc-O2")]
            for first, count, ways in tries:
                if not count:
                    continue
                # What goes wrong without the mistake too shows nothing.
                before = io.StringIO()
                with contextlib.redirect_stdout(before):
                    wrong = (how, first, count, ways) not in clean and batch([plain, how, first, count, o.inputs], ways.split(","), collections.Counter(), OUT / "plant")
                if wrong:
                    sys.exit(before.getvalue()[:1000] + f"without any mistake put in, functions {first} to {first + count} are not clean with {ways}: no plant can be judged by them")
                clean.add((how, first, count, ways))
                totals, seen = collections.Counter(), io.StringIO()
                with contextlib.redirect_stdout(seen):
                    noticed = batch([command, how, first, count, o.inputs], ways.split(","), totals, OUT / "plant")
                if noticed:
                    break
            lines = [l for l in seen.getvalue().splitlines() if " input " in l or "are wrong" in l or "fault in" in l or "compile" in l]
            if not noticed:
                # Some mistakes need a program that no random function makes.
                test = package_test_that_notices(name)
                if test:
                    by_package += 1
                    print(f"noticed  {name}: only by the package's test \"{test}\"", flush=True)
                    continue
                missed.append(name)
            print(f"{'noticed' if noticed else 'MISSED '}  {name}: {lines[0][:150] if lines else ''} ({totals['functions']} functions)", flush=True)
        print(f"{'ERROR: ' if missed else ''}{len(names) - len(missed)} of {len(names)} plants noticed ({by_package} only by the package's tests), {len(missed)} missed" + "".join(f"\n    {m}" for m in missed))
        for name, why in NO_FAULT.items():
            print(f"no fault  {name}: {why}")
        return 1 if missed else 0
    if o.joined and not CAN_JOIN:
        sys.exit("--joined: this cgen cannot put many functions into one text: join.blood or tests/joined.blood.txt is missing")
    generate = OUT / "generate" if o.no_build else build()
    if o.show is not None:
        subprocess.run([str(generate), "show", str(o.show)], check=True)
        text = subprocess.run([str(generate), "run", str(o.show), "1", str(o.inputs)], check=True, capture_output=True, text=True).stdout
        for way, c in split(text)[2].items():
            print(f"// {way[1]}\n{c}")
        return 0
    totals, bad, ways = collections.Counter(), 0, o.ways.split(",")
    if o.joined and (o.first % JOINED or o.count % JOINED or o.batch % JOINED):
        sys.exit(f"--joined puts {JOINED} functions into each text: --first, --count and --batch have to be multiples of that")
    if o.joined:
        # Calls that differ from the declaration go through a cast on purpose. The functions called are none of the C's.
        WAYS["clang-ubsan"] = [*WAYS["clang-ubsan"], "-fno-sanitize=function"]
    if o.file:
        command = [generate, "text", pathlib.Path(o.file).read_text(), "plain", o.inputs, o.first]
        text = subprocess.run([str(c) for c in command], check=True, capture_output=True, text=True).stdout
        for (_, way), c in split(text)[2].items():
            print(f"// {way}\n{c}")
        bad = batch(command, ways, totals, OUT / "file")
        o.count = 0
    for first in range(o.first, o.first + o.count, o.batch):
        bad += batch([generate, "joined" if o.joined else "run", first, min(o.batch, o.first + o.count - first), o.inputs], ways, totals, OUT / "batch")
        print(f"up to {min(first + o.batch, o.first + o.count)}: {totals['functions']} functions, {totals['runs']} runs, "
              f"{bad} batches with something wrong", flush=True)
        if bad >= 3:
            break
    for name, n in sorted(totals.items()):
        print(f"{n:10} {name}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
