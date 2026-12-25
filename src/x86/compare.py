#!/usr/bin/env python3
"""Hold the decoder and the assembly text against GNU objdump, an unrelated decoder.

usage: compare.py programs [COUNT [FOLDER]]   .text of COUNT programs from FOLDER (400 from /usr/bin)
       compare.py forms [COUNT [SEED]]        COUNT made-up instructions (2 000 000), one per 48-byte slot
       compare.py random [STARTS [SEED]]      decode at every offset of random bytes (12 000 000 starts)

For every instruction: the length, where the processor goes next, the jump target and the text. Each difference
must fall under a rule below that says why it is none; the rules are counted, and anything else is printed and
fails the run. Run on demand: it takes minutes. Uses two processes.
"""
import collections
import multiprocessing
import pathlib
import random
import re
import shutil
import struct
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
OUT = ROOT / "build" / "compare"
WORKERS = 2

TOOL = r'''
namespace dis

// Made by compare.py.

fn image(start: u64, move code: Vec<u8>) -> core.Image {
    let size = code.len()
    core.Image {
        arch: core.x86_64(), abi: core.sysv_x86_64(), moved_by: 0, movable: false, entry: .None,
        segments: [core.Segment {
            start: core.Addr.at(start), size, bytes: code, access: core.Access { read: true, execute: true },
        }],
        sections: [], symbols: [], imports: [], relocations: [], listed_starts: [], notes: [],
    }
}

fn flow_number(f: core.Flow) -> u64 {
    match f { .Next => 0, .Jump => 1, .Branch => 2, .Call => 3, .Return => 4, .System => 5, .Stop => 6 }
}

fn listed(path: str, base: u64, list: str, out_path: str)
    needs { core.Cpu, std.sys.Fs } fails { std.sys.IoError, std.Malformed }
{
    let code = std.sys.Fs.read(path)?
    let im = image(base, move code)
    let lines = std.sys.Fs.read_text(list)?.lines()
    let out = std.bytes.Bytes.new()
    for i in 0..lines.len() {
        let at = try { std.num.parse_u64(lines[i])? } catch { _ => continue }
        match core.Cpu.decode(im, core.Addr.at(at)) {
            .Ok(insn) => {
                let text = ""
                for t in core.Cpu.text(insn) { text.push(t.text) }
                let target = match insn.target { .Some(t) => "${t.offset}", .None => "-" }
                out.push_str("$at\t${insn.length}\t${flow_number(insn.flow)}\t$target\t$text\n")
            }
            .Err(e) => out.push_str("$at\t0\t0\t-\t$e\n"),
        }
    }
    std.sys.Fs.write(out_path, out.into_vec())?
}

@overflow(wrap)
fn next(mut state: u64) -> u64 {
    state = state ^ (state << 13)
    state = state ^ (state >> 7)
    state = state ^ (state << 17)
    state
}

/// Bytes with many prefixes and escapes among them, so that the rarer maps are reached.
@overflow(wrap)
fn noise(mut state: u64, size: u64) -> Vec<u8> {
    let special: [u8; 20] = [
        0x0f, 0x38, 0x3a, 0x62, 0xc4, 0xc5, 0x8f, 0x66, 0x67, 0xf0, 0xf2, 0xf3, 0x2e, 0x64, 0x65, 0x48, 0x41,
        0x0f, 0x0f, 0x62,
    ]
    let code: Vec<u8> = Vec.with_capacity(size)
    for i in 0..size {
        let r = next(mut state)
        code.push(if (r & 3) == 0 { special[(r >> 8) % 20] } else { (r >> 24).to_u8() })
    }
    code
}

const CHUNK: u64 = 65536

/// What must hold for every instruction, whatever the bytes were.
fn sound(insn: core.Insn, at: u64, left: u64, registers: u32) -> bool {
    if insn.at.offset != at || insn.length == 0 || insn.length > 15 || insn.length.to_u64() > left { return false }
    if insn.op == 0 || x86.op.name(insn.op).len() == 0 { return false }
    for o in insn.operands {
        match o.value {
            .Register { loc } => if loc.offset + loc.bytes() > registers { return false },
            .Memory { address } => {
                if address.base is .Some(b) && b.offset + b.bytes() > registers { return false }
                if address.index is .Some(i) && i.offset + i.bytes() > registers { return false }
            }
            .Immediate { .. } | .Relative { .. } | .Other { .. } => {}
        }
    }
    true
}

@overflow(wrap)
fn random(seed: u64, starts: u64) needs { core.Cpu, std.sys.Stdio } fails { std.sys.IoError } {
    let registers = core.x86_64().register_bytes
    let state = seed | 1
    let done: u64 = 0
    let ok: u64 = 0
    let invalid: u64 = 0
    let truncated: u64 = 0
    let bad: u64 = 0
    let unnamed: u64 = 0
    let letters: u64 = 0
    let chunk: u64 = 0
    while done < starts {
        // Every fourth chunk ends at the top of the address space.
        let base = if (chunk & 3) == 3 { std.u64.MAX - CHUNK } else { next(mut state) >> 1 }
        let code = noise(mut state, CHUNK)
        let im = image(base, move code)
        for off in 0..CHUNK {
            match core.Cpu.decode(im, core.Addr.at(base + off)) {
                .Ok(insn) => {
                    ok += 1
                    if !sound(insn, base + off, CHUNK - off, registers) { bad += 1 }
                    for t in core.Cpu.text(insn) {
                        letters += t.text.len()
                        if t.text == "?" {
                            unnamed += 1
                            if unnamed < 5 {
                                let what = std.bytes.Bytes.new()
                                what.push_str("no name: ${x86.op.name(insn.op)} ${im.read(insn.at, insn.length.to_u64())}\n")
                                std.sys.Stdio.write_out(what.view_of())?
                            }
                        }
                    }
                }
                .Err(.Invalid) => invalid += 1,
                .Err(.Truncated) => {
                    truncated += 1
                    // Only the end of the memory cuts an instruction off.
                    if CHUNK - off >= 15 { bad += 1 }
                }
            }
        }
        done += CHUNK
        chunk += 1
    }
    let line = "random: seed=$seed starts=$done ok=$ok invalid=$invalid truncated=$truncated letters=$letters "
    line.push("operands_without_a_name=$unnamed unsound=$bad\n")
    let out = std.bytes.Bytes.new()
    out.push_str(line)
    std.sys.Stdio.write_out(out.view_of())?
}

pub fn main() needs { std.sys.Host } fails { std.sys.IoError, std.Malformed, std.Overflow } {
    let a = std.os.args()
    if a.len() < 3 { fail std.Malformed { at: 0 } }
    provide { std.Unsafe, x86.Zx, x86.Cpu } {
        if a[0] == "listed" {
            listed(a[1], std.num.parse_u64(a[2])?, a[3], a[4])?
        } else {
            random(std.num.parse_u64(a[1])?, std.num.parse_u64(a[2])?)?
        }
    }
}
'''

