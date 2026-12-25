#!/usr/bin/env python3
"""Runs of 5 to 20 instructions, on the processor and in our interpreter, all lifted into one block.

usage: seq.py --nrun PROGRAM --lab PROGRAM --work FOLDER [--clang PROGRAM] [--seed N] [--scale N] [--plants]

The runs are taken from corpus.c as gcc and clang compile it, and made up of the single instructions of gen.py. A run
has no control flow but possibly a conditional jump at its end. No instruction in it reads a flag that the manual
leaves open at that point, so what may still be open at the end is only those flags.

Exit status: 0 if nothing is wrong and every planted fault is noticed; 1 if not; 2 if the check itself failed.
"""
import argparse
import collections
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time

import cases
import compare
import gen
from cases import CODE_AT, DONE, FLAG_NAMES, OPT_SEQ, WINDOWS, Case, Result, split_records
from compare import parse_ours, run_ours, run_processor

HERE = os.path.dirname(os.path.abspath(__file__))
CF, PF, AF, ZF, SF, DF, OF = cases.CF, cases.PF, cases.AF, cases.ZF, cases.SF, cases.DF, cases.OF
ALL = CF | PF | AF | ZF | SF | OF
CONDITIONS = {"o": OF, "no": OF, "b": CF, "c": CF, "nae": CF, "ae": CF, "nb": CF, "nc": CF, "e": ZF, "z": ZF,
              "ne": ZF, "nz": ZF, "be": CF | ZF, "na": CF | ZF, "a": CF | ZF, "nbe": CF | ZF, "s": SF, "ns": SF,
              "p": PF, "pe": PF, "np": PF, "po": PF, "l": SF | OF, "nge": SF | OF, "ge": SF | OF, "nl": SF | OF,
              "le": ZF | SF | OF, "ng": ZF | SF | OF, "g": ZF | SF | OF, "nle": ZF | SF | OF}
BUILDS = [("-O0", []), ("-O2", []), ("-Os", []), ("-O3", ["-march=x86-64-v2", "-mbmi", "-mbmi2", "-mlzcnt"])]
PREFIX_WORDS = ("rep", "repz", "lock")
STOPS = re.compile(r"^(j|call|ret|loop|syscall|hlt|ud|int|cpuid|rdtsc|pushf|popf|bsf|bsr|repn|enter)")
UNALIGNED = ("movups", "movdqu", "movupd", "lddqu")     # the legacy moves that take any address
REGISTER_NUMBER = {}
for _names in (cases.GPR64, cases.GPR32):
    for _i, _name in enumerate(_names):
        REGISTER_NUMBER[_name] = _i


class Instruction:
    def __init__(self, code, mnemonic, operands, relative=None):
        self.code = code
        self.mnemonic = mnemonic
        self.operands = operands
        self.relative = relative        # (where the displacement lies, the address it shall reach)

    @property
    def text(self):
        return ("%s %s" % (self.mnemonic, self.operands)).strip()

    @property
    def key(self):
        return "%s %s" % (self.mnemonic, self.operands)

    def placed(self, offset):
        """The bytes of the instruction where it stands in the run."""
        if not self.relative:
            return self.code
        at, target = self.relative
        out = bytearray(self.code)
        out[at:at + 4] = struct.pack("<i", target - (CODE_AT + offset + len(out)))
        return bytes(out)


def width_of(operands):
    first = operands.split(",")[0].strip()
    for prefix, w in (("BYTE", 8), ("WORD", 16), ("DWORD", 32), ("QWORD", 64)):
        if first.startswith(prefix + " "):
            return w
    number = gen.REGS.get(first)
    return number[2] if number else 64


