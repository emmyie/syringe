#!/usr/bin/env python3
"""Holds the IR's arithmetic against C. Run on demand:  python3 src/core/tests/against_c.py

A throwaway Blood program computes every operation on boundary and random values twice, with the fold functions
(core.evaluate) and with the interpreter (core.Machine running a function that loads, computes and stores). A C
program, compiled by gcc with _BitInt for each width, computes the same from the rules of ir.blood written in C and
compares. Exit 0: nothing differs, and every operation was tried at every width it has.

Needs gcc 14 or newer (_BitInt up to 1028 bits with the overflow builtins).
"""
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
BUILD = ROOT / "build"
WORKSPACE = BUILD / "ws"
OUT = BUILD / "against_c"
NAME = "against_c"

WIDTHS = [1, 5, 8, 16, 24, 32, 33, 63, 64, 65, 100, 127, 128, 129, 200, 256, 511, 512]
DIVIDE_WIDE = [1, 8, 16, 32, 33, 64, 65, 128, 256]      # width of the divisor
UNARY = ["not", "neg", "popcount", "clz", "ctz", "bswap"]
BINARY = ["add", "sub", "mul", "divu", "divs", "remu", "rems", "and", "or", "xor", "shl", "shr", "sar", "rol", "ror"]
COMPARE = ["eq", "ne", "lessu", "lessequ", "lesss", "lesseqs", "uaddo", "saddo", "ssubo", "umulo", "smulo"]
DIVIDE = ["divwideu", "divwides", "remwideu", "remwides"]
EXTEND = [(1, 8), (1, 64), (8, 16), (8, 32), (16, 64), (32, 64), (5, 33), (63, 64), (64, 65), (64, 128), (8, 512),
          (65, 127), (128, 256), (100, 129)]
EXTRACT = [(8, 0, 1), (64, 0, 32), (64, 32, 32), (64, 63, 1), (64, 5, 7), (128, 64, 64), (128, 1, 64), (128, 63, 2),
           (128, 60, 68), (512, 200, 129), (512, 448, 64), (65, 1, 64), (33, 32, 1)]
CONCAT = [(1, 1), (8, 8), (32, 32), (1, 63), (63, 1), (64, 64), (33, 32), (64, 1), (1, 64), (128, 128), (256, 256),
          (100, 29)]