PACKAGE = '''Package {
    name: "dis"
    version: "0.1.0"
    entry: "dis.main"
    ffi: Ffi {}
    deps: [Dep { name: "core" }, Dep { name: "x86", allow_ffi: true }]
}
'''


def build():
    """The tool that prints what our decoder says, as a package beside copies of core and x86."""
    subprocess.run([sys.executable, ROOT / "tools" / "build.py", "assemble"], check=True)
    ws = OUT / "ws"
    shutil.rmtree(ws, ignore_errors=True)
    for name in ("core", "x86"):
        shutil.copytree(ROOT / "build" / "ws" / name, ws / name, ignore=shutil.ignore_patterns(".blood", "*_tests.blood"))
    (ws / "dis").mkdir()
    (ws / "dis" / "main.blood").write_text(TOOL)
    (ws / "dis" / "package.blood").write_text(PACKAGE)
    (ws / "workspace.blood").write_text('Workspace {\n    members: ["core", "x86", "dis"]\n}\n')
    subprocess.run(["sh", "-c", '. "$1"; cd "$2"; exec blood build --release dis -o "$3"', "sh",
                    ROOT / ".tools" / "env.sh", ws, OUT / "dis-tool"], check=True)
    return OUT / "dis-tool"


# ------------------------------------------------------------------------------- both texts in one form

SIZES = {"byte": 8, "word": 16, "dword": 32, "fword": 48, "qword": 64, "tbyte": 80, "xmmword": 128,
         "oword": 128, "ymmword": 256, "zmmword": 512}
REGISTERS = {}
for name in "rax rcx rdx rbx rsp rbp rsi rdi".split():
    REGISTERS |= {name: 64, "e" + name[1:]: 32, name[1:]: 16}
for n in range(8, 16):
    REGISTERS |= {f"r{n}": 64, f"r{n}d": 32, f"r{n}w": 16, f"r{n}b": 8}
REGISTERS |= {r: 8 for r in "al cl dl bl ah ch dh bh spl bpl sil dil".split()}
REGISTERS |= {r: 16 for r in "es cs ss ds fs gs".split()}
for n in range(32):
    REGISTERS |= {f"xmm{n}": 128, f"ymm{n}": 256, f"zmm{n}": 512, f"mm{n}": 64}

