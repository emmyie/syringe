#!/usr/bin/env python3
"""Write a Blood program shaped like a decompiler, for build measurements.

The same arguments always give the same files. The code of one module does not
depend on how modules are spread over packages, apart from the package prefix
in names, so layouts can be compared.

    gen.py OUT --lines 100000 --packages 10 --shape mixed
    gen.py OUT --edit fn      # change one function body in a middle module
    gen.py OUT --edit type    # add a field to a type that every module uses
"""

import argparse
import json
import random
import re
from pathlib import Path

WINDOW = 6  # a module calls only the 6 modules before it
GROUP = 20  # modules per group file; main calls the groups


class Module:
    def __init__(self, i, seed, shape):
        self.i = i
        self.name = f"m{i:04}"
        self.rng = random.Random(seed * 1_000_003 + i)
        self.shape = shape
        self.out = []
        self.tests = []
        self.calls = []  # expressions in `x` that `run` combines

    def add(self, text):
        self.out.append(text)

    def other(self, value):
        """A call into an earlier module, or the value itself."""
        if self.i == 0:
            return value
        j = self.rng.randrange(max(0, self.i - WINDOW), self.i)
        return f"@{j}@.m{j:04}.leaf({value})"

    def base(self):
        return "@base@.base"

    def run_test(self, expr):
        n = len(self.tests)
        self.tests.append(
            f'test "{self.name} case {n}" {{\n    assert {expr} < std.u64.MAX\n}}\n'
        )

    def head(self):
        self.add(f"""pub fn leaf(x: u64) -> u64 {{
    let k: u64 = 17u64 // edit-me
    x.wrapping_mul(k).wrapping_add({self.i}u64)
}}
""")
        self.calls.append("leaf(x)")

    def finish(self):
        # A long `run` would be a huge function of its own, so it is cut up.
        parts = [self.calls[a : a + 25] for a in range(0, len(self.calls), 25)]
        for p, part in enumerate(parts):
            body = "".join(f"    acc = acc.wrapping_add({c})\n" for c in part)
            self.add(f"""priv fn part{p}(x: u64) -> u64 {{
    let acc: u64 = 0u64
{body}    acc
}}
""")
        body = "".join(f"    acc = acc.wrapping_add(part{p}(x))\n" for p in range(len(parts)))
        self.add(f"""pub fn run(x: u64) -> u64 {{
    let acc: u64 = 0u64
{body}    acc
}}
""")
        self.run_test("run(3u64)")


# --- shapes ------------------------------------------------------------------


def shape_enum(m, variants=72):
    """One big instruction enum and large matches over all of it."""
    fields = [i % 3 for i in range(variants)]
    decl = []
    for i, f in enumerate(fields):
        decl.append(f"    V{i}" + ["", " { a: u64 }", " { a: u64, b: u64 }"][f])
    m.add("@derive(Copy, Eq)\npub enum Ins {\n" + "\n".join(decl) + "\n}\n")

    def pat(i, bind):
        return f".V{i}" + ["", " { a }", " { a, b }"][fields[i]] if bind else f".V{i}" + ["", " { .. }", " { .. }"][fields[i]]

    def val(i):
        return ["{k}u64", "a.wrapping_add({k}u64)", "a.wrapping_mul(b)"][fields[i]].format(k=m.rng.randrange(1, 999))

    m.add("pub fn name(ins: Ins) -> str {\n    match ins {\n" + "".join(
        f'        {pat(i, False)} => "op{i}"\n' for i in range(variants)) + "    }\n}\n")
    m.add("pub fn eval(ins: Ins) -> u64 {\n    match ins {\n" + "".join(
        f"        {pat(i, True)} => {val(i)}\n" for i in range(variants)) + "    }\n}\n")
    m.add("pub fn arity(ins: Ins) -> u64 {\n    match ins {\n" + "".join(
        f"        {pat(i, False)} => {fields[i]}u64\n" for i in range(variants)) + "    }\n}\n")

    def make(i, x):
        return f".V{i}" + ["", f" {{ a: {x} }}", f" {{ a: {x}, b: {i}u64 }}"][fields[i]]

    m.add(f"pub fn decode(x: u64) -> Ins {{\n    let at = {m.base()}.Span.new(x, x.wrapping_add(4u64))\n    match x % {variants}u64 {{\n"
          + "".join(f"        {i} => {make(i, 'at.lo')}\n" for i in range(variants - 1))
          + f"        _ => {make(variants - 1, 'at.hi')}\n    }}\n}}\n")
    m.add("pub fn rewrite(ins: Ins) -> Ins {\n    match ins {\n" + "".join(
        f"        {pat(i, True)} => {make((i + 1) % variants, ['1u64', 'a', 'b'][fields[i]])}\n"
        for i in range(variants)) + "    }\n}\n")
    m.add(f"""pub fn step(x: u64) -> u64 {{
    let ins = decode(x)
    let next = rewrite(ins)
    let same: u64 = if ins == next {{ 1u64 }} else {{ 0u64 }}
    let text = name(next)
    eval(ins).wrapping_add(arity(next)).wrapping_add(text.len()).wrapping_add(same)
}}
""")
    m.calls.append("step(x)")
    for t in range(3):
        m.run_test(f"step({t}u64)")


