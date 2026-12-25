"""What is true about a test program, taken from its symbol table and debug info before anything is stripped.

WHAT THIS CANNOT SHOW
  * A variable the compiler optimised away has a declaration but no location; one that lived in a register for
    part of the function has a location that covers only that part. Location lists are not decoded here: a
    variable is only marked as having a location or not.
  * Two source variables that share a register or slot, or one that was split, look no different.
  * Code of an inlined function is inside its caller. Only the names of the inlined functions are kept.
  * Line numbers of optimised code are approximate, and some instructions have no line.
  * Parameters are those of the source. A compiler may pass or ignore them differently.
  * Nothing here says which bytes are instructions and which are data, and nothing lists jump tables.
  * Debug info is produced by the compiler and can itself be wrong. Ranges are checked against the symbol
    table, and parameter types against the source that was generated; nothing else is checked twice.
"""
import re
import subprocess

from .common import JudgeError


def _readelf(*args):
    done = subprocess.run(["readelf", *map(str, args)], capture_output=True, text=True, errors="replace")
    if done.returncode != 0:
        raise JudgeError(f"readelf failed: {done.stderr.strip()[:500]}")
    return done.stdout


def symbols(path, table=".symtab"):
    """Rows of one symbol table: dicts with name, value, size, type, bind, section."""
    rows, current = [], None
    for line in _readelf("-sW", path).splitlines():
        if line.startswith("Symbol table"):
            current = line.split("'")[1]
            continue
        parts = line.split()
        if current != table or len(parts) < 7 or not parts[0].endswith(":") or not parts[0][:-1].isdigit():
            continue
        rows.append({"value": int(parts[1], 16), "size": int(parts[2], 0), "type": parts[3], "bind": parts[4],
                     "section": parts[6], "name": parts[7].split("@")[0] if len(parts) > 7 else ""})
    return rows


# -- debug info ----------------------------------------------------------------------------------------------

_DIE = re.compile(r"^\s*<(\d+)><([0-9a-f]+)>: Abbrev Number: (\d+)(?: \((DW_TAG_\w+)\))?")
_ATTRIBUTE = re.compile(r"^\s*<[0-9a-f]+>\s+(DW_AT_\w+)\s*:\s?(.*)$")
_INDIRECT = re.compile(r"^\((?:indirect|indexed)[^)]*\):\s*(.*)$")


def parse_dies(text):
    """The top-level entries of every unit, and a map from offset to entry."""
    units, by_offset, stack, current = [], {}, [], None
    for line in text.splitlines():
        found = _DIE.match(line)
        if found:
            depth, offset, number, tag = found.groups()
            depth, current = int(depth), None
            if number == "0":
                continue
            current = {"tag": tag, "offset": int(offset, 16), "attrs": {}, "children": []}
            by_offset[current["offset"]] = current
            del stack[depth:]
            (stack[-1]["children"] if stack else units).append(current)
            stack.append(current)
            continue
        found = _ATTRIBUTE.match(line)
        if found and current is not None:
            name, value = found.groups()
            value = value.strip()
            indirect = _INDIRECT.match(value)
            if indirect and name in ("DW_AT_name", "DW_AT_linkage_name", "DW_AT_comp_dir", "DW_AT_producer"):
                value = indirect.group(1)
            current["attrs"][name] = value
    return units, by_offset


def _number(value):
    """The number an attribute stands for: the last one before any comment."""
    found = re.findall(r"0x[0-9a-f]+|\b\d+\b", value.split("\t")[0])
    if not found:
        raise JudgeError(f"no number in debug attribute {value!r}")
    return int(found[-1], 0)


def parse_ranges(text):
    lists, start, current = {}, None, []
    for line in text.splitlines():
        if "<End of list>" in line:
            if start is not None:
                lists[start] = current
            start, current = None, []
            continue
        found = re.match(r"^\s+([0-9a-f]{8})\s+([0-9a-f]{8,16})\s+(.*)$", line)
        if not found:
            continue
        offset, first, rest = found.groups()
        if start is None:
            start = int(offset, 16)
        end = re.match(r"([0-9a-f]{8,16})", rest)
        if end:
            low, high = int(first, 16), int(end.group(1), 16)
            if high > low:
                current.append((low, high))
    return lists