STRINGS = {"movs", "cmps", "stos", "lods", "scas", "ins", "outs"}
# Other names for the same instruction.
ALIASES = {"movabs": "mov", "pushf": "pushfq", "popf": "popfq", "pushfw": "pushf", "popfw": "popf", "iret": "iretd",
           "iretw": "iret", "sal": "shl", "icebp": "int1", "wait": "fwait", "ud2a": "ud2", "xlatb": "xlat",
           "pushw": "push", "popw": "pop", "retw": "ret", "callw": "call", "jmpw": "jmp", "leavew": "leave",
           "enterw": "enter", "sysretq": "sysret", "sysexitq": "sysexit", "sysretd": "sysret", "sysexitd": "sysexit",
           "retfq": "retf", "retfw": "retf"}
# Words objdump puts before a mnemonic for prefixes that change nothing about what is done, or whose effect
# stands in the operands. Ours writes lock, rep, repe and repne.
DROPPED = re.compile(r"^(data16|addr32|cs|ds|es|ss|fs|gs|notrack|bnd|rex(\.\w+)?|xacquire|xrelease|\{vex\}|\{evex\})$")
KEPT = {"lock": "lock", "rep": "rep", "repz": "repe", "repnz": "repne", "repe": "repe", "repne": "repne"}
FLOAT_PREDICATES = ("eq lt le unord neq nlt nle ord eq_uq nge ngt false neq_oq ge gt true eq_os lt_oq le_oq unord_s "
                    "neq_us nlt_uq nle_uq ord_s eq_us nge_uq ngt_uq false_os neq_os ge_oq gt_oq true_us").split()
INT_PREDICATES = "eq lt le false neq nlt nle true".split()


def split_operands(text):
    return [o for o in text.split(",") if o] if text else []


def theirs_of(address, length, text, mnemonic_ours):
    """objdump's line as (prefixes, mnemonic, operands), the operands written our way."""
    text = re.sub(r"\s*#.*$", "", text)
    text = re.sub(r"\s*<[^>]*>", "", text).strip().lower()
    text = re.sub(r"\((8087|287) only\)", "", text).replace("xcrypt-", "xcrypt_")
    words = text.split()
    prefixes = set()
    while words and (DROPPED.match(words[0]) or (words[0] in KEPT and len(words) > 1)):
        if words[0] in KEPT:
            prefixes.add(KEPT[words[0]])
        words.pop(0)
    if not words:
        return prefixes, text, []
    mnemonic, rest = words[0], " ".join(words[1:])
    mnemonic = ALIASES.get(mnemonic, mnemonic)
    operands = split_operands(rest.replace(", ", ","))
    if mnemonic in STRINGS and any("s:[" in o for o in operands):
        size = next((SIZES[o.split()[0]] for o in operands if o.split()[0] in SIZES), None)
        if size:
            return prefixes, mnemonic + {8: "b", 16: "w", 32: "d", 64: "q"}[size], []
    if mnemonic == "xlat":
        return prefixes, mnemonic, []
    out = []
    for o in operands:
        o = re.sub(r"\bbcst\b", "ptr", o)
        o = re.sub(r"\b(cs|ds|es|ss):(?=\[)", "", o)
        o = re.sub(r"\b(cs|ds|es|ss):(0x[0-9a-f]+)$", r"[\2]", o)
        o = re.sub(r"\b(fs|gs):(0x[0-9a-f]+)$", r"\1:[\2]", o)
        o = o.replace("oword ptr", "xmmword ptr")
        # objdump 2.44 writes no comma before a rounding mode in some forms.
        o = re.sub(r"(?<=[a-z0-9\]}])(\{(r[nduz]-sae|sae)\})$", r",\1", o)

        def relative(m):
            sign = -1 if m[2] == "-" else 1
            to = (address + length + sign * int(m[3], 16)) % (1 << (32 if m[1] == "eip" else 64))
            return f"[{to:#x}]"
        o = re.sub(r"\[(rip|eip)([+-])(0x[0-9a-f]+)\]", relative, o)
        # riz and eiz: a SIB byte that names no index.
        o = re.sub(r"\+[re]iz\*\d", "", o)
        o = re.sub(r"\[[re]iz\*\d\+?", "[", o)
        o = re.sub(r"\[\+", "[", o)
        o = re.sub(r"\[-(0x[0-9a-f]+)\]", lambda m: f"[{(1 << 64) - int(m[1], 16):#x}]", o)
        o = re.sub(r"[+-]0x0(?=\])", "", o)
        o = re.sub(r"(\[[a-z0-9]+\+[a-z0-9]+)\*1(?![0-9])", r"\1", o)
        if o == "st":
            o = "st(0)"
        out.extend(o.replace(",{", "\0{").split("\0"))
    branch = mnemonic.startswith(("j", "loop", "call", "xbegin"))
    if branch and len(out) == 1 and re.fullmatch(r"(0x)?[0-9a-f]+", out[0]):
        out[0] = f"{int(out[0], 16):#x}"
    if mnemonic != mnemonic_ours:
        # objdump writes some immediates into the name.
        if (m := re.fullmatch(r"(v?)cmp(\w+?)(ps|pd|ss|sd|ph|sh)", mnemonic)) and m[2] in FLOAT_PREDICATES:
            mnemonic, out = f"{m[1]}cmp{m[3]}", out + [f"{FLOAT_PREDICATES.index(m[2]):#x}"]
        elif m := re.fullmatch(r"vpcmp(eq|lt|le|false|neq|nlt|nle|true)(u?)([bwdq])", mnemonic):
            mnemonic, out = f"vpcmp{m[2]}{m[3]}", out + [f"{INT_PREDICATES.index(m[1]):#x}"]
        elif m := re.fullmatch(r"(v?)pclmul(lq|hq)(lq|hq)dq", mnemonic):
            mnemonic, out = f"{m[1]}pclmulqdq", out + [f"{(m[2] == 'hq') + 16 * (m[3] == 'hq'):#x}"]
    return prefixes, mnemonic, out


