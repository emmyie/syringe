#!/usr/bin/env python3
"""Take the truth about an unstripped x86-64 ELF program. Runs inside the tool image.

Usage: truth.py PROGRAM.debug OUT.json

Sources: the symbol table and DWARF for functions (read with pyelftools), binutils objdump for
instruction boundaries. Neither shares code with Ghidra.
"""
import json, re, subprocess, sys

from elftools.elf.elffile import ELFFile

# What compilers and linkers put between functions.
PADDING = re.compile(r"^(data16 |cs |ds )*(nop|int3|xchg\s+%ax,%ax)")
COLD = re.compile(r"\.cold(\.\d+)?$")


def disassemble(path):
    """{address: mnemonic text} for .text, as objdump sees it with all symbols present."""
    r = subprocess.run(["objdump", "-d", "-j", ".text", "--no-show-raw-insn", path],
                       capture_output=True, text=True, check=True)
    found = {}
    for line in r.stdout.splitlines():
        m = re.match(r"^\s*([0-9a-f]+):\t(.*)$", line)
        if m:
            found[int(m.group(1), 16)] = m.group(2).strip()
    return found


class Dwarf:
    """Function entries and prototypes."""

    def __init__(self, elf):
        self.structs, self.functions = {}, []
        if not elf.has_dwarf_info():
            return
        for unit in elf.get_dwarf_info().iter_CUs():
            for die in unit.iter_DIEs():
                if die.tag == "DW_TAG_subprogram" and "DW_AT_low_pc" in die.attributes:
                    self.functions.append(self.prototype(die))

    def attribute(self, die, name):
        """An attribute, also when it is on the declaration or the abstract copy."""
        for _ in range(4):
            if name in die.attributes:
                return die, die.attributes[name]
            for link in ("DW_AT_abstract_origin", "DW_AT_specification"):
                if link in die.attributes:
                    die = die.get_DIE_from_attribute(link)
                    break
            else:
                break
        return die, None

    def type_of(self, die, depth=0):
        owner, a = self.attribute(die, "DW_AT_type")
        if a is None:
            return "void"
        return self.type(owner.get_DIE_from_attribute("DW_AT_type"), depth + 1)

    def type(self, die, depth):
        tag = die.tag
        if depth > 40:  # no real chain of typedefs and pointers is this long
            sys.exit(f"truth: type chain too deep at DWARF offset {die.offset:#x}")
        if tag in ("DW_TAG_typedef", "DW_TAG_const_type", "DW_TAG_volatile_type",
                   "DW_TAG_restrict_type", "DW_TAG_atomic_type"):
            return self.type_of(die, depth)
        if tag == "DW_TAG_pointer_type":
            return "ptr:" + self.type_of(die, depth)
        if tag == "DW_TAG_base_type":
            size = die.attributes["DW_AT_byte_size"].value
            enc = die.attributes["DW_AT_encoding"].value
            if enc == 2:
                return "bool"
            if enc == 4:
                return {4: "f32", 8: "f64"}.get(size, "f80")
            if enc in (6, 8) and die.attributes["DW_AT_name"].value == b"char":
                return "char"
            return ("i" if enc in (5, 6) else "u") + str(size * 8)
        if tag == "DW_TAG_enumeration_type":
            return "i" + str(die.attributes["DW_AT_byte_size"].value * 8)
        if tag == "DW_TAG_array_type":
            count = 0
            for child in die.iter_children():
                if "DW_AT_upper_bound" in child.attributes and isinstance(child.attributes["DW_AT_upper_bound"].value, int):
                    count = child.attributes["DW_AT_upper_bound"].value + 1
                elif "DW_AT_count" in child.attributes:
                    count = child.attributes["DW_AT_count"].value
            return f"array:{count}:{self.type_of(die, depth)}"
        if tag in ("DW_TAG_structure_type", "DW_TAG_union_type"):
            return self.struct(die)
        return "void"  # a function type, behind a pointer

    def struct(self, die):
        name = f"s{die.offset:x}"
        if "DW_AT_byte_size" not in die.attributes:
            return "void"
        if name not in self.structs:
            s = {"size": die.attributes["DW_AT_byte_size"].value,
                 "union": die.tag == "DW_TAG_union_type", "fields": []}
            self.structs[name] = s
            for child in die.iter_children():
                if child.tag != "DW_TAG_member" or "DW_AT_bit_size" in child.attributes:
                    continue  # bit fields are left undefined
                at = child.attributes.get("DW_AT_data_member_location")
                t = self.type_of(child)  # a struct is entered once, so depth starts again
                if t != "void":
                    s["fields"].append({"offset": at.value if at else 0, "type": t})
        return "struct:" + name

    def prototype(self, die):
        params, variadic = [], False
        owner = die
        # A cloned or out-of-line copy takes its parameter list from the original.
        if "DW_AT_abstract_origin" in die.attributes:
            owner = die.get_DIE_from_attribute("DW_AT_abstract_origin")
        for child in owner.iter_children():
            if child.tag == "DW_TAG_formal_parameter":
                params.append(self.type_of(child))
            elif child.tag == "DW_TAG_unspecified_parameters":
                variadic = True
        _, name = self.attribute(die, "DW_AT_name")
        _, noreturn = self.attribute(die, "DW_AT_noreturn")
        return {"address": die.attributes["DW_AT_low_pc"].value,
                "name": name.value.decode() if name else "", "return": self.type_of(die),
                "params": params, "variadic": variadic, "noreturn": noreturn is not None}


def main(path, out):
    code = disassemble(path)
    with open(path, "rb") as f:
        elf = ELFFile(f)
        text = elf.get_section_by_name(".text")
        lo, hi = text["sh_addr"], text["sh_addr"] + text["sh_size"]
        symbols = {}
        for s in elf.get_section_by_name(".symtab").iter_symbols():
            if s["st_info"]["type"] == "STT_FUNC" and lo <= s["st_value"] < hi:
                old = symbols.get(s["st_value"])
                if old is None or s["st_size"] > old[1]:
                    symbols[s["st_value"]] = (s.name, s["st_size"])
        dwarf = Dwarf(elf)

    order = sorted(symbols)
    addresses = sorted(code)
    functions, inside = [], set()
    for i, start in enumerate(order):
        name, size = symbols[start]
        end = start + size
        if not size:  # hand-written start-up code: up to the next function, without padding
            end = order[i + 1] if i + 1 < len(order) else hi
        body = [a for a in addresses if start <= a < end]
        if not size:
            while body and PADDING.match(code[body[-1]]):
                body.pop()
        inside.update(body)
        functions.append({"start": start, "end": end, "name": name, "cold": bool(COLD.search(name))})

    protos = {p["address"]: p for p in dwarf.functions if lo <= p["address"] < hi}
    # DWARF must not know a function that the symbol table does not.
    missing = sorted(set(protos) - set(symbols))
    if missing:
        sys.exit(f"truth: DWARF has functions without a symbol: {missing[:5]}")

    outside = [a for a in addresses if a not in inside]
    unexplained = [a for a in outside if not PADDING.match(code[a])]
    if unexplained:
        sys.exit(f"truth: {len(unexplained)} instructions in .text belong to no function, "
                 f"first at {unexplained[0]:#x}: {code[unexplained[0]]}")
    with open(out, "w") as f:
        json.dump({"text": [lo, hi], "functions": functions, "instructions": sorted(inside),
                   "nops": sorted(a for a in inside if PADDING.match(code[a])),
                   "padding": outside, "dwarf_functions": len(protos),
                   "prototypes": {"structs": dwarf.structs, "functions": list(protos.values())}}, f)


main(*sys.argv[1:])
