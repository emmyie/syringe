"""Compare what our Blood program reads through libdwarf with what llvm-dwarfdump reads.

Both are turned into the same list: one entry per function, parameter, variable, member or type,
in the file's order, and the set of line-table rows. llvm-dwarfdump shares no code with libdwarf.
"""
import argparse, collections, json, os, pathlib, re, subprocess, sys

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE / "out"
DUMP = str(OUT / "llvm/bin/llvm-dwarfdump")

WANTED = {"DW_TAG_subprogram", "DW_TAG_inlined_subroutine", "DW_TAG_formal_parameter", "DW_TAG_variable",
          "DW_TAG_member", "DW_TAG_enumerator", "DW_TAG_structure_type", "DW_TAG_union_type",
          "DW_TAG_class_type", "DW_TAG_enumeration_type", "DW_TAG_typedef"}
AGGREGATES = {"DW_TAG_structure_type", "DW_TAG_union_type", "DW_TAG_class_type"}
STOPS = AGGREGATES | {"DW_TAG_enumeration_type", "DW_TAG_typedef", "DW_TAG_base_type", "DW_TAG_subroutine_type"}
M = 2**64 - 1


def run(args, env=None):
    p = subprocess.run(args, capture_output=True, env=env)
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


# ---------------------------------------------------------------------- libdwarf, through Blood

def tag_names():
    names, ops = {}, {}
    for line in (OUT / "libdwarf/include/dwarf.h").read_text().splitlines():
        m = re.match(r"#define (DW_TAG_\w+|DW_OP_\w+)\s+(0x[0-9a-fA-F]+)", line)
        if m:
            (names if m[1].startswith("DW_TAG") else ops).setdefault(int(m[2], 16), m[1])
    return names, ops


def entity(tag):
    return {"tag": tag, "name": "", "value": 0, "decl": None, "ranges": [], "types": [], "const": None, "locs": []}


def ours(path, binary, dwp="", lib=None, timeout=600):
    """(entities, lines, errors, exit code) as the Blood program prints them."""
    tags, _ = tag_names()
    env = dict(os.environ, LD_LIBRARY_PATH=str(lib or binary.parent / "vendor/lib"))
    code, out, err = run(["timeout", str(timeout), str(binary), "dump", str(path), str(dwp)], env)
    entities, lines, errors = [], collections.Counter(), []
    cur = None
    for row in out.split("\n"):
        if not row:
            continue
        head, name, file = row.split("\t")
        kind, tag, depth, flags, a, b, c = map(int, head.split())
        if kind == 2:
            cur = entity(tags.get(tag, hex(tag)))
            cur["name"], cur["value"] = name, a
            entities.append(cur)
        elif kind == 3:
            cur["ranges"].append((a, b))
        elif kind == 4:
            cur["types"].append((tags.get(tag, hex(tag)), name, a))
        elif kind == 5:
            cur["locs"].append(((a, b) if flags == 1 else ("default",) if flags == 3 else None, []))
        elif kind == 6:
            cur["locs"][-1][1].append(op_of(flags, name, tag, a, b))
        elif kind == 7:
            cur["const"] = a
        elif kind == 8:
            end = flags >> 1 & 1
            lines[(a, "" if end else os.path.basename(file), 0 if end else b, 0 if end else c, flags & 1, end)] += 1
        elif kind == 9:
            errors.append(name)
        elif kind == 10:
            cur["decl"] = (os.path.basename(file), a)
    if code not in (0,):
        errors.append(f"exit {code}: {err.strip()[-300:]}")
    return entities, lines, errors, code


OPERANDS = {"DW_OP_bregx": 2, "DW_OP_bit_piece": 2, "DW_OP_implicit_pointer": 2, "DW_OP_GNU_implicit_pointer": 2,
            "DW_OP_regval_type": 2, "DW_OP_deref_type": 2, "DW_OP_GNU_regval_type": 2, "DW_OP_GNU_deref_type": 2}
ONE = re.compile(r"DW_OP_(addr$|const[1248][us]$|const[us]$|plus_uconst|breg\d+$|fbreg|regx|piece|skip|bra|pick|"
                 r"deref_size|convert|reinterpret|GNU_convert|GNU_reinterpret|GNU_parameter_ref|call[24]|entry_value|GNU_entry_value)")