def ours_of(text):
    words = text.split(" ")
    prefixes = set()
    while words and words[0] in ("lock", "rep", "repe", "repne", "fs", "gs", "addr32"):
        if words[0] in KEPT:
            prefixes.add(words[0])
        words.pop(0)
    rest = " ".join(words[1:]).replace(", ", ",")
    return prefixes, words[0], split_operands(rest)


# objdump writes no size for these memory operands; ours says the size the library gives.
UNSIZED = re.compile(r"^(sgdt|sidt|lgdt|lidt|movdir64b|enqcmds?|invpcid|invept|invvpid|bndmov|aes(enc|dec)(wide)?(128|256)kl)$")
FAMILY = {}
for name in "rax rcx rdx rbx rsp rbp rsi rdi".split():
    FAMILY |= {name: name[1:], "e" + name[1:]: name[1:], name[1:]: name[1:]}
for n in range(8, 16):
    FAMILY |= {f"r{n}": f"r{n}", f"r{n}d": f"r{n}", f"r{n}w": f"r{n}"}


def operand_rule(mnemonic, ours, theirs, raw):
    """A rule under which the whole operand lists differ, or None."""
    rex_w = any(0x48 <= b <= 0x4f and (b & 8) for b in raw[:5])
    same = [a == b or a == re.sub(r"^\w+ ptr ", "", b) for a, b in zip(ours, theirs)]
    if mnemonic.startswith("f") and ours[:1] == ["st(0)"] and ours[1:] == theirs:
        return "objdump leaves out st(0), which the x87 instruction works on; ours names it"
    if not theirs and mnemonic in ("pvalidate", "psmash", "rmpadjust", "rmpupdate", "invlpgb", "vmload", "vmsave",
                                   "vmrun", "skinit"):
        return "ours names registers that the instruction takes without a field for them; objdump does not"
    if len(ours) != len(theirs):
        return None
    if UNSIZED.match(mnemonic) and all(a == b or re.sub(r"^\w+ ptr ", "", a) == b for a, b in zip(ours, theirs)):
        return "objdump writes no size for this memory operand"
    if mnemonic in ("lfs", "lgs", "lss", "jmp", "call") and rex_w:
        if [a.replace("tbyte", "fword") for a in ours] == theirs:
            return "far pointer with REX.W: 10 bytes on Intel (ours), 6 on AMD, which objdump writes"
        if 0x66 in raw[:4] and [a.replace("tbyte", "dword") for a in ours] == theirs:
            return "objdump is wrong: REX.W overrides 66 for a far pointer"
    if mnemonic == "movsxd" and rex_w and 0x66 in raw[:4] and (
            [a.replace("dword", "word") for a in ours] == theirs
            or all(a == b or FAMILY.get(a) == FAMILY.get(b) for a, b in zip(ours, theirs))):
        return "objdump is wrong: REX.W overrides 66, movsxd reads 32 bits"
    if mnemonic in ("lea", "bndcu", "bndcl", "bndcn", "bndmk", "bndldx", "bndstx"):
        if ours == [re.sub(r"(fs|gs):", "", o) for o in theirs] or all(
                a == re.sub(r"^\w+ ptr |(fs|gs):", "", b) for a, b in zip(ours, theirs)):
            return "a segment prefix on an address that is only computed does nothing"
    if mnemonic in ("pmovmskb", "vpmovmskb", "vmovmskps", "vmovmskpd", "movmskps", "movmskpd") and (rex_w or 0xc4 in raw[:4]) and all(a == b or FAMILY.get(a) == FAMILY.get(b) for a, b in zip(ours, theirs)):
        return "REX.W changes nothing: a 32-bit destination, which clears the upper half, as objdump's 64 bits would"
    if mnemonic == "movdq2q" and re.sub(r"xmm(\d+)", "", ours[0]) == "mm7" and theirs[0].startswith("xmm"):
        return "objdump is wrong: REX.R does not extend an MMX register"
    if mnemonic == "senduipi" and FAMILY.get(ours[0]) == FAMILY.get(theirs[0]):
        return "the decoder library is wrong: senduipi takes a 64-bit register, it says 32"
    if re.search(rb"[\x64\x65][\xf0\xf2\xf3\x66\x67]*[\x26\x2e\x36\x3e]", raw[:6]) and [
            re.sub(r"(fs|gs):", "", a) for a in ours] == theirs:
        return "es, cs, ss and ds do nothing in 64-bit code, also not against an fs or gs before them"
    if mnemonic == "nop" and len(ours) == 1 and FAMILY.get(ours[0]) and FAMILY.get(theirs[0]):
        return "a reserved nop with two registers: the library lists the one objdump leaves out"
    if mnemonic in ("mov", "ltr", "lldt", "verr", "verw", "lmsw", "arpl", "lsl", "lar", "umwait", "tpause") and all(
            a == b or (FAMILY.get(a) and FAMILY.get(a) == FAMILY.get(b)) for a, b in zip(ours, theirs)):
        return "only the low bits of the register are read: ours names those, objdump the whole"
    if mnemonic == "nop" and b"\x0f\x18" in raw and all(
            re.sub(r"^\w+ ptr ", "", a) == re.sub(r"^\w+ ptr ", "", b) for a, b in zip(ours, theirs)):
        return "objdump names a hint of a newer extension that the library reads as the nop it is elsewhere"
    if mnemonic in ("ud0", "ud1") and all(a == b or FAMILY.get(a) == FAMILY.get(b) or a == re.sub(r"^\w+ ptr ", "", b) for a, b in zip(ours, theirs)):
        return "ud0 and ud1 do nothing with their operands: the library names them without REX.W and 66"
    if mnemonic in ("vmovsd", "vmovss") and ours == [re.sub(r"^[yz]mm", "xmm", o) for o in theirs]:
        return "objdump is wrong: vmovsd and vmovss ignore VEX.L and work on xmm registers"
    return None


