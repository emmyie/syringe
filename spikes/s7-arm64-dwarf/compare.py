"""Compare exarmo (through our record) with LLVM on real and random words, and sort the differences.

GNU objdump is asked only about words the two disagree on, as a third opinion.
"""
import argparse, collections, functools, json, os, pathlib, re, struct, subprocess, sys, time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import render, words

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE / "out"
LLVM = OUT / "llvm/bin"
GNU = OUT / "corpus/binutils-aarch64"
MC = [str(LLVM / "llvm-mc"), "--triple=aarch64", "-mattr=+all"]

SUSPECT = {"text differs: GNU agrees with LLVM (exarmo suspect)", "text differs: all three differ or GNU refuses",
           "only exarmo: in no other source (exarmo suspect)", "only exarmo: GNU decodes it too",
           "only exarmo: LLVM's assembler makes this word, its disassembler refuses it",
           "only LLVM: GNU decodes it too (exarmo suspect)", "only LLVM: GNU refuses too",
           "only LLVM: it accepts a non-canonical form (should-be bits)"}
# exarmo faults we have checked by hand. Arm's 2026-12 data has TRCSEQEVR0 to 2 only.
KNOWN_WRONG = {"trcseqevr3"}
TOKEN = re.compile(r"(?P<id>[a-z_][a-z0-9_.]*)|(?P<num>-?(?:0x[0-9a-f]+|\d+(?:\.\d+)?(?:e[+-]?\d+)?))|(?P<p>[^\s#])")
NAMES = {"fp": "x29", "lr": "x30"}


def norm(text):
    """Text without the differences that are only spelling: spacing, '#', number base, fp/lr."""
    out = []
    for m in TOKEN.finditer(text.lower().split("//")[0]):
        if m.lastgroup == "id":
            out.append(NAMES.get(m["id"], m["id"]))
        elif m.lastgroup == "num":
            s = m["num"]
            if "x" not in s and ("." in s or "e" in s):
                out.append("f" + repr(float(s)))
            else:
                out.append(str(int(s, 0) & (2**64 - 1)))
        else:
            out.append(m["p"])
    return " ".join(out)


def llvm_disassemble(ws):
    """Text for each word, None where LLVM refuses it."""
    lines = "".join("[0x%02x 0x%02x 0x%02x 0x%02x]\n" % tuple(w.to_bytes(4, "little")) for w in ws)
    p = subprocess.run(MC + ["--disassemble", "--print-imm-hex"], input=lines, capture_output=True, text=True)
    bad = {int(m) for m in re.findall(r"<stdin>:(\d+):\d+: warning: invalid instruction encoding", p.stderr)}
    printed = iter(l.strip() for l in p.stdout.splitlines() if l.startswith("\t") and not l.startswith("\t."))
    result = [None if i + 1 in bad else next(printed) for i in range(len(ws))]
    if next(printed, None) is not None:
        sys.exit("compare: llvm-mc output does not line up with its input")
    return [t.replace("\t", " ") if t else t for t in result]


def llvm_assemble(texts):
    """The word each text assembles to, None where LLVM's assembler refuses it."""
    # A NOP between lines ends a MOVPRFX or memory-copy sequence, which the assembler checks.
    src = "".join(t + "\nnop\n" for t in texts)
    p = subprocess.run(MC + ["--show-encoding"], input=src, capture_output=True, text=True)
    bad = {int(m) for m in re.findall(r"<stdin>:(\d+):\d+: error:", p.stderr)}
    found = re.findall(r"encoding: \[([^\]]*)\]", p.stdout)
    at, result = 0, []
    for i in range(2 * len(texts)):
        if i + 1 in bad:
            word = None
        else:
            if at >= len(found):
                sys.exit("compare: llvm-mc assembler output does not line up with its input")
            try:
                word = int.from_bytes(bytes(int(b, 16) for b in found[at].split(",")), "little")
            except ValueError:
                word = None  # an unresolved fixup: a symbol name was read where a value was meant
            at += 1
        if i % 2 == 0:
            result.append(word)
    return result


def gnu_disassemble(ws, scratch):
    words.write(scratch, ws)
    env = dict(os.environ, LD_LIBRARY_PATH=str(GNU / "usr/lib/x86_64-linux-gnu"))
    p = subprocess.run([str(GNU / "usr/bin/aarch64-linux-gnu-objdump"), "-D", "-b", "binary", "-m", "aarch64",
                        "-z", str(scratch)], env=env, capture_output=True, text=True, check=True)
    result = []
    for line in p.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) >= 3 and parts[0].strip().endswith(":"):
            at = int(parts[0].strip()[:-1], 16)
            text = " ".join(parts[2:]).split("//")[0].strip()
            if text.startswith(".inst") or "undefined" in line:
                result.append(None)
                continue
            m = re.match(r"(b|bl|b\.\w+|bc\.\w+|cbz|cbnz|tbz|tbnz|adr|adrp|ldr|ldrsw|prfm|cb\w+)\b.*?(0x[0-9a-f]+)( <.*)?$", text)
            if m and "[" not in text:
                target = int(m[2], 16)
                offset = (target - (at & ~0xFFF if m[1] == "adrp" else at)) & (2**64 - 1)
                text = text[:m.start(2)] + hex(offset)
            result.append(text)
    if len(result) != len(ws):
        sys.exit(f"compare: objdump gave {len(result)} lines for {len(ws)} words")
    return result