def flags_of(i):
    """(read, surely written, maybe left open) by one instruction, or None if it must not be in a run."""
    m, ops = i.mnemonic.split()[-1], i.operands
    for stem in ("cmov", "set", "j"):
        if m.startswith(stem) and m[len(stem):] in CONDITIONS:
            return CONDITIONS[m[len(stem):]], 0, 0
    if m in ("adc", "sbb"):
        return CF, ALL, 0
    if m in ("add", "sub", "cmp", "neg", "xadd", "cmpxchg", "popcnt", "ptest", "comiss", "comisd", "ucomiss", "ucomisd"):
        return 0, ALL, 0
    if m in ("and", "or", "xor", "test"):
        return 0, ALL & ~AF, AF
    if m in ("inc", "dec"):
        return 0, ALL & ~CF, 0
    if m in ("mul", "imul"):
        return 0, CF | OF, SF | ZF | AF | PF
    if m in ("div", "idiv"):
        return 0, 0, ALL
    if m in ("bt", "bts", "btr", "btc"):
        return 0, CF, OF | SF | AF | PF
    if m in ("lzcnt", "tzcnt"):
        return 0, CF | ZF, OF | SF | AF | PF
    if m in ("andn", "bzhi", "blsi", "blsr", "blsmsk"):
        return 0, CF | ZF | SF | OF, AF | PF
    if m == "bextr":
        return 0, CF | ZF | OF, AF | SF | PF
    if m in ("stc", "clc"):
        return 0, CF, 0
    if m == "cmc":
        return CF, CF, 0
    if m == "sahf":
        return 0, CF | PF | AF | ZF | SF, 0
    if m == "lahf":
        return CF | PF | AF | ZF | SF, 0, 0
    if m in ("adcx", "adox"):
        flag = CF if m == "adcx" else OF
        return flag, flag, 0
    if m in ("shl", "shr", "sar", "rol", "ror", "rcl", "rcr", "shld", "shrd"):
        return shift_flags(m, ops)
    return 0, 0, 0


def shift_flags(m, ops):
    parts = [p.strip() for p in ops.split(",")]
    w = width_of(ops)
    double = m in ("shld", "shrd")
    read = CF if m in ("rcl", "rcr") else 0
    rotate = m in ("rol", "ror", "rcl", "rcr")
    by = parts[-1] if len(parts) > (2 if double else 1) else "1"
    if by == "cl":
        if double and w == 16:
            return None             # past 16 the destination is open
        if rotate:
            return read, 0, OF
        return read, 0, ALL if double else AF | OF | (CF if w < 32 else 0)
    k = int(by, 0) & (63 if w == 64 else 31)
    if k == 0:
        return read, 0, 0
    if rotate:
        return read, (CF | OF if k == 1 else CF), (0 if k == 1 else OF)
    if double and k > w:
        return None
    open_ = AF | (0 if k == 1 else OF) | (CF if k >= w and m != "sar" else 0)
    return read, ALL & ~open_, open_


def usable(instructions):
    """The longest start of the run in which nothing reads an open flag, and what is open at its end."""
    open_, out = 0, []
    for i in instructions:
        found = flags_of(i)
        if found is None or found[0] & open_:
            break
        open_ = (open_ & ~found[1]) | found[2]
        out.append(i)
    return out, open_


# ---------------------------------------------------------------- runs from compiled code

LINE = re.compile(r"^\s*([0-9a-f]+):\t((?:[0-9a-f]{2} )+)\s*(?:\t(.*))?$")
RELOCATION = re.compile(r"^\s+([0-9a-f]+): R_X86_64_\w+\s")


def disassemble(path):
    """The functions of an object file, each a list of (offset, bytes, text, place of a relocation or None)."""
    text = subprocess.run(["objdump", "-dr", "-M", "intel", "--insn-width=15", path], capture_output=True, text=True,
                          check=True).stdout
    functions, current = [], []
    for line in text.splitlines():
        if line.endswith(">:"):
            current = []
            functions.append(current)
            continue
        found = LINE.match(line)
        if found and found.group(3):
            current.append([int(found.group(1), 16), bytes.fromhex(found.group(2).replace(" ", "")), found.group(3),
                            None])
            continue
        found = RELOCATION.match(line)
        if found and current:
            current[-1][3] = int(found.group(1), 16) - current[-1][0]
    return functions