def shape_small(m, count=55):
    """Many small functions that call each other."""
    for k in range(count):
        call = f"small{m.rng.randrange(k)}(y % 7u64)" if k % 5 == 4 else m.other("y % 9u64") if k % 11 == 3 else "y"
        m.add(f"""pub fn small{k}(x: u64) -> u64 {{
    let at = {m.base()}.Span.new(x, x.wrapping_add({k}u64))
    let y = at.lo.wrapping_mul({m.rng.randrange(3, 999)}u64) ^ at.hi
    if y % 2u64 == 0u64 {{ {call} }} else {{ y >> {m.rng.randrange(1, 9)}u64 }}
}}
""")
        m.calls.append(f"small{k}(x)")
    for t in range(3):
        m.run_test(f"small{m.rng.randrange(count)}({t}u64)")


def shape_huge(m, count=2, blocks=28):
    """A few functions of hundreds of lines with loops, lists and maps."""
    for k in range(count):
        body = [f"""pub fn huge{k}(x: u64) -> u64 {{
    let acc: u64 = x
    let list: Vec<{m.base()}.Span> = []
    let seen: Map<u64, u64> = Map.new<u64, u64>()"""]
        for b in range(blocks):
            c = m.rng.randrange(3, 999)
            body.append(f"""    let v{b} = acc.wrapping_mul({c}u64) >> 3u64
    for i in 0u64..v{b} % 4u64 + 1u64 {{
        list.push({m.base()}.Span.new(i, v{b}))
        if (v{b} ^ i) % 3u64 == 0u64 {{ seen.insert(i.wrapping_add({b}u64), v{b}) }}
    }}
    if seen.contains(v{b} % 5u64) {{ acc = acc.wrapping_add({b}u64) }} else {{ acc ^= {m.other(f'v{b}') if b % 9 == 0 else f'v{b}'} }}
    let w{b}: u64 = match v{b} % 4u64 {{ 0 => acc, 1 => v{b}, 2 => {c}u64, _ => list.len() }}
    acc = acc.wrapping_add(w{b})""")
        body.append("""    for s in list { acc = acc.wrapping_add(s.hi) }
    acc.wrapping_add(seen.len())
}
""")
        m.add("\n".join(body))
        m.calls.append(f"huge{k}(x)")
        m.run_test(f"huge{k}({k}u64)")