def ours(ws, binary, scratch):
    """(word, record, exarmo's text) for every word, decoded by the Blood program."""
    words.write(scratch, ws)
    p = subprocess.Popen([str(binary), "dump", str(scratch)], stdout=subprocess.PIPE, text=True)
    for w, line in zip(ws, p.stdout):
        record, text = line.rstrip("\n").split("\t")
        inst = render.Inst(record)
        if inst.word != w:
            sys.exit(f"compare: record for {w:08x} says {inst.word:08x}")
        yield w, inst, text
    if p.wait() != 0:
        sys.exit(f"compare: s7arm exited with {p.returncode}")


def compare(ws, binary, scratch, accepted=None):
    """Return (counts of classes, {class: [(word, ours, llvm, gnu)]}, fidelity failures)."""
    counts = collections.Counter()
    fidelity = []
    one_sided_or_different = []
    CHUNK = 400_000
    for start in range(0, len(ws), CHUNK):
        chunk = ws[start:start + CHUNK]
        theirs = llvm_disassemble(chunk)
        for (w, inst, text), other in zip(ours(chunk, binary, scratch), theirs):
            mine = None
            if not inst.status:
                try:
                    exact = render.render(inst)
                    mine = render.render(inst, relative=True)
                except (IndexError, KeyError, ValueError, TypeError) as e:
                    exact = mine = f"<unrenderable {type(e).__name__}>"
                if exact != text:
                    fidelity.append((w, exact, text))
            if accepted is not None:
                accepted.append((mine is not None, other is not None))
            if mine is None and other is None:
                counts["agree: both refuse"] += 1
            elif mine is not None and other is not None and norm(mine) == norm(other):
                counts["agree: same text"] += 1
            else:
                one_sided_or_different.append((w, inst.status, inst.unpredictable if not inst.status else 0, mine, other))

    classes = collections.defaultdict(list)
    d = one_sided_or_different
    if d:
        again_mine = llvm_assemble([m or "nop" for _, _, _, m, _ in d])
        again_llvm = llvm_assemble([o or "nop" for _, _, _, _, o in d])
        gnu = gnu_disassemble([x[0] for x in d], scratch)
    listed = arm_names([x[0] for x in d])
    for (w, status, unpredictable, mine, other), am, al, g, arm in zip(
            d, again_mine if d else [], again_llvm if d else [], gnu if d else [], listed):
        generic = other is not None and other.split()[0] in ("hint", "sys", "sysp")
        if mine is not None and other is not None:
            if am == w:
                name = "alias or spelling: LLVM assembles exarmo's text to the same word"
            elif am is not None and am == al:
                name = "alias or spelling: both texts assemble to one other word (ignored bits)"
            elif unpredictable:
                name = "word marked CONSTRAINED UNPREDICTABLE"
            elif generic and arm:
                name = "newer than LLVM: it prints the generic form, Arm's data names the instruction"
            elif g is not None and norm(g) == norm(mine):
                name = "text differs: GNU agrees with exarmo"
            elif g is not None and norm(g) == norm(other):
                name = "text differs: GNU agrees with LLVM (exarmo suspect)"
            else:
                name = "text differs: all three differ or GNU refuses"
        elif mine is not None:
            if unpredictable:
                name = "only exarmo: marked CONSTRAINED UNPREDICTABLE"
            elif am == w:
                name = "only exarmo: LLVM's assembler makes this word, its disassembler refuses it"
            elif g is not None:
                name = "only exarmo: GNU decodes it too"
            elif arm:
                name = "only exarmo: newer than LLVM and GNU, and in Arm's data"
            else:
                name = "only exarmo: in no other source (exarmo suspect)"
        else:
            if re.search(r"^(msr|mrs|msrr|mrrs)\b.*\bS[01]_", other):
                name = "only LLVM: system register with op0 0 or 1, which Arm does not define"
            elif other.startswith("cas") and w & 0x7C00 != 0x7C00 and arm_names([w | 0x7C00])[0]:
                name = "only LLVM: it ignores Rt2, which Arm writes as should-be-ones"
            elif g is None:
                name = "only LLVM: GNU refuses too"
            elif al is not None and al != w:
                name = "only LLVM: it accepts a non-canonical form (should-be bits)"
            else:
                name = "only LLVM: GNU decodes it too (exarmo suspect)"
        counts[name] += 1
        classes[name].append((w, mine, other, g))
    return counts, classes, fidelity


@functools.cache
def leaf_list():
    return words.arm_leaves()[0]


def arm_names(ws):
    """For each word, the instructions of Arm's JSON whose fixed bits it has, hint space aside."""
    leaves = leaf_list()
    generic = ("HINT_", "HINTE_")
    return [[n for n, mask, value, _, _ in leaves if w & mask == value and not n.startswith(generic)] for w in ws]


