"""Test the generator and the judge on many programs that nobody has seen: a new set for every commit.

Every program must be free of sanitizer reports and behave the same in all builds, and the judge must accept the
original source of every sampled function as equivalent (no false alarms).

    python3 sweep.py [--modules N] [--seed TEXT]
"""
import argparse
import concurrent.futures
import json
import pathlib
import sys
import tempfile
import time

GATE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(GATE))
sys.dont_write_bytecode = True
sys.pycache_prefix = "/dev/null/none"

from judge import build, common, gatefile, runner, sandbox  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--modules", type=int, default=100)
    parser.add_argument("--functions", type=int, default=16)
    parser.add_argument("--checked", type=int, default=400, help="how many functions the judge compares")
    parser.add_argument("--seed")
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=4)
    args = parser.parse_args()
    root = common.repo_root()
    seed = args.seed or common.repo_state(root)["commit"]
    gate = gatefile.load(GATE / "gates" / "selftest.json")
    gate.data["input"]["parts"] = [{"name": "sweep", "modules": args.modules, "functions": args.functions,
                                    "builds": ["gcc-O0", "gcc-O2", "gcc-O3", "clang-O0", "clang-O2"],
                                    "variants": ["plain"]}]
    gate.data["input"]["inputs_per_function"] = 512
    started = time.monotonic()
    print(f"sweep: {args.modules} modules of {args.functions} functions, seed {seed}", flush=True)
    with tempfile.TemporaryDirectory(prefix="gate-sweep-") as temporary, \
            concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        work = pathlib.Path(temporary)
        (work / "candidates").mkdir()
        sandbox.self_test(work)
        toolchain = build.Toolchain(common.find_clang(root))
        inputs = runner.Inputs(gate, seed, toolchain, work, pool, lambda text: None)
        faults, coverage = inputs.prove_originals()
        cases = list(inputs.cases)
        common.Rng(f"{seed}|sweep").shuffle(cases)
        cases = cases[:args.checked]
        verdicts = list(pool.map(lambda c: (c.id, inputs.judge_answer(c, inputs.reference_answer(c))), cases))
    rejected = [(case, verdict) for case, verdict in verdicts if verdict[0] != "passed"]
    for fault in faults[:10]:
        print(f"  FAULT {fault}")
    for case, verdict in rejected[:10]:
        print(f"  REJECTED {case}: {verdict}")
    print(f"sweep: {len(inputs.builds)} programs, {args.modules * args.functions} functions; "
          f"{len(faults)} disagreements between builds or with sanitizers; {len(rejected)} of {len(cases)} correct "
          f"answers turned down; inputs reach {coverage['covered']} of {coverage['total']} branches "
          f"({coverage['share']:.1%}); {time.monotonic() - started:.0f}s")
    return 1 if faults or rejected else 0


if __name__ == "__main__":
    sys.exit(main())