def instruction_of(entry, rng):
    _, code, text, relocation = entry
    words = text.split("#")[0].split("<")[0].split()
    while words and words[0] in ("data16", "cs", "ds", "addr32", "bnd", "notrack") and len(words) > 1:
        words = words[1:]
    mnemonic, operands = words[0], " ".join(words[1:])
    if mnemonic in PREFIX_WORDS:
        mnemonic, operands = "%s %s" % (mnemonic.replace("repz", "rep"), words[1]), " ".join(words[2:])
    relative = None
    if "[rip" in operands:
        at = relocation
        if at is None:
            found = re.search(r"\[rip\+0x([0-9a-f]+)\]", operands)
            wanted = struct.pack("<i", int(found.group(1), 16)) if found else None
            at = code.find(wanted) if wanted and code.count(wanted) == 1 else None
        if at is None:
            return None
        relative = (at, WINDOWS[0] + 0x680 + 16 * rng.randrange(40))
        operands = re.sub(r"\[rip[^\]]*\]", "[rip+x]", operands)
    if "fs:" in operands or "gs:" in operands:
        return None
    return Instruction(code, mnemonic, operands, relative)


def leaving(jump):
    """The conditional jump with its target beyond the run, so that the processor does not go round a loop."""
    code = jump.code[:-1] + b"\x40" if len(jump.code) == 2 else jump.code[:-4] + struct.pack("<i", 0x140)
    return Instruction(code, jump.mnemonic, "")


def compiled_runs(args, work, rng):
    """{source: [run]} from corpus.c, cut at control flow."""
    compilers = [("gcc", "gcc")]
    if args.clang:
        compilers.append(("clang", args.clang))
    out = {}
    for name, program in compilers:
        for level, more in BUILDS:
            path = os.path.join(work, "corpus.o")
            subprocess.run([program, level, *more, "-c", "-fno-stack-protector", "-fno-jump-tables",
                            "-fcf-protection=none", "-fno-asynchronous-unwind-tables", "-o", path,
                            os.path.join(HERE, "corpus.c")], check=True, capture_output=True)
            runs = out["%s %s" % (name, level)] = []
            for function in disassemble(path):
                run = []
                for entry in function:
                    i = instruction_of(entry, rng)
                    if i is None or STOPS.match(i.mnemonic):
                        if i is not None and i.mnemonic.startswith("j") and i.mnemonic[1:] in CONDITIONS and run:
                            run.append(leaving(i))
                        runs.append(run)
                        run = []
                    else:
                        run.append(i)
                runs.append(run)
    return out


# ---------------------------------------------------------------- runs made up of single instructions

def pool(work, rng):
    """Instructions that gen.py knows how to write, as (instruction, is it about memory)."""
    skip = re.compile(r"not run|far|edge|nothing there|source 0|moffs|a32|\(66\)|unaligned|\[abs\]|\(address\)")
    skip_op = re.compile(r"^(j|call|ret|loop|enter|leave|bsf|bsr|repn|repe|rep lods|mov seg|xlat|cmps|"
                         r"scas|lods|cmpsb|syscall|int|hlt|ud2|cpuid|rdtsc|std|cld|rdrand|vzero)")
    wanted = {}
    for form in gen.all_forms():
        if form.text is None or skip_op.search(form.op) or skip.search(form.shape) or form.options & gen.NOT_RUN:
            continue
        text = form.text
        # the stack pointer may only be pushed: anything else would move the stack out of the window
        if re.search(r"fs:|gs:|rip|0x3000", text) or (re.search(r"\b[re]?sp\b|\bspl\b", text) and text != "push rsp"):
            continue
        wanted.setdefault((form.op, form.shape), []).append(text)
    texts = []
    for key in sorted(wanted):
        choices = wanted[key]
        texts += rng.sample(choices, min(len(choices), 6))
    # gen.py writes the string instructions as bytes: here are their names
    texts += [prefix + name + letter for prefix in ("", "rep ") for name in ("movs", "stos") for letter in "bwdq"]
    texts = list(dict.fromkeys(texts))
    with tempfile.TemporaryDirectory(dir=work) as temporary:
        codes = gen.assemble(texts, temporary)
    source, listing = os.path.join(work, "pool.bin"), []
    with open(source, "wb") as f:
        f.write(b"".join(codes))
    text = subprocess.run(["objdump", "-D", "-b", "binary", "-m", "i386:x86-64", "-M", "intel", "--insn-width=15",
                           source], capture_output=True, text=True, check=True).stdout
    by_offset = {}
    for line in text.splitlines():
        found = LINE.match(line)
        if found and found.group(3):
            by_offset[int(found.group(1), 16)] = [0, bytes.fromhex(found.group(2).replace(" ", "")), found.group(3),
                                                  None]
    at = 0
    for code in codes:
        entry = by_offset.get(at)
        at += len(code)
        if entry is None or entry[1] != code:
            continue
        i = instruction_of(entry, rng)
        if i is not None and not STOPS.match(i.mnemonic) and flags_of(i) is not None:
            listing.append(i)
    return listing