PROGRAM = r'''namespace against_c

/// The values that are most likely to find a fault at width w, and some without any plan.
fn values(w: u16, random: u64) -> Vec<core.Bits> {
    let out: Vec<core.Bits> = []
    let one = core.Bits.from_u64(1, w)
    let top = ok(core.eval_binary_wide(.ShiftLeft, one, core.Bits.from_u64(w.to_u64() - 1, w)), one)
    let small = [0u64, 1, 2, 3, 7, w.to_u64() - 1, w.to_u64(), w.to_u64() + 1, 0x7fff_ffff, 0x8000_0000,
        0xffff_ffff, 0x1_0000_0000, 0x8000_0000_0000_0000, u64.MAX]
    for v in small { add(mut out, core.Bits.from_u64(v, w)) }
    add(mut out, core.Bits.from_i64(-1, w))
    add(mut out, core.Bits.from_i64(-2, w))
    add(mut out, core.Bits.from_i64(-7, w))
    add(mut out, top)
    add(mut out, ok(core.eval_binary(.Add, top, one), one))
    add(mut out, ok(core.eval_binary(.Subtract, top, one), one))
    add(mut out, ok(core.eval_binary(.Subtract, top, core.Bits.from_u64(2, w)), one))
    add(mut out, core.Bits.from_words([0x5555_5555_5555_5555u64 for _ in 0..8], w))
    add(mut out, core.Bits.from_words([0xaaaa_aaaa_aaaa_aaaau64 for _ in 0..8], w))
    add(mut out, core.Bits.from_words([0u64, 1], w))
    add(mut out, core.Bits.from_words([u64.MAX, 0, u64.MAX], w))
    for i in 0..random {
        // Full ones, and short ones, so that a division has something to do.
        let v = core.Bits.from_words([core.noise(w.to_u64(), i, k) for k in 0..8u64], w)
        add(mut out, v)
        let by = core.noise(i, w.to_u64(), 99) % w.to_u64()
        add(mut out, ok(core.eval_binary(.ShiftRight, v, core.Bits.from_u64(by, w)), v))
    }
    out
}

fn ok(r: Result<core.Bits, core.Fault>, otherwise: core.Bits) -> core.Bits {
    match r { .Ok(v) => v, .Err(_) => otherwise }
}

fn add(mut list: Vec<core.Bits>, v: core.Bits) {
    for have in list { if have == v { return } }
    list.push(v)
}

fn hex(b: core.Bits) -> str {
    let text = b.hex()
    text[2..text.len].clone()
}

fn fault_name(e: core.Fault) -> str {
    match e {
        .DivideByZero => "F0",
        .DivideOverflow => "F1",
        .Load { .. } => "F2",
        .Store { .. } => "F3",
    }
}

fn shown(r: Result<core.Bits, core.Fault>) -> str {
    match r { .Ok(v) => hex(v), .Err(e) => fault_name(e) }
}

/// A function that loads its operands, computes and stores the result at 0x1100.
struct Case {
    f: core.Func
    m: core.Machine
    kind: core.Kind
    result: u16
}

fn case_of(kind: core.Kind, widths: Vec<u16>, result: u16) -> Case {
    let f = core.Func.new(core.Addr.at(0x10))
    f.stage = .Ssa
    let b = f.add_block(.None)
    let args: Vec<core.OpId> = []
    for i in 0..widths.len() {
        let at = f.push(b, .Global { at: core.Addr.at(0x1000 + 0x40 * i) }, 64, [], core.NO_SOURCE)
        let loaded: u16 = if widths[i] <= 64 { 64 } else { 512 }
        let v = f.push(b, .Load { space: core.MEMORY }, loaded, [at], core.NO_SOURCE)
        args.push(if widths[i] == loaded { v } else {
            f.push(b, .Extract { from: 0 }, widths[i], [v], core.NO_SOURCE)
        })
    }
    let out = f.push(b, kind, result, move args, core.NO_SOURCE)
    let bytes = (result + 7) / 8 * 8
    let stored = if bytes == result { out } else { f.push(b, .ZeroExtend, bytes, [out], core.NO_SOURCE) }
    let at = f.push(b, .Global { at: core.Addr.at(0x1100) }, 64, [], core.NO_SOURCE)
    let _ = f.push(b, .Store { space: core.MEMORY }, 0, [at, stored], core.NO_SOURCE)
    let _ = f.push(b, .Stop, 0, [], core.NO_SOURCE)
    let m = core.Machine.new(f, core.x86_64())
    assert m.map(core.MEMORY, 0x1000, 0x200, true, .Zero)
    Case { f, m, kind, result }
}

fn Case.run(mut c: Case, args: [core.Bits]) -> str {
    c.m.reset(0)
    for i in 0..args.len() {
        assert c.m.write(core.Addr.at(0x1000 + 0x40 * i), args[i].resize(512))
    }
    match c.m.step_until(c.f, 100) {
        .Stopped { .. } => {
            match c.m.read(core.Addr.at(0x1100), (c.result.to_u64() + 7) / 8) {
                .Some(v) => hex(v.resize(c.result)),
                .None => "unreadable",
            }
        },
        .Fault { fault, .. } => fault_name(fault),
        _ => "no-end",
    }
}

/// One line: what, widths, operands, what evaluate gives, what the machine gives.
fn line(mut out: str, mut c: Case, name: view str, note: view str, args: [core.Bits]) {
    let folded = match core.evaluate(c.kind, c.result, args) { .Some(r) => shown(r), .None => "none" }
    let ran = c.run(args)
    out.push("$name $note")
    for a in args { out.push(" ${hex(a)}") }
    out.push(" $folded $ran\n")
}

fn flush(mut out: str) needs { std.sys.Stdio } {
    try { std.sys.Stdio.write_out(out)? } catch { _ => {} }
    out = ""
}

fn count_of(w: u16) -> u64 { if w <= 64 { 8 } else if w <= 128 { 5 } else { 1 } }

pub fn main() needs { std.sys.Stdio } {
    let out = ""
@BODY@
    flush(mut out)
}

@CHUNKS@

fn unary(mut out: str, name: view str, op: core.Unary, w: u16) {
    let c = case_of(.Unary { op }, [w], w)
    for a in values(w, count_of(w) * 3) { line(mut out, mut c, name, "$w", [a]) }
}

fn pairs(mut out: str, mut c: Case, name: view str, note: view str, a_width: u16, b_width: u16) {
    let first = values(a_width, count_of(a_width))
    let second = values(b_width, count_of(b_width))
    for a in first {
        for b in second { line(mut out, mut c, name, note, [a, b]) }
    }
}

fn binary(mut out: str, name: view str, op: core.Binary, w: u16) {
    let c = case_of(.Binary { op }, [w, w], w)
    let note = "$w"
    pairs(mut out, mut c, name, note, w, w)
}

fn compare(mut out: str, name: view str, op: core.Compare, w: u16) {
    let c = case_of(.Compare { op }, [w, w], 1)
    let note = "$w"
    pairs(mut out, mut c, name, note, w, w)
}

/// Dividends of every kind: the boundary values of the double width, and products at the edge of what fits.
fn divide_wide(mut out: str, name: view str, op: core.WideDivision, n: u16) {
    let w = n * 2
    let c = case_of(.DivideWide { op }, [w, n], n)
    let divisors = values(n, 2)
    let dividends = values(w, 2)
    let note = "$n"
    for b in divisors {
        for a in dividends { line(mut out, mut c, name, note, [a, b]) }
        for q in divisors {
            let wide_b = b.resize_signed(w)
            let product = ok(core.eval_binary(.Multiply, q.resize_signed(w), wide_b), wide_b)
            line(mut out, mut c, name, note, [product, b])
            let less = ok(core.eval_binary(.Subtract, product, core.Bits.from_u64(1, w)), product)
            line(mut out, mut c, name, note, [less, b])
            // The same edges read without a sign.
            let unsigned = ok(core.eval_binary(.Multiply, q.resize(w), b.resize(w)), wide_b)
            line(mut out, mut c, name, note, [unsigned, b])
        }
    }
}

fn extend(mut out: str, name: view str, kind: core.Kind, from: u16, to: u16) {
    let c = case_of(kind, [from], to)
    let note = "$from $to"
    for a in values(from, 8) { line(mut out, mut c, name, note, [a]) }
}

fn extract(mut out: str, from_width: u16, at: u16, width: u16) {
    let c = case_of(.Extract { from: at }, [from_width], width)
    let note = "$from_width $at $width"
    for a in values(from_width, 12) { line(mut out, mut c, "extract", note, [a]) }
}

fn choose(mut out: str, w: u16) {
    let c = case_of(.Select, [1, w, w], w)
    let note = "$w"
    let all = values(w, 4)
    for yes in [0u64, 1] {
        for i in 0..all.len() {
            let other = all[(i * 7 + 3) % all.len()]
            line(mut out, mut c, "select", note, [core.Bits.from_u64(yes, 1), all[i], other])
        }
    }
}

fn concat(mut out: str, high: u16, low: u16) {
    let c = case_of(.Concat, [high, low], high + low)
    let note = "$high $low"
    pairs(mut out, mut c, "concat", note, high, low)
}
'''