def line_table(text, source):
    """(address, line) rows of one source file. Line 0 and end markers are left out. Of several rows at one
    address only the last is true: an earlier one is left over from the code before it."""
    rows = {}
    for line in text.splitlines():
        found = re.match(r"^(\S+)\s+(\d+)\s+(0x[0-9a-f]+)", line)
        if found and int(found.group(2)):
            rows[int(found.group(3), 16)] = (found.group(1).rsplit("/", 1)[-1], int(found.group(2)))
    return sorted((address, number) for address, (file, number) in rows.items() if file == source)


class _Types:
    def __init__(self, by_offset):
        self.by_offset = by_offset

    def of(self, die, depth=0):
        # Names for a type and qualifiers are followed to the end: there is no limit on how many a source stacks.
        seen = set()
        while True:
            ref = die["attrs"].get("DW_AT_type")
            if ref is None:
                return "void", 0
            entry = self.by_offset.get(int(ref.strip("<>"), 16))
            if entry is None or depth > 40 or entry["offset"] in seen:
                raise JudgeError("debug info refers to a type that is not there")
            if entry["tag"] not in ("DW_TAG_typedef", "DW_TAG_const_type", "DW_TAG_volatile_type",
                                    "DW_TAG_restrict_type"):
                break
            seen.add(entry["offset"])
            die = entry
        tag, attrs = entry["tag"], entry["attrs"]
        size = _number(attrs["DW_AT_byte_size"]) if "DW_AT_byte_size" in attrs else 0
        if tag == "DW_TAG_base_type":
            encoding = _number(attrs["DW_AT_encoding"])
            kind = {2: "bool", 4: "f", 5: "i", 6: "i", 7: "u", 8: "u"}.get(encoding, "other")
            return f"{kind}{size * 8}", size
        if tag == "DW_TAG_pointer_type":
            inner = self.of(entry, depth + 1)[0] if depth < 8 else "..."
            return f"ptr({inner})", size or 8
        if tag == "DW_TAG_array_type":
            inner, inner_size = self.of(entry, depth + 1)
            count = 1
            for child in entry["children"]:
                if "DW_AT_upper_bound" in child["attrs"]:
                    count *= _number(child["attrs"]["DW_AT_upper_bound"]) + 1
                elif "DW_AT_count" in child["attrs"]:
                    count *= _number(child["attrs"]["DW_AT_count"])
            return f"arr({inner},{count})", inner_size * count
        return tag.removeprefix("DW_TAG_"), size


def _merge(ranges):
    merged = []
    for low, high in sorted(ranges):
        if merged and low <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], high)
        else:
            merged.append([low, high])
    return merged


def return_type(path, name):
    """The declared return type of a function in an object with debug info, as ("u16", 2). None if the debug
    info has no such function."""
    units, by_offset = parse_dies(_readelf("--debug-dump=info", path))
    types = _Types(by_offset)
    for unit in units:
        for die in unit["children"]:
            base = die
            ref = die["attrs"].get("DW_AT_abstract_origin") or die["attrs"].get("DW_AT_specification")
            if ref:
                base = by_offset.get(int(ref.strip("<>"), 16), die)
            if die["tag"] == "DW_TAG_subprogram" and base["attrs"].get("DW_AT_name") == name \
                    and {"DW_AT_low_pc", "DW_AT_ranges"} & set(die["attrs"]):
                return types.of(base)
    return None


