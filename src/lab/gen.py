"""Makes the cases of the instruction check: which instructions, in which encodings, from which states.

Nothing here comes from the decoder or the lifter under test. Instructions are written as assembly text for GNU as, or
as bytes where the assembler would choose another encoding. The result depends only on the arguments of `build`.
"""
import itertools
import os
import random
import struct
import subprocess
import tempfile
import zlib

from cases import (AF, CF, CODE_AT, DF, GPR16, GPR32, GPR64, GPR8, HIGH8, M64, OF, OPT_FS, OPT_GS, OPT_REP, PF, READONLY, SF,
                   STACK_START, WINDOWS, ZF, pack_case)

# ---------------------------------------------------------------- registers, operands

REGS = {}  # name -> (number, lowest bit, width)
for _i in range(16):
    for _table, _w in ((GPR64, 64), (GPR32, 32), (GPR16, 16), (GPR8, 8)):
        REGS[_table[_i]] = (_i, 0, _w)
for _i, _n in enumerate(HIGH8):
    REGS[_n] = (_i, 8, 8)

SIZE_WORD = {8: "byte", 16: "word", 32: "dword", 64: "qword", 128: "xmmword", 256: "ymmword"}
RIP_MARK = 0x5A5A5A5A
NOT_RUN = 0x80  # in Form.options: the answer is the machine's own, or a test must not run it


def mask(w):
    return (1 << w) - 1


class R:
    """A general-purpose register."""

    def __init__(self, name):
        self.name = name
        self.number, self.low, self.w = REGS[name]

    def __str__(self):
        return self.name


class X:
    """A vector register: its low 128 bits are the input."""

    def __init__(self, n, w=128):
        self.n, self.w = n, w

    def __str__(self):
        return ("ymm%d" if self.w == 256 else "xmm%d") % self.n


class Mem:
    """A memory operand. w is the access width in bits, 0 for an operand that names no size."""

    def __init__(self, w, base=None, index=None, scale=1, disp=0, rip=False, seg=None, a32=False):
        self.w, self.base, self.index, self.scale, self.disp = w, base, index, scale, disp
        self.rip, self.seg, self.a32 = rip, seg, a32

    def __str__(self):
        parts = []
        if self.rip:
            parts.append("eip" if self.a32 else "rip")
        if self.base:
            parts.append(self.base)
        if self.index:
            parts.append(self.index + "*%d" % self.scale)
        inside = " + ".join(parts)
        if self.rip:
            inside += " + 0x%x" % RIP_MARK
        elif self.disp or not inside:
            d = self.disp
            inside = (inside + (" - " if d < 0 else " + ") if inside else ("-" if d < 0 else "")) + "0x%x" % abs(d)
        seg = self.seg + ":" if self.seg else ""
        size = SIZE_WORD[self.w] + " ptr " if self.w else ""
        return "%s%s[%s]" % (size, seg, inside)

    def shape(self):
        kind = "m%d" % self.w if self.w else "m"
        bits = []
        if self.rip:
            bits.append("rip")
        elif self.base and self.index:
            bits.append("sib")
        elif self.index:
            bits.append("index")
        elif not self.base:
            bits.append("abs")
        if self.seg:
            bits.append(self.seg)
        if self.a32:
            bits.append("a32")
        return kind + ("[%s]" % ",".join(bits) if bits else "")


# ---------------------------------------------------------------- values

def boundary(w):
    """The values of one width at which behaviour tends to change."""
    top = 1 << (w - 1)
    values = [0, 1, 2, mask(w), mask(w) - 1, top, top - 1, top + 1,
              0x5555555555555555, 0xAAAAAAAAAAAAAAAA, 0x0F0F0F0F0F0F0F0F, w - 1, w, 0x10]
    return list(dict.fromkeys(v & mask(w) for v in values))


def few(w):
    top = 1 << (w - 1)
    return list(dict.fromkeys([0, 1, mask(w), top, top - 1, 0x1234567890ABCDEF & mask(w)]))


def interesting(rng, w):
    """A random value, leaning towards small, negative and sparse ones."""
    k = rng.randrange(6)
    if k == 0:
        return rng.choice(boundary(w))
    if k == 1:
        return rng.randrange(0, 70) & mask(w)
    if k == 2:
        return -rng.randrange(1, 70) & mask(w)
    if k == 3:
        return (1 << rng.randrange(w)) & mask(w)
    return rng.getrandbits(w)


class In:
    """An input of a test: where it goes, the values tried in combination, and how to draw a random one."""
    vector = False

    def __init__(self, at, values=None, pick=None):
        self.at = at
        self.values = values if values is not None else boundary(at.w)
        self.pick = pick or (lambda rng: interesting(rng, at.w))


# ---------------------------------------------------------------- forms

class Form:
    def __init__(self, op, shape, text=None, code=None, inputs=(), flags="random", full=False, options=0, window=None,
                 mem=None, stack=None, offsets=None, count=None, patches=None, note="", meta=None):
        self.op, self.shape = op, shape
        self.text, self.code = text, code
        self.inputs = list(inputs)
        self.flags = flags          # "random", "cf": both values, "cc": all of cf pf zf sf of, "df", "all"
        self.full = full            # all combinations of the values
        self.options = options
        self.window = window        # None: chosen by the address form
        self.mem = mem              # a Mem whose address the test has to set up
        self.stack = stack          # callable (rng) -> (offset of rsp, patches[, registers]) for implicit memory
        self.offsets = offsets      # where the memory operand may lie
        self.count = count          # how many tests, instead of the default
        self.patches = patches      # callable (rng) -> [(offset, bytes)]
        self.note = note
        self.meta = meta or {}      # what the table of undefined results needs: width, count, destination


def shape_of(operand):
    if isinstance(operand, R):
        return "r%d%s" % (operand.w, "h" if operand.low else "")
    if isinstance(operand, X):
        return "ymm" if operand.w == 256 else "xmm"
    if isinstance(operand, Mem):
        return operand.shape()
    if isinstance(operand, int):
        return "imm"
    return str(operand)


class Forms:
    def __init__(self):
        self.list = []

    def add(self, op, shape, **kw):
        self.list.append(Form(op, shape, **kw))
        return self.list[-1]

    def asm(self, op, operands, inputs=None, shape=None, full=False, flags="random", prefix="", **kw):
        """A form from its operands. Registers, memory and vector operands are inputs unless inputs is given."""
        text = prefix + op
        if operands:
            text += " " + ", ".join(("0x%x" % o if o >= 0 else "-0x%x" % -o) if isinstance(o, int) else str(o)
                                    for o in operands)
        if inputs is None:
            inputs = [o for o in operands if not isinstance(o, (int, str))]
        inputs = [i if isinstance(i, In) else In(i) for i in inputs]
        mem = next((o for o in operands if isinstance(o, Mem)), None)
        if shape is None:
            shape = ", ".join(shape_of(o) for o in operands)
        if prefix:
            shape = prefix.strip() + " " + shape
        return self.add(op, shape, text=text, inputs=inputs, mem=mem, full=full, flags=flags, **kw)


# ---------------------------------------------------------------- address forms

def modes(w):
    """The ways to name memory: every special case of the ModRM and SIB bytes, and the prefixes that change them."""
    return [
        Mem(w, "rax"), Mem(w, "rbx", disp=16), Mem(w, "rsi", disp=-8), Mem(w, "rdi", disp=0x1234), Mem(w, "rsp"),
        Mem(w, "rsp", disp=8), Mem(w, "rbp"), Mem(w, "rbp", disp=-8), Mem(w, "r12"), Mem(w, "r13"),
        Mem(w, "r13", disp=0x100), Mem(w, "rax", "rcx"), Mem(w, "rbx", "rsi", 2), Mem(w, "rdx", "rdi", 4, 8),
        Mem(w, "r8", "r9", 8, -16), Mem(w, "rsp", "rax", 4), Mem(w, "rbp", "rbp", 1), Mem(w, "rax", "rax", 8),
        Mem(w, "r12", "r13", 2, 0x40), Mem(w, None, "rcx", 4, 0x30000100), Mem(w, disp=0x30000400),
        Mem(w, rip=True), Mem(w, "rbx", seg="fs"), Mem(w, "rax", "rcx", 4, 8, seg="gs"), Mem(w, disp=0x28, seg="fs"),
        Mem(w, "eax", a32=True), Mem(w, "ebx", "ecx", 4, 4, a32=True), Mem(w, "r13d", "r14d", 1, a32=True),
        Mem(w, "rax", seg="ds"), Mem(w, "rax", "r12", 1),
    ]


# ---------------------------------------------------------------- general-purpose instructions

PAIRS = {
    8: [("al", "cl"), ("r8b", "r15b"), ("ah", "bl"), ("al", "ah"), ("ch", "dh"), ("sil", "dil"), ("spl", "r9b"),
        ("bpl", "al"), ("dl", "dl"), ("bh", "bh"), ("r12b", "spl")],
    16: [("ax", "cx"), ("r8w", "r15w"), ("dx", "r9w"), ("si", "di"), ("bx", "bx"), ("sp", "ax"), ("r12w", "bp")],
    32: [("eax", "ecx"), ("r8d", "r15d"), ("edx", "r9d"), ("esi", "edi"), ("ebx", "ebx"), ("esp", "eax"),
         ("r13d", "ebp")],
    64: [("rax", "rcx"), ("r8", "r15"), ("rdx", "r9"), ("rsi", "rdi"), ("rbx", "rbx"), ("rsp", "rax"),
         ("r12", "rbp"), ("rax", "rsp")],
}
FIRST = {8: "al", 16: "ax", 32: "eax", 64: "rax"}
SECOND = {8: "cl", 16: "cx", 32: "ecx", 64: "rcx"}
DATA = {8: "dl", 16: "dx", 32: "edx", 64: "rdx"}


def signed_imms(w):
    """Immediates for one width: ones that fit the short 8-bit form, and ones that need the full form."""
    if w == 8:
        return [0, 1, 0x7F, 0x80, 0xFF]
    small = [0, 1, 0x7F, -0x80, -1]
    if w == 16:
        return small + [0x80, 0x1234, 0x7FFF, -0x8000]
    return small + [0x80, 0x12345678, 0x7FFFFFFF, -0x80000000]


def two_operand(f, op, w, flags, imm=True):
    for k, (a, b) in enumerate(PAIRS[w]):
        for pseudo in (("{load} ", "{store} ") if k == 0 else ("",)):
            form = f.asm(op, [R(a), R(b)], full=k < 2, flags=flags)
            form.text = pseudo + form.text
    data, mem = R(DATA[w]), Mem(w, "rbx", disp=8)
    f.asm(op, [data, mem], full=True, flags=flags)
    f.asm(op, [mem, data], full=True, flags=flags)
    if imm:
        for i, value in enumerate(signed_imms(w)):
            f.asm(op, [R(SECOND[w]), value], flags=flags, count=30)
            f.asm(op, [R(FIRST[w]), value], flags=flags, count=16)
            if i % 2 == 0:
                f.asm(op, [mem, value], flags=flags, count=16)