def shape_generic(m, types=12):
    """Own types, each pushed through generic functions and structs."""
    for t in range(types):
        m.add(f"""@derive(Copy, Eq)
pub struct Item{t} {{ at: {m.base()}.Span, rank: u64, tag: u{(8, 16, 32)[t % 3]} }}

pub impl {m.base()}.Weigh for Item{t} {{
    fn weigh(x: Item{t}) -> u64 {{ x.rank.wrapping_add(x.at.lo).wrapping_add(x.tag.to_u64()) }}
}}

pub fn use{t}(x: u64) -> u64 {{
    let items: Vec<Item{t}> = []
    for i in 0u64..x % 5u64 + 2u64 {{
        items.push(Item{t} {{ at: {m.base()}.Span.new(i, x), rank: i.wrapping_mul({m.rng.randrange(3, 99)}u64), tag: i.to_u{(8, 16, 32)[t % 3]}() }})
    }}
    let stack: {m.base()}.Stack<Item{t}> = {m.base()}.Stack.new<Item{t}>()
    for it in items {{ stack.push(it) }}
    let index = {m.base()}.index_by<Item{t}>(items)
    let kept = {m.base()}.keep_heavy<Item{t}>(items, x)
    let pairs = {m.base()}.pair_up<u64, Item{t}>(x, items[0])
    {m.base()}.total<Item{t}>(items)
        .wrapping_add({m.base()}.heaviest<Item{t}>(kept))
        .wrapping_add(stack.weight<Item{t}>())
        .wrapping_add(index.len())
        .wrapping_add(pairs.len())
}}
""")
        m.calls.append(f"use{t}(x)")
    for t in range(3):
        m.run_test(f"use{m.rng.randrange(types)}({t}u64)")


def shape_data(m, types=9):
    """Structs holding strings, lists, maps and sets of our own types."""
    for t in range(types):
        m.add(f"""pub struct Node{t} {{
    id: u64,
    at: {m.base()}.Span,
    label: str,
    preds: Vec<u32>,
    succs: Vec<u32>,
}}

pub struct Graph{t} {{
    nodes: Vec<Node{t}>,
    by_label: Map<str, u64>,
    live: Set<u64>,
}}

pub fn build{t}(size: u64) -> Graph{t} {{
    let g = Graph{t} {{ nodes: [], by_label: Map.new<str, u64>(), live: Set.new<u64>() }}
    for i in 0u64..size {{
        let label = "n$i"
        g.by_label.insert(label.clone(), i)
        let n = Node{t} {{ id: i, at: {m.base()}.Span.new(i, i.wrapping_add({t}u64)), label: move label, preds: [], succs: [] }}
        if i % {m.rng.randrange(2, 5)}u64 == 0u64 {{ let _ = g.live.insert(i) }}
        g.nodes.push(move n)
    }}
    for i in 1u64..size {{
        g.nodes[i].preds.push(i.wrapping_sub(1u64).to_u32())
        g.nodes[i - 1u64].succs.push(i.to_u32())
    }}
    g
}}

pub fn walk{t}(x: u64) -> u64 {{
    let g = build{t}(x % 6u64 + 3u64)
    let acc: u64 = {m.other("x % 5u64")}
    let work: Vec<u64> = [0u64]
    while work.len() > 0u64 {{
        let at = work.pop() ?? 0u64
        for s in g.nodes[at].succs {{ work.push(s.to_u64()) }}
        if g.live.contains(at) {{ acc = acc.wrapping_add(g.nodes[at].at.hi) }}
        acc = acc.wrapping_add(g.nodes[at].label.len()).wrapping_add(g.nodes[at].preds.len())
    }}
    acc.wrapping_add(g.by_label.len())
}}
""")
        m.calls.append(f"walk{t}(x)")
    for t in range(4):
        m.run_test(f"walk{m.rng.randrange(types)}({t}u64)")


