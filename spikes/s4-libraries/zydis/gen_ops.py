#!/usr/bin/env python3
"""Map Zydis mnemonic numbers to our own operation ids.

usage: gen_ops.py EnumMnemonic.h ops.txt opmap.inc
Our id is the line number of the name in ops.txt. That file is only ever appended to,
so an id keeps its meaning when the decoder library is upgraded. A mnemonic that is
missing from ops.txt stops the build.
"""
import pathlib
import re
import sys

header, ops_path, out = map(pathlib.Path, sys.argv[1:])
names = re.findall(r"^\s*ZYDIS_MNEMONIC_([A-Z0-9_]+),", header.read_text(), re.M)
ops = ops_path.read_text().split()
if len(set(ops)) != len(ops):
    sys.exit("gen_ops: ops.txt holds a name twice")
ids = {name: i for i, name in enumerate(ops, 1)}
missing = [n for n in names if n != "INVALID" and n.lower() not in ids]
if missing:
    sys.exit(f"gen_ops: not in ops.txt, append them: {' '.join(m.lower() for m in missing)}")
lines = ["static const uint16_t zx_opmap[ZYDIS_MNEMONIC_MAX_VALUE + 1] = {"]
lines += [f"    [ZYDIS_MNEMONIC_{n}] = {ids[n.lower()]}," for n in names if n != "INVALID"]
lines += ["};", f"static const char *const zx_names[{len(ops) + 1}] = {{", '    "",']
lines += [f'    "{n}",' for n in ops]
lines += ["};"]
out.write_text("\n".join(lines) + "\n")