def compare_operands(mnemonic, ours, theirs, note, raw):
    """True if the lists say the same. note(rule) records a difference that is one of notation."""
    ours = [re.sub(r"\{1to\d+\}", "", o) for o in ours]
    theirs = [re.sub(r"\{1to\d+\}", "", o) for o in theirs]
    if ours != theirs and (rule := operand_rule(mnemonic, ours, theirs, raw)):
        note(rule)
        return True
    if len(ours) != len(theirs):
        return False
    registers = {REGISTERS.get(re.sub(r"\{.*", "", o)) for o in ours}
    for a, b in zip(ours, theirs):
        if a == b:
            continue
        if (m := re.match(r"(\w+) ptr (.*)", b)) and " ptr " not in a and a == m[2]:
            # We leave the size out: then a register operand must say the same size.
            if SIZES.get(m[1]) in registers:
                note("size left out because a register says it")
                continue
            if mnemonic == "lea":
                note("objdump writes a size for the address of lea")
                continue
            return False
        if b == "1" and a == "0x1":
            note("objdump writes the implicit 1 of a shift without 0x")
            continue
        return False
    return True


def flow_of(mnemonic):
    """Where the processor goes next, from the name objdump gives."""
    if mnemonic == "jmp":
        return 1
    if mnemonic.startswith(("j", "loop")) or mnemonic == "xbegin":
        return 2
    if mnemonic == "call":
        return 3
    if mnemonic in ("ret", "retf"):
        return 4
    if mnemonic in ("syscall", "sysret", "sysenter", "sysexit", "rsm", "int", "int3", "int1", "into", "iretd", "iretq", "iret"):
        return 5
    if mnemonic in ("ud0", "ud1", "ud2", "hlt"):
        return 6
    return 0