def mnemonics(rows):
    c = collections.Counter((m or o or "?").split()[0] for _, m, o, _ in rows)
    return ", ".join(f"{k} {v}" for k, v in c.most_common(12))


def category(name, feats, group):
    if any(f.startswith("FEAT_PAuth") for f in feats):
        return "pointer authentication"
    if any(f.startswith(("FEAT_LSE", "FEAT_LRCPC", "FEAT_LSUI", "FEAT_LSFE", "FEAT_THE", "FEAT_LS64")) for f in feats) \
            or re.match(r"(LD|ST)(A|L)?(X|LX)(R|P)", name):
        return "atomics and exclusives"
    if group in ("sve", "sme"):
        return group.upper()
    if "simd" in group or any(f in ("FEAT_AdvSIMD", "FEAT_FP") for f in feats):
        return "scalar FP and Advanced SIMD"
    return "base integer, branches, loads, system"


def completeness(per_leaf, accepted):
    """For every instruction Arm lists: did each decoder accept any of the sample words?"""
    table = collections.defaultdict(collections.Counter)
    missing = collections.defaultdict(list)
    for i, (name, _, _, feats, group) in enumerate(leaf_list()):
        samples = accepted[i * per_leaf:(i + 1) * per_leaf]
        c = table[category(name, feats, group)]
        c["listed"] += 1
        for who, at in (("exarmo", 0), ("llvm", 1)):
            if any(s[at] for s in samples):
                c[who] += 1
            elif who == "exarmo":
                missing[category(name, feats, group)].append(name)
    print("instructions of Arm's 2026-12 JSON with at least one sample word accepted:")
    for cat, c in sorted(table.items()):
        print(f"  {cat:40s} listed {c['listed']:5d}  exarmo {c['exarmo']:5d}  llvm {c['llvm']:5d}")
        if missing[cat]:
            print("      exarmo accepted none of:", " ".join(missing[cat][:12]), f"({len(missing[cat])})")
    return {cat: dict(c) for cat, c in table.items()}, sum(len(v) for v in missing.values())


def main():
    a = argparse.ArgumentParser()
    a.add_argument("set", choices=["real", "random", "leaves"])
    a.add_argument("--binary", default=OUT / "arm/s7arm")
    a.add_argument("--limit", type=int, default=0, help="take every k-th distinct word, about this many")
    a.add_argument("--count", type=int, default=2_000_000, help="random words")
    a.add_argument("--per-leaf", type=int, default=64)
    a.add_argument("--show", type=int, default=3)
    args = a.parse_args()
    t0 = time.time()
    weights = None
    if args.set == "real":
        weights, sources = words.real()
        total = sum(weights.values())
        print("real words per package:", ", ".join(f"{n} {c}" for n, c in sources))
        print(f"real instructions {total}, distinct {len(weights)} (a decoder sees only the word, so each is compared once)")
        ws = sorted(weights)
        if args.limit and len(ws) > args.limit:
            ws = ws[::len(ws) // args.limit]
    elif args.set == "random":
        ws = words.uniform(args.count)
    else:
        ws = words.stratified(words.arm_leaves()[0], args.per_leaf)
    accepted = [] if args.set == "leaves" else None
    counts, classes, fidelity = compare(ws, args.binary, OUT / f"words-{args.set}.bin", accepted)
    print(f"{args.set}: {len(ws)} words compared in {time.time() - t0:.0f} s")
    for name, n in counts.most_common():
        extra = ""
        if weights and name != "agree: same text":
            covered = sum(weights[r[0]] for r in classes.get(name, []))
            if covered:
                extra = f" ({covered} occurrences)"
        print(f"  {n:9d} {name}{extra}")
        if name in classes:
            print("            mnemonics:", mnemonics(classes[name]))
            for w, m, o, g in classes[name][:args.show]:
                print(f"            {w:08x} exarmo: {m} | llvm: {o} | gnu: {g}")
    print(f"record fidelity: {len(fidelity)} words whose record does not give exarmo's text")
    for w, mine, text in fidelity[:args.show]:
        print(f"    {w:08x} record: {mine} | exarmo: {text}")
    table = completeness(args.per_leaf, accepted) if accepted is not None else None
    summary = {"completeness": table, "set": args.set, "words": len(ws), "counts": dict(counts), "fidelity": len(fidelity),
               "classes": {k: [f"{r[0]:08x}" for r in v] for k, v in classes.items()}}
    (OUT / f"result-{args.set}.json").write_text(json.dumps(summary))
    # Pass mark: the record is exarmo's text, and no difference is left that speaks against exarmo.
    left = [(k, r) for k, v in classes.items() if k in SUSPECT for r in v
            if (r[1] or "").split(", ", 1)[-1] not in KNOWN_WRONG]
    known = sum(len(classes.get(k, [])) for k in SUSPECT) - len(left)
    print(f"unexplained differences speaking against exarmo: {len(left)} (known exarmo faults seen: {known})")
    if fidelity or left or (table and table[1]):
        sys.exit("compare: FAIL")


if __name__ == "__main__":
    main()
