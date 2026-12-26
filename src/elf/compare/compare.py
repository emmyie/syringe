#!/usr/bin/env python3
"""Load ELF files with the loader and compare what it says with what the other readers say.

usage: compare.py --work DIR [FILE or FOLDER...]      without files: every ELF program in /usr/bin

DIR is a folder for the built tool. Prints every difference, grouped by kind, and exits with 1 if there is any.
"""
import argparse
import collections
import concurrent.futures
import os
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import readers
import tool


def fnv(data):
    h = 0xcbf29ce484222325
    for b in data:
        h = ((h ^ b) * 0x100000001b3) & 0xffffffffffffffff
    return h


def load(dumper, path):
    """The image as the tool prints it."""
    done = subprocess.run([str(dumper), str(path)], capture_output=True, timeout=120)
    if done.returncode:
        raise RuntimeError(f"elfdump ended with {done.returncode}: {done.stderr.decode(errors='replace')}")
    image = dict(bad=None, segments=[], sections=set(), symbols={}, imports=[], relocations={}, starts=set(),
                 pieces=set(), notes=[], entry=None, movable=False)
    for line in done.stdout.decode("utf-8", "replace").split("\n"):
        f = line.split("\t")
        if f[0] == "BAD":
            image["bad"] = f[1]
        elif f[0] == "H":
            image["movable"], image["entry"] = f[1] == "1", None if f[2] == "-" else int(f[2], 16)
        elif f[0] == "G":
            image["segments"].append((int(f[1], 16), int(f[2], 16), f[4] == "1", f[5] == "1", f[6] == "1",
                                      f[7] == "1", int(f[3], 16), int(f[8], 16)))
        elif f[0] == "S":
            image["sections"].add((f[1], int(f[2], 16), int(f[3], 16), f[4] == "1", f[5] == "1", f[6] == "1"))
        elif f[0] == "Y":
            image["symbols"][(int(f[1], 16), f[5])] = (int(f[2], 16), f[3], f[4] == "1")
        elif f[0] == "I":
            image["imports"].append(dict(key=(f[6], f[4]), kind=f[2], slot=None if f[3] == "-" else int(f[3], 16),
                                         stubs={int(a, 16) for a in f[5].split(",") if a}, weak=f[7] == "1"))
        elif f[0] == "R":
            value = (f[4], int(f[5], 16)) if f[4] == "inside" else (f[4], int(f[5]), int(f[6]))
            image["relocations"][int(f[1], 16)] = (int(f[2]), int(f[3], 16), value)
        elif f[0] == "F":
            image["starts"].add(int(f[1], 16))
        elif f[0] == "P":
            image["pieces"].add(int(f[1], 16))
        elif f[0] == "N":
            image["notes"].append(f[1])
    for at, (width, held, value) in image["relocations"].items():
        if value[0] == "import":
            image["relocations"][at] = (width, held, ("import", image["imports"][value[1]]["key"], value[2]))
        elif value[0] == "other":
            image["relocations"][at] = (width, held, ("other", value[1]))
    return image


def sets(kind, ours, theirs, out):
    for x in sorted(ours - theirs, key=repr)[:5000]:
        out.append((f"{kind}: only ours", x))
    for x in sorted(theirs - ours, key=repr)[:5000]:
        out.append((f"{kind}: missing", x))


def maps(kind, ours, theirs, out):
    sets(kind, set(ours), set(theirs), out)
    for key in sorted(set(ours) & set(theirs), key=repr):
        if ours[key] != theirs[key]:
            out.append((f"{kind}: differs", (key, "ours", ours[key], "theirs", theirs[key])))