CHECKER_HEAD = r'''#include <stdio.h>
#include <string.h>
#include <stdlib.h>

/* The rules of ir.blood in C. Signed and unsigned work is done in types wide enough that nothing can wrap. */
static char got_f[300], got_m[300], want[300];
static long total, wrong;

static int digit(char c) { return c <= '9' ? c - '0' : c - 'a' + 10; }

static void check(const char *line) {
    total++;
    if (strcmp(got_f, want) || strcmp(got_m, want)) {
        if (wrong++ < 25) printf("DIFFERS: %.400s -- C says %s\n", line, want);
    }
}
'''

PER_WIDTH = r'''
typedef unsigned _BitInt(@W@) U@W@;
static U@W@ parse@W@(const char *s) { U@W@ v = 0; for (; *s; s++) { v <<= 4; v |= (U@W@)digit(*s); } return v; }
static void show@W@(U@W@ v, char *out) {
    char rev[200]; int n = 0;
    do { rev[n++] = "0123456789abcdef"[(int)(v & (U@W@)15)]; v >>= 4; } while (v != 0);
    while (n) *out++ = rev[--n];
    *out = 0;
}
'''

# A width below 4 cannot shift by 4, so its digits are handled in int.
SMALL_WIDTH = r'''
typedef unsigned _BitInt(@W@) U@W@;
static U@W@ parse@W@(const char *s) { unsigned v = 0; for (; *s; s++) v = v * 16 + digit(*s); return (U@W@)v; }
static void show@W@(U@W@ v, char *out) { sprintf(out, "%x", (unsigned)v); }
'''

