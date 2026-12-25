#!/usr/bin/env python3
"""Runs every case on the processor and in our interpreter and reports where they differ.

usage: compare.py --nrun PROGRAM --lab PROGRAM --work FOLDER [--scale N] [--seed N] [--only REGEX]
                  [--plants] [--refused FILE] [--report FILE]

Exit status: 0 if nothing that was claimed is wrong, nothing is refused that the list does not have (without a list:
nothing that compiled code cannot do without) and every planted fault is noticed; 1 if not; 2 if the check itself
failed.
"""
import argparse
import collections
import os
import re
import struct
import subprocess
import sys
import time

import cases
import gen
import manual
from cases import BUS, DONE, FLAG_NAMES, FPE, GPR64, ILL, M64, NOT_RUN, SEGV, WINDOW_SIZE, Case, Result, split_records

BAD_ENCODING, REFUSED, BAD_IR, STOPPED, INTRINSIC, CRASH = 8, 9, 10, 11, 12, 14
L_STOP, L_UNSUPPORTED = 6, 7

# The faults planted on purpose (plant.blood), and the forms each one is tried on.
PLANTS = [
    ("borrow", r"^sbb "), ("carry-in", r"^(adc|sbb) "), ("compare-carry", r"^(cmp|sub) "),
    ("shift-zero", r"^(shl|shr|sar) "), ("rotate-zero", r"^(rol|ror|rcl|rcr) "),
    ("upper-half", r"^(mov|add|xor|lea) "), ("high-byte", r"^(mov|add|cmp|test) .*r8h"),
    ("remainder-sign", r"^idiv "), ("overflow-add", r"^add "), ("auxiliary-bit", r"^(add|sub) "),
    ("wide-parity", r"^(add|and) "), ("count-mask", r"^(shl|shr|sar|rol|ror|bt|bts) "),
    ("signed-condition", r"^(set|cmov|j)(l|ge|le|g) "), ("unsigned-condition", r"^(set|cmov|j)(be|a) "),
    ("shift-kind", r"^sar "), ("no-sign", r"^(movsx|movsxd|cbw|cwde|cdqe) "), ("push-rsp", r"^push "),
    ("inc-carry", r"^(inc|dec) "), ("signed-multiply", r"^mul "), ("definite", r"^imul "), ("left-open", r"^add "),
    ("lost-load", r"^cmov"), ("index-scale", r"^(lea|mov) "), ("halves", r"^(div|shld|shrd) "),
    ("copy-direction", r"^rep (movs|stos)"), ("copy-count", r"^rep (movs|stos)"), ("copy-width", r"^(rep )?movs"),
    ("address-direction", r"^(rep )?(movs|stos)"), ("atomic-kind", r"^(lock )?(add|and) (lock )?"),
    ("atomic-result", r"^(lock )?(xadd|xchg) "), ("exchange-swapped", r"^(lock )?cmpxchg "),
    ("accumulator", r"^(lock )?cmpxchg "), ("early-write", r"^(push|pop|xadd|cmpxchg) "),
    ("vector-upper", r"^(paddb|pxor|pblendvb|blendps|insertps|psignb|phaddw|movdqa) "),
]

# What compiled code cannot do without: refusing one of these fails the check.
MUST = set("""mov movzx movsx movsxd lea add sub adc sbb and or xor not neg inc dec cmp test shl shr sar rol ror imul
mul div idiv push pop call ret jmp cbw cwde cdqe cwd cdq cqo nop endbr64 leave xchg bsf bsr bswap""".split())
MUST |= {p + c for p in ("j", "cmov", "set") for c in gen.CC}
# Encodings of them that compilers do not write.
RARE = re.compile(r"a32|\(66\)|moffs|16-bit|push r16|pop r16|push sp|pop sp|bswap r16|leave r16|push m16|pop m16")


