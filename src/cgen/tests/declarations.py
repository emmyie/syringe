#!/usr/bin/env python3
"""What compilers conclude from a declaration: which way to name a piece of memory lets them assume nothing.

    declarations.py [--clang PATH]

The file says for a place without a symbol neither how large the variable there is nor whether it begins there. Each
function here reads and writes such a place, and the same memory in another way: through a pointer from before it or from
behind, with a constant or an index, with memset, or under a second name that overlaps the first. It is compiled with and
without optimization, and both have to give the same. The way that cgen prints ("static") must never differ. The others
are here to show that the test can fail, and what goes wrong with them: they must differ.
"""
import argparse, collections, pathlib, subprocess, sys, tempfile

TYPES = {"u64": 8, "u32": 4, "uint8_t": 1}
OFFSETS = (-64, -16, -8, -4, -1, 0, 1, 4, 8, 16, 64)
# For each way the declaration outside, the one in the function, and the name of the first element.
WAYS = {
    "number": ("extern {t} d{n};", "", "d{n}"),
    "array": ("extern {t} d{n}[];", "", "d{n}[0]"),
    "volatile": ("extern volatile {t} d{n}[];", "", "d{n}[0]"),
    "static": ("extern uint8_t d{n}[];", "static {t} *volatile e{n} = ({t} *)d{n};", "e{n}[0]"),
}
PRELUDE = """#include <stdint.h>
#include <string.h>
typedef uint64_t u64 __attribute__((aligned(1), may_alias));
typedef uint32_t u32 __attribute__((aligned(1), may_alias));
"""


def functions():
    """[(way, text of one function, where its pointer leads)] and the places of all names."""
    out, places = [], []
    for way, (outside, inside, first) in WAYS.items():
        def named(n, t, at):
            places.append((f"d{n}", at))
            return outside.format(t=t, n=n), inside.format(t=t, n=n), first.format(t=t, n=n)
        for t in TYPES:
            for u, size in TYPES.items():
                for off in OFFSETS:
                    access = {"cast": f"*({u} *)((uint8_t *)p + ({off}))"}
                    if off % size == 0:
                        access["constant"] = f"p[{off // size}]"
                        access["index"] = f"p[i + {off // size}]"
                    for other in access.values():
                        n = len(places)
                        far, near, x = named(n, t, 0)
                        for body in (f"uint64_t a = {x}; {other} = v; return a * 3 + {x};",
                                     f"{x} = 1; uint64_t a = {other}; {x} = 2; return a + {other};",
                                     f"uint64_t a = {x}; memset(&{other}, (int)v, {size}); return a * 3 + {x};"):
                            name = f"f{len(out)}"
                            out.append((way, name, f"{far}\n"
                                        f"uint64_t {name}({u} *p, uint64_t v, int64_t i) {{ {near} {body} }}\n", -off))
                for off in (-4, -1, 0, 1, 4):
                    n = len(places)
                    far, near, x = named(n, t, 0)
                    far2, near2, y = named(n + 1, u, off)
                    for body in (f"uint64_t a = {x}; {y} = v; return a * 3 + {x};",
                                 f"{x} = v; {y} = 5; {x} = 9; return {y};",
                                 f"uint64_t a = {x}; memset((void *)&{y}, (int)v, {size}); return a * 3 + {x};"):
                        name = f"f{len(out)}"
                        out.append((way, name, f"{far}\n{far2}\nuint64_t {name}({u} *p, uint64_t v, int64_t i) {{ {near} {near2} {body} }}\n", 0))
    return out, places


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--clang", default=str(pathlib.Path(__file__).resolve().parents[3] / ".tools" / "cc"))
    o = p.parse_args()
    list_, places = functions()
    wrong = collections.Counter()
    with tempfile.TemporaryDirectory() as where:
        def run(*words):
            return subprocess.run([str(w) for w in words], cwd=where, check=True, capture_output=True, text=True).stdout
        here = pathlib.Path(where)
        (here / "f.c").write_text(PRELUDE + "".join(text for _, _, text, _ in list_))
        (here / "d.s").write_text(".data\n.balign 4096\n.globl room\nroom: .skip 4096\n"
                                  + "".join(f".globl {n}\n.set {n}, room+{2048 + at}\n" for n, at in places))
        calls = "".join(f"memset(room, 7, 4096); show({name}(room + {2048 + at}, 0x2122232425262728, 0));\n" for _, name, _, at in list_)
        (here / "m.c").write_text(PRELUDE + "#include <stdio.h>\nextern uint8_t room[];\n"
                                  + "static void show(uint64_t r) { uint64_t h = r; for (int i = 1900; i < 2200; i++) h = h * 31 + room[i]; printf(\"%lx\\n\", h); }\n"
                                  + "".join(f"uint64_t {name}(void *, uint64_t, int64_t);\n" for _, name, _, _ in list_)
                                  + f"int main(void) {{\n{calls}return 0;\n}}\n")
        run("gcc", "-w", "-c", "d.s", "m.c")
        right = None
        for cc in ("gcc", o.clang):
            for level in ("-O0", "-O1", "-O2", "-O3"):
                run(cc, "-w", "-c", level, "f.c")
                run("gcc", "-no-pie", "-z", "noexecstack", "m.o", "f.o", "d.o", "-o", "t")
                got = run("./t").split()
                right = right or got
                for (way, name, text, _), a, b in zip(list_, right, got):
                    if a != b:
                        wrong[way, pathlib.Path(cc).name, level] += 1
                        if way == "static":
                            print(f"{pathlib.Path(cc).name} {level} {name}: {b} instead of {a}\n{text}")
    print(f"{len(list_)} functions")
    for k, n in sorted(wrong.items()):
        print(*k, n)
    unseen = [w for w in WAYS if w != "static" and not any(k[0] == w for k in wrong)]
    if unseen:
        print("nothing goes wrong with", *unseen)
    return 1 if unseen or any(k[0] == "static" for k in wrong) else 0


if __name__ == "__main__":
    sys.exit(main())