def integer_forms(f):
    for w in (8, 16, 32, 64):
        for op in ("add", "sub", "cmp", "and", "or", "xor"):
            two_operand(f, op, w, "random")
        for op in ("adc", "sbb"):
            two_operand(f, op, w, "cf")
        two_operand(f, "test", w, "random")
        two_operand(f, "mov", w, "random")
        two_operand(f, "xchg", w, "random", imm=False)
        for op in ("inc", "dec", "neg", "not"):
            for name in (FIRST[w], PAIRS[w][1][1], PAIRS[w][5][0]):
                f.asm(op, [R(name)], full=True)
            if w == 8:
                f.asm(op, [R("ah")], full=True)
                f.asm(op, [R("dh")])
            f.asm(op, [Mem(w, "rsi", disp=4)], full=True)
        exchange_forms(f, w)
    for op in ("add", "or", "adc", "sbb", "and", "sub", "xor", "inc", "dec", "neg", "not", "btc"):
        mem, src = Mem(32, "rdi"), R("esi")
        operands = [mem] if op in ("inc", "dec", "neg", "not") else [mem, src]
        # a bit offset in a register reaches far from the operand: keep it near
        inputs = [mem, In(src, list(range(-64, 65, 8)), lambda rng: rng.randrange(-4000, 4000) & mask(32))] \
            if op == "btc" else None
        f.asm(op, operands, inputs=inputs, prefix="lock ", count=30, flags="cf" if op in ("adc", "sbb") else "random")
    f.asm("xchg", [Mem(64, "rax"), R("rax")], shape="m64, r64 (address)", inputs=[Mem(64, "rax")], count=20)

    widening_forms(f)
    multiply_divide_forms(f)
    shift_forms(f)
    double_shift_forms(f)
    bit_forms(f)
    condition_forms(f)
    stack_forms(f)
    frame_forms(f)
    jump_forms(f)
    lea_forms(f)
    move_forms(f)
    string_forms(f)
    moving_forms(f)
    atomic_forms(f)
    other_forms(f)


def exchange_forms(f, w):
    """xadd and cmpxchg."""
    for op in ("xadd", "cmpxchg"):
        acc = [R(FIRST[w])] if op == "cmpxchg" else []
        for a, b in PAIRS[w][:6]:
            f.asm(op, [R(a), R(b)], inputs=[R(a), R(b)] + acc, count=120)
        f.asm(op, [R(SECOND[w]), R(DATA[w])], inputs=[R(SECOND[w]), R(DATA[w])] + acc, count=300)
        # one register in two places: the source with itself, and the accumulator as destination and as source
        for a, b in ((DATA[w], DATA[w]), (FIRST[w], DATA[w]), (DATA[w], FIRST[w]), (FIRST[w], FIRST[w])):
            f.asm(op, [R(a), R(b)], inputs=[R(a), R(b)] + ([] if FIRST[w] in (a, b) else acc), count=100)
        mem = Mem(w, "rbx")
        f.asm(op, [mem, R(DATA[w])], inputs=[mem, R(DATA[w])] + acc, count=300)
        f.asm(op, [mem, R(DATA[w])], inputs=[mem, R(DATA[w])] + acc, count=40, prefix="lock ")
    # equal values, so that cmpxchg succeeds often
    for dst in (R(SECOND[w]), Mem(w, "rbx")):
        same = lambda rng: rng.choice(few(w))
        f.asm("cmpxchg", [dst, R(DATA[w])],
              inputs=[In(dst, few(w), same), In(R(FIRST[w]), few(w), same), In(R(DATA[w]), few(w))], full=True)


def widening_forms(f):
    for dw, sw in ((16, 8), (32, 8), (64, 8), (32, 16), (64, 16)):
        for op in ("movzx", "movsx"):
            sources = [SECOND[sw], PAIRS[sw][1][1]] + (["ah", "bh", "dil", "spl"] if sw == 8 else ["sp"])
            for s in sources:
                if s in HIGH8 and dw == 64:
                    continue    # not encodable: REX would be needed
                dst = DATA[dw]
                f.asm(op, [R(dst), R(s)], inputs=[R(s), R(dst)], full=True)
            f.asm(op, [R({16: "r9w", 32: "r9d", 64: "r9"}[dw]), Mem(sw, "rbx")], count=40)
            f.asm(op, [R(FIRST[dw]), Mem(sw, "rax")], inputs=[Mem(sw, "rax")], count=20,
                  shape="r%d, m%d (address)" % (dw, sw))
    for a, b in (("rdx", "ecx"), ("rax", "eax"), ("r9", "r12d"), ("rsp", "eax")):
        f.asm("movsxd", [R(a), R(b)], inputs=[R(b), R(a)], full=True)
    f.asm("movsxd", [R("rdx"), Mem(32, "rbx")], count=40)
    # movsxd without REX.W only moves; the assembler will not write it
    f.add("movsxd", "r32, r32", code=bytes.fromhex("63d1"), inputs=[In(R("ecx")), In(R("edx"))],
          note="movsxd edx, ecx")
    for op, reads, other in (("cbw", "al", None), ("cwde", "ax", None), ("cdqe", "eax", None), ("cwd", "ax", "dx"),
                             ("cdq", "eax", "edx"), ("cqo", "rax", "rdx")):
        ins = [In(R(reads))] + ([In(R(other))] if other else [])
        f.add(op, "", text=op, inputs=ins, full=True)


def multiply_divide_forms(f):
    for w in (8, 16, 32, 64):
        acc = R(FIRST[w])
        high = R({8: "ah", 16: "dx", 32: "edx", 64: "rdx"}[w])
        sources = [R(SECOND[w]), R(PAIRS[w][1][0]), Mem(w, "rbx")]
        if w == 8:
            sources += [R("ch"), R("ah"), R("al"), R("spl")]
        else:
            sources += [R(FIRST[w]), R(DATA[w])]
        for op in ("mul", "imul"):
            for s in sources:
                f.asm(op, [s], inputs=[acc, s], full=True)
        for op in ("div", "idiv"):
            division_forms(f, op, w, acc, high, sources[:5])
    for w in (16, 32, 64):
        d, s = R(DATA[w]), R(SECOND[w])
        for a, b in PAIRS[w][:6]:
            f.asm("imul", [R(a), R(b)], full=a == FIRST[w])
        f.asm("imul", [d, s], full=True)
        f.asm("imul", [d, Mem(w, "rbx")], full=True)
        f.asm("imul", [R(FIRST[w]), Mem(w, "rax")], inputs=[Mem(w, "rax")], shape="r%d, m%d (address)" % (w, w))
        for imm in signed_imms(w):
            f.asm("imul", [d, s, imm], inputs=[s, d], count=60)
            f.asm("imul", [d, d, imm], inputs=[d], count=20)
            f.asm("imul", [d, Mem(w, "rbx"), imm], inputs=[Mem(w, "rbx"), d], count=20)


def division_forms(f, op, w, acc, high, sources):
    values = boundary(w)
    divisors = list(dict.fromkeys(few(w) + [2, 3, 7, 10, mask(w) - 1, (1 << (w - 1)) + 1]))
    highs = list(dict.fromkeys([0, 1, 2, mask(w), 1 << (w - 1), (1 << (w - 1)) - 1, mask(w) - 1]))
    for s in sources:
        if str(s) in (str(acc), str(high)):
            f.asm(op, [s], inputs=[In(acc), In(high)], full=True)
            continue
        text = "%s %s" % (op, s)
        mem = s if isinstance(s, Mem) else None
        # quotients that fit: the high half is zero, or the sign of the low one
        for h in ([0, mask(w)] if op == "idiv" else [0]):
            f.add(op, shape_of(s), text=text, mem=mem, full=True,
                  inputs=[In(acc, values), In(high, [h], lambda rng, h=h: h), In(s, divisors)])
        f.add(op, shape_of(s), text=text, mem=mem, count=900, inputs=[In(acc, few(w)), In(high, highs), In(s, divisors)])
    f.asm(op, [Mem(w, "rax")], inputs=[acc, Mem(w, "rax")], shape="m%d (address)" % w, count=60)
    quotient_edges(f, op, w, acc, high, R(SECOND[w]) if str(high) != SECOND[w] else R(DATA[w]))


def quotient_edges(f, op, w, acc, high, divisor):
    """Dividends whose quotient is the last that fits and the first that does not."""
    top = 1 << (w - 1)
    for d in (1, 2, 3, 7, top - 1, top, top + 1, mask(w)):
        pairs = []
        if op == "div":
            for q, rest in ((mask(w), 0), (mask(w), d - 1), (mask(w) + 1, 0)):
                pairs.append(q * d + rest)
        else:
            d_signed = d - (1 << w) if d >= top else d
            for q in (top - 1, top, -top, -top - 1):
                for rest in (0, abs(d_signed) - 1):
                    product = q * d_signed
                    pairs.append(product + (rest if product >= 0 else -rest))
        for dividend in pairs:
            dividend &= (1 << 2 * w) - 1
            f.asm(op, [divisor], inputs=[In(acc, [dividend & mask(w)]), In(high, [dividend >> w]), In(divisor, [d])],
                  full=True, shape="r%d (edge)" % w)


def counts_for(w):
    return sorted({0, 1, 2, 3, 7, 8, 9, 15, 16, 17, 18, 31, 32, 33, 34, 63, 64, 65, 66, w - 1, w, w + 1,
                   127, 128, 129, 191, 192, 255})


