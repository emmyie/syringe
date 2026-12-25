#!/usr/bin/env python3
"""Run a gate, or ask what its last result is worth.

  run.py run GATE.json --engine ENGINE.json [options]
      exit 0 passed, 1 failed, 2 the gate could not be run, 3 passed but not a gate result
  run.py status GATE.json
      exit 0 only if the last official result passed and is not out of date
  run.py bars GATE.json
      print the hash of the gate's bars, for the decisions file
"""
import sys

# Start again in Python's isolated mode. Without it, this folder stands in front of the standard library, where a
# compiled file that Git ignores could replace a module of the judge, and the environment can do the same.
if __name__ == "__main__" and not sys.flags.isolated:
    import os
    if sys.path:
        sys.path.pop(0)
    os.execv(sys.executable, [sys.executable, "-I", "-B", os.path.abspath(__file__), *sys.argv[1:]])

import argparse
import pathlib
import traceback

if sys.version_info < (3, 12):
    sys.exit("gate: Python 3.12 or newer is needed")
# At the end of the search path: nothing here may take the place of a standard module.
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
# Compile the judge from its source every time: a cached .pyc in an ignored folder could differ from it.
sys.dont_write_bytecode = True
sys.pycache_prefix = "/dev/null/none"

from judge import common, gatefile, runner  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    run.add_argument("gate")
    run.add_argument("--engine", required=True)
    run.add_argument("--jobs", type=int, default=runner.MAX_JOBS, help="at most 4")
    run.add_argument("--seed", help="instead of the commit id; the result is then not a gate result")
    run.add_argument("--allow-dirty", action="store_true", help="run with uncommitted files; not a gate result")
    run.add_argument("--ledger-dir", help="not a gate result")
    run.add_argument("--decisions", help="not a gate result")
    run.add_argument("--out", help="folder for the report (default: gate/out/...)")
    for name in ("status", "bars"):
        commands.add_parser(name).add_argument("gate")
    args = parser.parse_args(argv)
    try:
        if args.command == "bars":
            print(gatefile.load(args.gate).bar_hash())
            return 0
        if args.command == "status":
            word, why = runner.status(args.gate)
            print(word + "".join(f"\n  {line}" for line in why))
            return 0 if word == "passed" else 1 if word == "failed" else 3
        options = runner.Options(jobs=args.jobs, seed=args.seed, allow_dirty=args.allow_dirty,
                                 ledger_dir=args.ledger_dir, decisions=args.decisions, out=args.out,
                                 log=lambda text: print(f"gate: {text}", file=sys.stderr, flush=True))
        report = runner.run_gate(args.gate, args.engine, options)
    except (common.GateInvalid, common.JudgeError) as error:
        print(f"gate: cannot judge: {error}", file=sys.stderr)
        return 2
    except Exception:
        # A fault in the judge is not a failed gate, and certainly not a passed one.
        traceback.print_exc()
        print("gate: cannot judge: the judge itself failed", file=sys.stderr)
        return 2
    print(runner.summary(report), end="")
    print(f"report: {report['out']}/report.json")
    if report["verdict"] != "pass":
        return 1
    return 0 if report["official"] else 3


if __name__ == "__main__":
    sys.exit(main())
