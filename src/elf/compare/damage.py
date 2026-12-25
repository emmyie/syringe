#!/usr/bin/env python3
"""Damage ELF files at random and load each copy, all in one process.

usage: damage.py --work DIR [--variants N] [--seed S] FILE...

N copies are made of each file. A trap ends the process, which shows as a failure here; so does a hang (there is
a time limit) and running out of the 2 GB that the process may have.
"""
import argparse
import os
import pathlib
import re
import resource
import shutil
import subprocess
import sys
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import tool

# Sections whose bytes the loader reads as numbers.
TELLING = (".interp", ".dynamic", ".dynsym", ".dynstr", ".gnu.hash", ".hash", ".gnu.version", ".gnu.version_r",
           ".gnu.version_d", ".rela.dyn", ".rela.plt", ".relr.dyn", ".plt", ".plt.sec", ".plt.got", ".eh_frame",
           ".eh_frame_hdr", ".symtab", ".shstrtab")


def regions(path):
    """[(start, length)] in the file: the headers and the tables."""
    data = path.read_bytes()
    out = [(0, 64)]
    head = subprocess.run(["readelf", "-hW", str(path)], capture_output=True, text=True).stdout
    number = lambda name: int(re.search(name + r":\s+(\d+)", head).group(1))
    start = number("Start of program headers")
    out.append((start, 56 * number("Number of program headers")))
    start, count = number("Start of section headers"), number("Number of section headers")
    out.append((start, 64 * count))
    for line in subprocess.run(["readelf", "-SW", str(path)], capture_output=True, text=True).stdout.splitlines():
        m = re.match(r"^\s*\[\s*\d+\] (\S+)\s+\S+\s+[0-9a-f]{16} ([0-9a-f]+) ([0-9a-f]+)", line)
        if m and m.group(1) in TELLING:
            out.append((int(m.group(2), 16), int(m.group(3), 16)))
    return [(a, n) for a, n in out if n and a < len(data)]


def main():
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("--work", required=True)
    options.add_argument("--variants", type=int, default=25000)
    options.add_argument("--seed", type=int, default=1)
    options.add_argument("--timeout", type=int, default=1800)
    options.add_argument("files", nargs="+")
    a = options.parse_args()
    work = pathlib.Path(a.work).resolve()
    (work / "damage-files").mkdir(parents=True, exist_ok=True)
    program = tool.build("damage", work)
    copies = []
    for n, file in enumerate(a.files):
        copy = work / "damage-files" / f"{n}-{pathlib.Path(file).name}"
        shutil.copyfile(file, copy)
        pathlib.Path(str(copy) + ".regions").write_text("".join(f"{s} {c}\n" for s, c in regions(copy)))
        copies.append(copy)
    limit = lambda: resource.setrlimit(resource.RLIMIT_AS, (2 << 30, 2 << 30))
    child = subprocess.Popen([str(program), str(a.variants), str(a.seed), *map(str, copies)], preexec_fn=limit)
    hung = threading.Timer(a.timeout, child.kill)
    hung.start()
    _, status, usage = os.wait4(child.pid, 0)
    hung.cancel()
    code = os.waitstatus_to_exitcode(status)
    print(f"exit status {code}, largest memory {usage.ru_maxrss // 1024} MB")
    return 1 if code else 0


if __name__ == "__main__":
    sys.exit(main())
