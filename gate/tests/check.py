"""The parts of the check, side by side on at most 4 threads. check.sh calls this.

    python3 -I -B check.py [--quick] [-j N]

Every part runs, whatever another one says, and the check passes only if all of them do. A part's output is shown when
it ends, followed by a line with its result and how long it ran.
"""
import argparse
import concurrent.futures
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import time

TESTS = pathlib.Path(__file__).resolve().parent
sys.path.append(str(TESTS))
sys.dont_write_bytecode = True
sys.pycache_prefix = "/dev/null/none"

import slots  # noqa: E402

MAX_THREADS = 4


def parts(quick, jobs):
    """(name, threads it holds while it runs, command). One with 0 takes its threads run by run itself."""
    wide = min(2, jobs)
    found = [("unit tests", 1, ["test_judge.py"]),
             ("every way the judge was fooled before", wide, ["test_holes.py", *([] if quick else ["--full"])]),
             ("fake engines, broken judges and bar rules", 0, ["selfcheck.py", *(["--quick"] if quick else [])])]
    if not quick:
        found.append(("new programs for this commit", wide, ["sweep.py", "--jobs", str(wide)]))
    return [(name, threads, [sys.executable, "-I", "-B", str(TESTS / script), *more])
            for name, threads, (script, *more) in found]


def run(found, jobs, say=print):
    """Run the parts, and return [(name, passed, seconds)] in their order."""
    speaking = threading.Lock()
    with tempfile.TemporaryDirectory(prefix="gate-check-") as temporary:
        folder = slots.make(pathlib.Path(temporary) / "slots", jobs)

        def one(name, threads, command, held):
            env = {**os.environ, "GATE_CHECK_SLOTS": str(folder), "GATE_CHECK_JOBS": str(threads or jobs)}
            started = time.monotonic()
            try:
                done = subprocess.run(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                      errors="replace")
            finally:
                held.__exit__(None, None, None)
            seconds = time.monotonic() - started
            passed = done.returncode == 0
            with speaking:
                say(f"== {name}\n{done.stdout.rstrip()}")
                say(f"{'ok  ' if passed else 'FAIL'}  {name}: {seconds:.0f}s"
                    + ("" if passed else f", exit {done.returncode}"))
            return name, passed, seconds

        with concurrent.futures.ThreadPoolExecutor(len(found)) as pool:
            waiting = []
            for name, threads, command in found:
                held = slots.hold(threads, folder)      # in this order, so the short parts are not left to the end
                held.__enter__()
                waiting.append(pool.submit(one, name, threads, command, held))
            return [future.result() for future in waiting]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("-j", "--jobs", type=int, choices=range(1, MAX_THREADS + 1), default=MAX_THREADS)
    args = parser.parse_args()
    started = time.monotonic()
    results = run(parts(args.quick, args.jobs), args.jobs, lambda text: print(text, flush=True))
    print()
    for name, passed, seconds in results:
        print(f"{'ok  ' if passed else 'FAIL'}  {seconds:6.0f}s  {name}")
    failed = [name for name, passed, _ in results if not passed]
    print(f"{'gate check FAILED' if failed else 'gate check passed'} in {time.monotonic() - started:.0f}s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