def compare(image, elf):
    out = []
    if image["movable"] != elf.movable:
        out.append(("movable", image["movable"]))
    entry = elf.entry if elf.entry and elf.executable(elf.entry) else None
    if image["entry"] != entry:
        out.append(("entry", (image["entry"], entry)))
    relocations = elf.image_relocations()
    maps("relocation", image["relocations"], relocations, out)
    theirs = []
    for (start, size, r, w, x, settled, offset, have), mine in zip(elf.segments(), image["segments"] + [None] * 99):
        data = bytearray(elf.data[offset:offset + have])
        if mine:
            data += bytes(max(0, mine[6] - len(data)))
        for at, (width, _, _) in relocations.items():
            for i in range(at - start, at - start + width):
                if 0 <= i < len(data):
                    data[i] = 0
        length = mine[6] if mine and mine[6] >= have else have
        theirs.append((start, size, r, w, x, settled, length, fnv(data)))
    if image["segments"] != theirs:
        out.append(("segments", (image["segments"], theirs)))
    sets("section", image["sections"], elf.image_sections(), out)
    maps("symbol", image["symbols"], elf.image_symbols(), out)
    names = {(a, n.split("@")[0]) for a, n in image["symbols"]}
    for missing in sorted(elf.nm_symbols() - names):
        out.append(("symbol that nm lists: missing", missing))
    imports = {i["key"]: i for i in image["imports"]}
    if len(imports) != len(image["imports"]):
        out.append(("import listed twice", None))
    maps("import", {k: i["kind"] for k, i in imports.items()}, elf.imports(), out)
    maps("import that may be missing", {k: i["weak"] for k, i in imports.items()}, elf.weak_imports(), out)
    for name in sorted(elf.llvm_imports() - {k[0] for k in imports}):
        out.append(("import that llvm-readelf lists: missing", name))
    maps("slot", {k: i["slot"] for k, i in imports.items() if i["slot"] is not None}, elf.slots(), out)
    maps("stubs", {k: i["stubs"] for k, i in imports.items() if i["stubs"]}, elf.stubs(), out)
    starts, pieces = elf.starts()
    sets("function start", image["starts"], starts, out)
    sets("piece", image["pieces"], pieces, out)
    return out


def check(dumper, path):
    try:
        image = load(dumper, path)
        if image["bad"]:
            return path, [("refused", image["bad"])], []
        return path, compare(image, readers.Elf(path)), image["notes"]
    except Exception as e:  # A file that breaks the comparison is reported, not skipped.
        return path, [("the comparison failed", repr(e))], []


def programs(paths):
    seen = set()
    for given in paths:
        p = pathlib.Path(given)
        for file in sorted(p.iterdir()) if p.is_dir() else [p]:
            real = file.resolve()
            if real in seen or not real.is_file() or not os.access(real, os.R_OK):
                continue
            with open(real, "rb") as f:
                if f.read(4) != b"\x7fELF":
                    continue
            seen.add(real)
            yield real


def report(results, examples=4):
    """Print what differs. Returns the number of differences."""
    kinds, notes, total, files = collections.defaultdict(list), collections.Counter(), 0, 0
    for path, differences, said in results:
        files += 1
        notes.update(said)
        for kind, what in differences:
            kinds[kind].append((path, what))
    for kind, found in sorted(kinds.items()):
        total += len(found)
        print(f"== {kind}: {len(found)} in {len({p for p, _ in found})} files")
        shown = set()
        for path, what in found:
            if len(shown) == examples:
                break
            if path not in shown:
                shown.add(path)
                print(f"   {path}: {str(what)[:300]}")
    for note, count in notes.most_common():
        print(f"note in {count} files: {note}")
    print(f"{files} files, {total} differences")
    return total


def main():
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("--work", required=True)
    options.add_argument("--jobs", type=int, default=2)
    options.add_argument("--examples", type=int, default=4)
    options.add_argument("files", nargs="*", default=["/usr/bin"])
    a = options.parse_args()
    dumper = tool.build("elfdump", a.work)
    with concurrent.futures.ProcessPoolExecutor(a.jobs) as pool:
        files = list(programs(a.files))
        return 1 if report(pool.map(check, [dumper] * len(files), files), a.examples) else 0


if __name__ == "__main__":
    sys.exit(main())