def extract(program, source, function_names, global_names):
    """Truth for the named functions and globals of one linked program that still has its debug info."""
    table = symbols(program)
    by_name = {}
    for row in table:
        by_name.setdefault(row["name"], []).append(row)
    units, by_offset = parse_dies(_readelf("--debug-dump=info", program))
    ranges = parse_ranges(_readelf("--debug-dump=Ranges", program))
    lines = line_table(_readelf("--debug-dump=decodedline", program), source)
    types = _Types(by_offset)

    def origin(die):
        ref = die["attrs"].get("DW_AT_abstract_origin") or die["attrs"].get("DW_AT_specification")
        return by_offset[int(ref.strip("<>"), 16)] if ref else die

    def die_ranges(die):
        attrs = die["attrs"]
        if "DW_AT_ranges" in attrs:
            return ranges.get(_number(attrs["DW_AT_ranges"]), [])
        if "DW_AT_low_pc" in attrs and "DW_AT_high_pc" in attrs:
            low = _number(attrs["DW_AT_low_pc"])
            return [(low, low + _number(attrs["DW_AT_high_pc"]))]
        return []

    wanted, variables = {}, {}
    for unit in units:
        if unit["attrs"].get("DW_AT_name", "").rsplit("/", 1)[-1] != source:
            continue
        for die in unit["children"]:
            base = origin(die)
            name = base["attrs"].get("DW_AT_name")
            if die["tag"] == "DW_TAG_subprogram" and name in function_names and die_ranges(die):
                wanted[name] = (die, base)
            elif die["tag"] == "DW_TAG_variable" and name in global_names and "DW_AT_declaration" not in die["attrs"]:
                variables[name] = die

    functions = {}
    for name in function_names:
        if name not in wanted:
            raise JudgeError(f"debug info has no code for function {name}")
        die, base = wanted[name]
        own = [r for r in by_name.get(name, []) if r["type"] == "FUNC"]
        if len(own) != 1:
            raise JudgeError(f"{name} has {len(own)} symbols")
        parts = own + [r for r in table if r["name"] == f"{name}.cold" and r["type"] == "FUNC"]
        from_symbols = _merge((r["value"], r["value"] + r["size"]) for r in parts)
        from_debug = _merge(die_ranges(die))
        if from_symbols != from_debug:
            raise JudgeError(f"{name}: symbols say {from_symbols}, debug info says {from_debug}")

        concrete = {}
        inlined, found_variables = set(), []
        stack = list(die["children"])
        while stack:
            child = stack.pop(0)
            child_base = origin(child)
            tag = child["tag"]
            if tag == "DW_TAG_formal_parameter":
                concrete[child_base["offset"]] = child
            elif tag == "DW_TAG_variable" and "DW_AT_name" in child_base["attrs"]:
                kind, size = types.of(child_base)
                found_variables.append({"name": child_base["attrs"]["DW_AT_name"], "type": kind, "size": size,
                                        "has_location": bool({"DW_AT_location", "DW_AT_const_value"} & set(child["attrs"]))})
            elif tag == "DW_TAG_lexical_block":
                stack += child["children"]
            elif tag == "DW_TAG_inlined_subroutine":
                inlined.add(child_base["attrs"].get("DW_AT_name", "?"))
                stack += [c for c in child["children"] if c["tag"] == "DW_TAG_inlined_subroutine"]

        parameters = []
        for child in base["children"]:
            if child["tag"] != "DW_TAG_formal_parameter":
                continue
            actual = concrete.get(child["offset"], child)
            child_base = origin(child)
            kind, size = types.of(child_base)
            parameters.append({"name": child_base["attrs"].get("DW_AT_name"), "type": kind, "size": size,
                               "has_location": bool({"DW_AT_location", "DW_AT_const_value"} & set(actual["attrs"]))})
        inside = [(address, line) for address, line in lines
                  if any(low <= address < high for low, high in from_symbols)]
        functions[name] = {"start": own[0]["value"], "ranges": from_symbols, "parts": sorted(r["name"] for r in parts),
                           "return": types.of(base)[0], "parameters": parameters, "variables": found_variables,
                           "lines": inside, "inlined": sorted(inlined)}

    globals_ = {}
    for name in global_names:
        own = [r for r in by_name.get(name, []) if r["type"] == "OBJECT"]
        if len(own) != 1 or name not in variables:
            raise JudgeError(f"global {name} has {len(own)} symbols or no debug entry")
        kind, size = types.of(origin(variables[name]))
        if size != own[0]["size"]:
            raise JudgeError(f"global {name}: debug info says {size} bytes, the symbol table {own[0]['size']}")
        globals_[name] = {"address": own[0]["value"], "size": size, "type": kind}
    return {"functions": functions, "globals": globals_}