def op_of(nested, name, code, a, b):
    if name.startswith("DW_OP_"):
        n = OPERANDS.get(name, 1 if ONE.match(name) else 0)
        return (nested, name, *[a, b][:n])
    return (nested, "DW_OP_implicit_value", a, name)


# ---------------------------------------------------------------------- llvm-dwarfdump

DIE = re.compile(r"^0x([0-9a-f]+):( +)(DW_TAG_\w+|NULL)")
ATTR = re.compile(r"^ +(DW_AT_\w+)\t\((.*)$", re.S)


INTERVAL = re.compile(r"\[0x[0-9a-f]+, 0x[0-9a-f]+\)")


def balanced(text):
    text = INTERVAL.sub("", text)  # "[lo, hi)" closes a bracket it did not open with "("
    depth, quoted, skip = 0, False, False
    for ch in text:
        if skip:
            skip = False
        elif ch == "\\":
            skip = True
        elif ch == '"':
            quoted = not quoted
        elif not quoted:
            depth += (ch == "(") - (ch == ")")
    return depth


def llvm_dies(text):
    """[(offset, depth, tag, {attribute: text})] in file order, split per unit."""
    dies, pending, open_parens = [], None, 0
    for line in text.split("\n"):
        if pending:
            pending[1] += "\n" + line
            open_parens += balanced(line)
            if open_parens <= 0:
                dies[-1][3][pending[0]] = pending[1].rstrip()[:-1]
                pending = None
            continue
        m = DIE.match(line)
        if m:
            if m[3] != "NULL":
                dies.append((int(m[1], 16), (len(m[2]) - 1) // 2, m[3], {}))
            continue
        m = ATTR.match(line)
        if m:
            open_parens = 1 + balanced(m[2])
            if open_parens <= 0:
                dies[-1][3][m[1]] = m[2].rstrip()[:-1]
            else:
                pending = [m[1], m[2]]
    return dies


def number(text):
    m = re.match(r"\s*([+-]?(?:0x[0-9a-f]+|\d+))", text)
    return int(m[1], 0) & M if m else None


def split_ops(text):
    out, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        depth += (ch == "(") - (ch == ")")
        if ch == "," and depth == 0:
            out.append(text[start:i])
            start = i + 1
    out.append(text[start:])
    return [o.strip() for o in out if o.strip()]


def llvm_ops(text, addresses, nested=0):
    ops = []
    for item in split_ops(text):
        m = re.match(r"(DW_OP_\w+)\s*(.*)$", item, re.S)
        if not m:
            ops.append((nested, "?" + item))
            continue
        name, rest = m[1], m[2]
        if name.endswith("entry_value"):
            inner = llvm_ops(rest[rest.index("(") + 1:rest.rindex(")")], addresses, 1)
            # the operand is the length of the inner block, which the text does not show
            ops.append((nested, name, None))
            ops.extend(inner)
            continue
        if name == "DW_OP_implicit_value":
            parts = rest.split()
            ops.append((nested, name, int(parts[0], 0), "".join(f"{int(p, 0):02x}" for p in parts[1:])[:128]))
            continue
        if name in ("DW_OP_addrx", "DW_OP_GNU_addr_index", "DW_OP_constx", "DW_OP_GNU_const_index"):
            index = number(rest)
            name = "DW_OP_addr" if "addr" in name else "DW_OP_constu"
            ops.append((nested, name, addresses[index] if index < len(addresses) else None))
            continue
        if name == "DW_OP_regx" and not re.search(r"0x|^\d", rest):
            # llvm prints the register's name instead of its number (AArch64 numbering)
            x87 = re.match(r"ST(\d)", rest)  # x86-64: registers 33 to 40
            if x87:
                ops.append((nested, name, 33 + int(x87[1])))
                continue
            m = re.match(r"([XWBHSDQVZ])(\d+)", rest)
            ops.append((nested, name, int(m[2]) + (64 if m and m[1] in "BHSDQV" else 0)) if m else (nested, name, rest))
            continue
        if name == "DW_OP_convert":
            ops.append((nested, name, int(any(int(v, 0) for v in re.findall(r"0x[0-9a-f]+", rest)))))
            continue
        # drop register names and type names; keep the numbers, including the offset in "RSP+8"
        rest = re.sub(r'"[^"]*"', "", rest).replace("->", " ")
        values = [int(v, 0) & M for v in re.findall(r"(?<![A-Za-z_0-9])[+-]?(?:0x[0-9a-f]+|\d+)|(?<=[A-Z0-9])[+-]\d+", rest)]
        want = OPERANDS.get(name, 1 if ONE.match(name) else 0)
        ops.append((nested, name, *(values[-want:] if want else [])))
    return ops


def addr_tables(path):
    """{offset of a table's first entry: [addresses]} from .debug_addr."""
    _, text, _ = run([DUMP, "--debug-addr", str(path)])
    tables, at, following = {}, None, 0
    for line in text.split("\n"):
        m = re.match(r"(?:0x([0-9a-f]+): )?Address table header: length = 0x([0-9a-f]+)", line)
        if m:
            start = int(m[1], 16) if m[1] else following  # llvm does not say where a table starts
            following = start + 4 + int(m[2], 16)
            at = start + 8  # length, version, address size, segment size
            tables[at] = []
        elif at is not None and re.match(r"0x[0-9a-f]+$", line):
            tables[at].append(int(line, 16))
    return tables


def split_addresses(exe):
    """(.debug_addr of the program, the unit's low pc): what a .dwo's indices count in."""
    _, text, _ = run([DUMP, "--debug-info", str(exe)])
    attrs = llvm_dies(text)[0][3]
    low = number(attrs.get("DW_AT_low_pc", "0")) or 0
    if "DW_AT_addr_base" in attrs:  # DWARF 5: tables with headers
        return addr_tables(exe).get(number(attrs["DW_AT_addr_base"]), []), low
    raw = OUT / "debug_addr.bin"
    subprocess.run([str(OUT / "llvm/bin/llvm-objcopy"), f"--dump-section=.debug_addr={raw}", str(exe),
                    os.devnull], check=True)
    data = raw.read_bytes()[number(attrs.get("DW_AT_GNU_addr_base", "0")):]
    return [int.from_bytes(data[i:i + 8], "little") for i in range(0, len(data) - 7, 8)], low


ROW = re.compile(r"\s*(?:DW_LLE_(\w+)\s*\(0x([0-9a-f]+)(?:, 0x([0-9a-f]+))?\)"
                 r"|\[0x([0-9a-f]+), 0x([0-9a-f]+)\)|<default location>)[^:]*(?:: ?(.*))?$")


def location_rows(text, addresses, low):
    """The rows of a location list as ((lo, hi) or ('default',), operations)."""
    base, rows = low, []
    for row in text.split("\n"):
        m = ROW.match(row)
        if not m:
            continue
        kind, x, y, lo, hi, ops = m.groups()
        x, y = int(x or "0", 16), int(y or "0", 16)
        if kind == "base_addressx":
            base = addresses[x]
            continue
        if kind in ("end_of_list", "base_address"):
            base = x if kind == "base_address" else base
            continue
        if kind == "startx_length":
            where = (addresses[x], addresses[x] + y)
        elif kind == "startx_endx":
            where = (addresses[x], addresses[y])
        elif kind == "offset_pair":
            where = (base + x, base + y)
        elif kind == "start_length":
            where = (x, x + y)
        elif kind == "start_end":
            where = (x, y)
        elif lo is not None:
            where = (int(lo, 16), int(hi, 16))
        else:
            where = ("default",)
        if len(where) == 1 or where[0] != where[1]:
            rows.append((where, llvm_ops(ops or "", addresses)))
    return rows


def llvm_entities(path, exe=None):
    """exe: path is then a .dwo, and exe the program whose addresses it indexes."""
    code, text, err = run([DUMP, "--debug-info", str(path)])
    if code and not exe:  # for a .dwo, llvm fails on ranges it cannot resolve and prints the rest
        sys.exit(f"compare_dw: llvm-dwarfdump failed on {path}: {err}")
    dies = llvm_dies(text)
    by_offset = {d[0]: i for i, d in enumerate(dies)}
    tables = addr_tables(path)
    split_addr, low = split_addresses(exe) if exe else ([], 0)

    def ref(value):
        return by_offset.get(number(value))

    def inherited(i, attr):
        for _ in range(8):
            attrs = dies[i][3]
            if attr in attrs:
                return i, attrs[attr]
            nxt = attrs.get("DW_AT_abstract_origin") or attrs.get("DW_AT_specification")
            if nxt is None or ref(nxt) is None:
                break
            i = ref(nxt)
        return None, None

    def types(i):
        holder, value = inherited(i, "DW_AT_type")
        chain, at = [], ref(value) if value is not None else None
        for _ in range(64):
            if at is None:
                break
            _, depth, tag, attrs = dies[at]
            name = string(attrs.get("DW_AT_name"))
            chain.append((tag, name, number(attrs.get("DW_AT_byte_size", "0"))))
            if tag == "DW_TAG_array_type":
                k = at + 1
                while k < len(dies) and dies[k][1] > depth:
                    if dies[k][2] == "DW_TAG_subrange_type":
                        a = dies[k][3]
                        def constant(v):
                            return None if v is None or re.match(r"\s*0x[0-9a-f]{8}", v) else number(v)
                        count, upper = constant(a.get("DW_AT_count")), constant(a.get("DW_AT_upper_bound"))
                        if count is None:
                            count = 0 if upper is None else upper + 1
                        chain.append(("DW_TAG_subrange_type", "", count))
                    k += 1
            if tag in STOPS:
                break
            at = ref(attrs["DW_AT_type"]) if "DW_AT_type" in attrs else None
        return chain

    def string(value):
        if value is None:
            return ""
        s = value.strip()
        return s[s.index('"') + 1:s.rindex('"')] if '"' in s else s

    def intervals(value):
        return [(int(a, 16), int(b, 16)) for a, b in re.findall(r"\[0x([0-9a-f]+), 0x([0-9a-f]+)\)", value) if a != b]

    entities, addresses = [], []
    for i, (offset, depth, tag, attrs) in enumerate(dies):
        if depth == 0:
            base = number(attrs.get("DW_AT_addr_base") or attrs.get("DW_AT_GNU_addr_base") or "")
            addresses = split_addr if exe else tables.get(base, [])
        if tag not in WANTED:
            continue
        e = entity(tag)
        _, name = inherited(i, "DW_AT_name")
        e["name"] = string(name)
        if tag == "DW_TAG_member":
            e["value"] = number(attrs.get("DW_AT_data_member_location", "0")) or 0
        if tag == "DW_TAG_enumerator":
            e["value"] = number(attrs.get("DW_AT_const_value", "0"))
        if tag in AGGREGATES:
            e["value"] = number(attrs.get("DW_AT_byte_size", "0"))
        holder, line = inherited(i, "DW_AT_decl_line")
        if line is not None:
            e["decl"] = (os.path.basename(string(dies[holder][3].get("DW_AT_decl_file"))), number(line))
        if tag in ("DW_TAG_subprogram", "DW_TAG_inlined_subroutine"):
            lo, hi = attrs.get("DW_AT_low_pc"), attrs.get("DW_AT_high_pc")
            if lo is not None and hi is not None:
                e["ranges"].append((number(lo), number(hi)))
            if "DW_AT_ranges" in attrs:
                e["ranges"].extend(intervals(attrs["DW_AT_ranges"]))
        if tag not in AGGREGATES:
            e["types"] = types(i)
        if tag in ("DW_TAG_variable", "DW_TAG_formal_parameter"):
            _, const = inherited(i, "DW_AT_const_value")
            if const is not None:
                e["const"] = number(const)
            loc = attrs.get("DW_AT_location")
            if loc is not None:
                if loc.lstrip().startswith("DW_OP"):
                    e["locs"].append((None, llvm_ops(loc, addresses)))
                else:
                    e["locs"].extend(location_rows(loc, addresses, low))
        entities.append(e)
    return entities


def llvm_lines(path):
    code, text, err = run([DUMP, "--debug-line", str(path)])
    rows = collections.Counter()
    version, files, index = 0, {}, None
    for line in text.split("\n"):
        if line.startswith("debug_line["):
            files = {}
        m = re.match(r"file_names\[ *(\d+)\]:", line)
        if m:
            index = int(m[1])
        m = re.match(r'\s+name: "(.*)"', line)
        if m and index is not None:
            files[index] = os.path.basename(m[1])
        m = re.match(r"0x([0-9a-f]+) +(\d+) +(\d+) +(\d+) +\d+ +\d+ +\d+(.*)$", line)
        if m:
            end = int("end_sequence" in m[5])
            rows[(int(m[1], 16), "" if end else files.get(int(m[4]), "?"), 0 if end else int(m[2]),
                  0 if end else int(m[3]), int("is_stmt" in m[5]), end)] += 1
    return rows


def strip_block_length(entities):
    """llvm-dwarfdump does not print the length operand of DW_OP_entry_value."""
    for e in entities:
        e["locs"] = [(w, [(o[0], o[1], None) if o[1].endswith("entry_value") else o for o in ops]) for w, ops in e["locs"]]
    return entities


def undecodable(mine, want):
    """llvm-dwarfdump cannot print some GCC operations (GNU_uninit, GNU_parameter_ref). Where it
    says so, compare the operations before that point only, and count the place."""
    n = 0
    for a, b in zip(mine, want):
        for (_, ops), (_, theirs) in zip(a["locs"], b["locs"]):
            for k, o in enumerate(theirs):
                if str(o[1]).startswith("?<decoding error>"):
                    if k < len(ops) and ops[k][1].startswith("DW_OP_GNU_"):
                        del ops[k:]
                        del theirs[k:]
                        n += 1
                    break
    return n


def show(e):
    return json.dumps(e)[:600]


def range_sets(entities):
    return collections.Counter((e["tag"], e["name"], tuple(sorted(map(tuple, e["ranges"])))) for e in entities if e["ranges"])


def compare(path, truth, binary, dwp="", dwo=None):
    """truth: the file llvm reads. For a split program, dwo is its .dwo (read by llvm for everything
    but code ranges) and truth the same program built in one piece (for ranges and lines)."""
    mine, lines, errors, _ = ours(path, binary, dwp)
    strip_block_length(mine)
    want, want_lines = llvm_entities(truth), llvm_lines(truth)
    range_faults = 0
    if dwo:
        whole, want = want, llvm_entities(dwo, exe=path)
        # llvm cannot resolve a .dwo's ranges: take them from the same program built in one piece.
        theirs, ourselves = range_sets(whole), range_sets(mine)
        range_faults = sum((theirs - ourselves).values()) + sum((ourselves - theirs).values())
        files = collections.defaultdict(set)
        for e in whole:
            if e["decl"]:
                files[(e["tag"], e["name"], e["decl"][1])].add(e["decl"][0])
        for a, b in zip(mine, want):
            b["ranges"] = a["ranges"]
            # llvm prints a .dwo's file indices only; the program built in one piece knows the names.
            if a["decl"] and b["decl"] and a["decl"][1] == b["decl"][1] and b["decl"][0].startswith("0x"):
                if not a["decl"][0] or a["decl"][0] in files[(a["tag"], a["name"], a["decl"][1])]:
                    b["decl"] = a["decl"]
    for e in mine:
        for _, ops in e["locs"]:
            for i, op in enumerate(ops):
                if op[1] == "DW_OP_convert":
                    ops[i] = (op[0], op[1], int(bool(op[2])))
    skipped = undecodable(mine, want)
    nameless = 0
    for a, b in zip(mine, want):
        if dwo and a["decl"] and b["decl"] and not a["decl"][0] and a["decl"][1] == b["decl"][1]:
            nameless += 1
            a["decl"] = b["decl"]
    bad = collections.Counter()
    examples = []
    if range_faults:
        bad["ranges differ"] = range_faults
    if len(mine) != len(want):
        bad["count"] += 1
        examples.append(f"{len(mine)} entries, llvm has {len(want)}")
    for i, (a, b) in enumerate(zip(mine, want)):
        a = json.loads(json.dumps(a))
        b = json.loads(json.dumps(b))
        for k in a:
            if a[k] != b[k]:
                bad[k] += 1
                if len(examples) < 8:
                    examples.append(f"entry {i} {a['tag']} {a['name']!r} {k}:\n      ours {show(a[k])}\n      llvm {show(b[k])}")
                if k in ("tag",):
                    break
        if bad.get("tag"):
            break
    missing, extra = want_lines - lines, lines - want_lines
    if missing or extra:
        bad["lines"] = sum(missing.values()) + sum(extra.values())
        examples.append(f"lines: llvm only {list(missing)[:3]}, ours only {list(extra)[:3]}")
    stats = collections.Counter(entries=len(want), lines=sum(want_lines.values()))
    stats["expressions llvm cannot decode"] = skipped
    stats["declarations without a file name (split GCC units)"] = nameless
    for e in want:
        stats["functions with code"] += bool(e["ranges"]) and e["tag"] == "DW_TAG_subprogram"
        stats["inlined"] += e["tag"] == "DW_TAG_inlined_subroutine"
        stats["several ranges"] += len(e["ranges"]) > 1
        stats["locations"] += len(e["locs"])
        stats["location lists"] += bool(e["locs"]) and e["locs"][0][0] is not None
    return bad, examples, errors, stats