def shift_forms(f):
    for w in (8, 16, 32, 64):
        targets = [R(DATA[w]), R(PAIRS[w][1][1]), Mem(w, "rbx")]
        if w == 8:
            targets += [R("ah"), R("ch")]
        for op in ("shl", "shr", "sar", "rol", "ror", "rcl", "rcr"):
            flags = "cf" if op in ("rcl", "rcr") else "random"
            values = list(dict.fromkeys(few(w) + [2, mask(w) - 1, 0xA5A5A5A5A5A5A5A5 & mask(w), 1 << (w - 2)]))
            for k, target in enumerate(targets):
                mem = target if isinstance(target, Mem) else None
                # by one, in its own encoding
                f.add(op, shape_of(target) + ", 1", text="%s %s, 1" % (op, target), mem=mem, inputs=[In(target)],
                      flags=flags, full=True, meta={"w": w, "count": 1})
                # by cl: every count
                every = list(range(256)) if k == 0 else counts_for(w)
                f.add(op, shape_of(target) + ", cl", text="%s %s, cl" % (op, target), mem=mem,
                      inputs=[In(target, values[:7] if k == 0 else values[:4]), In(R("cl"), every)], flags=flags,
                      full=True, meta={"w": w, "count": "cl"})
            # by an immediate: every count that the processor keeps apart, and a few beyond
            imms = sorted(set(range(34)) | {62, 63, 64, 65, 127, 128, 255}) if w >= 32 else \
                sorted(set(range(20)) | {31, 32, 33, 64, 255})
            for imm in imms:
                if imm == 1:
                    continue    # the assembler would take the shorter form, tested above
                f.add(op, shape_of(targets[0]) + ", imm8", text="%s %s, %d" % (op, targets[0], imm),
                      inputs=[In(targets[0], values)], flags=flags, count=12, meta={"w": w, "count": imm})
                if imm in (0, 2, 31, 32, w - 1, w, 63, 64):
                    f.add(op, shape_of(targets[2]) + ", imm8", text="%s %s, %d" % (op, targets[2], imm),
                          mem=targets[2], inputs=[In(targets[2], values)], flags=flags, count=8,
                          meta={"w": w, "count": imm})
            # the count and the target in one register
            f.add(op, "r%d, cl (count is the target)" % w, text="%s %s, cl" % (op, SECOND[w]),
                  inputs=[In(R(SECOND[w]), sorted(set(counts_for(w) + few(w))))], flags=flags, full=True,
                  meta={"w": w, "count": "cl"})
            # an amount of nothing on memory that is not there: the processor reads it all the same
            for imm in (0, 32 if w < 64 else 64):
                f.add(op, "m%d, imm8 (nothing there)" % w, text="%s %s, %d" % (op, targets[2], imm), mem=targets[2],
                      flags=flags, offsets=[0x1000], count=4, meta={"w": w, "count": imm})
            f.add(op, "m%d, cl (nothing there)" % w, text="%s %s, cl" % (op, targets[2]), mem=targets[2],
                  inputs=[In(R("cl"), [0, 1, 32, 64])], flags=flags, offsets=[0x1000], full=True,
                  meta={"w": w, "count": "cl"})


def double_shift_forms(f):
    for w in (16, 32, 64):
        for op in ("shld", "shrd"):
            d, s = R(DATA[w]), R({16: "bx", 32: "ebx", 64: "rbx"}[w])
            values = list(dict.fromkeys(few(w) + [0xA5A5A5A5A5A5A5A5 & mask(w)]))
            for target in (d, Mem(w, "rsi")):
                mem = target if isinstance(target, Mem) else None
                dest = ("m", w) if mem else ("r", d.number, w)
                f.add(op, "%s, r%d, cl" % (shape_of(target), w), text="%s %s, %s, cl" % (op, target, s), mem=mem,
                      inputs=[In(target, values[:4]), In(s, values[2:6]),
                              In(R("cl"), sorted(set(counts_for(w) + [w + 2, 20, 24])))], full=True,
                      meta={"w": w, "count": "cl", "dest": dest})
                for imm in (0, 1, 2, 7, w - 1, w, w + 1, 31, 32, 33, 63, 64, 255):
                    f.add(op, "%s, r%d, imm8" % (shape_of(target), w), text="%s %s, %s, %d" % (op, target, s, imm),
                          mem=mem, inputs=[In(target, values), In(s, values)], count=16,
                          meta={"w": w, "count": imm, "dest": dest})
            f.add(op, "r%d, r%d, cl (same)" % (w, w), text="%s %s, %s, cl" % (op, d, d),
                  inputs=[In(d, values), In(R("cl"), counts_for(w))], full=True,
                  meta={"w": w, "count": "cl", "dest": ("r", d.number, w)})


def bit_forms(f):
    for w in (16, 32, 64):
        d, i = R(DATA[w]), R(SECOND[w])
        indices = sorted({0, 1, 7, 8, 15, 16, 17, 31, 32, 33, 63, 64, 65, 127, mask(w), mask(w) - 1,
                          1 << (w - 1), (-w) & mask(w), (-w - 1) & mask(w)})
        near = [v & mask(w) for v in (0, 1, 7, 8, w - 1, w, w + 1, 2 * w + 3, 1000, 4000, -1, -w, -w - 1, -1000, -4000)]
        for op in ("bt", "bts", "btr", "btc"):
            f.asm(op, [d, i], inputs=[In(d, few(w)), In(i, indices)], full=True)
            f.asm(op, [d, d], inputs=[In(d, indices)], full=True, shape="r%d, r%d (same)" % (w, w))
            mem = Mem(w, "rbx")
            f.asm(op, [mem, i], inputs=[In(mem, few(w)[:3]),
                                        In(i, near, lambda rng: rng.randrange(-4000, 4000) & mask(w))],
                  full=True, offsets=[0x800, 0x808, 0x801])
            # thousands of bytes away from the operand, to both sides, inside the window and past its ends
            far = [v & mask(w) for v in (0x3000, 0x3FFF, 0x4000, 0x7FFF, -0x3000, -0x3FFF, -0x4000, -0x4001,
                                         -0x8000)]
            if w > 16:
                far += [v & mask(w) for v in (0x8000, 0x70000, -0x8001, -0x7FFF8)]
            f.asm(op, [mem, i], inputs=[In(mem, few(w)[:2]),
                                        In(i, far, lambda rng: rng.randrange(-0x3FF0, 0x3FF0) & mask(w))],
                  shape="m%d, r%d (far)" % (w, w), full=True, count=60)
            for imm in (0, 1, w - 1, w, w + 1, 63, 64, 127, 255):
                f.asm(op, [d, imm], count=10)
                f.asm(op, [mem, imm], count=10)
        for op in ("bsf", "bsr", "tzcnt", "lzcnt", "popcnt"):
            values = sorted(set(boundary(w) + [1 << k for k in range(w)] + [mask(w) >> k for k in range(w)]))
            for dst, src in ((d, i), (i, i), (R(PAIRS[w][1][0]), R(PAIRS[w][1][1]))):
                ins = [In(src, values)] + ([In(dst, few(w))] if str(dst) != str(src) else [])
                f.asm(op, [dst, src], inputs=ins, count=3 * len(values), meta={"dest": ("r", dst.number, w)})
            f.asm(op, [d, Mem(w, "rbx")], inputs=[In(Mem(w, "rbx"), values), In(d, few(w))], count=2 * len(values),
                  meta={"dest": ("r", d.number, w)})
            # a source of zero is where manuals and processors differ
            f.asm(op, [d, i], inputs=[In(i, [0], lambda rng: 0), In(d)], full=True, shape="r%d, r%d (source 0)" % (w, w),
                  meta={"dest": ("r", d.number, w)})
    for name in ("eax", "r9d", "esp", "rax", "r15", "rsp"):
        f.asm("bswap", [R(name)], full=True)
    for name, code in (("ax", "660fc8"), ("r10w", "66410fca")):
        f.add("bswap", "r16", code=bytes.fromhex(code), inputs=[In(R(name))], note="bswap " + name,
              meta={"dest": ("r", REGS[name][0], 16)})


CC = "o no b ae e ne be a s ns p np l ge le g".split()


def condition_forms(f):
    for cc, name in enumerate(CC):
        for w in (16, 32, 64):
            d, s = R(DATA[w]), R(SECOND[w])
            f.asm("cmov" + name, [d, s], flags="cc", count=2)
            f.asm("cmov" + name, [d, Mem(w, "rbx")], flags="cc", count=1)
        f.asm("cmov" + name, [R("eax"), R("eax")], flags="cc", count=1)
        for target in (R("dl"), R("ah"), R("sil"), R("r11b"), Mem(8, "rbx")):
            f.asm("set" + name, [target], flags="cc", count=1)
        for rel in (0, 16, -2, 127, -128):
            f.add("j" + name, "rel8", code=bytes([0x70 + cc, rel & 0xFF]), flags="cc", count=1,
                  note="j%s .%+d" % (name, rel + 2))
        for rel in (0, 0x1234, -0x1000, 0x7FFFFF0):
            f.add("j" + name, "rel32", code=bytes([0x0F, 0x80 + cc]) + struct.pack("<i", rel), flags="cc", count=1,
                  note="j%s .%+d" % (name, rel + 6))
    rcx = [0, 1, 2, 3, 0x100000000, 0x100000001, 0xFFFFFFFF, M64, 0x8000000000000000, 0x10000]
    for code, name in ((0xE0, "loopne"), (0xE1, "loope"), (0xE2, "loop"), (0xE3, "jrcxz")):
        for a32 in (False, True):
            for rel in (16, -2):
                f.add("jecxz" if a32 and code == 0xE3 else name, "rel8" + (" a32" if a32 else ""),
                      code=(b"\x67" if a32 else b"") + bytes([code, rel & 0xFF]), inputs=[In(R("rcx"), rcx)],
                      flags="cc", count=40, note="%s%s .%+d" % ("addr32 " if a32 else "", name, rel + 2 + a32))


def stack_at(offsets=(0x800, 0x800, 0x808, 0x7F8, 0x803, 0xFF8, 0x10)):
    """A stack for push, pop and return: mostly inside the window, sometimes at its edges."""
    def make(rng):
        off = rng.choice(offsets)
        return off, [(off, struct.pack("<Q", interesting(rng, 64))[:4096 - off])]
    return make


def stack_forms(f):
    values = boundary(64)
    for n in range(16):
        r = R(GPR64[n])
        if n == 4:
            f.asm("push", [r], inputs=[], stack=stack_at(), count=20, shape="rsp")
            f.asm("pop", [r], inputs=[], stack=stack_at(), count=40, shape="rsp")
        else:
            f.asm("push", [r], inputs=[In(r, values)], stack=stack_at(), count=20, shape="r64")
            f.asm("pop", [r], inputs=[r], stack=stack_at(), count=20, shape="r64")
    for name in ("ax", "r9w", "sp"):
        for op in ("push", "pop"):
            f.asm(op, [R(name)], inputs=[] if name == "sp" else [R(name)], stack=stack_at(), count=12,
                  shape="sp" if name == "sp" else "r16")
    for imm in (0, 1, 0x7F, -0x80, -1, 0x80, 0x12345678, 0x7FFFFFFF, -0x80000000):
        f.asm("push", [imm], inputs=[], stack=stack_at(), count=6, shape="imm")
    for code, note in (("666a80", "pushw -0x80"), ("66683412", "pushw 0x1234"), ("66688000", "pushw 0x80")):
        f.add("push", "imm (16-bit)", code=bytes.fromhex(code), stack=stack_at(), count=8, note=note)
    for w in (16, 64):
        for mem in (Mem(w, "rbx"), Mem(w, "rsp"), Mem(w, "rsp", disp=8), Mem(w, "rax", "rcx", 8), Mem(w, rip=True)):
            f.asm("push", [mem], inputs=[mem], stack=stack_at((0x800,)), count=16)
            f.asm("pop", [mem], inputs=[], stack=stack_at((0x800,)), count=16)
    for op in ("pushfq", "pushf"):
        f.add(op, "", text=op, stack=stack_at(), count=40, flags="all")

    def flags_on_stack(rng):
        v = rng.getrandbits(64) & ~((1 << 18) | (1 << 14) | (3 << 12) | (1 << 8))
        if rng.random() < 0.5:
            v = rng.choice([0, 2, 0xCD5, 0x8D5, 0x400, 0x200ED7 & ~0x3100])
        return 0x800, [(0x800, struct.pack("<Q", v))]
    for op in ("popfq", "popf"):
        f.add(op, "", text=op, stack=flags_on_stack, count=60, flags="all")
    for op in ("lahf", "sahf"):
        f.add(op, "", text=op, inputs=[In(R("ah"), boundary(8) + [0x40, 0xD5, 0x2A])], flags="cc", full=True)
    for op in ("cmc", "clc", "stc", "cld", "std"):
        f.add(op, "", text=op, flags="all", count=8)


