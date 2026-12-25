"""The tests of the host, against the stand-in engine.

usage: run.py STANDIN [--quick] [--only WORDS] [--jobs N]

Every test has folders of its own, so they can run side by side.
"""
import argparse
import concurrent.futures
import importlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lab import Lab  # noqa: E402

MODULES = ["test_commands", "test_history", "test_crash", "test_workers", "test_files", "test_hostile"]


def one(exe, test):
    lab = Lab(exe)
    start = time.monotonic()
    try:
        test(lab)
        return test.__name__, time.monotonic() - start, None
    except BaseException:
        return test.__name__, time.monotonic() - start, traceback.format_exc() + lab.log()
    finally:
        lab.close()


def build_shim():
    """powercut.so, which the crash tests load into the host."""
    here = os.path.dirname(os.path.abspath(__file__))
    out = os.path.join(tempfile.mkdtemp(prefix="shim-"), "powercut.so")
    subprocess.run(["cc", "-shared", "-fPIC", "-O2", "-Wall", "-o", out, os.path.join(here, "powercut.c"),
                    "-ldl", "-lpthread"], check=True)
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("standin")
    p.add_argument("--quick", action="store_true", help="leave out the slow tests and do fewer rounds")
    p.add_argument("--only", default="", help="only tests whose name contains this")
    p.add_argument("--jobs", type=int, default=2)
    args = p.parse_args()
    if args.quick:
        os.environ["HOST_TESTS_QUICK"] = "1"
    shim = build_shim()
    os.environ["HOST_TESTS_POWERCUT"] = shim
    tests = []
    for name in MODULES:
        module = importlib.import_module(name)
        slow = getattr(module, "SLOW", [])
        tests += [t for t in module.TESTS if args.only in "%s.%s" % (name, t.__name__)
                  and not (args.quick and t in slow)]
    if not tests:
        sys.exit("no test matches")
    os.environ["HOST_TESTS_EXE"] = os.path.abspath(args.standin)
    failures = 0
    start = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        for name, seconds, error in pool.map(lambda t: one(os.path.abspath(args.standin), t), tests):
            print("%-4s %-40s %5.1f s" % ("FAIL" if error else "ok", name, seconds), flush=True)
            if error:
                failures += 1
                print(error, flush=True)
    shutil.rmtree(os.path.dirname(shim))
    print("%d tests, %d failed, %.1f s" % (len(tests), failures, time.monotonic() - start))
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
