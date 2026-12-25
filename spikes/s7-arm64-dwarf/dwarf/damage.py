#!/usr/bin/env python3
"""Damage the debug information of test programs and see that the reader survives.

A run is fine when it ends by itself. Crashes (a signal), hangs and sanitizer reports are findings:
each is kept in the output folder and listed."""
import argparse, collections, concurrent.futures, os, pathlib, random, resource, shutil, struct, subprocess, sys

HERE = pathlib.Path(__file__).resolve().parent.parent
OUT = HERE / "out"
FIX = OUT / "fixtures"

# (file to damage, program to open, the .dwp or "", further files the program needs beside it)
SOURCES = [
    ("base-gcc-x86_64-dwarf5-O2/types",) * 2 + ("", ()),
    ("base-gcc-arm64-dwarf4-O2/types",) * 2 + ("", ()),
    ("base-clang-arm64-dwarf5-O2/types",) * 2 + ("", ()),
    ("base-clang-x86_64-dwarf4-O0/types",) * 2 + ("", ()),
    ("base-gcc-x86_64-dwarf5-O2/shapes",) * 2 + ("", ()),
    ("zlib-gcc-x86_64-dwarf5-O2/types",) * 2 + ("", ()),
    ("zstd-clang-x86_64-dwarf5-O2/types",) * 2 + ("", ()),
    ("dwz/a",) * 2 + ("", ()),
    ("split-clang-x86_64-dwarf5-O2/types.dwo", "split-clang-x86_64-dwarf5-O2/types", "", ()),
    ("split-gcc-x86_64-dwarf4-O2/types.dwo", "split-gcc-x86_64-dwarf4-O2/types", "", ()),
    ("split-clang-x86_64-dwarf4-O2/types.dwp", "split-clang-x86_64-dwarf4-O2/types",
     "split-clang-x86_64-dwarf4-O2/types.dwp", ()),
    ("split-gcc-x86_64-dwarf5-O2/types.dwp", "split-gcc-x86_64-dwarf5-O2/types",
     "split-gcc-x86_64-dwarf5-O2/types.dwp", ()),
]


def debug_sections(data):
    shoff = struct.unpack_from("<Q", data, 0x28)[0]
    size, count, names = struct.unpack_from("<HHH", data, 0x3A)
    headers = [struct.unpack_from("<IIQQQQ", data, shoff + i * size) for i in range(count)]
    table = headers[names][4]
    found = []
    for name, _, _, _, offset, length in headers:
        text = data[table + name:data.index(b"\0", table + name)]
        if text.startswith((b".debug_", b".zdebug_")) and length:
            found.append((offset, length))
    return found


def damage(data, seed):
    r = random.Random(seed)
    data = bytearray(data)
    kind = r.choices(["section", "anywhere", "truncate"], [85, 10, 5])[0]
    if kind == "truncate":
        return bytes(data[:r.randrange(len(data))])
    spans = debug_sections(bytes(data)) if kind == "section" else [(0, len(data))]
    for _ in range(r.choice([1, 1, 1, 2, 4, 16])):
        start, length = r.choice(spans)
        at = start + (r.randrange(min(length, 64)) if r.random() < 0.2 else r.randrange(length))
        how = r.randrange(4)
        if how == 0:
            data[at] ^= 1 << r.randrange(8)
        elif how == 1:
            data[at] = r.randrange(256)
        else:
            value = r.choice([0, 0xFF, 0x80, 0x7F]) if how == 2 else 0xFF
            width = r.choice([2, 4, 8])
            data[at:at + width] = bytes([value]) * len(data[at:at + width])
    return bytes(data)


def limits():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def one(job):
    binary, lib, work, source, seed, seconds = job
    damaged_name, program, dwp, _ = source
    folder = work / f"{seed}"
    folder.mkdir(parents=True)
    bad = folder / pathlib.Path(damaged_name).name
    bad.write_bytes(damage((FIX / damaged_name).read_bytes(), seed))
    target = folder / pathlib.Path(program).name
    if damaged_name != program:
        target.symlink_to(FIX / program)
    args = [str(binary), "dump", str(target)] + ([str(bad)] if dwp else [])
    env = dict(os.environ, LD_LIBRARY_PATH=str(lib), ASAN_OPTIONS="detect_leaks=0:abort_on_error=1:hard_rss_limit_mb=3000:allocator_may_return_null=1",
               UBSAN_OPTIONS="halt_on_error=1:abort_on_error=1:print_stacktrace=1")
    try:
        p = subprocess.run(args, capture_output=True, env=env, timeout=seconds, preexec_fn=limits)
    except subprocess.TimeoutExpired:
        return source, seed, "hang", "", folder
    errors = p.stderr.decode("utf-8", "replace")
    if p.returncode < 0 or "ERROR: AddressSanitizer" in errors or "runtime error" in errors or p.returncode not in (0, 1, 2):
        return source, seed, f"crash {p.returncode}", errors, folder
    said = b"\n9 " in p.stdout or p.stdout.startswith(b"9 ")
    shutil.rmtree(folder)
    return source, seed, "reported an error" if said else "read without complaint", "", None


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--binary", type=pathlib.Path, default=OUT / "dw/s7dw")
    a.add_argument("--lib", type=pathlib.Path, default=OUT / "dw/vendor/lib")
    a.add_argument("--cases", type=int, default=500, help="damaged copies of each source")
    a.add_argument("--work", type=pathlib.Path, default=OUT / "damage")
    a.add_argument("--seconds", type=float, default=20)
    args = a.parse_args()
    shutil.rmtree(args.work, ignore_errors=True)
    jobs = [(args.binary.resolve(), args.lib.resolve(), args.work.resolve(), s, i * 100000 + n, args.seconds)
            for i, s in enumerate(SOURCES) for n in range(args.cases)]
    counts, findings = collections.Counter(), []
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        for source, seed, what, errors, folder in pool.map(one, jobs):
            counts[what.split()[0] if what.startswith(("crash", "hang")) else what] += 1
            if folder:
                findings.append((source[0], seed, what, errors, folder))
    print(f"damaged files read: {len(jobs)}", ", ".join(f"{k}: {v}" for k, v in counts.items()))
    for name, seed, what, errors, folder in findings[:40]:
        first = [line for line in errors.split("\n") if "ERROR" in line or "runtime error" in line or line.lstrip().startswith("#")]
        print(f"FINDING {what} seed {seed} ({name}), kept in {folder.relative_to(HERE) if folder.is_relative_to(HERE) else folder}")
        for line in first[:8]:
            print("     ", line.strip()[:220])
    print(f"{len(findings)} findings")
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
