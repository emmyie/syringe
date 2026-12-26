#!/usr/bin/env python3
"""Run a gate, or ask what its last result is worth.

  run.py run GATE.json --engine ENGINE.json [options]
      exit 0 passed, 1 failed, 2 the gate could not be run, 3 passed but not a gate result
  run.py status GATE.json
      exit 0 only if the last official result passed and is not out of date
  run.py bars GATE.json
      print the hash of the gate's bars, for the decisions file
  run.py restore GATE.json
      make the two copies of the gate's record whole again (see README.md)

A run works from a private copy of this folder, made as it starts: what is changed here while it goes on is not
what judges, and cannot pass for it by being changed back.
"""
import sys

# Start again in Python's isolated mode. Without it, this folder stands in front of the standard library, where a
# compiled file that Git ignores could replace a module of the judge, and the environment can do the same.
if __name__ == "__main__" and not sys.flags.isolated:
    import os
    if sys.path:
        sys.path.pop(0)
    os.execv(sys.executable, [sys.executable, "-I", "-B", os.path.abspath(__file__), *sys.argv[1:]])

# A run goes on in a copy. Only modules of the standard library are used to make it.
if __name__ == "__main__" and sys.argv[1:2] == ["run"]:
    import os
    import shutil
    import tempfile
    here = os.path.dirname(os.path.realpath(__file__))
    folder = tempfile.mkdtemp(prefix="gate-judge-")
    shutil.copytree(here, os.path.join(folder, "gate"), symlinks=True,
                    ignore=lambda inside, names: {"out", "ledger"} & set(names) if inside == here else set())
    os.execv(sys.executable, [sys.executable, "-I", "-B", os.path.join(folder, "gate", "run.py"), "--copy-of", here,
                              *sys.argv[1:]])

import argparse
import atexit
import pathlib
import shutil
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
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--copy-of"]:
        common.use_source(argv[1])
        argv = argv[2:]
        # Only a folder that was made above is removed again.
        folder = pathlib.Path(__file__).resolve().parent.parent
        if folder.name.startswith("gate-judge-"):
            atexit.register(shutil.rmtree, folder, True)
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
    for name in ("status", "bars", "restore"):
        commands.add_parser(name).add_argument("gate")
    args = parser.parse_args(argv)
    try:
        if args.command == "bars":
            print(gatefile.load(args.gate).bar_hash())
            return 0
        if args.command == "restore":
            here, there = runner.restore(args.gate)
            print(f"restored: {here} lines in the ledger, {there} lines in the copy in the Git folder")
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
    if report["verdict"] == "fault":
        print("gate: cannot judge: the judge failed its own test; see the report", file=sys.stderr)
        return 2
    if report["verdict"] != "pass":
        return 1
    return 0 if report["official"] else 3


if __name__ == "__main__":
    sys.exit(main())