def frame_forms(f):
    def frame(rng):
        rsp, bp = rng.choice([0x800, 0x810]), rng.choice([0x900, 0x7F8, 0x801, 0xFF8])
        return rsp, [(bp, struct.pack("<Q", interesting(rng, 64))[:4096 - bp])], {5: WINDOWS[0] + bp}
    f.add("leave", "", text="leave", stack=frame, count=30)
    f.add("leave", "r16", code=b"\x66\xc9", stack=frame, count=12, note="leavew")
    for size in (0, 8, 0x20, 0x1000, 0xFFF8, 0xFFFF):
        f.add("enter", "imm16, 0", code=b"\xc8" + struct.pack("<HB", size, 0), stack=stack_at((0x800, 0x808, 0x10)),
              inputs=[In(R("rbp"))], count=8, note="enter %d, 0" % size)


TARGETS = [CODE_AT + 0x100, CODE_AT - 0x40, 0x401000, 0x7F0000001000, 0x10, 0, 0x800000000000, 0xFFFF800000000000,
           0x123456789, M64]


def near_target(rng):
    return CODE_AT + rng.randrange(-4096, 4096)


def jump_forms(f):
    for rel in (0, 1, 16, 127, -2, -128):
        f.add("jmp", "rel8", code=bytes([0xEB, rel & 0xFF]), count=2, note="jmp .%+d" % (rel + 2))
    for rel in (0, 0x1234, -0x1234, 0x7FFFFF0, -0x7FFFFF0):
        f.add("jmp", "rel32", code=b"\xe9" + struct.pack("<i", rel), count=2, note="jmp .%+d" % (rel + 5))
        f.add("call", "rel32", code=b"\xe8" + struct.pack("<i", rel), stack=stack_at(), count=12,
              note="call .%+d" % (rel + 5))
    f.add("call", "rel32 (66 66 REX.W)", code=bytes.fromhex("666648e8") + struct.pack("<i", 0x100), stack=stack_at(),
          count=8, note="data16 data16 rex.W call .+0x108")
    for op in ("jmp", "call"):
        for name in ("rax", "r11", "rsp", "rbp", "r12"):
            r = R(name)
            if name == "rsp":
                f.asm(op, [r], inputs=[], stack=stack_at(), count=12, shape="rsp")
                continue
            f.asm(op, [r], inputs=[In(r, TARGETS, near_target)], stack=stack_at() if op == "call" else None, count=30,
                  shape="r64")
        for mem in (Mem(64, "rbx"), Mem(64, "rsp"), Mem(64, "rsp", disp=8), Mem(64, "rbp", "rax", 8), Mem(64, rip=True),
                    Mem(64, "rax")):
            f.asm(op, [mem], inputs=[In(mem, TARGETS, near_target)],
                  stack=stack_at((0x800,)) if op == "call" else None, count=30)
        f.add(op, "r64 (notrack)", code=b"\x3e\xff\xd0" if op == "call" else b"\x3e\xff\xe0",
              inputs=[In(R("rax"), TARGETS[:4])], stack=stack_at(), count=8, note="notrack %s rax" % op)

    # with 66 in 64-bit mode, AMD takes a 16-bit operand size and Intel ignores the prefix
    f.add("jmp", "rel (66)", code=bytes.fromhex("66e900010000"), count=4, note="data16 jmp .+0x106 (Intel)")
    f.add("call", "rel (66)", code=bytes.fromhex("66e800010000"), stack=stack_at((0x800,)), count=4,
          note="data16 call .+0x106 (Intel)")
    f.add("jz", "rel8 (66)", code=bytes.fromhex("667410"), flags="cc", count=1, note="data16 jz .+0x13")

    def returning(rng):
        off = rng.choice([0x800, 0x808, 0xFF8, 0x800])
        return off, [(off, struct.pack("<Q", rng.choice(TARGETS))[:4096 - off])]
    f.add("ret", "", text="ret", stack=returning, count=60)
    f.add("ret", "(rep)", code=b"\xf3\xc3", stack=returning, count=20, note="rep ret")
    f.add("ret", "(bnd)", code=b"\xf2\xc3", stack=returning, count=10, note="bnd ret")
    f.add("ret", "(66)", code=b"\x66\xc3", stack=returning, count=8, note="data16 ret")
    for imm in (0, 8, 16, 0x1000, 0x8000, 0xFFFF):
        f.add("ret", "imm16", code=b"\xc2" + struct.pack("<H", imm), stack=returning, count=10, note="ret %d" % imm)


def lea_forms(f):
    count = 0
    for base in [None] + GPR64:
        for index in [None] + [r for r in GPR64 if r != "rsp"]:
            count += 1
            scale = 1 << (count % 4)
            disp = [0, 8, -8, 0x1000, -0x1000, 0x7FFFFFFF, -0x80000000][count % 7]
            mem = Mem(0, base, index, scale if index else 1, disp)
            w = [64, 32, 64, 16, 64][count % 5]
            dst = R({64: "rdx", 32: "r14d", 16: "r9w"}[w])
            named = [R(n) for n in dict.fromkeys(x for x in (base, index) if x)]
            f.add("lea", "r%d, %s" % (w, mem.shape()), text="lea %s, %s" % (dst, mem),
                  inputs=[In(r) for r in named] + [In(dst)], count=3)
    for w in (16, 32, 64):
        for a32 in (False, True):
            base, index = ("eax", "ecx") if a32 else ("rax", "rcx")
            for scale, disp in itertools.product((1, 2, 4, 8), (0, -1, 0x7FFFFFFF)):
                dst = R(DATA[w])
                mem = Mem(0, base, index, scale, disp, a32=a32)
                f.add("lea", "r%d, %s" % (w, mem.shape()), text="lea %s, %s" % (dst, mem),
                      inputs=[In(R(base), few(32)), In(R(index), few(32)), In(dst, few(w))], count=12)
    for mem in (Mem(0, rip=True), Mem(0, rip=True, a32=True), Mem(0, "rax", seg="fs"), Mem(0, "rbx", seg="gs"),
                Mem(0, disp=-1), Mem(0, "rax", "rax", 2)):
        for dst in ("rdx", "edx", "dx"):
            f.add("lea", "r%d, %s" % (REGS[dst][2], mem.shape()), text="lea %s, %s" % (dst, mem),
                  inputs=[In(R(dst))] + ([In(R(mem.base))] if mem.base else []), count=8,
                  options=(OPT_FS if mem.seg == "fs" else OPT_GS if mem.seg == "gs" else 0))


def move_forms(f):
    for w in (8, 16, 32, 64):
        for mem in modes(w):
            d = R(DATA[w])
            if mem.base == "rdx" or mem.index == "rdx":
                d = R(SECOND[w] if w != 8 else "bl")
            f.asm("mov", [d, mem], inputs=[mem, d], count=6 if w == 8 else 10)
            f.asm("mov", [mem, d], inputs=[d, mem], count=6 if w == 8 else 10)
            if w >= 32:
                f.asm("add", [d, mem], inputs=[mem, d], count=6)
                f.asm("add", [mem, d], inputs=[d, mem], count=6)
        for mem in (Mem(w, "rsp", disp=-8), Mem(w, "rax"), Mem(w, "rcx", "rdx", 2)):
            for imm in signed_imms(w)[:8]:
                f.asm("mov", [mem, imm], count=3)
        name = FIRST[w]
        f.asm("mov", [R(name), Mem(w, "rax")], inputs=[Mem(w, "rax")], shape="r%d, m%d (address)" % (w, w), count=20)
        f.asm("mov", [Mem(w, "rax"), R(name)], inputs=[Mem(w, "rax")], shape="m%d, r%d (address)" % (w, w), count=20)
        f.asm("add", [R(name), Mem(w, "rax", "rax", 1)], inputs=[Mem(w, "rax", "rax", 1)],
              shape="r%d, m%d (address)" % (w, w), count=20)
        # the accumulator with a full address in the instruction
        opcode = 0xA0 if w == 8 else 0xA1
        prefix = {8: b"", 16: b"\x66", 32: b"", 64: b"\x48"}[w]
        for store in (0, 2):
            off = 0x400
            code = prefix + bytes([opcode + store]) + struct.pack("<Q", WINDOWS[0] + off)
            f.add("mov", ("moffs, r%d" if store else "r%d, moffs") % w, code=code, inputs=[In(R(name))], count=10,
                  window=0, patches=lambda rng, off=off: [(off, struct.pack("<Q", rng.getrandbits(64)))],
                  note=("mov [0x%x], %s" % (WINDOWS[0] + off, name)) if store else
                  ("mov %s, [0x%x]" % (name, WINDOWS[0] + off)))
    for imm in boundary(64) + [0x123456789ABCDEF0]:
        f.add("mov", "r64, imm64", text="movabs r10, 0x%x" % imm, inputs=[In(R("r10"))], count=3)
    for w, names in ((8, ["al", "ah", "r9b", "sil"]), (16, ["ax", "r9w"]), (32, ["eax", "r9d", "esp"])):
        for name in names:
            for imm in boundary(w)[:6]:
                f.asm("mov", [R(name), imm], count=3)
    f.asm("mov", [R("rax"), -1], count=4)
    f.asm("mov", [R("r9"), 0x7FFFFFFF], count=4)


def string_forms(f):
    codes = {"movs": (0xA4, 0xA5), "cmps": (0xA6, 0xA7), "stos": (0xAA, 0xAB), "lods": (0xAC, 0xAD),
             "scas": (0xAE, 0xAF)}
    letter = {1: "b", 2: "w", 4: "d", 8: "q"}
    for op, (byte, full) in codes.items():
        for size in (1, 2, 4, 8):
            body = {1: bytes([byte]), 2: b"\x66" + bytes([full]), 4: bytes([full]), 8: b"\x48" + bytes([full])}[size]
            reps = [("", b"")]
            if op in ("movs", "stos", "lods"):
                reps.append(("rep ", b"\xf3"))
            else:
                reps += [("repe ", b"\xf3"), ("repne ", b"\xf2")]
            for word, prefix in reps:
                def setup(rng, size=size, word=word):
                    n = rng.choice([0, 1, 2, 3, 5, 8, 17])
                    si = rng.choice([0x400, 0x403, 0x500, 0x500 - size, 0x500 + size, 0x501])
                    di = rng.choice([0x500, 0x500, 0x600, 0x505])
                    # equal runs, so that the repeated compares get past the first element
                    fill = bytes([rng.randrange(256)]) * 64
                    other = bytearray(fill)
                    if rng.random() < 0.7:
                        other[rng.randrange(32)] ^= rng.choice([1, 0x80])
                    patches = [(si - 0x80, fill + fill), (di - 0x80, fill + bytes(other))]
                    acc = int.from_bytes(fill[:8], "little") if rng.random() < 0.6 else rng.getrandbits(64)
                    regs = {1: n if word else rng.getrandbits(64), 6: WINDOWS[0] + si, 7: WINDOWS[0] + di, 0: acc}
                    return STACK_START, patches, regs
                f.add(word + op + letter[size], "", code=prefix + body, stack=setup, count=60, flags="df",
                      options=OPT_REP if word else 0, note=word + op + letter[size])