OPERATIONS = r'''
typedef unsigned _BitInt(@W2@) U2_@W@;
typedef _BitInt(@W2@) S_@W@;
static S_@W@ sext@W@(U@W@ a) {
    S_@W@ v = (S_@W@)a;
    if ((a >> (@W@ - 1)) & 1) v -= (S_@W@)1 << @W@;
    return v;
}
static void op@W@(const char *name, U@W@ a, U@W@ b) {
    U@W@ r = 0;
    U@W@ ones = (U@W@)~(U@W@)0;
    S_@W@ sa = sext@W@(a), sb = sext@W@(b);
    S_@W@ smax = ((S_@W@)1 << (@W@ - 1)) - 1, smin = -((S_@W@)1 << (@W@ - 1));
    U2_@W@ ua = a, ub = b;
    int flag = -1;
    want[0] = 0;
    if (!strcmp(name, "not")) r = (U@W@)~a;
    else if (!strcmp(name, "neg")) r = (U@W@)((U2_@W@)0 - ua);
    else if (!strcmp(name, "popcount")) { int n = 0; for (int i = 0; i < @W@; i++) n += (int)((ua >> i) & 1); r = (U@W@)n; }
    else if (!strcmp(name, "clz")) { int n = 0; while (n < @W@ && !((ua >> (@W@ - 1 - n)) & 1)) n++; r = (U@W@)n; }
    else if (!strcmp(name, "ctz")) { int n = 0; while (n < @W@ && !((ua >> n) & 1)) n++; r = (U@W@)n; }
    else if (!strcmp(name, "bswap")) {
        U2_@W@ out = 0;
        for (int i = 0; i < @W@ / 8; i++) out = (out << 8) | ((ua >> (8 * i)) & 255);
        r = (U@W@)out;
    }
    else if (!strcmp(name, "add")) r = (U@W@)(ua + ub);
    else if (!strcmp(name, "sub")) r = (U@W@)(ua - ub);
    else if (!strcmp(name, "mul")) r = (U@W@)(ua * ub);
    else if (!strcmp(name, "and")) r = a & b;
    else if (!strcmp(name, "or")) r = a | b;
    else if (!strcmp(name, "xor")) r = a ^ b;
    else if (!strcmp(name, "divu")) { if (!b) strcpy(want, "F0"); else r = a / b; }
    else if (!strcmp(name, "remu")) { if (!b) strcpy(want, "F0"); else r = a % b; }
    else if (!strcmp(name, "divs") || !strcmp(name, "rems")) {
        if (!b) strcpy(want, "F0");
        else if (sa == smin && sb == -1) strcpy(want, "F1");
        else r = (U@W@)(name[0] == 'd' ? sa / sb : sa % sb);
    }
    else if (!strcmp(name, "shl")) r = ub >= @W@ ? (U@W@)0 : (U@W@)(ua << (int)ub);
    else if (!strcmp(name, "shr")) r = ub >= @W@ ? (U@W@)0 : (U@W@)(ua >> (int)ub);
    else if (!strcmp(name, "sar")) r = ub >= @W@ ? (sa < 0 ? ones : (U@W@)0) : (U@W@)(sa >> (int)ub);
    else if (!strcmp(name, "rol") || !strcmp(name, "ror")) {
        int by = (int)(ub % (U2_@W@)@W@);
        if (name[2] == 'r') by = (@W@ - by) % @W@;
        r = by == 0 ? a : (U@W@)((ua << by) | (ua >> (@W@ - by)));
    }
    else if (!strcmp(name, "eq")) flag = a == b;
    else if (!strcmp(name, "ne")) flag = a != b;
    else if (!strcmp(name, "lessu")) flag = a < b;
    else if (!strcmp(name, "lessequ")) flag = a <= b;
    else if (!strcmp(name, "lesss")) flag = sa < sb;
    else if (!strcmp(name, "lesseqs")) flag = sa <= sb;
    else if (!strcmp(name, "uaddo")) flag = ua + ub > (U2_@W@)ones;
    else if (!strcmp(name, "saddo")) flag = sa + sb > smax || sa + sb < smin;
    else if (!strcmp(name, "ssubo")) flag = sa - sb > smax || sa - sb < smin;
    else if (!strcmp(name, "umulo")) flag = ua * ub > (U2_@W@)ones;
    else if (!strcmp(name, "smulo")) flag = sa * sb > smax || sa * sb < smin;
    else strcpy(want, "unknown");
    if (flag >= 0) sprintf(want, "%x", flag);
    else if (!want[0]) show@W@(r, want);
}
'''