PREFIX_BYTES = {0x26, 0x2e, 0x36, 0x3e, 0x64, 0x65, 0x66, 0x67, 0xf0, 0xf2, 0xf3, *range(0x40, 0x50)}


def judge(rows, i, mine, note, labels):
    """None if rows[i] agrees or the difference is explained (noted), else why it does not."""
    address, raw, text = rows[i]
    length, flow, target, ours = mine
    if "(bad)" in text:
        if length:
            return "objdump calls (bad) what we decode"
        note("both reject the bytes (the skipped bytes are counted differently)")
        return None
    if length == 0:
        if ours == "DecodeError.Truncated":
            note("cut off by the end of the section")
            return None
        return "we reject what objdump decodes"
    if raw[:length].endswith(b"\x9b") and len(raw) > length and all(b in PREFIX_BYTES for b in raw[:length - 1]):
        note("objdump joins fwait (9B) to the x87 instruction after it")
        return None
    if raw[0] == 0x9b and ours == "fwait" and text.startswith("rex"):
        note("objdump is wrong: it names the fwait byte after the REX byte that follows it")
        return None
    if length != len(raw):
        if length > len(raw) and address + len(raw) in labels:
            note("objdump cuts the instruction off where a symbol starts")
            return None
        if length > len(raw) and all(b in PREFIX_BYTES for b in raw):
            note("objdump prints unused prefixes on lines of their own")
            return None
        return "length"
    mine_text = ours_of(ours)
    theirs = theirs_of(address, len(raw), text, mine_text[1])
    if theirs[1] == "ret" and theirs[0] == {"repe"} and not mine_text[0]:
        note("objdump writes the prefix of repz ret, which does nothing")
        theirs = (set(), *theirs[1:])
    if mine_text[1] == "nop" and theirs[1] == "xchg" and theirs[2] in (["ax", "ax"], ["rax", "rax"]):
        note("66 90 and REX.W 90 are nops; objdump writes them as xchg of a register with itself")
        return None
    if flow_of(theirs[1]) != flow:
        return "flow"
    if target != "-" and theirs[2] != [f"{int(target):#x}"]:
        return "target"
    if target == "-" and theirs[1].startswith(("j", "loop", "call")) and re.fullmatch(r"0x[0-9a-f]+", ",".join(theirs[2])):
        return "target missing"
    if mine_text[0] != theirs[0]:
        extra = theirs[0] - mine_text[0]
        string = mine_text[1][:-1] in STRINGS and not mine_text[2]
        # f2 or f3 that the instruction has no use for, and the first of two on a string operation.
        if mine_text[0] == {"rep"} and theirs[0] >= {"repe"}:
            note("f3 is rep or repz, whatever stands before it")
        elif mine_text[0] <= theirs[0] and extra <= {"rep", "repe", "repne"} and (not string or mine_text[0] & {"rep", "repe", "repne"}):
            note("objdump writes a rep prefix that does nothing here")
        else:
            return "prefixes"
    if mine_text[1] != theirs[1]:
        name = mine_text[1]
        if theirs[1] == name + "q" and name in ("pcmpestri", "pcmpestrm", "vpcmpestri", "vpcmpestrm"):
            note("objdump adds q to the pcmpestr forms with REX.W")
        elif theirs[1] == name + "w" and name in ("fldenv", "fnstenv", "fnsave", "frstor"):
            note("objdump adds w to the 16-bit forms of the x87 state instructions")
        elif name == "addsubps" and theirs[1] == "addsubpd" and {0x66, 0xf2} <= set(raw[:4]):
            note("objdump is wrong: with both 66 and f2, f2 picks the instruction")
        elif name == "wbinvd" and theirs[1] == "wbnoinvd":
            note("the decoder library has no wbnoinvd and reads f3 0f 09 as wbinvd, as older processors do")
        elif (name, theirs[1]) in (("feni8087_nop", "fneni"), ("fdisi8087_nop", "fndisi"),
                                   ("fsetpm287_nop", "fnsetpm"), ("xstore", "xstore-rng"), ("pfsqrt", "pfrsqrt")):
            note("another name for an instruction nobody emits (old x87, VIA, 3DNow)")
        elif name == "vmmcall" and theirs[1] == "vmgexit":
            note("the decoder library has no vmgexit and reads it as vmmcall, as processors without SEV-ES do")
        elif name == "nop" and theirs[1].startswith("prefetch") and raw.find(b"\x0f\x18") >= 0:
            note("objdump names a hint of a newer extension that the library reads as the nop it is elsewhere")
        else:
            return "mnemonic"
    if not compare_operands(mine_text[1], mine_text[2], theirs[2], note, raw):
        return "operands"
    return None