def moving_forms(f):
    """Repeated moves and stores, where it matters in which order the elements go: stretches that overlap, stretches
    that run out of the window on the way, a count of nothing with addresses of nothing."""
    letter = {1: "b", 2: "w", 4: "d", 8: "q"}
    for op, byte, full in (("movs", 0xA4, 0xA5), ("stos", 0xAA, 0xAB)):
        for size in (1, 2, 4, 8):
            body = {1: bytes([byte]), 2: b"\x66" + bytes([full]), 4: bytes([full]), 8: b"\x48" + bytes([full])}[size]
            name = "rep " + op + letter[size]

            def overlapping(rng, size=size):
                si = 0x600 + rng.randrange(-8, 9)
                di = si + rng.choice([-2 * size, -size - 1, -size, -1, 0, 1, size, size + 1, 2 * size, 3 * size])
                return STACK_START, [], {1: rng.randrange(0, 40), 6: WINDOWS[0] + si, 7: WINDOWS[0] + di}

            def running_out(rng, size=size):
                # the window's end with the direction flag clear, or its start with it set, a few elements away
                def near():
                    k = rng.randrange(0, 4)
                    return rng.choice([4096 - k * size - rng.choice([0, 0, 1]), k * size - rng.choice([0, 0, 1])])
                si, di = near(), near()
                which = rng.randrange(3)
                if which == 0:
                    si = 0x600
                elif which == 1:
                    di = 0x600
                return STACK_START, [], {1: rng.randrange(0, 12), 6: WINDOWS[0] + si, 7: WINDOWS[0] + di}

            def nothing(rng):
                return STACK_START, [], {1: 0, 6: 0, 7: rng.choice([0, 0x1000])}

            for shape, setup, count in (("(overlapping)", overlapping, 120), ("(runs out)", running_out, 120),
                                        ("(count 0, nothing there)", nothing, 8)):
                f.add(name, shape, code=b"\xf3" + body, stack=setup, count=count, flags="df", options=OPT_REP,
                      note=name)
            f.add(op + letter[size], "(nothing there)", code=body, count=8, flags="df",
                  stack=lambda rng: (STACK_START, [], {6: rng.choice([0, WINDOWS[0]]), 7: 0}), note=op + letter[size])
    # forms that are refused today, to see that they still are
    for code, note, options, source in (("65f348a5", "rep movsq from gs", OPT_REP | OPT_GS, 0x400),
                                        ("67f3a4", "rep movsb a32", OPT_REP, WINDOWS[0] + 0x400),
                                        ("f2a4", "repne movsb", OPT_REP, WINDOWS[0] + 0x400),
                                        ("f2aa", "repne stosb", OPT_REP, WINDOWS[0] + 0x400)):
        def setup(rng, source=source):
            return STACK_START, [], {1: 3, 6: source, 7: WINDOWS[0] + 0x500}
        f.add(note.split()[1], "(%s)" % note, code=bytes.fromhex(code), stack=setup, count=4, options=options,
              note=note)


ATOMIC_PLACES = [0x400, 0x408, 0x401, 0x43F, 0x7FD, 0xFF8, 0x400, 0xFFD, 0x1000]


def atomic_forms(f):
    """Instructions that read and write memory in one step, with and without lock."""
    for w in (8, 16, 32, 64):
        mem, data = Mem(w, "rbx"), R(DATA[w])
        values = few(w)
        for op in ("add", "sub", "and", "or", "xor", "adc", "sbb"):
            f.asm(op, [mem, data], inputs=[In(mem, values), In(data, values)], prefix="lock ", count=60,
                  offsets=ATOMIC_PLACES)
            for imm in (1, -1 if w > 8 else 0xFF, 0x7F if w > 8 else 0x80):
                f.asm(op, [mem, imm], inputs=[In(mem, values)], prefix="lock ", count=16, shape="m%d, imm" % w)
        for op in ("inc", "dec", "neg", "not"):
            f.asm(op, [mem], inputs=[In(mem, values)], prefix="lock ", count=40, offsets=ATOMIC_PLACES)
        acc = R(FIRST[w])
        for prefix in ("", "lock "):
            f.asm("xchg", [mem, data], inputs=[In(mem, values), In(data, values)], prefix=prefix, count=40,
                  offsets=ATOMIC_PLACES, shape="m%d, r%d" % (w, w))
        f.asm("xadd", [mem, data], inputs=[In(mem, values), In(data, values)], prefix="lock ", count=90,
              offsets=ATOMIC_PLACES)
        f.asm("cmpxchg", [mem, data], inputs=[In(mem, values), In(acc, values), In(data, values)], prefix="lock ",
              full=True, offsets=ATOMIC_PLACES)
        # the address comes from a register that the instruction also reads or writes
        for op, prefix in (("xchg", ""), ("xadd", "lock "), ("add", "lock ")):
            if w > 8:
                through = Mem(w, "rax")
                f.asm(op, [through, acc], inputs=[through, acc], prefix=prefix, count=20,
                      shape="m%d, r%d (address)" % (w, w))
        f.asm("cmpxchg", [Mem(w, "rax"), data], inputs=[Mem(w, "rax"), data], prefix="lock ", count=40,
              shape="m%d, r%d (address in the accumulator)" % (w, w))
        for where, mem in (("rsp", Mem(w, "rsp", disp=8)), ("rip", Mem(w, rip=True)), ("sib", Mem(w, "rax", "rcx", 4, 8)),
                           ("fs", Mem(w, "rbx", seg="fs")), ("gs", Mem(w, "rax", "rcx", 2, seg="gs"))):
            for op, prefix in (("xchg", ""), ("add", "lock "), ("xadd", "lock "), ("cmpxchg", "lock ")):
                f.asm(op, [mem, data], inputs=[mem, data], prefix=prefix, count=10, shape="m%d[%s], r%d" % (w, where, w))


def other_forms(f):
    for code, note in (("90", "nop"), ("6690", "xchg ax, ax"), ("4890", "rex.W nop"), ("4190", "xchg r8d, eax"),
                       ("664190", "xchg r8w, ax"), ("4990", "xchg r8, rax"), ("87c0", "xchg eax, eax"),
                       ("87db", "xchg ebx, ebx"), ("93", "xchg ebx, eax"), ("4893", "xchg rbx, rax"),
                       ("97", "xchg edi, eax"), ("0f1f00", "nop dword [rax]"),
                       ("660f1f840000000000", "nop word [rax+rax]"), ("662e0f1f840000000000", "cs nop word"),
                       ("f30f1efa", "endbr64"), ("f30f1efb", "endbr32"), ("f390", "pause"), ("0f1f4000", "nop (4)"),
                       ("0faef0", "mfence"), ("0faee8", "lfence"), ("0faef8", "sfence"),
                       ("0f1808", "prefetcht0 [rax]"), ("0f0d08", "prefetchw [rax]")):
        f.add(note.split()[0], "[%s]" % code, code=bytes.fromhex(code), inputs=[In(R("rax")), In(R("r8"))], count=12,
              note=note)
    # prefixes that change nothing, or not what one would think
    for code, note in (("4001c8", "rex add eax, ecx"), ("486601c8", "rex.W (ignored) add ax, cx"),
                       ("664801c8", "data16 (ignored) add rax, rcx"), ("2e01c8", "cs add eax, ecx"),
                       ("660fb6c1", "movzx ax, cl"), ("4488e0", "mov al, r12b"), ("4088e0", "mov al, spl"),
                       ("88e0", "mov al, ah"), ("400fb6c4", "movzx eax, spl"), ("0fb6c4", "movzx eax, ah"),
                       ("f3480fbcc1", "tzcnt rax, rcx"), ("66f30fbdc1", "lzcnt ax, cx"),
                       ("488d042500000000", "lea rax, [0]"), ("4863c1", "movsxd rax, ecx")):
        words = note.replace("(ignored)", "").split()
        real = next(x for x in words if x not in ("rex", "rex.W", "data16", "cs"))
        f.add("prefix", "[%s]" % code, code=bytes.fromhex(code), inputs=[In(R("rax")), In(R("rcx"))], count=30,
              note=note, meta={"as": real})

    def table(rng):
        return STACK_START, [(0x300, bytes(rng.randrange(256) for _ in range(255)))], {3: WINDOWS[0] + 0x300}
    f.add("xlatb", "", text="xlatb", stack=table, inputs=[In(R("al"), list(range(0, 256, 17)) + [255])], full=True)
    for code, name in (("cc", "int3"), ("0f0b", "ud2"), ("f4", "hlt")):
        f.add(name, "", code=bytes.fromhex(code), count=3, note=name)
    for code, name in (("0fa2", "cpuid"), ("0f31", "rdtsc"), ("0f01f9", "rdtscp"), ("0fc7f0", "rdrand eax"),
                       ("0f05", "syscall"), ("0f01d0", "xgetbv"), ("cd80", "int 0x80"), ("0fae10", "ldmxcsr [rax]"),
                       ("8ee0", "mov fs, eax")):
        f.add(name.split()[0], "(not run)", code=bytes.fromhex(code), count=1, note=name, options=NOT_RUN)


