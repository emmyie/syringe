#!/usr/bin/env python3
"""Run the libdwarf comparison over the built programs and the Debian debug packages."""
import argparse, collections, pathlib, subprocess, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import compare_dw

OUT = compare_dw.OUT
FIX = OUT / "fixtures"


def build_id_debug(pkg, binary):
    note = subprocess.run(["readelf", "-n", str(binary)], capture_output=True, text=True).stdout
    build_id = note.split("Build ID:")[1].split()[0]
    return pkg / "usr/lib/debug/.build-id" / build_id[:2] / (build_id[2:] + ".debug")


def cases(quick):
    """(label, file our reader opens, file llvm reads, dwp, dwo)."""
    for d in sorted(p for p in FIX.iterdir() if p.is_dir()):
        kind = d.name.split("-")[0]
        if quick and not d.name.endswith(("gcc-x86_64-dwarf5-O2", "clang-arm64-dwarf5-O2", "gcc-arm64-dwarf4-O2")):
            continue
        if kind == "big":
            if not quick:
                yield d.name, d / "libdwarf-fixture.so", d / "libdwarf-fixture.so", "", None
            continue
        if kind == "dwz":
            continue
        for p in ("types", "shapes"):
            if kind == "split":
                base = FIX / d.name.replace("split-", "base-", 1) / p
                yield f"{d.name}/{p}.dwo", d / p, base, "", d / f"{p}.dwo"
                if (d / f"{p}.dwp").exists():
                    yield f"{d.name}/{p}.dwp", d / p, base, d / f"{p}.dwp", d / f"{p}.dwo"
            else:
                yield f"{d.name}/{p}", d / p, d / p, "", None
    for arch in ("arm64", "amd64"):
        binary = OUT / "corpus" / f"bash-{arch}/usr/bin/bash"
        debug = build_id_debug(OUT / "corpus" / f"bash-dbgsym-{arch}", binary)
        if not quick or arch == "arm64":
            yield f"debian bash {arch} (GCC, compressed)", debug, debug, "", None


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--quick", action="store_true")
    a.add_argument("--binary", type=pathlib.Path, default=OUT / "dw/s7dw")
    a.add_argument("--only", default="")
    a.add_argument("--show", type=int, default=3)
    args = a.parse_args()
    total, failed, groups = collections.Counter(), [], collections.defaultdict(lambda: [0, 0])
    for label, path, truth, dwp, dwo in cases(args.quick):
        if args.only not in label:
            continue
        bad, examples, errors, stats = compare_dw.compare(path, truth, args.binary, dwp, dwo)
        total += stats
        group = label.split("-")[0].split()[0] + (" dwp" if label.endswith(".dwp") else "")
        groups[group][0] += 1
        if bad or errors:
            failed.append(label)
            print(f"DIFFERS {label}: {dict(bad)} errors={errors[:3]}")
            for e in examples[:args.show]:
                print("   ", e)
        else:
            groups[group][1] += 1
    if not groups:
        sys.exit("run_dw: nothing was compared")
    print("files equal to llvm-dwarfdump, by group:", ", ".join(f"{g} {ok}/{n}" for g, (n, ok) in groups.items()))
    print("compared:", ", ".join(f"{v} {k}" for k, v in total.items()))
    print(f"{len(failed)} files differ")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