def shape_tables(m, rows=430):
    """Constant decode tables, one row per line."""
    m.add("@derive(Copy)\npub struct Row { mask: u32, value: u32, name: u32, ops: [u8; 4] }\n")
    body = "".join(
        f"    Row {{ mask: {m.rng.randrange(1 << 32)}u32, value: {m.rng.randrange(1 << 32)}u32, "
        f"name: {i}u32, ops: [{m.rng.randrange(256)}u8, {m.rng.randrange(256)}u8, 0u8, {i % 7}u8] }},\n"
        for i in range(rows))
    m.add(f"pub const TABLE: [Row; {rows}] = [\n{body}]\n")
    m.add(f"""pub fn find(word: u32) -> u64 {{
    let at = {m.base()}.Span.new(word.to_u64(), {rows}u64)
    for i in 0u64..at.hi {{
        let r = TABLE[i]
        if (word & r.mask) == r.value {{ return r.name.to_u64() }}
    }}
    at.lo
}}
""")
    m.calls.append("find(x.to_u32())")
    m.run_test("find(5u32)")


def shape_tests(m, funcs=12, cases=90):
    """A little code and very many test blocks."""
    shape_small(m, funcs)
    for c in range(cases):
        k = m.rng.randrange(funcs)
        m.tests.append(f"""test "{m.name} many {c}" {{
    let a = small{k}({c}u64)
    let b = small{k}({c}u64)
    assert a == b
}}
""")


LAYERS = [
    "std.sys.MemFs", "std.sys.Clock.Fixed", "std.sys.Stdio.Null", "std.sys.Random.Fixed",
    "std.sys.Fs.Empty", "std.sys.MemFs, std.sys.Clock.Fixed", "std.sys.MemFs, std.sys.Stdio.Null",
    "std.sys.Clock.Fixed, std.sys.Random.Fixed",
]


def shape_layers(m, passes=14):
    """Our own services with several layers, and tests that provide different sets."""
    m.add(f"""pub service Names {{
    fn label(n: u64) -> u64
}}

pub layer Names.Plain: Names {{
    fn label(n: u64) -> u64 {{ n }}
}}

pub layer Names.Shifted: Names {{
    fn label(n: u64) -> u64 {{ n.wrapping_add({m.i}u64) }}
}}
""")
    for p in range(passes):
        m.add(f"""pub fn pass{p}(x: u64) -> u64 needs {{ Names }} {{
    let work: Vec<{m.base()}.Span> = []
    for i in 0u64..x % 4u64 + 1u64 {{
        work.push({m.base()}.Span.new(i, Names.label(i)))
    }}
    let acc: u64 = {m.other("x % 3u64")}
    for s in work {{
        acc = acc.wrapping_add(s.hi.wrapping_mul({m.rng.randrange(3, 99)}u64))
    }}
    acc
}}
""")
    calls = "".join(f"    acc = acc.wrapping_add(pass{p}(x))\n" for p in range(passes))
    for suffix, layer in (("plain", "Names.Plain"), ("shifted", "Names.Shifted")):
        m.add(f"""pub fn all_{suffix}(x: u64) -> u64 {{
    provide {{ {layer} }} {{
        let acc: u64 = 0u64
{calls}        acc
    }}
}}
""")
        m.calls.append(f"all_{suffix}(x)")
    for t, layers in enumerate(LAYERS):
        kind = ("Names.Plain", "Names.Shifted")[t % 2]
        m.tests.append(f"""test "{m.name} layers {t}" {{
    provide {{ {layers} }} {{
        provide {{ {kind} }} {{
            assert pass{t % passes}({t}u64) < std.u64.MAX
        }}
    }}
}}
""")


def shape_bigenum(m):
    """Like `enum`, with five times as many variants in one enum."""
    shape_enum(m, variants=360)


def shape_medium(m):
    """The code of `huge`, cut into functions of about 70 lines."""
    shape_huge(m, count=8, blocks=7)


def shape_giant(m):
    """One function of more than a thousand lines."""
    shape_huge(m, count=1, blocks=120)