WIDE = r'''
typedef _BitInt(@W4@) Q_@N@;
static void wide@N@(const char *name, U@D@ a, U@N@ b) {
    Q_@N@ sa = (Q_@N@)a, sb = (Q_@N@)b, q, r, low, high;
    int is_signed = name[strlen(name) - 1] == 's';
    want[0] = 0;
    if (!b) { strcpy(want, "F0"); return; }
    if (is_signed) {
        if ((sa >> (@D@ - 1)) & 1) sa -= (Q_@N@)1 << @D@;
        if ((sb >> (@N@ - 1)) & 1) sb -= (Q_@N@)1 << @N@;
        low = -((Q_@N@)1 << (@N@ - 1));
        high = ((Q_@N@)1 << (@N@ - 1)) - 1;
    } else {
        low = 0;
        high = ((Q_@N@)1 << @N@) - 1;
    }
    q = sa / sb;
    r = sa % sb;
    if (q < low || q > high) { strcpy(want, "F1"); return; }
    show@N@((U@N@)(name[0] == 'd' ? q : r), want);
}
'''


def width_code(w):
    return (SMALL_WIDTH if w < 4 else PER_WIDTH).replace("@W@", str(w))


def checker():
    widths = set(WIDTHS)
    for n in DIVIDE_WIDE:
        widths |= {n, 2 * n}
    for a, b in EXTEND:
        widths |= {a, b}
    for a, _, b in EXTRACT:
        widths |= {a, b}
    for a, b in CONCAT:
        widths |= {a, b, a + b}
    out = [CHECKER_HEAD]
    out += [width_code(w) for w in sorted(widths)]
    out += [OPERATIONS.replace("@W2@", str(2 * w + 2)).replace("@W@", str(w)) for w in WIDTHS]
    out += [WIDE.replace("@W4@", str(4 * n + 4)).replace("@D@", str(2 * n)).replace("@N@", str(n))
            for n in DIVIDE_WIDE]
    main = ["""
int main(void) {
    static char line[2000], copy[2000];
    while (fgets(line, sizeof line, stdin)) {
        line[strcspn(line, "\\n")] = 0;
        strcpy(copy, line);
        char *t[10]; int n = 0;
        for (char *p = strtok(copy, " "); p && n < 10; p = strtok(NULL, " ")) t[n++] = p;
        if (n < 4) { printf("DIFFERS: bad line %s\\n", line); wrong++; continue; }
        strcpy(got_f, t[n - 2]); strcpy(got_m, t[n - 1]);
        strcpy(want, "no such case");
        const char *name = t[0];
        int w = atoi(t[1]);
        if (!strncmp(name, "divw", 4) || !strncmp(name, "remw", 4)) {"""]
    for n in DIVIDE_WIDE:
        main.append(f"            if (w == {n}) wide{n}(name, parse{2 * n}(t[2]), parse{n}(t[3]));")
    main.append('        } else if (!strcmp(name, "zext") || !strcmp(name, "sext")) {\n            int to = atoi(t[2]);')
    for a, b in EXTEND:
        main.append(f"""            if (w == {a} && to == {b}) {{
                U{a} x = parse{a}(t[3]);
                U{b} y = (U{b})x;
                if (name[0] == 's' && ((U{b})y >> ({a} - 1)) & 1) y |= (U{b})((U{b})~(U{b})0 << {a});
                show{b}(y, want);
            }}""")
    main.append('        } else if (!strcmp(name, "select")) {')
    for w in WIDTHS:
        main.append(f"            if (w == {w}) show{w}(t[2][0] == '1' ? parse{w}(t[3]) : parse{w}(t[4]), want);")
    main.append('        } else if (!strcmp(name, "extract")) {\n            int from = atoi(t[2]), to = atoi(t[3]);')
    for a, f, b in EXTRACT:
        main.append(f"            if (w == {a} && from == {f} && to == {b}) "
                    f"show{b}((U{b})(parse{a}(t[4]) >> {f}), want);")
    main.append('        } else if (!strcmp(name, "concat")) {\n            int low = atoi(t[2]);')
    for a, b in CONCAT:
        main.append(f"            if (w == {a} && low == {b}) "
                    f"show{a + b}((U{a + b})(((U{a + b})parse{a}(t[3]) << {b}) | (U{a + b})parse{b}(t[4])), want);")
    main.append("        } else {")
    unary = " || ".join(f'!strcmp(name, "{u}")' for u in UNARY)
    for w in WIDTHS:
        main.append(f"            if (w == {w}) op{w}(name, parse{w}(t[2]), ({unary}) ? (U{w})0 : parse{w}(t[3]));")
    main.append("""        }
        check(line);
    }
    printf("cases %ld, differences %ld\\n", total, wrong);
    return wrong != 0 || total == 0;
}""")
    return "".join(out) + "\n".join(main) + "\n"