class Tally:
    def __init__(self):
        self.instructions = 0
        self.rules = collections.Counter()
        self.faults = collections.Counter()
        self.examples = {}

    def add(self, other):
        self.instructions += other.instructions
        self.rules += other.rules
        self.faults += other.faults
        for k, v in other.examples.items():
            self.examples.setdefault(k, v)

    def one(self, where, rows, i, mine, labels):
        address, raw, text = rows[i]
        self.instructions += 1
        why = judge(rows, i, mine, lambda rule: self.rules.update([rule]), labels)
        if why is None:
            return
        self.faults[why] += 1
        # One line for each kind of difference and each name is enough to see the kind.
        key = (why, text.split()[0] if text else "")
        self.examples.setdefault(key, f"{where} {address:x}: {raw.hex(' ')}  objdump '{text}'  ours {mine}")

    def report(self):
        print(f"compared {self.instructions} instructions")
        for rule, n in self.rules.most_common():
            print(f"  explained: {n} x {rule}")
        for why, n in self.faults.most_common():
            print(f"  UNEXPLAINED: {n} x {why}")
        shown = collections.Counter()
        for (why, name), line in sorted(self.examples.items()):
            shown[why] += 1
            if shown[why] <= 60:
                print(f"    [{why} {name}] {line}")
        print(f"unexplained={sum(self.faults.values())}")
        return 1 if self.faults or not self.instructions else 0


# ------------------------------------------------------------------------------- where the bytes come from

LINE = re.compile(r"^\s*([0-9a-f]+):\t((?:[0-9a-f]{2} )+)\s*\t?(.*)$")
LABEL = re.compile(r"^([0-9a-f]+) <.*>:$")


def text_section(path):
    """(bytes, address) of .text of an x86-64 ELF file, or None."""
    data = path.read_bytes()
    if len(data) < 64 or data[:5] != b"\x7fELF\x02" or struct.unpack_from("<H", data, 18)[0] != 62:
        return None
    shoff, = struct.unpack_from("<Q", data, 40)
    size, count, names = struct.unpack_from("<HHH", data, 58)
    if not count or shoff + size * count > len(data):
        return None
    headers = [struct.unpack_from("<IIQQQQ", data, shoff + i * size) for i in range(count)]
    table = headers[names][4]
    for name, _, _, address, offset, length in headers:
        if data[table + name:table + name + 6] == b".text\0":
            return data[offset:offset + length], address
    return None


def ask(tool, work, code, base, addresses):
    (work / "code").write_bytes(code)
    (work / "addresses").write_text("".join(f"{a}\n" for a in addresses))
    subprocess.run([tool, "listed", work / "code", str(base), work / "addresses", work / "answers"], check=True)
    answers = {}
    for line in (work / "answers").read_text().splitlines():
        at, length, flow, target, text = line.split("\t")
        answers[int(at)] = (int(length), int(flow), target, text)
    return answers


def disassemble(arguments):
    command = ["objdump", "-w", "-z", "--insn-width=16",
               # intel64: 66 does not shorten a near branch, as Intel's processors and our decoder have it.
               "-M", "intel,intel64", *arguments]
    return subprocess.run(command, check=True, capture_output=True, text=True, errors="replace").stdout.splitlines()


def one_program(job):
    tool, path = job
    work = OUT / f"work-{multiprocessing.current_process().name}"
    work.mkdir(exist_ok=True)
    tally = Tally()
    found = text_section(path)
    if found is None:
        return tally
    code, base = found
    rows, labels = [], set()
    for line in disassemble(["-d", "-j", ".text", path]):
        if label := LABEL.match(line):
            labels.add(int(label[1], 16))
        if m := LINE.match(line):
            rows.append((int(m[1], 16), bytes.fromhex(m[2].replace(" ", "")), m[3].strip()))
    answers = ask(tool, work, code, base, [a for a, _, _ in rows])
    for i, row in enumerate(rows):
        tally.one(path.name, rows, i, answers[row[0]], labels)
    return tally