def shape_threaded(m, count=55):
    """Every function needs a service, and tests run the chain under four layers."""
    if m.i == 0:
        first = "x"
    else:
        first = f"@{m.i - 1}@.m{m.i - 1:04}.chain(x / 2u64)"
    for k in range(count):
        call = first if k == 0 else f"thread{k - 1}(y % 1009u64)" if k % 4 == 1 else "y"
        m.add(f"""pub fn thread{k}(x: u64) -> u64 needs {{ {m.base()}.Trace }} {{
    let at = {m.base()}.Span.new(x, x.wrapping_add({k}u64))
    let y = {m.base()}.Trace.hit(at.lo.wrapping_mul({m.rng.randrange(3, 999)}u64) ^ at.hi)
    if y % 2u64 == 0u64 {{ {call} }} else {{ y >> {m.rng.randrange(1, 9)}u64 }}
}}
""")
    calls = "".join(f"    acc = acc.wrapping_add(thread{k}(x))\n" for k in range(count))
    m.add(f"""pub fn chain(x: u64) -> u64 needs {{ {m.base()}.Trace }} {{
    let acc: u64 = 0u64
{calls}    acc
}}

pub fn traced(x: u64) -> u64 {{
    provide {{ {m.base()}.Trace.Keep }} {{ chain(x) }}
}}
""")
    m.calls.append("traced(x)")
    for t, layer in enumerate(["Keep", "Add", "Flip", "Halve"]):
        m.tests.append(f"""test "{m.name} under {layer}" {{
    provide {{ {m.base()}.Trace.{layer} }} {{
        assert thread{t + 1}({t}u64) < std.u64.MAX
    }}
}}
""")


SHAPES = {
    "enum": shape_enum,
    "small": shape_small,
    "huge": shape_huge,
    "generic": shape_generic,
    "data": shape_data,
    "tables": shape_tables,
    "tests": shape_tests,
    "layers": shape_layers,
    "bigenum": shape_bigenum,
    "medium": shape_medium,
    "giant": shape_giant,
    "threaded": shape_threaded,
}
# Share of modules in the mixed program, per 20 modules.
MIXED = ["enum"] * 3 + ["small"] * 4 + ["huge"] * 2 + ["generic"] * 3 + ["data"] * 4 + ["tables"] * 2 + ["layers"] * 2

BASE = """namespace @base@.base

@derive(Copy, Eq)
pub struct Span { pub lo: u64, pub hi: u64 }

pub fn Span.new(lo: u64, hi: u64) -> Span { Span { lo, hi } }

pub trait Weigh {
    fn weigh(x: Self) -> u64
}

pub service Trace {
    fn hit(n: u64) -> u64
}

pub layer Trace.Keep: Trace {
    fn hit(n: u64) -> u64 { n }
}

pub layer Trace.Add: Trace {
    fn hit(n: u64) -> u64 { n.wrapping_add(1u64) }
}

pub layer Trace.Flip: Trace {
    fn hit(n: u64) -> u64 { n ^ 1u64 }
}

pub layer Trace.Halve: Trace {
    fn hit(n: u64) -> u64 { n >> 1u64 }
}

pub struct Stack<T> { pub items: Vec<T> }

pub fn Stack.new<T>() -> Stack<T> { Stack<T> { items: [] } }

pub fn Stack.push<T>(mut s: Stack<T>, move x: T) { s.items.push(move x) }

pub fn Stack.weight<T: Weigh>(s: Stack<T>) -> u64 { total<T>(s.items) }

pub fn total<T: Weigh>(xs: [T]) -> u64 {
    let acc: u64 = 0u64
    for x in xs { acc = acc.wrapping_add(x.weigh()) }
    acc
}

pub fn heaviest<T: Weigh>(xs: [T]) -> u64 {
    let best: u64 = 0u64
    for x in xs {
        let w = x.weigh()
        if w > best { best = w }
    }
    best
}

pub fn index_by<T: Weigh + Copy>(xs: [T]) -> Map<u64, T> {
    let out: Map<u64, T> = Map.new<u64, T>()
    for x in xs { out.insert(x.weigh(), x.clone()) }
    out
}

pub fn keep_heavy<T: Weigh + Copy>(xs: [T], limit: u64) -> Vec<T> {
    let out: Vec<T> = []
    for x in xs {
        if x.weigh() >= limit % 8u64 { out.push(x.clone()) }
    }
    out.push(xs[0].clone())
    out
}

pub fn pair_up<A: Copy, B: Copy>(a: A, b: B) -> Vec<(A, B)> {
    let out: Vec<(A, B)> = []
    out.push((a, b))
    out
}
"""

