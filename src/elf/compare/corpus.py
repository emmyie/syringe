#!/usr/bin/env python3
"""Build small programs with GCC and Clang in every form the loader has to read, and compare.

usage: corpus.py --work DIR

Each program is compared with the other readers (see compare.py). Then its section headers are removed, and it
must load to the same memory, imports, relocations and function starts as before.
"""
import argparse
import pathlib
import struct
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import compare
import readers
import tool

PROGRAM = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
__thread int per_thread = 7;
static __thread long own_per_thread[4];
int shared_counter = 5;
static const char *const names[] = { "one", "two", "three" };
int (*through)(const char *) = puts;
void *table[] = { (void *)strlen, (void *)&shared_counter, (void *)names };
int big_zeroed[100000];
int *into_zeroed = &big_zeroed[99999];
static int fast(int x) { return x + 1; }
static int (*choose(void))(int) { return fast; }
int chosen(int) __attribute__((ifunc("choose")));
__attribute__((constructor)) static void before(void) { through("start"); }
__attribute__((destructor)) static void after(void) { puts("end"); }
__attribute__((noinline)) int twice(int x) { return 2 * x; }
__attribute__((noinline)) int tail(const char *s) { return puts(s); }
int main(int argc, char **argv) {
    fprintf(stderr, "%d %s\n", optind, names[argc % 3]);
    own_per_thread[argc % 4] = per_thread;
    char *s = strdup(argv[0]);
    printf("%d %d %zu %d\n", chosen(argc), twice(shared_counter), strlen(s), *into_zeroed);
    free(s);
    return tail(environ[0]) < 0 ? 1 : (int)own_per_thread[0];
}
"""

LIBRARY = r"""
#include <stdio.h>
#include <string.h>
__thread int lib_thread = 3;
int lib_value = 9;
int *lib_pointer = &lib_value;
static int hidden_value;
int *hidden_pointer = &hidden_value;
int exported(const char *s) { return puts(s) + lib_thread; }
int calls_own(const char *s) { return exported(s) + (int)strlen(s); }
__asm__(".symver old_way, way@VERS_1");
__asm__(".symver new_way, way@@VERS_2");
int old_way(void) { return 1; }
int new_way(void) { return 2; }
"""

VERSION_SCRIPT = "VERS_1 { global: exported; calls_own; lib_*; hidden_pointer; way; local: *; };\nVERS_2 {} VERS_1;\n"

PROGRAM_FORMS = {
    "pie": [],
    "pie-O0": ["-O0"],
    "no-pie": ["-no-pie", "-fno-pie"],
    "static": ["-static"],
    "static-pie": ["-static-pie", "-fPIE"],
    "now": ["-Wl,-z,now"],
    "lazy": ["-Wl,-z,lazy"],
    "ibt": ["-fcf-protection=full", "-Wl,-z,ibtplt"],
    "ibt-now": ["-fcf-protection=full", "-Wl,-z,ibtplt", "-Wl,-z,now"],
    "no-plt": ["-fno-plt"],
    "relr": ["-Wl,-z,pack-relative-relocs"],
    "sysv-hash": ["-Wl,--hash-style=sysv"],
    "no-relro": ["-Wl,-z,norelro"],
    "stripped": ["-s"],
    "stripped-no-pie": ["-s", "-no-pie", "-fno-pie"],
    "exports": ["-rdynamic"],
}
LIBRARY_FORMS = {
    "so": [], "so-now": ["-Wl,-z,now"], "so-ibt": ["-fcf-protection=full", "-Wl,-z,ibtplt"], "so-stripped": ["-s"],
    "so-relr": ["-Wl,-z,pack-relative-relocs"],
}


def compilers():
    clang = str(readers.LLVM / "clang")
    return {
        "gcc": ["gcc"],
        "clang": [clang],
        "lld": [clang, "-fuse-ld=lld", f"-B{readers.LLVM}"],
    }


def build(work):
    """[path] of everything that could be built. A form a compiler cannot make is reported."""
    (work / "program.c").write_text("#define _GNU_SOURCE\n" + PROGRAM)
    (work / "library.c").write_text(LIBRARY)
    (work / "versions.map").write_text(VERSION_SCRIPT)
    built, failed = [], []
    for name, cc in compilers().items():
        forms = [(f, "program.c", flags) for f, flags in PROGRAM_FORMS.items()]
        forms += [(f, "library.c",
                   ["-shared", "-fPIC", f"-Wl,--version-script={work / 'versions.map'}", *flags])
                  for f, flags in LIBRARY_FORMS.items()]
        for form, source, flags in forms:
            out = work / f"{name}-{form}"
            done = subprocess.run([*cc, "-O2", *flags, str(work / source), "-o", str(out)], capture_output=True,
                                  text=True, env=readers.ENV)
            if done.returncode:
                failed.append((f"{name}-{form}", done.stderr.strip().splitlines()[-3:]))
            else:
                built.append(out)
    return built, failed


def without_sections(path):
    """A copy of the file with no section table: the header says there is none, and the table is cut off."""
    data = bytearray(path.read_bytes())
    table = struct.unpack_from("<Q", data, 40)[0]
    struct.pack_into("<Q", data, 40, 0)
    struct.pack_into("<HHH", data, 58, 0, 0, 0)
    out = path.with_name(path.name + ".bare")
    out.write_bytes(data[:table])
    return out


def same_without_sections(dumper, path):
    """Differences between a file and its copy without section headers."""
    copy = without_sections(path)
    full, bare = compare.load(dumper, path), compare.load(dumper, copy)
    if bare["bad"]:
        return [("without sections: refused", bare["bad"])]
    elf = readers.Elf(path)
    out = []
    # A static program at a fixed address has no dynamic segment: only the section table says where its few
    # relocations are.
    static = not elf.has_dynamic
    # The first segment holds the file header, which is what was changed: its hash cannot agree.
    for image in (full, bare):
        image["segments"] = [s[:-1] if n == 0 else s for n, s in enumerate(image["segments"])]
    searchable = any(h[0] == "GNU_EH_FRAME" for h in elf.headers)
    for key in ("entry", "movable", "starts", "pieces", "imports", "segments", "relocations"):
        if static and key in ("segments", "relocations"):
            continue
        if static and key == "starts":
            # Without the search table the unwind tables are found by their section only.
            if not bare[key] <= full[key] or (searchable and not bare[key]):
                out.append(("without sections: function starts differ", (full[key] - bare[key], bare[key] - full[key])))
            continue
        if static and key == "pieces":
            if not bare[key] <= full[key]:
                out.append(("without sections: pieces differ", bare[key] - full[key]))
            continue
        if full[key] != bare[key]:
            out.append((f"without sections: {key} differ", (str(full[key])[:200], str(bare[key])[:200])))
    dynamic = {(s["value"], s["name"]) for s in elf.dynsym.values() if elf.defined(s)}
    have = {(a, n.split("@")[0]) for a, n in bare["symbols"]}
    for missing in sorted(dynamic - have):
        out.append(("without sections: exported symbol missing", missing))
    for extra in sorted(set(bare["symbols"]) - set(full["symbols"])):
        out.append(("without sections: symbol only then", extra))
    return out


def main():
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("--work", required=True)
    work = pathlib.Path(options.parse_args().work).resolve()
    (work / "corpus").mkdir(parents=True, exist_ok=True)
    built, failed = build(work / "corpus")
    for name, why in failed:
        print(f"could not build {name}: {why}")
    dumper = tool.build("elfdump", work)
    results = []
    for path in built:
        _, differences, notes = compare.check(dumper, path)
        differences += same_without_sections(dumper, path)
        results.append((path, differences, notes))
    print(f"built {len(built)} of {len(built) + len(failed)} forms")
    return 1 if compare.report(results) or failed else 0


if __name__ == "__main__":
    sys.exit(main())