def parse_ours(raw):
    """The record of our side: the processor's layout, then what only we know."""
    r = Result(raw)
    at = r.end
    r.open_flags = raw[at]
    at += 1
    r.open_regs, r.open_zmm, r.open_mem = {}, {}, {}
    mask = struct.unpack_from("<H", raw, at)[0]
    at += 2
    for i in range(16):
        if mask >> i & 1:
            r.open_regs[i] = struct.unpack_from("<Q", raw, at)[0]
            at += 8
    mask = struct.unpack_from("<H", raw, at)[0]
    at += 2
    for i in range(16):
        if mask >> i & 1:
            r.open_zmm[i] = raw[at:at + 64]
            at += 64
    n = struct.unpack_from("<H", raw, at)[0]
    at += 2
    for _ in range(n):
        off, v = struct.unpack_from("<HB", raw, at)
        r.open_mem[off] = v
        at += 3
    r.lifted = raw[at]
    at += 1
    texts = []
    for _ in range(2):
        n = struct.unpack_from("<H", raw, at)[0]
        texts.append(raw[at + 2:at + 2 + n].decode("utf-8", "replace"))
        at += 2 + n
    r.text, r.reason = texts
    r.effects = raw[at]
    n = struct.unpack_from("<H", raw, at + 1)[0]
    at += 3
    r.writes = [struct.unpack_from("<IH", raw, at + 6 * i) for i in range(n)]
    return r


def fake_record(status, reason):
    """A record in our side's place, for a case it could not answer."""
    reason = reason.encode()[:1000]
    body = struct.pack("<BQQ16QBHH", status, 0, 0, *([0] * 16), 0, 0, 0) + struct.pack("<BHHH", 0, 0, 0, 0)
    body += bytes([L_UNSUPPORTED]) + struct.pack("<HH", 0, len(reason)) + reason + bytes(3)
    return struct.pack("<I", len(body)) + body


# ---------------------------------------------------------------- running both sides

class Harness(Exception):
    pass


def run_processor(nrun, case_file, result_file, sandbox):
    command = [nrun]
    if sandbox:
        command = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--ro-bind", nrun, "/nrun", "/nrun"]
    with open(case_file, "rb") as inp, open(result_file, "wb") as out:
        done = subprocess.run(command, stdin=inp, stdout=out, stderr=subprocess.PIPE, timeout=900)
    if done.returncode:
        raise Harness("the native runner failed (%d): %s" % (done.returncode, done.stderr.decode()[-500:]))
    with open(result_file, "rb") as f:
        return split_records(f.read(), 4)


def read(path):
    if not os.path.exists(path):
        return b""
    with open(path, "rb") as f:
        return f.read()


def run_ours(lab, chunk, case_file, result_file, plant):
    """One record for each case. A case that ends the program gets a record that says so, and the rest goes on."""
    if os.path.exists(result_file):
        os.remove(result_file)
    first, crashes, planted = 0, collections.Counter(), 0
    while True:
        command = [lab, case_file, result_file, str(first)] + ([plant] if plant else [])
        try:
            done = subprocess.run(command, capture_output=True, timeout=600)
            code, said = done.returncode, done.stderr.decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            code, said = -1, "no answer within 10 minutes"
        records = split_records(read(result_file), 4)
        found = re.search(r"planted (\d+) times", said)
        planted += int(found.group(1)) if found else 0
        if code == 0 and len(records) == len(chunk):
            return records, planted
        first = len(records)
        if first >= len(chunk):
            raise Harness("lab failed after its last case (%d): %s" % (code, said[-500:]))
        if code == 0 or (not records and code != 101 and code >= 0 and "trap" not in said):
            raise Harness("lab failed (%d): %s" % (code, said[-500:]))
        key = Case(chunk[first]).code
        reason = said.strip().split("\n")[-1] or "ended with status %d" % code
        crashes[key] += 1
        if sum(crashes.values()) > 300:
            raise Harness("lab ends again and again, last: " + reason)
        with open(result_file, "wb") as out:
            out.write(b"".join(records))
            out.write(fake_record(CRASH, reason))
            first += 1
            # an instruction that keeps ending the program is not asked again
            while crashes[key] >= 3 and first < len(chunk) and Case(chunk[first]).code == key:
                out.write(fake_record(CRASH, reason))
                first += 1
        if first >= len(chunk):
            return split_records(read(result_file), 4), planted


# ---------------------------------------------------------------- judging one case

def outcome(status):
    if status in (SEGV, BUS):
        return "memory fault"
    return {DONE: "goes on", FPE: "divide fault", ILL: "invalid", cases.BREAK: "breakpoint"}.get(
        status, cases.STATUS[status])