MAIN = """namespace app

pub fn main() needs {{ std.sys.Stdio, std.sys.Env }} fails {{ std.sys.IoError }} {{
    let args = std.os.args()
    let n: u64 = if args.len() > 0u64 {{ std.num.parse_u64(args[0]) ?? 9u64 }} else {{ 9u64 }}
    let acc: u64 = 0u64
{calls}    std.sys.Stdio.write_out("acc=$acc\\n")?
}}
"""


def build(lines, shape, seed):
    modules, total, i = [], 0, 0
    order = MIXED[:]
    random.Random(seed).shuffle(order)
    while total < lines:
        kind = order[i % len(order)] if shape == "mixed" else shape
        m = Module(i, seed, kind)
        m.head()
        SHAPES[kind](m)
        m.finish()
        modules.append(m)
        total += "".join(x + "\n" for x in m.out).count("\n") + "".join(x + "\n" for x in m.tests).count("\n")
        i += 1
    return modules


REACH_LAYERS = [
    "std.sys.MemFs", "std.sys.Clock.Fixed", "std.sys.Stdio.Null", "std.sys.Random.Fixed",
    "std.sys.Fs.Empty", "std.sys.MemFs, std.sys.Clock.Fixed", "std.sys.MemFs, std.sys.Stdio.Null",
    "std.sys.Clock.Fixed, std.sys.Random.Fixed",
]