def calls():
    """The statements of the Blood program's main, and the (name, width) pairs it must produce."""
    lines, expected = [], set()
    kinds = {"unary": UNARY, "binary": BINARY, "compare": COMPARE}
    variants = {
        "unary": ["Not", "Negate", "CountOnes", "LeadingZeros", "TrailingZeros", "ReverseBytes"],
        "binary": ["Add", "Subtract", "Multiply", "DivideUnsigned", "DivideSigned", "RemainderUnsigned",
                   "RemainderSigned", "And", "Or", "Xor", "ShiftLeft", "ShiftRight", "ShiftRightSigned",
                   "RotateLeft", "RotateRight"],
        "compare": ["Equal", "NotEqual", "LessUnsigned", "LessEqualUnsigned", "LessSigned", "LessEqualSigned",
                    "AddOverflowsUnsigned", "AddOverflowsSigned", "SubtractOverflowsSigned",
                    "MultiplyOverflowsUnsigned", "MultiplyOverflowsSigned"],
    }
    for kind, names in kinds.items():
        for name, variant in zip(names, variants[kind]):
            for w in WIDTHS:
                if name == "bswap" and w % 16:
                    continue
                lines.append(f'{kind}(mut out, "{name}", .{variant}, {w})')
                expected.add((name, w))
    for name, variant in zip(DIVIDE, ["QuotientUnsigned", "QuotientSigned", "RemainderUnsigned", "RemainderSigned"]):
        for n in DIVIDE_WIDE:
            lines.append(f'divide_wide(mut out, "{name}", .{variant}, {n})')
            expected.add((name, n))
    for w in WIDTHS:
        lines.append(f"choose(mut out, {w})")
        expected.add(("select", w))
    for a, b in EXTEND:
        lines.append(f'extend(mut out, "zext", .ZeroExtend, {a}, {b})')
        lines.append(f'extend(mut out, "sext", .SignExtend, {a}, {b})')
        expected |= {("zext", a), ("sext", a)}
    for a, f, b in EXTRACT:
        lines.append(f"extract(mut out, {a}, {f}, {b})")
        expected.add(("extract", a))
    for a, b in CONCAT:
        lines.append(f"concat(mut out, {a}, {b})")
        expected.add(("concat", a))
    return lines, expected