def extension_forms(f):
    """movbe, crc32 and the bit manipulation extensions."""
    for w in (16, 32, 64):
        d = R(DATA[w])
        f.asm("movbe", [d, Mem(w, "rbx")], inputs=[Mem(w, "rbx"), d], full=True)
        f.asm("movbe", [Mem(w, "rbx"), d], inputs=[d, Mem(w, "rbx")], full=True)
    for w in (32, 64):
        a, b, c = R(DATA[w]), R(SECOND[w]), R({32: "ebx", 64: "rbx"}[w])
        counts = sorted({0, 1, 2, 7, 8, 15, 16, 31, 32, 33, 63, 64, 65, 255, 0x100, 0x101, mask(w)})
        controls = sorted({s | (n << 8) for s in (0, 1, 7, 31, 32, 63, 64, 255) for n in (0, 1, 8, 31, 32, 63, 64, 255)})
        for src in (b, Mem(w, "rsi")):
            f.asm("andn", [a, c, src], inputs=[c, src, a], full=True)
            for op, third in (("bextr", controls), ("bzhi", counts)):
                f.asm(op, [a, src, c], inputs=[In(src, few(w)), In(c, third), In(a, few(w))], count=400)
            for op in ("shlx", "shrx", "sarx"):
                f.asm(op, [a, src, c], inputs=[In(src, few(w)), In(c, counts), In(a, few(w))], count=200)
            for op in ("blsi", "blsr", "blsmsk"):
                f.asm(op, [a, src], inputs=[In(src), In(a, few(w))], full=True)
            for op in ("pdep", "pext"):
                f.asm(op, [a, c, src], inputs=[c, src, a], full=True)
            for imm in (0, 1, 7, w - 1, w, 63, 255):
                f.asm("rorx", [a, src, imm], inputs=[In(src), In(a, few(w))], count=20)
            d = R({32: "edx", 64: "rdx"}[w])
            f.asm("mulx", [b, c, src], inputs=[In(src), In(d), In(c, few(w))], count=200)
            f.asm("mulx", [c, c, src], inputs=[In(src), In(d)], count=60,
                  shape="r%d, r%d (same), %s" % (w, w, shape_of(src)))
            for op in ("adcx", "adox"):
                f.asm(op, [c, src], inputs=[c, src], flags="all", full=True)
    for src in (R("cl"), R("ah"), R("cx"), R("ecx"), R("rcx"), Mem(8, "rbx"), Mem(32, "rbx")):
        d = R("rdx" if src.w == 64 else "edx")
        f.asm("crc32", [d, src], inputs=[In(R("edx")), In(src)], count=60)


# ---------------------------------------------------------------- vector instructions

FP32 = [0, 0x80000000, 0x3F800000, 0xBF800000, 0x40490FDB, 0x7F800000, 0xFF800000, 0x7FC00000, 0x7F800001,
        0x00000001, 0x807FFFFF, 0x7F7FFFFF, 0x4F000000, 0xCF000001, 0x3FC00000, 0x40200000]
FP64 = [0, 1 << 63, 0x3FF0000000000000, 0xBFF0000000000000, 0x400921FB54442D18, 0x7FF0000000000000,
        0xFFF0000000000000, 0x7FF8000000000000, 0x7FF0000000000001, 1, 0x800FFFFFFFFFFFFF, 0x7FEFFFFFFFFFFFFF,
        0x41E0000000000000, 0xC3E0000000000001, 0x3FF8000000000000, 0x4004000000000000]