def write(out, modules, packages, reach=0):
    n = len(modules)
    packages = max(1, min(packages, n))
    pkg_of = [f"p{i * packages // n:02}" if packages > 1 else "app" for i in range(n)]
    base_pkg = "base" if packages > 1 else "app"
    files, deps = {}, {}

    def place(pkg, name, text):
        def sub(match):
            key = match.group(1)
            target = base_pkg if key == "base" else pkg_of[int(key)]
            if target != pkg:
                deps.setdefault(pkg, set()).add(target)
            return target

        path = f"{pkg}/{name}" if packages > 1 else name
        files[path] = re.sub(r"@(base|\d+)@", sub, text)

    place(base_pkg, "base.blood", BASE)
    groups = []  # (package, group name, module indexes)
    for i, m in enumerate(modules):
        if not groups or groups[-1][0] != pkg_of[i] or len(groups[-1][2]) == GROUP:
            groups.append((pkg_of[i], f"g{len(groups):03}", []))
        groups[-1][2].append(i)
        head = f"namespace {pkg_of[i]}.{m.name}\n\n"
        place(pkg_of[i], f"{m.name}.blood", head + "\n".join(m.out))
        place(pkg_of[i], f"{m.name}_tests.blood", head + "\n".join(m.tests))
    for pkg, g, ids in groups:
        calls = "".join(f"    acc = acc.wrapping_add(@{i}@.m{i:04}.run(x))\n" for i in ids)
        place(pkg, f"{g}.blood", f"namespace {pkg}.{g}\n\npub fn run(x: u64) -> u64 {{\n    let acc: u64 = 0u64\n{calls}    acc\n}}\n")

    calls = ""
    for pkg, g, _ in groups:
        if packages > 1:
            deps.setdefault("app", set()).add(pkg)
        calls += f"    acc = acc.wrapping_add({pkg}.{g}.run(n))\n"
    main = MAIN.format(calls=calls)
    if packages > 1:
        files["app/main.blood"] = main
        names = sorted({*pkg_of, "base", "app"})
        for name in names:
            lines = ["Package {", f'    name: "{name}"']
            if name == "app":
                lines.append('    entry: "app.main"')
            if deps.get(name):
                wanted = ", ".join(f'Dep {{ name: "{d}" }}' for d in sorted(deps[name]))
                lines.append(f"    deps: [{wanted}]")
            files[f"{name}/package.blood"] = "\n".join(lines + ["}", ""])
        members = ", ".join(f'"{x}"' for x in names)
        files["workspace.blood"] = f"Workspace {{\n    members: [{members}]\n}}\n"
    else:
        files["main.blood"] = main
        files["package.blood"] = 'Package {\n    name: "app"\n    entry: "app.main"\n}\n'

    if reach:
        body = "".join(f"    acc = acc.wrapping_add({pkg}.{g}.run(3u64))\n" for pkg, g, _ in groups)
        text = f"namespace app\n\npub fn everything() -> u64 {{\n    let acc: u64 = 0u64\n{body}    acc\n}}\n"
        files[("app/" if packages > 1 else "") + "reach.blood"] = text
        tests = "".join(
            f'test "everything {t}" {{\n    provide {{ {REACH_LAYERS[t % len(REACH_LAYERS)]} }} {{\n'
            f"        assert everything() != {t}u64\n    }}\n}}\n"
            for t in range(reach))
        files[("app/" if packages > 1 else "") + "reach_tests.blood"] = "namespace app\n\n" + tests

    for path, text in files.items():
        target = out / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    mid = n // 2
    info = {
        "lines": sum(t.count("\n") for p, t in files.items() if p.endswith(".blood") and not p.endswith(("package.blood", "workspace.blood"))),
        "test_lines": sum(t.count("\n") for p, t in files.items() if p.endswith("_tests.blood")),
        "tests": sum(len(m.tests) for m in modules),
        "modules": n,
        "packages": packages,
        "fn_file": (f"{pkg_of[mid]}/" if packages > 1 else "") + f"m{mid:04}.blood",
        "base_file": "base/base.blood" if packages > 1 else "base.blood",
    }
    (out / "gen.json").write_text(json.dumps(info, indent=1))
    return info


def edit(out, what):
    info = json.loads((out / "gen.json").read_text())
    if what == "fn":
        swaps = [(info["fn_file"], "let k: u64 = 17u64 // edit-me", "let k: u64 = 19u64 // edit-me")]
    else:
        swaps = [
            (info["base_file"], "pub struct Span { pub lo: u64, pub hi: u64 }", "pub struct Span { pub lo: u64, pub hi: u64, pub file: u64 }"),
            (info["base_file"], "Span { lo, hi } }", "Span { lo, hi, file: 0u64 } }"),
        ]
    for name, old, new in swaps:
        path = out / name
        text = path.read_text()
        if text.count(old) != 1:
            raise SystemExit(f"edit {what}: {old!r} is not exactly once in {path}")
        path.write_text(text.replace(old, new))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("--lines", type=int, default=2000)
    ap.add_argument("--packages", type=int, default=1)
    ap.add_argument("--shape", choices=["mixed", *SHAPES], default="mixed")
    ap.add_argument("--seed", type=int, default=6)
    ap.add_argument("--reach", type=int, default=0, help="add tests that run the whole program, each under other layers")
    ap.add_argument("--edit", choices=["fn", "type"])
    a = ap.parse_args()
    if a.edit:
        edit(a.out, a.edit)
        return
    if a.out.exists() and any(a.out.iterdir()):
        raise SystemExit(f"{a.out} is not empty")
    a.out.mkdir(parents=True, exist_ok=True)
    print(json.dumps(write(a.out, build(a.lines, a.shape, a.seed), a.packages, a.reach)))


if __name__ == "__main__":
    main()