def value_of(table, image, at):
    v = table.get(at)
    return image[at] if v is None else v


def compare_states(form, case, processor, ours):
    """The differences between two states that both went on, as a set of tags."""
    op, meta = form[0], form[4]
    may_flags, may_regs, may_mem = manual.undefined(op, meta, case, processor)
    tags = set()
    if processor.rip != ours.rip:
        tags.add("rip")
    for i, name in enumerate(FLAG_NAMES):
        bit = 1 << i
        if ours.open_flags & bit:
            if not may_flags & bit:
                tags.add("undefined where the manual defines: " + name)
        elif (processor.flags ^ ours.flags) & bit:
            tags.add("flag " + name)
    for i in range(16):
        open_bits = ours.open_regs.get(i, 0)
        if open_bits & ~may_regs.get(i, 0):
            tags.add("undefined where the manual defines: register")
        differ = (processor.regs[i] ^ ours.regs[i]) & ~open_bits
        if differ:
            tags.add("rsp" if i == 4 else "register, only bits 32-63" if not differ & 0xFFFFFFFF else "register")
    for n in set(processor.zmm) | set(ours.zmm) | set(ours.open_zmm):
        a = processor.zmm.get(n, case.zmm[n])
        b = ours.zmm.get(n, case.zmm[n])
        open_bits = ours.open_zmm.get(n, bytes(64))
        if any(open_bits):
            tags.add("undefined where the manual defines: vector")
        differ = [k for k in range(64) if (a[k] ^ b[k]) & ~open_bits[k] & 0xFF]
        if differ:
            tags.add("vector, low 128 bits" if differ[0] < 16 else "vector, bits above 128")
    mem = processor.mem
    if case.code[-1] == 0x9C:       # pushf: the trap flag in the pushed word is the harness's own
        at = case.regs[4] - (2 if case.code[0] == 0x66 else 8) - case.base
        if 0 <= at + 1 < WINDOW_SIZE:
            mem = dict(mem)
            mem[at + 1] = value_of(mem, case.image, at + 1) & ~1
    if len(ours.open_mem) > may_mem:
        tags.add("undefined where the manual defines: memory")
    for at in set(mem) | set(ours.mem) | set(ours.open_mem):
        if (value_of(mem, case.image, at) ^ value_of(ours.mem, case.image, at)) & ~ours.open_mem.get(at, 0) & 0xFF:
            tags.add("memory")
    return tags