def program():
    lines, expected = calls()
    # A function of thousands of lines is slow to build, so the calls are spread over several.
    chunks, names = [], []
    for i in range(0, len(lines), 40):
        name = f"part{i // 40}"
        names.append(f"    {name}()")
        body = "".join(f"    {line}\n    flush(mut out)\n" for line in lines[i:i + 40])
        chunks.append(f'fn {name}() needs {{ std.sys.Stdio }} {{\n    let out = ""\n{body}}}\n')
    return PROGRAM.replace("@BODY@", "\n".join(names)).replace("@CHUNKS@", "\n".join(chunks)), expected


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, TMPDIR=os.environ.get("TMPDIR") or str(OUT))
    run = lambda *a, **k: subprocess.run(a, check=True, env=env, **k)
    run(sys.executable, str(ROOT / "tools" / "build.py"), "assemble")
    text, expected = program()
    package = WORKSPACE / NAME
    workspace = WORKSPACE / "workspace.blood"
    listed = workspace.read_text()
    binary = OUT / "compute"
    try:
        package.mkdir(exist_ok=True)
        (package / "package.blood").write_text(
            f'Package {{\n    name: "{NAME}"\n    entry: "{NAME}.main"\n    deps: [Dep {{ name: "core" }}]\n}}\n')
        (package / "main.blood").write_text(text)
        workspace.write_text(listed.replace("members: [", f'members: ["{NAME}", '))
        run("sh", "-c", '. "$1"; cd "$2"; exec blood build --release "$3" -o "$4"', "sh",
            str(ROOT / ".tools" / "env.sh"), str(WORKSPACE), NAME, str(binary))
    finally:
        workspace.write_text(listed)
        for f in package.glob("*"):
            if f.is_file():
                f.unlink()
        if package.is_dir() and not any(package.iterdir()):
            package.rmdir()
    (OUT / "check.c").write_text(checker())
    run("gcc", "-std=gnu2x", "-O1", "-w", str(OUT / "check.c"), "-o", str(OUT / "check"))
    with open(OUT / "cases.txt", "wb") as f:
        run(str(binary), stdout=f)
    seen = set()
    with open(OUT / "cases.txt") as f:
        for line in f:
            parts = line.split(" ", 2)
            seen.add((parts[0], int(parts[1])))
    with open(OUT / "cases.txt", "rb") as f:
        result = subprocess.run([str(OUT / "check")], stdin=f, env=env)
    missing = sorted(expected - seen)
    if missing:
        print("never tried:", missing)
    return 1 if missing or result.returncode else 0


if __name__ == "__main__":
    sys.exit(main())