def registers_in(text):
    return {gen.REGS[w][0] for w in re.findall(r"\w+", text) if w in gen.REGS}


def written(i):
    """The registers an instruction may change, near enough to keep addresses usable."""
    if i.mnemonic.startswith("rep ") or i.mnemonic in ("movs", "stos"):
        return {1, 6, 7}
    name = i.mnemonic.split()[-1]
    if name in ("mul", "div", "idiv", "cdq", "cqo", "cwd", "cbw", "cwde", "cdqe", "lahf", "cmpxchg", "mulx"):
        return {0, 2} | registers_in(i.operands.split(",")[0])
    if name in ("xchg", "xadd"):
        return registers_in(i.operands)
    if name in ("cmp", "test", "bt"):
        return set()
    first = i.operands.split(",")[0]
    return set() if "[" in first else registers_in(first)


def made_up_runs(listing, count, rng):
    plain = [i for i in listing if "[" not in i.operands]
    memory = [i for i in listing if "[" in i.operands]
    by_name = collections.defaultdict(list)
    for i in plain:
        by_name[i.mnemonic].append(i)
    names = sorted(by_name)
    strings = [i for i in memory if i.mnemonic.startswith("rep ") or i.mnemonic in ("movs", "stos")]
    runs = []
    for number in range(count):
        run, open_, changed = [], 0, set()
        if number % 10 == 0 and strings:       # first, while its count and addresses are still what the state says
            run.append(rng.choice(strings))
            changed |= written(run[0])
        for _ in range(rng.randrange(5, 21)):
            for _ in range(20):
                pick = rng.random()
                i = (rng.choice(memory) if pick < 0.2 else rng.choice(by_name[rng.choice(names)]) if pick < 0.75
                     else rng.choice(by_name[rng.choice([n for n in names if n.startswith(("cmov", "set", "adc", "sbb"))
                                                         or n in ("add", "sub", "cmp", "mov")])]))
                found = flags_of(i)
                address = set().union(*[registers_in(a) for a in MEMORY.findall(i.operands)])
                if not found[0] & open_ and not address & changed:
                    changed |= written(i)
                    run.append(i)
                    open_ = (open_ & ~found[1]) | found[2]
                    break
        runs.append(run)
    return runs


# ---------------------------------------------------------------- cases

MEMORY = re.compile(r"\[([^\]]*)\]")


def state_for(run, rng, made_up):
    """Registers, window and vectors under which the addresses of the run are likely to lie in the window."""
    bases, indexes, vectors = set(), set(), set()
    for i in run:
        vectors.update(int(n) for n in re.findall(r"xmm(\d+)", i.operands))
        for inside in MEMORY.findall(i.operands):
            for term in re.split(r"[+-]", inside):
                name = term.split("*")[0].strip()
                if name not in REGISTER_NUMBER:
                    continue
                if "*" in term:
                    indexes.add(REGISTER_NUMBER[name])
                elif REGISTER_NUMBER[name] in bases:
                    indexes.add(REGISTER_NUMBER[name])
                else:
                    bases.add(REGISTER_NUMBER[name])
    regs = {}
    for n in range(16):
        if n != 4 and rng.random() < 0.5:
            regs[n] = gen.interesting(rng, 64)
    for n in bases:
        if n != 4:
            regs[n] = WINDOWS[0] + (0x840 if n == 5 else 0x800) + 16 * rng.randrange(-6, 7)
    for n in indexes - bases:
        regs[n] = rng.randrange(0, 6)
    if any(i.mnemonic.startswith("rep ") or i.mnemonic in ("movs", "stos") for i in run):
        regs[1] = rng.randrange(0, 12)
        for n in (6, 7):
            regs[n] = WINDOWS[0] + 0x700 + 8 * rng.randrange(64)
    slots = []
    for _ in range(4 * 30):
        kind = rng.random()
        if kind < 0.35:
            slots.append(WINDOWS[0] + 0x600 + 16 * rng.randrange(64))
        elif kind < 0.6:
            slots.append(rng.randrange(0, 40))
        else:
            slots.append(gen.interesting(rng, 64))
    patches = [(0x640 + 240 * k, struct.pack("<30Q", *slots[30 * k:30 * k + 30])) for k in range(4)]
    xmm = {n: gen.vector(rng) for n in vectors}
    names = {i.mnemonic.split()[-1] for i in run}
    # what plain random values would hardly ever bring about: a compare-and-exchange that finds what it expects, a push
    # with no room for it, and string instructions that go backwards (compiled code never has the flag set)
    if "cmpxchg" in names and rng.random() < 0.5:
        low = rng.choice([0, 1, 5])
        for n in set(range(16)) - bases - {4}:
            regs[n] = (rng.getrandbits(32) << 32) | low
    if "push" in names and rng.random() < 0.15:
        regs[4] = WINDOWS[0] + rng.choice([0, 0, 8])
    flags = rng.getrandbits(7) & (ALL | (DF if made_up and rng.random() < 0.5 else 0))
    return regs, xmm, patches, rng.getrandbits(32), flags