def beyond_declared(case, processor, ours):
    """For an intrinsic: what the processor changed or did that the declaration does not admit."""
    tags = set()
    written = [(off, off + (bits + 7) // 8) for off, bits in ours.writes]

    def declared(off):
        return any(a <= off < b for a, b in written)
    if processor.status != DONE:
        if not ours.effects & 4 and not (ours.effects & 3 and processor.status in (SEGV, BUS)):
            tags.add("intrinsic: faults, but may_not_return is not set")
        return tags
    for i in range(16):
        differ = processor.regs[i] ^ case.regs[i]
        if any(differ >> 8 * k & 0xFF and not declared(8 * i + k) for k in range(8)):
            tags.add("intrinsic: changes a register that it does not declare")
    for i in range(7):
        if (processor.flags ^ case.flags) >> i & 1 and not declared(128 + i):
            tags.add("intrinsic: changes a flag that it does not declare: " + FLAG_NAMES[i])
    for n, after in processor.zmm.items():
        if any(after[k] != case.zmm[n][k] and not declared(256 + 64 * n + k) for k in range(64)):
            tags.add("intrinsic: changes a vector register that it does not declare")
    if processor.mem and not ours.effects & 2:
        tags.add("intrinsic: writes memory, but writes_memory is not set")
    return tags


def judge(form, case, processor, ours):
    """(verdict, tags). Verdicts: agree, fault, repfault, wrong, refused, untestable, intrinsic, alignment, claimed."""
    shape, not_run = form[1], form[3]
    if ours.status == CRASH:
        return "wrong", {"the program ends: " + ours.reason}
    if ours.status == BAD_IR:
        return "wrong", {"bad IR: " + ours.reason}
    if ours.status == REFUSED:
        return "refused", {ours.reason}
    if not_run:
        return ("claimed" if ours.status == DONE else "untestable"), set()
    if processor.status == NOT_RUN:
        return "untestable", {"the runner does not run it"}
    if ours.status == BAD_ENCODING:
        if processor.status == ILL:
            return "fault", set()
        return "wrong", {"decoder: " + ours.reason}
    if ours.status == INTRINSIC:
        tags = beyond_declared(case, processor, ours)
        return ("wrong" if tags else "intrinsic"), tags
    if ours.status == STOPPED:
        return "untestable", {"the interpreter stops: " + ours.reason}
    if ours.lifted == L_STOP:
        if processor.status != DONE:
            return "fault", set()
        return "wrong", {"stops, the processor goes on"}
    if processor.status != DONE:
        if outcome(processor.status) == outcome(ours.status):
            return at_a_fault(form, case, processor, ours)
        if ours.status == DONE and processor.status == SEGV and processor.fault == 0 and "unaligned" in shape:
            return "alignment", set()
        return "wrong", {"processor: %s, ours: %s" % (outcome(processor.status), outcome(ours.status))}
    if ours.status != DONE:
        return "wrong", {"processor: goes on, ours: " + outcome(ours.status)}
    tags = compare_states(form, case, processor, ours)
    return ("wrong" if tags else "agree"), tags


def at_a_fault(form, case, processor, ours):
    """An instruction that faults leaves no trace, and both sides have faulted: what is there must agree. A repeated
    string instruction is the exception, on the processor: it keeps its count and its addresses as far as it came,
    which the lifted form does only at the end. That difference is declared, and counted apart."""
    tags = set()
    for at in set(processor.mem) | set(ours.mem):
        if value_of(processor.mem, case.image, at) != value_of(ours.mem, case.image, at):
            tags.add("at a fault: memory")
    repeated = form[0].startswith("rep ")
    within = processor.rip - cases.CODE_AT in form[4].get("repeats", ())        # of a sequence
    progress = False
    for i in range(16):
        if (processor.regs[i] ^ ours.regs[i]) & ~ours.open_regs.get(i, 0):
            if i in (1, 6, 7) and (within or repeated and ours.regs[i] == case.regs[i]):
                progress = True
            else:
                tags.add("at a fault: register")
    if (processor.flags ^ ours.flags) & ~ours.open_flags:
        tags.add("at a fault: flags")
    if tags:
        return "wrong", tags
    return ("repfault" if progress else "fault"), set()


# ---------------------------------------------------------------- what the processor does where manuals are silent or differ

class Observations:
    def __init__(self):
        self.tallies = collections.defaultdict(collections.Counter)
        self.flags = collections.defaultdict(set)

    def see(self, form, case, r):
        op, shape, text, not_run, meta = form
        if not_run or r.status != DONE:
            return
        op = meta.get("as", op)
        may, _, _ = manual.undefined(op, meta, case, r)
        for i, name in enumerate(FLAG_NAMES):
            if may >> i & 1:
                self.flags[op, name].add((case.flags >> i & 1, r.flags >> i & 1))
        words = text.replace(",", " ").split()
        dest = gen.REGS.get(words[1]) if len(words) > 1 else None
        if dest and dest[2] == 32:
            number = dest[0]
            before, after = case.regs[number] >> 32, r.regs[number] >> 32
            if before:
                what = "cleared" if after == 0 else "kept" if after == before else "changed"
                if op == "cmpxchg" and not r.flags & cases.ZF:
                    self.tallies["cmpxchg r32 that fails: bits 32-63 of the destination are"][what] += 1
                if op in ("bsf", "bsr") and r.flags & cases.ZF:
                    self.tallies["bsf/bsr r32 of zero: bits 32-63 of the destination are"][what] += 1
                if op in manual.SHIFTS and meta.get("count") == "cl" and case.regs[1] & 31 == 0 and number != 1:
                    self.tallies["32-bit shift by 0: bits 32-63 of the destination are"][what] += 1
                if op.startswith("cmov") and r.regs[number] & 0xFFFFFFFF == case.regs[number] & 0xFFFFFFFF:
                    self.tallies["cmov r32 that does not move: bits 32-63 of the destination are"][what] += 1
        if op in ("bsf", "bsr") and r.flags & cases.ZF and meta.get("dest"):
            _, number, w = meta["dest"]
            kept = (r.regs[number] ^ case.regs[number]) & (0xFFFF if w == 16 else 0xFFFFFFFF) == 0
            self.tallies["%s of zero (Intel: destination undefined, AMD: unchanged): the destination is" % op][
                "unchanged" if kept else "changed"] += 1
        if "(66)" in shape:
            self.tallies["%s with 66 (AMD: 16-bit operand size, Intel: ignored): rip goes to start plus" % op][
                "%#x" % ((r.rip - cases.CODE_AT) & M64)] += 1

    def lines(self):
        out = []
        by_flag = collections.defaultdict(list)
        for (op, name), seen in self.flags.items():
            if all(b == a for b, a in seen):
                said = "as it was"
            elif all(a == 0 for _, a in seen):
                said = "0"
            elif all(a == 1 for _, a in seen):
                said = "1"
            else:
                said = "set from the operands"
            by_flag[name, said].append(op)
        for (name, said), ops in sorted(by_flag.items()):
            out.append("undefined %s, the processor leaves it %s after: %s" % (name.upper(), said, " ".join(sorted(ops))))
        for what in sorted(self.tallies):
            out.append("%s %s" % (what, ", ".join("%s (%d)" % kv for kv in self.tallies[what].most_common(4))))
        return out


# ---------------------------------------------------------------- the report

def flag_list(flags):
    return "[%s]" % " ".join(n for i, n in enumerate(FLAG_NAMES) if flags >> i & 1)


def plain_registers(case):
    state, plain = case.seed, []
    for _ in range(16):
        state, v = cases.splitmix(state)
        plain.append(v)
    return plain


def weight(case_raw):
    """How simple an example is to read: shorter, and with fewer set bits, is simpler."""
    case = Case(case_raw)
    plain = plain_registers(case)
    given = sum(bin(v).count("1") for i, v in enumerate(case.regs) if v != plain[i] and i != 4)
    given += sum(bin(int.from_bytes(d, "little")).count("1") for _, d in case.patches)
    return (len(case.code), given + bin(case.flags).count("1"))


def describe(form, case_raw, processor_raw, ours_raw):
    case, p, o = Case(case_raw), Result(processor_raw), parse_ours(ours_raw)
    lines = ["  bytes %s   as written: %s   ours reads: %s" % (case.code.hex(" "), form[2], o.text)]
    plain = plain_registers(case)
    show = {i for i in range(16) if (case.regs[i] != plain[i] and i != 4) or p.regs[i] != case.regs[i]
            or (o.status == DONE and o.regs[i] != p.regs[i])}
    if "[" in form[2] or "push" in form[2] or "pop" in form[2]:
        show.add(4)
    show = sorted(show)
    lines.append("  before:    " + " ".join("%s=%#x" % (GPR64[i], case.regs[i]) for i in show)
                 + " flags=" + flag_list(case.flags))
    if case.patches:
        lines.append("             " + " ".join("[%#x]=%s" % (case.base + off, data.hex(" "))
                                                for off, data in case.patches[:4]))
    vectors = sorted(set(p.zmm) | set(o.zmm)) or ([1, 2] if "xmm" in form[2] else [])
    for n in vectors[:3]:
        lines.append("             ymm%d=%#x" % (n, int.from_bytes(case.zmm[n][:32], "little")))

    def after(r, ours):
        if r.status != DONE:
            said = cases.STATUS[r.status] + (" (%s)" % o.reason if ours and o.reason else "")
            return said + (" at %#x" % r.fault if r.fault else "")
        parts = ["rip=start%+d" % (((r.rip - cases.CODE_AT + (1 << 63)) & M64) - (1 << 63))]
        parts += ["%s=%#x" % (GPR64[i], r.regs[i]) for i in show]
        parts.append("flags=" + flag_list(r.flags))
        for n in vectors[:3]:
            parts.append("ymm%d=%#x" % (n, int.from_bytes(r.zmm.get(n, case.zmm[n])[:32], "little")))
        if r.mem:
            parts.append("memory " + " ".join("[%#x]=%02x" % (case.base + k, v) for k, v in sorted(r.mem.items())[:12]))
        if ours and o.open_flags:
            parts.append("undefined flags=" + flag_list(o.open_flags))
        if ours and o.open_regs:
            parts.append("undefined " + " ".join("%s:%#x" % (GPR64[i], m) for i, m in o.open_regs.items()))
        return " ".join(parts)
    lines.append("  processor: " + after(p, False))
    lines.append("  ours:      " + after(o, True))
    return lines


class Totals:
    def __init__(self):
        self.forms = collections.defaultdict(collections.Counter)    # (op, shape) -> verdict -> runs
        self.causes = {}                                             # (op, tags) -> [count, weight, example]
        self.refusals = collections.defaultdict(collections.Counter)  # reason -> (op, shape) -> runs
        self.untestable = collections.Counter()
        self.intrinsics = collections.Counter()
        self.claimed = {}
        self.runs = 0
        self.must_refused = collections.Counter()
        self.observations = Observations()

    def add(self, form, case_raw, processor_raw, ours_raw):
        op, shape = form[0], form[1]
        self.runs += 1
        # nearly every case agrees in every byte, and is judged without being taken apart
        length = len(processor_raw)
        if (processor_raw[4] == DONE and ours_raw[4] == DONE and not form[3] and ours_raw[4:length] == processor_raw[4:]
                and ours_raw[length:length + 7] == bytes(7) and ours_raw[length + 7] != L_STOP):
            self.forms[op, shape]["agree"] += 1
            if self.runs % 7 == 0:
                self.observations.see(form, Case(case_raw), Result(processor_raw))
            return "agree"
        case, processor, ours = Case(case_raw), Result(processor_raw), parse_ours(ours_raw)
        self.observations.see(form, case, processor)
        verdict, tags = judge(form, case, processor, ours)
        self.count(form, verdict, tags, ours, (form, case_raw, processor_raw, ours_raw))
        return verdict

    def count_as(self, form, case_raw, processor_raw, ours_raw, verdict, tags):
        """For a caller that has judged the case itself."""
        self.runs += 1
        self.count(form, verdict, tags, parse_ours(ours_raw), (form, case_raw, processor_raw, ours_raw))

    def count(self, form, verdict, tags, ours, example):
        op, shape = form[0], form[1]
        case_raw = example[1]
        self.forms[op, shape][verdict] += 1
        if verdict == "wrong":
            key = (op, tuple(sorted(tags)))
            entry = self.causes.get(key)
            if entry is None:
                self.causes[key] = [1, weight(case_raw), example]
            else:
                entry[0] += 1
                if entry[0] < 2000:
                    w = weight(case_raw)
                    if w < entry[1]:
                        entry[1], entry[2] = w, example
        elif verdict == "refused":
            reason = next(iter(tags))
            self.refusals[reason][op, shape] += 1
            if op in MUST and not RARE.search(op + " " + shape):
                self.must_refused[op, shape] += 1
        elif verdict == "untestable":
            self.untestable[next(iter(tags), "%s: the machine's own answer" % op)] += 1
        elif verdict == "intrinsic":
            self.intrinsics[op] += 1
        elif verdict == "claimed":
            self.claimed[op] = ours.text

    def total(self, verdict):
        return sum(c[verdict] for c in self.forms.values())


def show_functions(lab, work, examples):
    """The lifted function of each example, as core.show writes it."""
    case_file, out_file = os.path.join(work, "examples.bin"), os.path.join(work, "examples.txt")
    with open(case_file, "wb") as f:
        f.write(b"".join(examples))
    if os.path.exists(out_file):
        os.remove(out_file)
    subprocess.run([lab, case_file, out_file, "0", "show"], capture_output=True, timeout=120)
    shown = read(out_file).decode("utf-8", "replace").split("=====\n")
    return shown + [""] * (len(examples) - len(shown))


VERDICTS = ("agree", "fault", "repfault", "wrong", "refused", "untestable", "intrinsic", "alignment", "claimed")


def write_report(path, totals, lab, work):
    out = []
    w = out.append
    w("Instruction check: %d cases, %d forms of %d operations" %
      (totals.runs, len(totals.forms), len({op for op, _ in totals.forms})))
    w("  " + "  ".join("%s %d" % (v, totals.total(v)) for v in VERDICTS))
    w("\n## Wrong, by operation and kind of difference (%d causes)\n" % len(totals.causes))
    ordered = sorted(totals.causes.items(), key=lambda kv: (kv[0][1], kv[0][0]))
    shown = show_functions(lab, work, [entry[2][1] for _, entry in ordered]) if ordered else []
    for ((op, tags), (count, _, example)), function in zip(ordered, shown):
        w("%s: %s (%d cases)" % (op, "; ".join(tags), count))
        out.extend(describe(*example))
        out.extend("    | " + line for line in function.strip().split("\n")[1:60])
        w("")
    w("## Refused by us, by reason\n")
    for reason, forms in sorted(totals.refusals.items()):
        w("%s: %d cases in %d forms: %s" % (reason, sum(forms.values()), len(forms),
                                            "; ".join("%s %s" % f for f in list(forms)[:12])))
    w("\n## Not testable\n")
    for reason, n in totals.untestable.most_common():
        w("%6d  %s" % (n, reason))
    if totals.intrinsics:
        w("\n## Intrinsics: only the declared effects were checked\n")
        w("  " + " ".join("%s(%d)" % kv for kv in sorted(totals.intrinsics.items())))
    if totals.claimed:
        w("\n## Given a meaning, but not run on the processor\n")
        for op, text in sorted(totals.claimed.items()):
            w("  " + op)
    w("\n## What this processor does where the manuals leave it open or differ\n")
    out.extend("  " + line for line in totals.observations.lines())
    w("\n## Every operation and form\n")
    w("%-46s %8s %8s %8s %8s %8s %8s %8s" % ("form", "runs", "agree", "fault", "wrong", "refused", "nottest", "other"))
    for (op, shape), c in sorted(totals.forms.items()):
        w("%-46s %8d %8d %8d %8d %8d %8d %8d" % (
            "%s %s" % (op, shape), sum(c.values()), c["agree"], c["fault"], c["wrong"], c["refused"],
            c["untestable"] + c["claimed"], c["intrinsic"] + c["alignment"] + c["repfault"]))
    with open(path, "w") as f:
        f.write("\n".join(out) + "\n")


def summary(totals, report, seconds):
    ops = {op for op, _ in totals.forms}
    print("instruction check: %d operations, %d forms, %d runs, %.0f s" % (
        len(ops), len(totals.forms), totals.runs, seconds))
    for verdict, what in (("agree", "same state after"), ("fault", "same fault, same state"), ("wrong", "WRONG"),
                          ("repfault", "fault inside a repetition: ours still has rcx, rsi, rdi as before"),
                          ("refused", "refused by us"), ("untestable", "not run on the processor"),
                          ("intrinsic", "intrinsic: declared effects only"),
                          ("alignment", "misaligned operand: processor faults, the ir has no such fault"),
                          ("claimed", "given a meaning but not run")):
        print("  %9d  %s" % (totals.total(verdict), what))
    wrong = collections.Counter()
    for (op, _), (count, _, _) in totals.causes.items():
        wrong[op] += count
    if wrong:
        print("  wrong: %d causes in %d operations: %s" % (
            len(totals.causes), len(wrong), " ".join("%s(%d)" % kv for kv in wrong.most_common(30))))
    refused = sorted({op for forms in totals.refusals.values() for op, _ in forms})
    if refused:
        print("  refused operations (%d): %s" % (len(refused), " ".join(refused[:60])))
    print("  report: " + report)


def refused_forms(totals):
    return sorted("%s %s" % f for f, c in totals.forms.items() if c["refused"])


def check_refused(totals, path, write):
    """Refusing is not passing, and a form refused that was not before is a step back. The list of the forms that are
    refused now is kept beside the check; nothing but a person adds to it."""
    now = refused_forms(totals)
    if write:
        with open(path, "w") as f:
            f.write("".join(line + "\n" for line in now))
    with open(path) as f:
        expected = set(f.read().splitlines())
    new = [line for line in now if line not in expected]
    seen = {"%s %s" % f for f in totals.forms}
    gone = [line for line in expected if line in seen and line not in now]
    if new:
        print("  newly refused (not in %s): %d forms, e.g. %s" % (os.path.basename(path), len(new), "; ".join(new[:8])))
    if gone:
        print("  no longer refused, take off the list: %d forms, e.g. %s" % (len(gone), "; ".join(gone[:8])))
    print("  forms refused on the list: %d, of them needed by compiled code: %d" % (
        len(now) - len(new), len(totals.must_refused)))
    return not new


def try_plants(args, kept, work_cases, work_ours):
    """Every plant has to turn some case that was right into a wrong one."""
    forms, cases_raw, processor_raw, clean = kept
    good = True
    print("planted faults:")
    for name, pattern in PLANTS:
        rx = re.compile(pattern)
        wanted = {i for i, f in enumerate(forms) if rx.search("%s %s" % (f[0], f[1]))}
        chosen, per_form = [], collections.Counter()
        for k, c in enumerate(cases_raw):
            number = struct.unpack_from("<I", c, 2)[0]
            if number in wanted and clean[k] in ("agree", "fault"):
                per_form[number] += 1
                if per_form[number] <= args.per_form:
                    chosen.append(k)
        chunk = [cases_raw[k] for k in chosen]
        if not chunk:
            print("  %-20s no case to try it on" % name)
            good = False
            continue
        with open(work_cases, "wb") as f:
            f.write(b"".join(chunk))
        ours, planted = run_ours(args.lab, chunk, work_cases, work_ours, name)
        noticed, broken, example = 0, 0, ""
        for k, c, o in zip(chosen, chunk, ours):
            form = forms[struct.unpack_from("<I", c, 2)[0]]
            p, q = Result(processor_raw[k]), parse_ours(o)
            if "plant" in q.reason and q.status == STOPPED:
                broken += 1
                continue
            verdict, tags = judge(form, Case(c), p, q)
            if verdict == "wrong":
                noticed += 1
                example = example or "%s: %s" % (form[2], "; ".join(sorted(tags)))
        caught = noticed > 0 and planted > 0 and not broken
        good &= caught
        print("  %-20s %s  changed %6d cases, noticed in %6d%s  (%s)" % (
            name, "caught" if caught else "MISSED", planted, noticed,
            ", %d made bad IR" % broken if broken else "", example))
    return good


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--nrun", required=True)
    parser.add_argument("--lab", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--scale", type=float, default=1.0)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--only")
    parser.add_argument("--plants", action="store_true")
    parser.add_argument("--per-form", type=int, default=100)
    parser.add_argument("--refused")
    parser.add_argument("--write-refused", action="store_true")
    parser.add_argument("--report")
    parser.add_argument("--no-sandbox", action="store_true")
    args = parser.parse_args()
    started = time.time()
    os.makedirs(args.work, exist_ok=True)
    only = None
    if args.only:
        pattern = re.compile(args.only)

        def only(form):
            return pattern.search("%s %s" % (form.op, form.shape))
    case_file, native_file, ours_file = (os.path.join(args.work, n) for n in ("cases.bin", "native.bin", "ours.bin"))
    totals = Totals()
    all_cases, all_processor, clean = [], [], []
    try:
        forms, chunks = gen.build(seed=args.seed, scale=args.scale, only=only, work=args.work)
        for chunk in chunks:
            with open(case_file, "wb") as f:
                f.write(b"".join(chunk))
            processor = run_processor(args.nrun, case_file, native_file, not args.no_sandbox)
            if len(processor) != len(chunk):
                raise Harness("the native runner answered %d of %d cases" % (len(processor), len(chunk)))
            ours, _ = run_ours(args.lab, chunk, case_file, ours_file, "")
            for c, p, o in zip(chunk, processor, ours):
                verdict = totals.add(forms[struct.unpack_from("<I", c, 2)[0]], c, p, o)
                if args.plants:
                    all_cases.append(c)
                    all_processor.append(p)
                    clean.append(verdict)
    except Harness as e:
        print("instruction check: " + str(e), file=sys.stderr)
        return 2
    report = args.report or os.path.join(args.work, "report.txt")
    write_report(report, totals, args.lab, args.work)
    summary(totals, report, time.time() - started)
    good = not totals.causes
    if args.refused:
        good &= check_refused(totals, args.refused, args.write_refused)
    elif totals.must_refused:
        good = False
    if args.plants:
        try:
            good &= try_plants(args, (forms, all_cases, all_processor, clean), case_file, ours_file)
        except Harness as e:
            print("instruction check: " + str(e), file=sys.stderr)
            return 2
        print("  whole run %.0f s" % (time.time() - started))
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
