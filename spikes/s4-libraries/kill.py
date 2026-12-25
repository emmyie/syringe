#!/usr/bin/env python3
"""Kill a writing process at random moments and check what it left behind.

usage: kill.py SX WORKDIR ROUNDS SEED [--halfway-only]
The writer says "ack N" after each commit. After the kill the database must be sound,
hold no half transaction, and hold at least the N last acknowledged.
"""
import pathlib
import random
import shutil
import subprocess
import sys
import time


def start(args):
    return subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)


def last_ack(lines, otherwise):
    for line in reversed(lines):
        if line.startswith("ack ") and line.endswith("\n"):
            return int(line.split()[1])
    return otherwise


def kill(process, lines):
    process.kill()
    rest = process.stdout.read()
    lines += rest.splitlines(keepends=True)
    process.stdin.close()
    if process.wait() != -9:
        sys.exit(f"kill: the writer ended by itself: {lines[-3:]}")


def verify(sx, db, acked):
    done = subprocess.run([sx, "verify", db, str(acked)], capture_output=True, text=True, timeout=60)
    if done.returncode:
        print(done.stdout + done.stderr, end="")
    return done.returncode == 0


def main():
    sx, work, rounds, seed = sys.argv[1], pathlib.Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
    rng = random.Random(seed)
    work.mkdir(parents=True, exist_ok=True)
    bad = logs = acks = largest = 0

    # Once at a chosen point, so that it does not depend on luck: in the middle of a
    # transaction, with its rows written and its counter not.
    db = work / "halfway.db"
    process = start([sx, "halfway", db, "3"])
    lines = []
    while True:
        line = process.stdout.readline()
        lines.append(line)
        if line in ("mid\n", ""):
            break
    if line != "mid\n":
        sys.exit(f"kill: never got halfway: {lines}")
    kill(process, lines)
    if not verify(sx, db, last_ack(lines, 0)):
        bad += 1
    print(f"kill halfway: acked={last_ack(lines, 0)} bad={bad}")
    if "--halfway-only" in sys.argv:
        return 1 if bad else 0

    acked = 0
    for n in range(rounds):
        if n % 25 == 0:
            db = work / f"random{n}.db"
            acked = 0
        process = start([sx, "writer", db, "1000000"])
        lines = []
        for _ in range(rng.randrange(0, 20)):
            lines.append(process.stdout.readline())
        time.sleep(rng.random() * 0.004)
        kill(process, lines)
        acked = last_ack(lines, acked)
        acks = max(acks, acked)
        log = pathlib.Path(f"{db}-wal")
        if log.exists():
            logs += 1
            # Checking the database folds the log back in, so keep a copy of the
            # biggest pair first: check.sh damages it.
            kept = work / "kept.db"
            if log.stat().st_size > largest:
                largest = log.stat().st_size
                shutil.copyfile(db, kept)
                shutil.copyfile(log, f"{kept}-wal")
        if not verify(sx, db, acked):
            bad += 1
    print(f"kill: rounds={rounds} left_a_log={logs} most_commits={acks} bad={bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