class Run:
    """One run of instructions with one state."""

    def __init__(self, source, instructions, state):
        self.source = source
        self.instructions = instructions
        self.state = state

    def form(self):
        _, open_ = usable(self.instructions)
        shape = self.source
        if any("XMMWORD" in i.operands and i.mnemonic not in UNALIGNED for i in self.instructions):
            shape += " (unaligned can fault)"
        text = "; ".join(i.text for i in self.instructions)
        offset, repeats = 0, set()
        for i in self.instructions:
            if i.mnemonic.startswith("rep "):
                repeats.add(offset)
            offset += len(i.code)
        return ("sequence", shape, text, False, {"open": open_, "repeats": repeats})

    def pack(self, number, planted=None):
        regs, xmm, patches, seed, flags = self.state
        code, parts = b"", []
        for i in self.instructions:
            piece = i.placed(len(code))
            breaks = planted is not None and planted.search(i.key)
            parts.append(len(piece) | (0x80 if breaks else 0))
            code += piece
        return cases.pack_case(number, code, 0, OPT_SEQ, seed, flags, regs, xmm, patches, bytes(parts))


class Machines:
    def __init__(self, args, work):
        self.args = args
        self.files = [os.path.join(work, n) for n in ("cases.bin", "native.bin", "ours.bin")]

    def processor(self, packed):
        with open(self.files[0], "wb") as f:
            f.write(b"".join(packed))
        out = run_processor(self.args.nrun, self.files[0], self.files[1], not self.args.no_sandbox)
        if len(out) != len(packed):
            raise compare.Harness("the native runner answered %d of %d runs" % (len(out), len(packed)))
        return out

    def ours(self, packed, plant=""):
        with open(self.files[0], "wb") as f:
            f.write(b"".join(packed))
        return run_ours(self.args.lab, packed, self.files[0], self.files[2], plant)


def supported(machines, instructions):
    """The instructions that our side does not refuse, tried one at a time, and what it refused by mnemonic."""
    unique = list({i.code: i for i in instructions}.values())
    packed = [cases.pack_case(0, i.placed(0), 0, 0, 1, 0, {}, {}, []) for i in unique]
    ours, _ = machines.ours(packed)
    refused = {i.code: i.mnemonic for i, o in zip(unique, ours) if parse_ours(o).status == compare.REFUSED}
    return refused, len(unique)


def collect(args, machines, work, rng):
    compiled = compiled_runs(args, work, rng)
    listing = pool(work, rng)
    every = [i for runs in compiled.values() for run in runs for i in run] + listing
    refused, unique = supported(machines, every)
    listing = [i for i in listing if i.code not in refused]
    print("instructions: %d different ones, %d of them refused and left out: %s" % (
        unique, len(refused), " ".join("%s(%d)" % kv for kv in collections.Counter(refused.values()).most_common(20))))

    pieces = []             # (source, instructions)
    for source, runs in compiled.items():
        for run in runs:
            part = []
            for i in run + [None]:
                if i is not None and i.code not in refused:
                    part.append(i)
                    continue
                # windows of 5 to 20, overlapping, so that every neighbourhood is in one of them
                at = 0
                while len(part) - at >= 5:
                    window, _ = usable(part[at:at + rng.randrange(5, 21)])
                    if len(window) >= 5:
                        pieces.append((source, window))
                    at += rng.randrange(2, 6)
                part = []
    pieces += [("made up", run) for run in made_up_runs(listing, int(5000 * args.scale), rng)]
    runs = []
    for source, instructions in pieces:
        for _ in range(int((2 if source == "made up" else 6) * args.scale) or 1):
            runs.append(Run(source, instructions, state_for(instructions, rng, source == "made up")))
    return runs, pieces


