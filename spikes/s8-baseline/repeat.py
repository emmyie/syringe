#!/usr/bin/env python3
"""Run Ghidra several times on the same programs and report where the results differ.

Exits with 1 only if something differs that has to be the same: see VARYING in compare.py.

Usage: repeat.py PROGRAM... [--runs N] [--cpus 1 4] [--jobs 2] [--keep DIR]
"""
import argparse, collections, concurrent.futures, json, pathlib, sys

import compare, ghidra


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("programs", nargs="+")
    a.add_argument("--runs", type=int, default=5)
    a.add_argument("--cpus", type=int, nargs="+", default=[1])
    a.add_argument("--jobs", type=int, default=2)
    a.add_argument("--keep")
    args = a.parse_args()
    plan = [(p, c, i) for p in args.programs for c in args.cpus for i in range(args.runs)]
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        results = dict(zip(plan, pool.map(lambda x: ghidra.analyze(x[0], max_cpu=x[1]), plan)))
    differ = False
    for p in args.programs:
        first = results[(p, args.cpus[0], 0)]
        functions = sum(not f["external"] for f in first["functions"])
        same = [results[(p, c, i)] for c in args.cpus for i in range(args.runs)]
        digests = collections.Counter(compare.digest(r) for r in same)
        texts = collections.Counter(compare.text_digest(r) for r in same)
        print(f"{p}: {functions} functions, {args.runs} runs at each of max-cpu {args.cpus}: "
              f"{len(digests)} different result(s), {len(texts)} different C texts or ranges")
        where = collections.Counter()
        for c in args.cpus:
            for i in range(args.runs):
                for part, address, field in compare.differences(first, results[(p, c, i)]):
                    where[(part, field, address)] += 1
        for (part, field, address), n in sorted(where.items())[:40]:
            print(f"  {part} {field} at {address:#x}: differs from run 1 in {n} of {len(args.cpus) * args.runs - 1}")
        if len(where) > 40:
            print(f"  ... {len(where) - 40} more places")
        differ = differ or len(digests) > 1
        if args.keep:
            for (q, c, i), r in results.items():
                if q == p:
                    d = pathlib.Path(args.keep)
                    d.mkdir(parents=True, exist_ok=True)
                    (d / f"{pathlib.Path(p).parent.name}-{pathlib.Path(p).name}-cpu{c}-{i}.json").write_text(json.dumps(r))
    sys.exit(1 if differ else 0)


if __name__ == "__main__":
    main()
