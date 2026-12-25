#!/usr/bin/env python3
"""Plant faults and demand that each one is caught, for the reason given.

usage: faults.py HERE DEPS WORKDIR PACKAGES [--quick]
Each fault is an exact text replacement in a copy of a package. A replacement whose
text is not found is an error, so a fault cannot silently stop being planted.
--quick plants only the faults whose names are in QUICK.
"""
import pathlib
import subprocess
import sys
import time

here, deps, work, packages = (pathlib.Path(p).resolve() for p in sys.argv[1:5])


def run(args, **kw):
    done = subprocess.run([str(a) for a in args], capture_output=True, text=True,
                          errors="replace", timeout=600, **kw)
    return done.returncode, done.stdout + done.stderr


def zx_known(exe, _):
    return run([exe, "known", here / "zydis/known.txt"])


def zx_fields(exe, _):
    return run([exe, "fields"])


def zx_compare(exe, box):
    return run([sys.executable, "-I", here / "objdump_compare.py", exe, box, "/usr/bin/bash"])


def sx_basic(exe, box):
    (box / "db").mkdir()
    return run([exe, "basic", box / "db"])


def sx_halfway(exe, box):
    return run([sys.executable, "-I", here / "kill.py", exe, box / "kill", 0, 1, "--halfway-only"])


# name, package, build flags, [(file, old, new)], test (None: the build must fail), evidence
FAULTS = [
    ("C shim struct in the wrong field order", "zydis", [],
     [("zx.h", "uint32_t flags_read, flags_written,", "uint32_t flags_written, flags_read,")],
     None, "zx_insn.flags_read"),
    ("Blood struct in the wrong field order", "zydis", [],
     [("record.blood", "    flags_read: u32\n    flags_written: u32\n",
       "    flags_written: u32\n    flags_read: u32\n")],
     zx_fields, "C->Blood field"),
    ("Blood struct of the wrong size", "sqlite", [],
     [("db.blood", "    reserved: u16\n", "    reserved: u32\n")],
     None, "assertion_failed"),
    ("binding with a wrong parameter type (address declared u32)", "zydis", [],
     [("record.blood", "fn decode(mode: u32, code: [u8], address: u64,",
       "fn decode(mode: u32, code: [u8], address: u32,"),
      # the callers follow the declaration, as their author would have written them
      ("main.blood", "code[at..code.len()], address + at, mut r)",
       "code[at..code.len()], (address + at).to_u32(), mut r)"),
      ("main.blood", "code, 0x1000, mut r)", "code, 0x1000u32, mut r)"),
      ("main.blood", "code, high, mut far)", "code, high.to_u32(), mut far)"),
      ("main.blood", "code, 0x7fff_ffff_f000, mut r)", "code, 0xffff_f000u32, mut r)"),
      ("main.blood", "short, 0x1000, mut r)", "short, 0x1000u32, mut r)"),
      ("main.blood", "t.bytes[off..t.bytes.len()], address, mut r)",
       "t.bytes[off..t.bytes.len()], address.to_u32(), mut r)")],
     zx_known, "high address kept: false"),
    ("C returns a narrower integer than the binding says", "sqlite", [],
     [("sx.h", "int64_t sx_column_int(", "int32_t sx_column_int("),
      ("sx.c", "int64_t sx_column_int(", "int32_t sx_column_int(")],
     sx_basic, "WRONG: number"),
    ("wrong instruction length", "zydis", [],
     [("zx.c", "out->length = in.length;", "out->length = in.length > 7 ? 7 : in.length;")],
     zx_compare, "UNEXPLAINED"),
    ("shim writes past the caller's buffer (ASan)", "sqlite", ["--asan"],
     [("sx.c", "memcpy(out, data, n < cap ? n : cap);", "memcpy(out, data, n);")],
     sx_basic, "AddressSanitizer"),
    ("shim keeps a pointer into Blood memory (ASan)", "sqlite", ["--asan"],
     [("sx.c", "data, len, SQLITE_TRANSIENT));", "data, len, SQLITE_STATIC));")],
     sx_basic, "heap-use-after-free"),
    ("signed overflow in the shim (UBSan)", "zydis", ["--ubsan"],
     [("zx.c", "out->length = in.length;",
       "volatile int big = 0x7fffffff; big = big + in.length; out->length = in.length;")],
     zx_known, "signed integer overflow"),
    ("defensive mode left off", "sqlite", [],
     [("sx.c", "SQLITE_DBCONFIG_DEFENSIVE, 1, NULL", "SQLITE_DBCONFIG_DEFENSIVE, 0, NULL")],
     sx_basic, "WRONG: defensive is on"),
    ("commits are not transactions", "sqlite", [],
     [("main.blood", 'exec(db, "BEGIN IMMEDIATE") != 0', 'exec(db, "SELECT 1") != 0'),
      ("main.blood", 'exec(db, "COMMIT") == 0\n}', 'exec(db, "SELECT 1") == 0\n}')],
     sx_halfway, "good=false"),
]


QUICK = {
    "C shim struct in the wrong field order",
    "Blood struct in the wrong field order",
    "binding with a wrong parameter type (address declared u32)",
    "C returns a narrower integer than the binding says",
    "wrong instruction length",
}


def main():
    faults = [f for f in FAULTS if "--quick" not in sys.argv or f[0] in QUICK]
    if "--quick" in sys.argv and len(faults) != len(QUICK):
        sys.exit("faults: a name in QUICK matches no fault")
    caught = 0
    for n, (name, package, flags, edits, test, evidence) in enumerate(faults):
        started = time.monotonic()
        box = work / f"fault{n}"
        pkg = packages / {"zydis": "zx", "sqlite": "sx"}[package]
        box.mkdir(parents=True)
        code, out = run(["sh", here / "assemble.sh", package, pkg, deps])
        if code:
            sys.exit(out)
        for file, old, new in edits:
            text = (pkg / file).read_text()
            if text.count(old) != 1:
                sys.exit(f"faults: '{name}': {file} holds {old!r} {text.count(old)} times, not once")
            (pkg / file).write_text(text.replace(old, new))
        exe = box / "exe"
        code, out = run(["blood", "build", "--release", *flags, "-o", exe], cwd=pkg)
        if test is None:
            ok = code != 0 and evidence in out
        elif code != 0:
            ok = False  # it had to build, and be caught by running it
        else:
            code, out = test(exe, box)
            ok = code != 0 and evidence in out
        caught += ok
        how = "at build time" if test is None else "when run"
        print(f"fault {'caught ' + how if ok else 'NOT CAUGHT'}: {name} ({time.monotonic() - started:.1f}s)", flush=True)
        if not ok:
            print(out[-3000:])
    print(f"faults: planted={len(faults)} caught={caught}")
    return 0 if caught == len(faults) else 1


if __name__ == "__main__":
    sys.exit(main())
