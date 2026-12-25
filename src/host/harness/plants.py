"""Break the host on purpose, in a copy of the sources, and see that a test notices.

usage: plants.py [--only WORDS] [--jobs N]

Each fault is put into a copy of the sources, which is built; then the test that should notice it is run and must
fail. A copy that does not build proves nothing and counts as not caught.
"""
import argparse
import concurrent.futures
import os
import pathlib
import queue
import shutil
import subprocess
import sys
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]

# (what is broken, file below src/, the text there, what it becomes, the test that must notice; "unit" for the
# tests in Blood)
PLANTS = [
    ("the project is written without being synced", "host/disk.c",
     'flags & F_RELAXED ? "PRAGMA synchronous=OFF" : "PRAGMA synchronous=FULL"', '"PRAGMA synchronous=OFF"',
     "test_power_cut"),
    ("a function that crashes is tried for ever", "host/derive.blood",
     "count(mut h.deaths, key) >= MOST_DEATHS", "count(mut h.deaths, key) >= 1000000", "test_bad_functions"),
    ("a worker that sleeps is never ended", "host/pool.blood",
     "age > budget + hard_ms || ", "", "test_stopped_worker"),
    ("a signature is used before its round is over", "host/analysis.blood",
     "a.circles[c].results.push((f, move signature))",
     "let _ = a.take(f, signature.clone(), false)\n    a.circles[c].results.push((f, move signature))", "unit"),
    ("answers in a circle are never joined", "host/analysis.blood",
     "const JOIN_FROM: u64 = 5", "const JOIN_FROM: u64 = 1000000", "unit"),
    ("a circle has no limit on its work", "host/analysis.blood",
     "next.len() > 0 && a.circles[c].spent < allowed", "next.len() > 0 && allowed > 0", "unit"),
    ("a project is made as soon as a program is opened", "host/store.blood",
     "    f.begin(0, p.epoch)\n", "    f.begin(0, p.epoch)\n    p.create(path.clone())\n", "test_looking_leaves_nothing"),
    ("undo takes back what was changed since", "host/facts.blood",
     "if now != wanted {", "if now != wanted && false {", "unit"),
    ("an outdated edit is accepted", "host/facts.blood",
     "if f.stale(thing, seen) {", "if f.stale(thing, seen) && false {", "test_two_clients"),
    ("Close does not wait for the disk", "host/answers.blood",
     "} else if h.peers[i].version > h.project.durable {",
     "} else if h.peers[i].version > h.project.durable && false {", "test_close_waits_for_disk"),
    ("Close overtakes held questions", "host/answers.blood",
     ".Close if h.peers[i].held > 0 &&", ".Close if false &&", "test_close_waits_for_disk"),
    ("a newer layout is opened", "host/store.blood",
     "if version > LAYOUT {", "if version > 99 {", "test_damaged_project"),
    ("damage in the history goes unnoticed", "host/store.blood",
     " && sum == checksum(number, body.view_of())", "", "test_damaged_project"),
    ("a change that could not be saved is dropped", "host/store.blood",
     "p.pending.bytes.push_bytes(later.bytes.view_of())", "p.pending = later", "test_full_disk"),
    ("what a worker sends is not checked", "host/check.blood",
     " || t.source.to_u64() >= std.num.max(c.sources.len(), 1)", "", "test_bad_functions"),
    ("a signature from a worker is not checked", "host/check.blood",
     "s.params.len() > MOST_PARAMS || ", "", "test_bad_functions"),
    ("listing lines from a worker are not counted", "host/check.blood",
     "if lines.len() != expected { return false }", "if lines.len() > expected { return false }",
     "test_answers_that_do_not_fit"),
    ("any database is taken for a project", "host/disk.c",
     "if (app == APP_ID) state = 1;", "state = 1;", "test_not_ours"),
    ("a stored result is used whatever it was made from", "host/cache.blood",
     "if same.eq(known) {", "if same.eq(known) || true {", "test_first_then_in_full"),
    ("no limit on the length of a frame", "proto/frame.blood",
     "if n == 0 || n > q.most {", "if n == 0 {", "test_hostile_frames"),
]


def copy_tree(to):
    shutil.copytree(ROOT / "tools", to / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "src", to / "src", ignore=shutil.ignore_patterns("__pycache__", "out", ".blood"))
    (to / ".tools").symlink_to((ROOT / ".tools").resolve())


def run(command, timeout):
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=timeout, errors="replace")
        return done.returncode, done.stdout + done.stderr
    except subprocess.TimeoutExpired as e:
        return None, "timed out: %s" % e


def one(tree, plant):
    what, name, old, new, test = plant
    path = tree / "src" / name
    good = path.read_text()
    if good.count(old) != 1:
        return what, False, "the text to replace occurs %d times in %s" % (good.count(old), name)
    path.write_text(good.replace(old, new))
    try:
        build = [sys.executable, "-B", str(tree / "tools" / "build.py")]
        if test == "unit":
            code, out = run(build + ["test", name.split("/")[0]], 900)
            caught = code not in (0, None) and " failed=" in out and " failed=0 " not in out
            return what, caught, out[-1500:]
        code, out = run(build + ["build", "standin"], 900)
        if code != 0:
            return what, False, "it does not build:\n" + out[-1500:]
        code, out = run([sys.executable, "-B", str(HERE / "run.py"), str(tree / "build" / "bin" / "standin"),
                         "--quick", "--only", test, "--jobs", "1"], 600)
        return what, code != 0 and "FAIL %s " % test in out, out[-1500:]
    finally:
        path.write_text(good)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--only", default="")
    p.add_argument("--jobs", type=int, default=2)
    args = p.parse_args()
    plants = [x for x in PLANTS if args.only in x[0]]
    with tempfile.TemporaryDirectory(prefix="plants-") as tmp:
        trees = queue.Queue()
        for i in range(args.jobs):
            copy_tree(pathlib.Path(tmp) / str(i))
            trees.put(pathlib.Path(tmp) / str(i))

        def work(plant):
            tree = trees.get()
            start = time.monotonic()
            try:
                return one(tree, plant) + (time.monotonic() - start,)
            finally:
                trees.put(tree)

        missed = 0
        with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
            for what, caught, out, seconds in pool.map(work, plants):
                print("%-6s %-52s %5.0f s" % ("caught" if caught else "MISSED", what, seconds), flush=True)
                if not caught:
                    missed += 1
                    print(out, flush=True)
    print("%d faults planted, %d missed" % (len(plants), missed))
    sys.exit(1 if missed or not plants else 0)


if __name__ == "__main__":
    main()