def programs(tool, count=400, folder="/usr/bin"):
    candidates = []
    for path in sorted(pathlib.Path(folder).iterdir()):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            with open(path, "rb") as f:
                head = f.read(20)
        except PermissionError:
            continue
        if head[:5] == b"\x7fELF\x02" and head[18:20] == b"\x3e\x00":
            candidates.append(path)
    step = max(1, len(candidates) // int(count))
    chosen = candidates[::step][:int(count)]
    print(f"programs: {len(chosen)} of {len(candidates)} x86-64 programs in {folder}")
    return [(tool, p) for p in chosen], one_program


SLOT = 48
LEGACY = [0x66, 0x67, 0xf0, 0xf2, 0xf3, 0x2e, 0x64, 0x65]


def made_up(rng):
    """Up to 15 bytes shaped like an instruction: prefixes, an opcode map, then anything."""
    code = [rng.choice(LEGACY) for _ in range(rng.choice([0, 0, 0, 1, 1, 2]))]
    kind = rng.randrange(8)
    if kind >= 5:
        code = [c for c in code if c in (0x67, 0x2e, 0x64, 0x65)]
    elif rng.random() < 0.4:
        code.append(0x40 + rng.randrange(16))
    if kind == 2:
        code.append(0x0f)
    elif kind == 3:
        code += [0x0f, 0x38]
    elif kind == 4:
        code += [0x0f, 0x3a]
    elif kind == 5:
        code += [0xc5, rng.randrange(256)]
    elif kind == 6:
        code += [0xc4, rng.choice([0xe1, 0xe2, 0xe3, 0x41, 0x62]), rng.randrange(256)]
    elif kind == 7:
        code += [0x62, rng.choice([0xf1, 0xf2, 0xf3, 0x71]), rng.randrange(256) | 4, rng.randrange(256)]
    code.append(rng.randrange(256))
    # Small and large values of the bytes behind, so that signs are met.
    code += [rng.choice([0, 1, 0x7f, 0x80, 0xff, rng.randrange(256), rng.randrange(256)]) for _ in range(15)]
    return bytes(code[:15])


def some_forms(job):
    number, tool, count, seed = job
    work = OUT / f"work-{multiprocessing.current_process().name}"
    work.mkdir(exist_ok=True)
    rng = random.Random(seed * 1000 + number)
    code = b"".join(made_up(rng).ljust(SLOT, b"\x90") for _ in range(count))
    (work / "slots").write_bytes(code)
    rows = []
    for line in disassemble(["-D", "-b", "binary", "-m", "i386:x86-64", work / "slots"]):
        if m := LINE.match(line):
            at = int(m[1], 16)
            if at % SLOT == 0:
                rows.append((at, bytes.fromhex(m[2].replace(" ", "")), m[3].strip()))
    answers = ask(tool, work, code, 0, [a for a, _, _ in rows])
    tally = Tally()
    for i, (at, raw, text) in enumerate(rows):
        # Made-up bytes: what only one of the two decoders takes is counted apart, by name.
        mine = answers[at]
        bad = "(bad)" in text or "{bad}" in text or "/(bad)" in text
        if mine[0] == 0 and bad:
            tally.rules.update(["both reject the bytes"])
        elif mine[0] == 0:
            tally.rules.update([f"made-up bytes that only objdump takes"])
            tally.examples.setdefault(("only objdump takes", text.split()[0]), f"{raw.hex(' ')}  '{text}'")
        elif bad:
            tally.rules.update([f"made-up bytes that only we take"])
            tally.examples.setdefault(("only we take", mine[3].split()[0]), f"{code[at:at + mine[0]].hex(' ')}  '{mine[3]}'")
        else:
            tally.one("forms", rows, i, mine, set())
    return tally


def forms(tool, count=2_000_000, seed=1):
    part = 100_000
    return [(i, tool, part, int(seed)) for i in range(max(1, int(count) // part))], some_forms


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else "help"
    if what not in ("programs", "forms", "random"):
        print(__doc__)
        return 2
    OUT.mkdir(parents=True, exist_ok=True)
    tool = build()
    if what == "random":
        starts = int(sys.argv[2]) if len(sys.argv) > 2 else 12_000_000
        seed = int(sys.argv[3]) if len(sys.argv) > 3 else 1
        running = [subprocess.Popen([tool, "random", str(seed + i), str(starts // WORKERS)]) for i in range(WORKERS)]
        codes = [p.wait() for p in running]
        return 1 if any(codes) else 0
    jobs, work = {"programs": programs, "forms": forms}[what](tool, *sys.argv[2:])
    tally = Tally()
    with multiprocessing.Pool(WORKERS) as pool:
        for part in pool.imap(work, jobs):
            tally.add(part)
    return tally.report()


if __name__ == "__main__":
    sys.exit(main())
