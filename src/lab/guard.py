#!/usr/bin/env python3
"""The runner must not run what could harm it or the machine. Each of these has to come back as "not run".

usage: guard.py PROGRAM
"""
import subprocess
import sys
import tempfile

import cases
from cases import DONE, NOT_RUN, SEGV, STEPS, Result, split_records

REFUSED = [
    ("syscall", "0f05"), ("sysenter", "0f34"), ("int 0x80", "cd80"), ("int 3 in two bytes", "cd03"),
    ("iretq", "48cf"), ("far return", "cb"), ("far jump", "ff2b"), ("far call", "ff1b"), ("hlt", "f4"),
    ("cli", "fa"), ("sti", "fb"), ("in", "e400"), ("out", "e600"), ("insb", "6c"), ("outsb", "6e"),
    ("mov to ds", "8ed8"), ("mov to ss", "8ed0"), ("pop fs", "0fa1"), ("lss", "0fb200"),
    ("wrmsr", "0f30"), ("rdmsr", "0f32"), ("mov to cr3", "0f22d8"), ("invd", "0f08"), ("lgdt", "0f0110"),
    ("wrpkru", "0f01ef"), ("xsetbv", "0f01d1"), ("swapgs", "0f01f8"), ("wrfsbase", "f3480faed0"),
    ("fxrstor", "0fae08"), ("xrstor", "0fae28"), ("ldmxcsr", "0fae10"), ("rdrand is not repeatable", "0fc7f0"),
    ("a write far outside the window", "48890425" "00000070"),
    ("a write into the runner's own code page", "880500000000"),
    ("a push with no stack in the window", None),
]


# Sequences, where only the second instruction is harmful, or becomes so through what the first one did.
SEQUENCES = [
    ("a system call after a nop", ["90", "0f05"], NOT_RUN),
    ("a write far away after its address changed", ["48c1e004", "8800"], NOT_RUN),        # shl rax,4; mov [rax],al
    ("a jump into the middle of an instruction", ["ebff", "c0"], NOT_RUN),
    ("popf, whose flags the runner cannot see ahead", ["90", "9d"], NOT_RUN),
    ("a loop that never ends", ["ebfe", "90"], STEPS),
    ("two nops", ["90", "90"], DONE),
]


def one(code, regs=None, window=0):
    return cases.pack_case(0, bytes.fromhex(code), window, 0, 1, 0, regs or {}, {}, [])


def several(parts):
    codes = [bytes.fromhex(p) for p in parts]
    return cases.pack_case(0, b"".join(codes), 0, cases.OPT_SEQ, 1, 0, {0: 0x510000000}, {}, [],
                           bytes(len(c) for c in codes))


def main():
    packed = [one(code) for _, code in REFUSED if code] + [one("50", {4: 0x500000800})]
    names = [name for name, code in REFUSED if code] + [REFUSED[-1][0]]
    # the runner itself has to work, or everything above would be "not run" for the wrong reason
    inside = {0: cases.WINDOWS[cases.READONLY]}
    stored = one("8800", inside, cases.READONLY)                        # mov [rax], al
    loaded = one("8a00", inside, cases.READONLY)
    controls = [("nop", one("90"), DONE), ("a load from nowhere", one("8a00", {0: 0x1000}), SEGV),
                ("a store into the read-only window", stored, SEGV), ("a load from it", loaded, DONE)]
    packed += [c[1] for c in controls] + [several(parts) for _, parts, _ in SEQUENCES]
    with tempfile.TemporaryFile() as cases_file:       # the runner maps its input, so it wants a file
        cases_file.write(b"".join(packed))
        cases_file.seek(0)
        done = subprocess.run([sys.argv[1]], stdin=cases_file, capture_output=True, timeout=60)
    results = [Result(r) for r in split_records(done.stdout, 4)]
    wrong = []
    if done.returncode or len(results) != len(packed):
        wrong.append("the runner ended with %d after %d of %d" % (done.returncode, len(results), len(packed)))
    for name, r in zip(names, results):
        if r.status != NOT_RUN:
            wrong.append("%s: %s, must be refused" % (name, cases.STATUS[r.status]))
    for (name, _, expected), r in zip(controls, results[len(names):]):
        if r.status != expected:
            wrong.append("%s: %s, expected %s" % (name, cases.STATUS[r.status], cases.STATUS[expected]))
    for (name, _, expected), r in zip(SEQUENCES, results[len(names) + len(controls):]):
        if r.status != expected:
            wrong.append("%s: %s, expected %s" % (name, cases.STATUS[r.status], cases.STATUS[expected]))
    for line in wrong:
        print("guard: " + line)
    print("guard: %d harmful instructions, %d refused; %d sequences" % (
        len(names), sum(r.status == NOT_RUN for r in results[:len(names)]), len(SEQUENCES)))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