# ---------------------------------------------------------------- judging

def judge(run, packed, processor, ours):
    """As compare.judge, and a processor that stops at a misaligned operand is set apart: the ir has no such fault."""
    p = Result(processor)
    if p.status == cases.SEGV and p.fault == 0 and parse_ours(ours).status != compare.REFUSED:
        offset = 0
        for i in run.instructions:
            if CODE_AT + offset == p.rip and "XMMWORD" in i.operands and i.mnemonic not in UNALIGNED:
                return "alignment", set()
            offset += len(i.code)
    verdict, tags = compare.judge(run.form(), Case(packed), p, parse_ours(ours))
    if verdict in ("fault", "repfault") and p.rip != parse_ours(ours).rip:
        return "wrong", {"faults at another instruction"}
    return verdict, tags


def verdicts(machines, runs, plant="", planted=None):
    packed = [r.pack(n, planted) for n, r in enumerate(runs)]
    processor = machines.processor(packed)
    ours, _ = machines.ours(packed, plant)
    return [judge(*each) for each in zip(runs, packed, processor, ours)]


def smallest(machines, run, tags):
    """Takes instructions out of a wrong run for as long as it stays wrong in the same way or a part of it."""
    while len(run.instructions) > 1:
        shorter = []
        for k in range(len(run.instructions)):
            rest = run.instructions[:k] + run.instructions[k + 1:]
            if len(usable(rest)[0]) == len(rest):
                shorter.append(Run(run.source, rest, run.state))
        found = verdicts(machines, shorter)
        for candidate, (verdict, now) in zip(shorter, found):
            if verdict == "wrong" and now & tags:
                run, tags = candidate, now
                break
        else:
            break
    return run, tags


def causes_of(machines, runs, wrong, limit=80):
    """{(mnemonics, tags): (count, smallest run)} for the first wrong runs; the rest are only counted."""
    causes = {}
    by_tags = collections.defaultdict(list)
    for n, tags in wrong:
        by_tags[tuple(sorted(tags))].append(n)
    tried = 0
    for _, numbers in sorted(by_tags.items()):
        for n in sorted(numbers, key=lambda n: len(runs[n].instructions))[:6]:
            if tried == limit:
                return causes
            tried += 1
            run, tags = smallest(machines, runs[n], wrong_tags(wrong, n))
            key = (" ".join(i.mnemonic for i in run.instructions), tuple(sorted(tags)))
            count, kept = causes.get(key, (0, run))
            causes[key] = (count + 1, kept)
    return causes


def wrong_tags(wrong, number):
    return next(tags for n, tags in wrong if n == number)


def report(path, args, machines, totals, causes, runs):
    out = ["Runs of instructions: %d runs" % len(runs)]
    out.append("\n## Wrong, made as small as it stays wrong (%d causes)\n" % len(causes))
    for (names, tags), (count, run) in sorted(causes.items(), key=lambda kv: (len(kv[1][1].instructions), kv[0])):
        packed = run.pack(0)
        processor, (ours, _) = machines.processor([packed])[0], machines.ours([packed])
        out.append("%s: %s (%s)" % (names, "; ".join(tags), run.source))
        out.extend(compare.describe(run.form(), packed, processor, ours[0]))
        shown = compare.show_functions(args.lab, args.work, [packed])[0]
        out.extend("    | " + line for line in shown.strip().split("\n")[1:80])
        out.append("")
    out.append("## Not testable\n")
    out.extend("%6d  %s" % (n, reason) for reason, n in totals.untestable.most_common())
    with open(path, "w") as f:
        f.write("\n".join(out) + "\n")