def vector(rng):
    """16 bytes of lanes of one kind, each a value at which something changes."""
    kind = rng.randrange(8)
    if kind == 0:
        return bytes(rng.choice([0, 1, 0x7F, 0x80, 0xFF, 0x81, 0x10]) for _ in range(16))
    if kind == 1:
        return struct.pack("<8H", *[rng.choice(boundary(16)) for _ in range(8)])
    if kind == 2:
        return struct.pack("<4I", *[rng.choice(boundary(32)) for _ in range(4)])
    if kind == 3:
        return struct.pack("<2Q", *[rng.choice(boundary(64)) for _ in range(2)])
    if kind == 4:
        return struct.pack("<4I", *[rng.choice(FP32) for _ in range(4)])
    if kind == 5:
        return struct.pack("<2Q", *[rng.choice(FP64) for _ in range(2)])
    if kind == 6:   # where a narrower lane saturates, from both sides
        edges = [0x7E, 0x7F, 0x80, 0xFF, 0x100, -0x7F, -0x80, -0x81, 0x7FFF, 0x8000, 0xFFFF, 0x10000, -0x8000,
                 -0x8001, 0, -1]
        width, code = rng.choice([(16, "<8H"), (32, "<4I")])
        return struct.pack(code, *[rng.choice(edges) & mask(width) for _ in range(128 // width)])
    return bytes(rng.getrandbits(8) for _ in range(16))


def shift_count(rng):
    """The amount is the low 64 bits, all of them; the other half must not matter."""
    return struct.pack("<QQ", rng.choice([0, 1, 7, 8, 9, 14, 15, 16, 17, 31, 32, 33, 63, 64, 65, 255, 256, 257,
                                          1 << 16, 1 << 32, (1 << 32) + 1, 1 << 63, M64]),
                       rng.getrandbits(64))


class V(In):
    """A vector register or memory operand: only random lanes, no combinations."""
    vector = True

    def __init__(self, at, pick=None):
        if pick is None:
            pick = (lambda rng: vector(rng) + vector(rng)) if at.w == 256 else vector
        super().__init__(at, [], pick)


BOTH_128 = """paddb paddw paddd paddq psubb psubw psubd psubq pxor por pand pandn xorps xorpd andps andpd andnps andnpd
orps orpd pcmpeqb pcmpeqw pcmpeqd pcmpeqq pcmpgtb pcmpgtw pcmpgtd pcmpgtq pminub pmaxub pminsw pmaxsw pminsb pmaxsb
pminsd pmaxsd pminuw pmaxuw pminud pmaxud pmullw pmulhw pmulhuw pmulhrsw pmulld pmuludq pmuldq pmaddwd pmaddubsw
paddsb paddsw paddusb paddusw psubsb psubsw psubusb psubusw pavgb pavgw psadbw punpcklbw punpcklwd punpckldq
punpcklqdq punpckhbw punpckhwd punpckhdq punpckhqdq unpcklps unpckhps unpcklpd unpckhpd packsswb packssdw packuswb
packusdw pshufb phaddw phaddd phaddsw phsubw phsubd phsubsw psignb psignw psignd haddps haddpd addsubps""".split()
UNARY_128 = "pabsb pabsw pabsd phminposuw".split()
SHIFTS = {"psllw": 16, "pslld": 32, "psllq": 64, "psrlw": 16, "psrld": 32, "psrlq": 64, "psraw": 16, "psrad": 32}
SHUFFLES = "pshufd pshuflw pshufhw".split()
TWO_IMM = "shufps shufpd palignr pblendw blendps blendpd pclmulqdq mpsadbw insertps dpps".split()
PACKED_EXTEND = {"bw": 64, "bd": 32, "bq": 16, "wd": 64, "wq": 32, "dq": 64}


def vector_forms(f):
    a, b = X(1), X(2)
    high_a, high_b = X(9), X(14)
    for op in BOTH_128:
        f.asm(op, [a, b], inputs=[V(a), V(b)], count=60)
        f.asm(op, [high_a, high_b], inputs=[V(high_a), V(high_b)], count=8)
        f.asm(op, [a, a], inputs=[V(a)], count=20, shape="xmm, xmm (same)")
        mem = Mem(128, "rbx")
        f.asm(op, [a, mem], inputs=[V(a), V(mem)], count=30, offsets=[0x400, 0x410, 0x7F0])
        f.asm(op, [a, mem], inputs=[V(a), V(mem)], count=3, offsets=[0x401, 0x408], shape="xmm, m128 (unaligned)")
    for op in UNARY_128:
        f.asm(op, [a, b], inputs=[V(b)], count=60)
    for op, w in SHIFTS.items():
        for n in sorted({0, 1, 2, 7, w - 1, w, w + 1, 255}):
            f.asm(op, [a, n], inputs=[V(a)], count=12)
        f.asm(op, [a, b], inputs=[V(a), V(b, shift_count)], count=100)
        f.asm(op, [a, Mem(128, "rbx")], inputs=[V(a), V(Mem(128, "rbx"), shift_count)], count=20,
              offsets=[0x400, 0x410])
    for op in ("pslldq", "psrldq"):
        for n in (0, 1, 4, 8, 15, 16, 17, 255):
            f.asm(op, [a, n], inputs=[V(a)], count=8)
    for op in SHUFFLES:
        for n in (0, 1, 0x1B, 0x4E, 0x55, 0xAA, 0xB1, 0xD8, 0xE4, 0xFF, 0x39, 0x93):
            f.asm(op, [a, b, n], inputs=[V(b), V(a)], count=4)
        f.asm(op, [a, Mem(128, "rbx"), 0x2D], inputs=[V(Mem(128, "rbx")), V(a)], count=8, offsets=[0x400, 0x410])
    for op in TWO_IMM:
        imms = (0, 1, 2, 3, 4, 7, 8, 15, 16, 17, 0x1B, 31, 32, 0x31, 0x55, 0xF0, 0xFF)
        for n in imms if op == "palignr" else imms[::2]:
            f.asm(op, [a, b, n], inputs=[V(a), V(b)], count=6)
        if op != "insertps":
            f.asm(op, [a, Mem(128, "rbx"), 5], inputs=[V(a), V(Mem(128, "rbx"))], count=8, offsets=[0x400, 0x410])
    f.asm("ptest", [a, b], inputs=[V(a), V(b)], count=200, flags="all")
    f.asm("ptest", [a, a], inputs=[V(a)], count=40, flags="all", shape="xmm, xmm (same)")
    for kind, width in PACKED_EXTEND.items():
        for op in ("pmovzx" + kind, "pmovsx" + kind):
            f.asm(op, [a, b], inputs=[V(b), V(a)], count=30)
            f.asm(op, [a, Mem(width, "rbx")], inputs=[V(Mem(width, "rbx")), V(a)], count=12)
    vector_moves(f)
    vector_float(f)
    vex_forms(f)
    sse4_forms(f)


def vector_moves(f):
    a, b = X(3), X(12)
    mem = Mem(128, "rbx")
    for op in ("movaps", "movups", "movapd", "movupd", "movdqa", "movdqu", "lddqu", "movntdq", "movntps"):
        store_only, load_only = op.startswith("movnt"), op == "lddqu"
        if not (store_only or load_only):
            for pseudo in ("{load} ", "{store} "):
                form = f.asm(op, [a, b], inputs=[V(b), V(a)], count=12)
                form.text = pseudo + form.text
        if not store_only:
            f.asm(op, [a, mem], inputs=[V(mem), V(a)], count=16, offsets=[0x400, 0x410, 0x7F0, 0xFF0])
            f.asm(op, [a, mem], inputs=[V(mem), V(a)], count=8, offsets=[0x401, 0x40F, 0xFF8],
                  shape="xmm, m128 (unaligned)")
        if not load_only:
            f.asm(op, [mem, a], inputs=[V(a), V(mem)], count=16, offsets=[0x400, 0x410, 0x7F0])
            f.asm(op, [mem, a], inputs=[V(a), V(mem)], count=8, offsets=[0x402, 0xFF8], shape="m128, xmm (unaligned)")
        if op in ("movaps", "movups", "movdqu"):
            for m in (Mem(128, "rsp"), Mem(128, rip=True), Mem(128, "rax", "rcx", 8)):
                f.asm(op, [a, m], inputs=[V(m), V(a)], count=6, offsets=[0x400, 0x410])
    for op, w in (("movd", 32), ("movq", 64)):
        for name in (("eax", "r9d") if w == 32 else ("rax", "r9")):
            f.asm(op, [a, R(name)], inputs=[R(name), V(a)], count=30)
            f.asm(op, [R(name), a], inputs=[V(a), R(name)], count=30)
        m = Mem(w, "rbx")
        f.asm(op, [a, m], inputs=[m, V(a)], count=30)
        f.asm(op, [m, a], inputs=[V(a), m], count=30)
    f.asm("movq", [a, b], inputs=[V(b), V(a)], count=30)
    f.add("movq", "xmm, xmm (store form)", code=bytes.fromhex("66410fd6dc"), inputs=[V(a), V(b)], count=20,
          note="movq xmm12, xmm3")
    for op, w in (("movss", 32), ("movsd", 64), ("movlps", 64), ("movhps", 64), ("movlpd", 64), ("movhpd", 64)):
        m = Mem(w, "rbx")
        f.asm(op, [a, m], inputs=[m, V(a)], count=30)
        f.asm(op, [m, a], inputs=[V(a), m], count=30)
    for op in ("movss", "movsd", "movhlps", "movlhps", "movddup", "movsldup", "movshdup"):
        f.asm(op, [a, b], inputs=[V(b), V(a)], count=30)
    f.asm("movddup", [a, Mem(64, "rbx")], inputs=[Mem(64, "rbx"), V(a)], count=20)
    for op in ("pmovmskb", "movmskps", "movmskpd"):
        for g in ("eax", "r10d"):
            f.asm(op, [R(g), a], inputs=[V(a), R(g)], count=60)
    for op, n, w in (("pextrb", 16, 8), ("pextrw", 8, 16), ("pextrd", 4, 32), ("pextrq", 2, 64), ("extractps", 4, 32)):
        r = R("rdx" if w == 64 else "edx")
        for imm in sorted({0, 1, n - 1, n, 255}):
            f.asm(op, [r, a, imm], inputs=[V(a), r], count=10)
        f.asm(op, [Mem(w, "rbx"), a, 1], inputs=[V(a), Mem(w, "rbx")], count=20)
    for op, n, w in (("pinsrb", 16, 8), ("pinsrw", 8, 16), ("pinsrd", 4, 32), ("pinsrq", 2, 64)):
        r = R("rdx" if w == 64 else "edx")
        for imm in sorted({0, 1, n - 1, n, 255}):
            f.asm(op, [a, r, imm], inputs=[V(a), r], count=10)
        f.asm(op, [a, Mem(w, "rbx"), 1], inputs=[V(a), Mem(w, "rbx")], count=20)


def vector_float(f):
    a, b = X(1), X(2)
    widths = {"ss": 32, "sd": 64, "ps": 128, "pd": 128}
    for stem in ("add", "sub", "mul", "div", "min", "max", "sqrt"):
        for kind, w in widths.items():
            f.asm(stem + kind, [a, b], inputs=[V(a), V(b)], count=60)
            f.asm(stem + kind, [a, Mem(w, "rbx")], inputs=[V(a), V(Mem(w, "rbx"))], count=20, offsets=[0x400, 0x410])
    for op in ("comiss", "comisd", "ucomiss", "ucomisd"):
        m = Mem(32 if op.endswith("ss") else 64, "rbx")
        f.asm(op, [a, b], inputs=[V(a), V(b)], count=200)
        f.asm(op, [a, m], inputs=[V(a), V(m)], count=30)
    for kind in widths:
        for n in range(8):
            f.asm("cmp" + kind, [a, b, n], inputs=[V(a), V(b)], count=24)
    for op in ("cvtss2sd", "cvtsd2ss", "cvtdq2ps", "cvtps2dq", "cvttps2dq", "cvtdq2pd", "cvtpd2ps", "cvtps2pd",
               "cvtpd2dq", "cvttpd2dq", "rcpps", "rsqrtps", "rcpss", "rsqrtss"):
        f.asm(op, [a, b], inputs=[V(b), V(a)], count=60)
    for name in ("eax", "r9"):
        g = R(name)
        for op in ("cvtsi2ss", "cvtsi2sd"):
            m = Mem(g.w, "rbx")
            f.asm(op, [a, g], inputs=[g, V(a)], count=60)
            f.asm(op, [a, m], inputs=[m, V(a)], count=20)
        for op, w in (("cvtss2si", 32), ("cvttss2si", 32), ("cvtsd2si", 64), ("cvttsd2si", 64)):
            f.asm(op, [g, a], inputs=[V(a), g], count=80)
            f.asm(op, [g, Mem(w, "rbx")], inputs=[V(Mem(w, "rbx")), g], count=20)
    for op in ("roundss", "roundsd", "roundps", "roundpd"):
        for n in (0, 1, 2, 3, 4, 8, 11):
            f.asm(op, [a, b, n], inputs=[V(b), V(a)], count=10)


def sse4_forms(f):
    """Blends by a register and by an immediate, inserting and taking out a lane, stores past the cache, crc32."""
    a, b, mask_, high_a, high_b = X(1), X(2), X(0), X(9), X(14)
    mem = Mem(128, "rbx")
    for op in ("pblendvb", "blendvps", "blendvpd"):
        for d, s in ((a, b), (high_a, high_b), (a, a), (mask_, b), (b, mask_), (mask_, mask_)):
            seen = []
            for x in (d, s, mask_):
                if x.n not in [y.n for y in seen]:
                    seen.append(x)
            shape = "xmm%d, xmm%d, xmm0" % (d.n, s.n)
            f.asm(op, [d, s, mask_], inputs=[V(x) for x in seen], count=40, shape=shape)
        f.asm(op, [a, mem, mask_], inputs=[V(a), V(mem), V(mask_)], count=40, offsets=[0x400, 0x410, 0x7F0])
        f.asm(op, [a, mem, mask_], inputs=[V(a), V(mem), V(mask_)], count=6, offsets=[0x401, 0x408],
              shape="xmm, m128, xmm0 (unaligned)")
    for op, imms in (("blendps", list(range(16)) + [0xF0, 0xFF]), ("blendpd", [0, 1, 2, 3, 0xFC, 0xFF])):
        for n in imms:
            f.asm(op, [high_a, high_b, n], inputs=[V(high_a), V(high_b)], count=4, shape="xmm, xmm, every imm")
            f.asm(op, [a, mem, n], inputs=[V(a), V(mem)], count=3, offsets=[0x400, 0x410], shape="xmm, m128, every imm")
        f.asm(op, [a, a, 5 & (15 if op == "blendps" else 3)], inputs=[V(a)], count=12, shape="xmm, xmm (same), imm")
    word = Mem(32, "rbx")
    for n in range(256):
        f.asm("insertps", [a, b, n], inputs=[V(a), V(b)], count=3, shape="xmm, xmm, every imm")
        if n % 5 == 0:
            f.asm("insertps", [a, word, n], inputs=[V(a), In(word)], count=3, offsets=[0x400, 0x401, 0xFFC],
                  shape="xmm, m32, imm")
    for n in (0, 0x10, 0x4E, 0x9D, 0xE4):
        f.asm("insertps", [a, a, n], inputs=[V(a)], count=8, shape="xmm, xmm (same), imm")
    for n in (0, 1, 2, 3, 4, 7, 0xFE):
        f.asm("extractps", [R("r10d"), high_a, n], inputs=[V(high_a), R("r10d")], count=8, shape="r32, xmm, every imm")
        f.asm("extractps", [word, a, n], inputs=[V(a), word], count=8, offsets=[0x400, 0x401, 0xFFC, 0xFFE],
              shape="m32, xmm, every imm")
    for op in ("movsldup", "movshdup"):
        f.asm(op, [a, mem], inputs=[V(mem), V(a)], count=20, offsets=[0x400, 0x410, 0x7F0])
        f.asm(op, [a, mem], inputs=[V(mem), V(a)], count=4, offsets=[0x408], shape="xmm, m128 (unaligned)")
        f.asm(op, [a, a], inputs=[V(a)], count=12, shape="xmm, xmm (same)")
    f.asm("movntpd", [mem, a], inputs=[V(a), V(mem)], count=16, offsets=[0x400, 0x410, 0xFF0])
    f.asm("movntpd", [mem, a], inputs=[V(a), V(mem)], count=4, offsets=[0x408], shape="m128, xmm (unaligned)")
    for w, name in ((32, "ecx"), (64, "rcx"), (32, "r9d"), (64, "r15")):
        m = Mem(w, "rbx")
        f.asm("movnti", [m, R(name)], inputs=[In(R(name)), In(m)], count=30, offsets=[0x400, 0x401, 0xFF8, 0xFFE, 0x1000])
    for src in (R("sil"), R("r9b"), R("bh"), R("r9w"), R("r9d"), R("r9"), Mem(8, "rsp"), Mem(16, "rbx"),
                Mem(64, "rbx"), Mem(32, "rax", "rcx", 4)):
        d = R("r10" if src.w == 64 else "r10d")
        if isinstance(src, R) and src.low:
            d = R("edx")
        f.asm("crc32", [d, src], inputs=[In(R("edx" if d.name == "edx" else "r10d")), In(src)], count=60)
    for d, src in (("eax", "al"), ("eax", "ah"), ("eax", "ax"), ("eax", "eax"), ("rax", "rax"), ("rax", "al")):
        f.asm("crc32", [R(d), R(src)], inputs=[In(R(d))], count=60, shape="%s, %s (same register)" % (d, src))


def vex_forms(f):
    """The three-operand encodings: they zero what legacy encodings leave alone."""
    a, b, c = X(1), X(2), X(3)
    for op in ("vpxor", "vpor", "vpand", "vpandn", "vpaddb", "vpaddd", "vpaddq", "vpsubd", "vxorps", "vxorpd",
               "vandps", "vorps", "vpcmpeqb", "vpcmpeqd", "vpshufb", "vpminub", "vpmulld", "vpunpcklqdq", "vunpcklps",
               "vpaddw", "vpsubb"):
        f.asm(op, [a, b, c], inputs=[V(b), V(c), V(a)], count=20)
        f.asm(op, [a, b, Mem(128, "rbx")], inputs=[V(b), V(Mem(128, "rbx")), V(a)], count=6)
        f.asm(op, [X(1, 256), X(2, 256), X(3, 256)], inputs=[V(b), V(c), V(a)], count=10)
    for op in ("vaddss", "vaddsd", "vsubss", "vmulsd", "vdivss", "vaddps", "vmulpd", "vsqrtsd", "vminss", "vmaxsd",
               "vcvtss2sd", "vcvtsd2ss"):
        f.asm(op, [a, b, c], inputs=[V(b), V(c), V(a)], count=20)
    for op in ("vmovdqa", "vmovdqu", "vmovaps", "vmovups"):
        m, y, my = Mem(128, "rbx"), X(1, 256), Mem(256, "rbx")
        f.asm(op, [a, b], inputs=[V(b), V(a)], count=12)
        f.asm(op, [a, m], inputs=[V(m), V(a)], count=12, offsets=[0x400, 0x410])
        f.asm(op, [m, a], inputs=[V(a), V(m)], count=12, offsets=[0x400, 0x410])
        f.asm(op, [y, my], inputs=[V(y)], count=8, offsets=[0x400, 0x420])
        f.asm(op, [my, y], inputs=[V(y)], count=8, offsets=[0x400, 0x420])
    for op, w, g in (("vmovd", 32, "eax"), ("vmovq", 64, "rax")):
        m = Mem(w, "rbx")
        f.asm(op, [a, R(g)], inputs=[R(g), V(a)], count=20)
        f.asm(op, [R(g), a], inputs=[V(a), R(g)], count=20)
        f.asm(op, [a, m], inputs=[m, V(a)], count=20)
        f.asm(op, [m, a], inputs=[V(a), m], count=20)
    for op, w in (("vmovss", 32), ("vmovsd", 64)):
        m = Mem(w, "rbx")
        f.asm(op, [a, m], inputs=[m, V(a)], count=12)
        f.asm(op, [m, a], inputs=[V(a), m], count=12)
        f.asm(op, [a, b, c], inputs=[V(b), V(c), V(a)], count=12)
    f.asm("vpmovmskb", [R("eax"), a], inputs=[V(a), R("eax")], count=30)
    f.asm("vpshufd", [a, b, 0x1B], inputs=[V(b), V(a)], count=20)
    f.add("vzeroupper", "", text="vzeroupper", count=6)


def all_forms():
    f = Forms()
    integer_forms(f)
    extension_forms(f)
    vector_forms(f)
    return f.list


# ---------------------------------------------------------------- from forms to bytes

def assemble(texts, work):
    """The bytes of each line of assembly, by GNU as."""
    source = os.path.join(work, "cases.s")
    with open(source, "w") as out:
        out.write(".intel_syntax noprefix\n.text\n")
        for i, text in enumerate(texts):
            out.write(".Ls%d: %s\n.Le%d:\n" % (i, text, i))
        out.write('.section .lens,"a"\n')
        for i in range(len(texts)):
            out.write(".byte .Le%d - .Ls%d\n" % (i, i))
    obj = os.path.join(work, "cases.o")
    done = subprocess.run(["as", "--64", "-o", obj, source], capture_output=True, text=True)
    if done.returncode:
        raise SystemExit("gen: as refused:\n" + done.stderr[:3000])
    parts = []
    for section in (".text", ".lens"):
        out = os.path.join(work, "cases" + section)
        subprocess.run(["objcopy", "-O", "binary", "--only-section=" + section, obj, out], check=True)
        parts.append(open(out, "rb").read())
    code, lens = parts
    out, at = [], 0
    for n in lens:
        out.append(code[at:at + n])
        at += n
    assert len(out) == len(texts) and at <= len(code)
    return out


OFFSETS = [0x400, 0x400, 0x408, 0x401, 0x7FD, 0x400, 0x403, 0xFF8, 0x400, 0, 0x400, 0xFFD]


def place(mem, rng, offset, readonly=False):
    """Chooses the registers of a memory operand so that it names the window at offset.

    Returns (window, {register number: value}, address for a rip-relative operand or None, options, the offset the
    operand really got)."""
    options = OPT_FS if mem.seg == "fs" else OPT_GS if mem.seg == "gs" else 0
    window = 1 if mem.a32 or (not mem.base and not mem.rip and not options) else 0
    if readonly and window == 0:
        window = READONLY
    start = 0 if options else WINDOWS[window]
    target = start + offset
    if mem.rip:
        return window, {}, target, options, offset
    regs = {}
    width = 32 if mem.a32 else 64

    def put(name, v):
        v &= mask(width)
        if mem.a32:
            v |= rng.getrandbits(32) << 32  # the upper half must not matter
        regs[REGS[name][0]] = v

    if not mem.base and not mem.index:
        return window, regs, None, options, (mem.disp - start) & 0xFFFF
    if mem.base and mem.index and REGS[mem.base][0] == REGS[mem.index][0]:
        value = ((target - mem.disp) & mask(width)) // (1 + mem.scale)
        put(mem.base, value)
        got = value * (1 + mem.scale) + mem.disp
    elif mem.base:
        rest = target - mem.disp
        if mem.index:
            i = rng.choice([0, 1, 2, -1, -4, 7, 0x100, 3, -16 if mem.a32 else -0x1000000000])
            put(mem.index, i)
            rest -= i * mem.scale
        put(mem.base, rest)
        got = target
    else:
        value = (target - mem.disp) // mem.scale
        put(mem.index, value)
        got = value * mem.scale + mem.disp
    return window, regs, None, options, (got - start) & 0xFFFF


class Builder:
    def __init__(self, seed, scale):
        self.seed, self.scale = seed, scale
        self.cases, self.forms = [], []
        self.readonly = False       # whether the tests being made are on memory that can only be read

    def tests(self, form, rng):
        """The values of the inputs of each test of a form."""
        if form.full:
            limit, extra = int(400 * self.scale), max(1, int(12 * self.scale))
        else:
            n = form.count if form.count is not None else 24
            limit, extra = max(1, int(n * self.scale * 0.8)), int(n * self.scale * 0.2)
        if not form.inputs:
            return [[] for _ in range(limit)]
        if any(i.vector for i in form.inputs):
            return [[i.pick(rng) for i in form.inputs] for _ in range(limit + extra)]
        lists = [i.values for i in form.inputs]
        total = 1
        for values in lists:
            total *= len(values)
        if total <= limit:
            out = [list(t) for t in itertools.product(*lists)]
        elif form.full:
            out = []
            for k in rng.sample(range(total), limit):
                t = []
                for values in lists:
                    k, j = divmod(k, len(values))
                    t.append(values[j])
                out.append(t)
        else:
            out = [[rng.choice(v) for v in lists] for _ in range(limit)]
        out += [[i.pick(rng) for i in form.inputs] for _ in range(extra)]
        return out

    def flag_sets(self, form, rng, k):
        base = [rng.getrandbits(7), 0x7F, 0, rng.getrandbits(7)][k % 4]
        if form.flags != "df" and k % 3:
            base &= ~DF
        if form.flags == "cf":
            return [base | CF, base & ~CF]
        if form.flags == "cc":
            keep = base & (AF | DF)
            return [keep | sum(bit for j, bit in enumerate((CF, PF, ZF, SF, OF)) if n >> j & 1) for n in range(32)]
        if form.flags == "df":
            return [base | DF if k % 3 == 0 else base & ~DF]
        if form.flags == "all":
            return [base, 0x7F ^ base]
        return [base]

    def add_form(self, number, form, code, text):
        rng = random.Random((self.seed << 32) ^ zlib.crc32(("%s|%s|%s" % (form.op, form.shape, text)).encode()))
        self.forms.append((form.op, form.shape, text, bool(form.options & NOT_RUN), form.meta))
        rip_at = code.find(struct.pack("<I", RIP_MARK)) if form.mem is not None and form.mem.rip else -1
        tests = self.tests(form, rng)
        for k, values in enumerate(tests):
            self.add_test(number, form, code, rip_at, rng, k, values)
        if form.mem is None and form.stack is None:
            return
        # Some of them again, on memory that can only be read: whatever writes there has to fault and leave no trace,
        # and it is the only way to see a write of what was there already, or a check that it could be written.
        self.readonly = True
        for k, values in list(enumerate(tests))[::max(1, len(tests) // 12)][:12]:
            self.add_test(number, form, code, rip_at, rng, k, values)
        self.readonly = False

    def add_test(self, number, form, code, rip_at, rng, k, values):
        regs, xmm, patches = {}, {}, []
        window = form.window or 0
        options = form.options & ~NOT_RUN
        offset, address, stack_regs, rsp = None, {}, {}, STACK_START
        if form.patches:
            patches += form.patches(rng)
        if form.stack:
            made = form.stack(rng)
            rsp = made[0]
            patches += made[1]
            stack_regs = made[2] if len(made) > 2 else {}
        mem = form.mem
        if mem is not None:
            choices = form.offsets or OFFSETS
            offset = choices[k % len(choices)]
            if (mem.w or 64) > 64 and not form.offsets:
                offset = [0x400, 0x410, 0x7F0][k % 3]
            window, address, rip_target, more, offset = place(mem, rng, offset, self.readonly)
            options |= more
            if rip_target is not None:
                disp = (rip_target - (CODE_AT + len(code))) & 0xFFFFFFFF
                code = code[:rip_at] + struct.pack("<I", disp) + code[rip_at + 4:]
        if self.readonly:
            if window not in (0, READONLY):
                return
            window = READONLY
            # what a setup made to point into or near the first window points into this one
            stack_regs = {n: v + WINDOWS[READONLY] - WINDOWS[0] if -0x10000 <= v - WINDOWS[0] < 0x11000 else v
                          for n, v in stack_regs.items()}
        regs[4] = WINDOWS[window] + rsp
        regs.update(stack_regs)
        for inp, value in zip(form.inputs, values):
            at = inp.at
            if isinstance(at, R):
                old = regs.get(at.number)
                if old is None:
                    old = rng.getrandbits(64)
                regs[at.number] = (old & ~(mask(at.w) << at.low)) | ((value & mask(at.w)) << at.low)
            elif isinstance(at, X):
                xmm[at.n] = value[:16]
            elif offset is not None and 0 <= offset < 4096:
                data = value if isinstance(value, bytes) else (value & mask(at.w)).to_bytes(at.w // 8, "little")
                patches.append((offset, data[:max(at.w // 8, 1)][:4096 - offset]))
        regs.update(address)    # the address wins over a value in the same register
        seed = rng.getrandbits(32)
        for flags in self.flag_sets(form, rng, k):
            self.cases.append(pack_case(number, code, window, options, seed, flags, regs, xmm, patches))


def build(seed=1, scale=1.0, only=None, work=None, chunk=200000):
    """Returns (forms, chunks).

    forms[i] is (operation, shape, text, not run, meta). chunks yields lists of packed cases, in form order; a form's
    cases are never split between two lists, and forms is complete for a list when it is yielded."""
    chosen = all_forms()
    if only:
        chosen = [f for f in chosen if only(f)]
    texts = list(dict.fromkeys(f.text for f in chosen if f.text is not None))
    with tempfile.TemporaryDirectory(dir=work) as temporary:
        encoded = dict(zip(texts, assemble(texts, temporary))) if texts else {}
    builder = Builder(seed, scale)

    def chunks():
        for number, form in enumerate(chosen):
            code = form.code if form.code is not None else encoded[form.text]
            text = form.text if form.text is not None else (form.note or "bytes")
            builder.add_form(number, form, code, text)
            if len(builder.cases) >= chunk:
                yield builder.cases
                builder.cases = []
        if builder.cases:
            yield builder.cases
            builder.cases = []
    return builder.forms, chunks()
