#!/usr/bin/env python3
"""Print the files that are made from the decoder library's headers, as {name: text}.

usage: generate.py ZYCORE ZYDIS

ops.txt lists our operation names. The line number is our id, so an id keeps its meaning when the library renumbers its
own: names are only ever added at the end. A mnemonic of the library that is missing from ops.txt stops the build.
"""
import json
import pathlib
import re
import sys

here = pathlib.Path(__file__).resolve().parent
header = pathlib.Path(sys.argv[2]) / "include" / "Zydis" / "Generated" / "EnumMnemonic.h"
names = [n for n in re.findall(r"^\s*ZYDIS_MNEMONIC_([A-Z0-9_]+),", header.read_text(), re.M) if n != "INVALID"]
known = (here / "ops.txt").read_text().split()
if len(set(known)) != len(known):
    sys.exit("ops.txt holds a name twice")
ids = {name: i for i, name in enumerate(known, 1)}
missing = [n.lower() for n in names if n.lower() not in ids]
if missing:
    sys.exit(f"not in ops.txt, append them: {' '.join(missing)}")
table = ["static const uint16_t zx_opmap[ZYDIS_MNEMONIC_MAX_VALUE + 1] = {",
         *[f"    [ZYDIS_MNEMONIC_{n}] = {ids[n.lower()]}," for n in names], "};",
         # Names of our own: the library says ret, call and jmp for the far forms too.
         *[f"#define ZX_OP_{n.upper()} {ids[n]}" for n in ("retf", "callf", "jmpf")]]
constants = [f"pub const {n.upper()}: u16 = {i}" for n, i in ids.items()]
lookup = [f"const NAMES: [str; {len(known) + 1}] = [", '    "",', *[f'    "{n}",' for n in known], "]", "",
          "/// The decoder library's name of an operation, or nothing for a number that is none.",
          "pub fn name(op: u16) -> str {",
          f"    if op.to_u64() > {len(known)} {{ NAMES[0].clone() }} else {{ NAMES[op.to_u64()].clone() }}", "}"]
print(json.dumps({"opmap.inc": "\n".join(table) + "\n", "ops.blood":
                  "/// The operations by name, as in Insn.op. Made by generate.py from ops.txt.\nnamespace x86.op\n\n"
                  + "\n".join(constants) + "\n\n" + "\n".join(lookup) + "\n"}))