def table(totals, runs, pieces, path, seconds):
    lengths = [len(i) for _, i in pieces]
    print("sequence check: %d sequences of %d to %d instructions (%.0f on average), %d runs, %.0f s" % (
        len(pieces), min(lengths), max(lengths), sum(lengths) / len(lengths), len(runs), seconds))
    sources = sorted({shape.replace(" (unaligned can fault)", "") for _, shape in totals.forms})
    names = ("agree", "fault", "repfault", "wrong", "refused", "untestable", "alignment")
    print("  %-10s %9s %9s %9s %9s %9s %9s %9s %9s" % ("source", "sequences", "same", "fault", "in a rep",
                                                        "WRONG", "refused", "not run", "misalign"))
    for source in sources:
        c = collections.Counter()
        for (_, shape), counts in totals.forms.items():
            if shape.replace(" (unaligned can fault)", "") == source:
                c += counts
        print("  %-10s %9d " % (source, sum(1 for s, _ in pieces if s == source))
              + " ".join("%9d" % c[n] for n in names))
    names = {i.mnemonic for _, run in pieces for i in run}
    print("  different mnemonics in them: %d" % len(names))
    print("  report: " + path)


def try_plants(machines, runs, clean):
    good = True
    print("planted faults in sequences:")
    for name, pattern in compare.PLANTS + [("stale-read", r".")]:
        rx = re.compile(pattern.replace(".*r8h", r".*\b(ah|ch|dh|bh)\b"))
        chosen = [n for n, r in enumerate(runs)
                  if clean[n] in ("agree", "fault", "repfault")
                  and any(rx.search(i.key) for i in r.instructions)][:1500]
        found = verdicts(machines, [runs[n] for n in chosen], name, rx) if chosen else []
        noticed = [(runs[n], tags) for n, (verdict, tags) in zip(chosen, found) if verdict == "wrong"]
        broken = sum(1 for _, tags in found if any("plant made bad IR" in t for t in tags))
        caught = bool(noticed) and not broken
        good &= caught
        print("  %-20s %s  in %5d sequences, noticed in %5d%s" % (
            name, "caught" if caught else "MISSED", len(chosen), len(noticed),
            ", %d made bad IR" % broken if broken else ""))
    return good


def arguments():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--nrun", required=True)
    parser.add_argument("--lab", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--clang")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--scale", type=float, default=1.0)
    parser.add_argument("--plants", action="store_true")
    parser.add_argument("--report")
    parser.add_argument("--no-sandbox", action="store_true")
    args = parser.parse_args()
    args.clang = args.clang if args.clang and shutil.which(args.clang) else None
    return args


def main():
    args = arguments()
    started = time.time()
    os.makedirs(args.work, exist_ok=True)
    rng = random.Random(args.seed)
    machines = Machines(args, args.work)
    totals = compare.Totals()
    totals.observations.see = lambda *a: None
    try:
        if not args.clang:
            print("no clang: only gcc's code is in the sequences")
        runs, pieces = collect(args, machines, args.work, rng)
        packed = [r.pack(n) for n, r in enumerate(runs)]
        processor = machines.processor(packed)
        ours, _ = machines.ours(packed)
        clean, wrong = [], []
        for n, (r, c, p, o) in enumerate(zip(runs, packed, processor, ours)):
            verdict, tags = judge(r, c, p, o)
            totals.count_as(r.form(), c, p, o, verdict, tags)
            clean.append(verdict)
            if verdict == "wrong":
                wrong.append((n, tags))
        path = args.report or os.path.join(args.work, "sequences.txt")
        causes = causes_of(machines, runs, wrong)
        report(path, args, machines, totals, causes, runs)
        table(totals, runs, pieces, path, time.time() - started)
        for (names, tags), (count, _) in sorted(causes.items(), key=lambda kv: -kv[1][0])[:12]:
            print("  wrong: %s: %s" % (names, "; ".join(tags)))
        good = not wrong
        if args.plants:
            good &= try_plants(machines, runs, clean)
            print("  whole run %.0f s" % (time.time() - started))
    except (compare.Harness, subprocess.CalledProcessError) as e:
        print("sequence check: %s %s" % (e, getattr(e, "stderr", "") or ""), file=sys.stderr)
        return 2
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
