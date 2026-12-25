"""The three sets of instruction words the decoder is tested on."""
import json, pathlib, random, struct

OUT = pathlib.Path(__file__).resolve().parent / "out"


def exec_sections(path):
    """(name, bytes) of every executable section of a little-endian AArch64 ELF64 file."""
    d = path.read_bytes()
    if d[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<H", d, 18)[0] != 183:
        return
    shoff, = struct.unpack_from("<Q", d, 40)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", d, 58)
    heads = [struct.unpack_from("<IIQQQQIIQQ", d, shoff + i * shentsize) for i in range(shnum)]
    names = heads[shstrndx][4]
    for h in heads:
        if h[1] == 1 and h[2] & 4:  # PROGBITS, executable
            name = d[names + h[0]:d.index(b"\0", names + h[0])].decode()
            yield name, d[h[4]:h[4] + h[5]]


def real():
    """Every word of every executable section of the ARM64 packages: ({word: count}, total)."""
    counts, sources = {}, []
    for pkg in sorted((OUT / "corpus").iterdir()):
        if pkg.name == "binutils-aarch64" or "dbgsym" in pkg.name:
            continue
        n = 0
        for f in sorted(pkg.rglob("*")):
            if f.is_symlink() or not f.is_file() or f.stat().st_size < 64:
                continue
            for _, body in exec_sections(f):
                for w, in struct.iter_unpack("<I", body[:len(body) & ~3]):
                    counts[w] = counts.get(w, 0) + 1
                n += len(body) // 4
        if n:
            sources.append((pkg.name, n))
    return counts, sources


def uniform(n, seed=1):
    r = random.Random(seed)
    return [r.getrandbits(32) for _ in range(n)]


def bits_of(node):
    """(mask, value) that a node of Arm's JSON fixes in the instruction word."""
    mask = value = 0
    for v in (node.get("encoding") or {}).get("values", []):
        start, width = v["range"]["start"], v["range"]["width"]
        for i, c in enumerate(reversed(v["value"]["value"].strip("'"))):
            if c in "01":
                mask |= 1 << (start + i)
                value |= int(c) << (start + i)
    return mask, value


def features(cond, found):
    if isinstance(cond, dict):
        if cond.get("_type") == "AST.Function" and cond.get("name") == "IsFeatureImplemented":
            found.update(a["value"] for a in cond["arguments"] if a.get("_type") == "AST.Identifier")
        for v in cond.values():
            features(v, found)
    elif isinstance(cond, list):
        for v in cond:
            features(v, found)


def arm_leaves():
    """Every A64 instruction of Arm's BSD-licensed JSON: name, fixed bits, features, top group."""
    data = json.loads((OUT / "corpus/aarchmrs/Instructions.json").read_text())
    a64 = next(n for n in data["instructions"] if n["name"] == "A64")
    leaves, aliases = [], [0]
    stack = [(a64, 0, 0, frozenset(), "")]
    while stack:
        node, mask, value, feats, group = stack.pop()
        m, v = bits_of(node)
        mask, value = mask | m, (value & ~m) | v
        found = set()
        features(node.get("condition"), found)
        feats = feats | found
        if node["_type"] == "Instruction.Instruction":
            leaves.append((node["name"], mask, value, tuple(sorted(feats)), group))
        elif node["_type"] == "Instruction.InstructionAlias":
            aliases[0] += 1
        for child in reversed(node.get("children", [])):
            stack.append((child, mask, value, feats, group or (child["name"] if node is a64 else group)))
    return leaves, aliases[0], data["_meta"]["version"]


def stratified(leaves, per_leaf, seed=2):
    """per_leaf random words for every instruction Arm lists."""
    r = random.Random(seed)
    out = []
    for _, mask, value, _, _ in leaves:
        for _ in range(per_leaf):
            out.append((r.getrandbits(32) & ~mask & 0xFFFFFFFF) | value)
    return out


def write(path, words):
    path.write_bytes(struct.pack(f"<{len(words)}I", *words))


def stream(per_package):
    """Instructions in program order, an equal slice from each package: what speed is measured on."""
    out = []
    for pkg in sorted((OUT / "corpus").iterdir()):
        if pkg.name == "binutils-aarch64" or "dbgsym" in pkg.name:
            continue
        body = b"".join(b for f in sorted(pkg.rglob("*")) if not f.is_symlink() and f.is_file() and f.stat().st_size >= 64
                        for _, b in exec_sections(f))
        out.extend(w for w, in struct.iter_unpack("<I", body[:per_package * 4]))
    return out
