#!/usr/bin/env python3
"""Measure what `blood check`, `build` and `test` cost on generated programs.

Memory is the resident size of every process of one run added together
(the compiler and the C compiler it starts), read from /proc about 50 times a
second. A run above the hard limit is stopped and reported as over that limit.
Linux only. Run it through check.sh.
"""

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import gen
import slowfn

GB = 1024**3
PAGE = os.sysconf("SC_PAGE_SIZE")
THREADS = 8

OPS = {
    "check": ["check"],
    "debug": ["build", "--dev", "app.main", "-o", "{bin}"],
    "release": ["build", "--release", "app.main", "-o", "{bin}"],
    "test": ["test"],
    "test-part": ["test", "{part}"],
    "test-name": ["test", "-k", "{module} "],
}
# The steps of one pass, all on the same cache: the first is the clean one.
STEPS = ["clean", "no change", "one function", "shared type"]


def session_rss(sid):
    total = 0
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/stat", "rb") as f:
                rest = f.read().rsplit(b")", 1)[1].split()
        except OSError:
            continue
        # rest[0] is the state; session is field 6 and rss field 24 of stat.
        if int(rest[3]) == sid:
            total += int(rest[21]) * PAGE
    return total


def session_pids(sid):
    pids = []
    for entry in os.listdir("/proc"):
        if entry.isdigit():
            try:
                if os.getsid(int(entry)) == sid:
                    pids.append(int(entry))
            except OSError:
                pass
    return pids


def kill_session(sid):
    """Stop a run and everything it started (the C compiler has its own group)."""
    for pid in session_pids(sid):
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def mem_available():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) * 1024
    return 0


def run(cmd, cwd, env, hard_limit, timeout):
    """Run one command and return seconds, peak bytes and how it ended."""
    waited = time.monotonic()
    while mem_available() < min(hard_limit, 6 * GB) and time.monotonic() - waited < 900:
        time.sleep(5)
    cpus = sorted(os.sched_getaffinity(0))[:THREADS]
    with tempfile.TemporaryFile(dir=cwd.parent) as log:
        start = time.monotonic()
        proc = subprocess.Popen(
            cmd, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True, preexec_fn=lambda: os.sched_setaffinity(0, cpus),
        )
        peak, stopped = 0, None
        try:
            while True:
                pid, status, usage = os.wait4(proc.pid, os.WNOHANG)
                if pid:
                    break
                rss = session_rss(proc.pid)
                peak = max(peak, rss)
                if stopped is None and rss > hard_limit:
                    stopped = "memory"
                if stopped is None and time.monotonic() - start > timeout:
                    stopped = "time"
                if stopped:
                    kill_session(proc.pid)
                time.sleep(0.02)
        except BaseException:
            kill_session(proc.pid)
            raise
        seconds = time.monotonic() - start
        kill_session(proc.pid)  # anything the run left behind
        proc.returncode = os.waitstatus_to_exitcode(status)
        log.seek(0)
        text = log.read().decode(errors="replace")
    # The kernel's own high-water mark catches a spike between two samples.
    peak = max(peak, usage.ru_maxrss * 1024)
    if stopped is None and peak > hard_limit:
        stopped = "memory"
    return {"seconds": seconds, "peak": peak, "code": proc.returncode, "stopped": stopped, "output": text[-3000:]}


def tree_size(path):
    total = 0
    for root, _, files in os.walk(path):
        for name in files:
            try:
                total += os.lstat(os.path.join(root, name)).st_blocks * 512
            except OSError:
                pass
    return total


class Bench:
    def __init__(self, a):
        self.a = a
        self.work = a.work.resolve()
        self.work.mkdir(parents=True, exist_ok=True)
        self.cache = self.work / "cache"
        self.results = []
        self.failures = []
        self.sources = {}
        self.env = dict(os.environ, BLOOD_CACHE_DIR=str(self.cache), BLOOD_JOBS=str(a.jobs))

    def source(self, lines, packages, shape):
        key = (lines, packages, shape)
        if key not in self.sources:
            path = self.work / f"src-{shape}-{lines}-{packages}"
            shutil.rmtree(path, ignore_errors=True)
            path.mkdir()
            info = gen.write(path, gen.build(lines, shape, self.a.seed), packages, self.a.reach)
            if self.a.plant_type_error:
                target = path / info["fn_file"]
                target.write_text(target.read_text().replace("17u64 // edit-me", "true // edit-me"))
            self.sources[key] = (path, info)
        return self.sources[key]

    def passes(self, lines, packages, shape, op, steps):
        """One or several passes of one operation, each from an empty cache."""
        pristine, info = self.source(lines, packages, shape)
        project = self.work / "project"
        binary = self.work / "program"
        samples = {s: [] for s in steps}
        sizes = {}
        for rep in range(self.a.repeat):
            for path in (project, self.cache):
                shutil.rmtree(path, ignore_errors=True)
            shutil.copytree(pristine, project)
            binary.unlink(missing_ok=True)
            part = info["fn_file"]
            module = Path(part).stem
            cmd = [self.a.blood] + [x.format(bin=binary, part=part, module=module) for x in OPS[op]]
            for step in steps:
                if step == "one function":
                    gen.edit(project, "fn")
                elif step == "shared type":
                    gen.edit(project, "type")
                r = run(cmd, project, self.env, self.a.hard_gb * GB, self.a.timeout)
                ran_nothing = op.startswith("test") and step == "clean" and " executed=0 " in r["output"]
                r["ok"] = r["code"] == 0 and not r["stopped"] and not ran_nothing
                samples[step].append(r)
                if not r["ok"]:
                    break
                if step == "clean":
                    sizes = {"cache": tree_size(self.cache), "program": binary.stat().st_size if binary.exists() else None}
            done = [r for s in steps for r in samples[s]]
            # Long passes are run once; short ones are repeated to show the spread.
            if not all(r["ok"] for r in done) or sum(samples[s][-1]["seconds"] for s in steps) > self.a.long:
                break
        for step in steps:
            got = samples[step]
            if not got:
                continue
            seconds = sorted(r["seconds"] for r in got)
            worst = max(got, key=lambda r: (not r["ok"], r["peak"]))
            row = {
                "lines": info["lines"], "asked": lines, "packages": info["packages"], "shape": shape, "op": op, "step": step,
                "runs": len(got), "seconds": seconds[len(seconds) // 2], "low": seconds[0], "high": seconds[-1],
                "peak": worst["peak"], "ok": all(r["ok"] for r in got),
                "stopped": worst["stopped"], "tests": info["tests"],
            }
            if step == "clean":
                row.update(sizes)
            if not row["ok"]:
                bad = next(r for r in got if not r["ok"])
                row["output"] = bad["output"]
            row["reach"] = self.a.reach
            row["jobs"] = self.a.jobs
            self.results.append(row)
            self.judge(row)
            print(line(row), flush=True)
            if not row["ok"]:
                print(row["output"][-1500:], flush=True)
        shutil.rmtree(project, ignore_errors=True)
        shutil.rmtree(self.cache, ignore_errors=True)
        self.save()

    def slow_function(self, blocks):
        """Release time against the length of one function. Reported, not judged by time."""
        project, binary = self.work / "project", self.work / "program"
        for n in blocks:
            for mode in ("--dev", "--release"):
                for path in (project, self.cache):
                    shutil.rmtree(path, ignore_errors=True)
                slowfn.write(project, n)
                r = run([self.a.blood, "build", mode, "app.main", "-o", str(binary)], project, self.env,
                        self.a.hard_gb * GB, self.a.timeout)
                r["ok"] = r["code"] == 0 and not r["stopped"]
                length = (project / "main.blood").read_text().count("\n")
                row = {"shape": "one-fn", "lines": length, "asked": length, "packages": 1, "op": mode[2:],
                       "step": "clean", "runs": 1, "seconds": r["seconds"], "low": r["seconds"], "high": r["seconds"],
                       "peak": r["peak"], "ok": r["ok"], "stopped": r["stopped"]}
                self.results.append(row)
                self.judge(row)
                print(line(row), flush=True)
        self.save()

    def save(self):
        if self.a.json:
            self.a.json.parent.mkdir(parents=True, exist_ok=True)
            self.a.json.write_text(json.dumps(self.results, indent=1))

    def judge(self, row):
        name = f"{row['shape']} {row['asked']} lines, {row['packages']} packages, {row['op']}, {row['step']}"
        if row["stopped"] == "memory":
            self.failures.append(f"ALARM: {name}: stopped, {memory(row, self.a.hard_gb)}")
        elif row["peak"] > self.a.limit_gb * GB:
            self.failures.append(f"ALARM: {name}: {memory(row)} is above {self.a.limit_gb:g} GB")
        elif not row["ok"]:
            self.failures.append(f"FAILED: {name}" + (" (time limit)" if row["stopped"] == "time" else ""))


def memory(row, hard=10):
    if row["stopped"] == "memory":
        return f"over {hard:g} GB"
    return f"{row['peak'] / GB:.2f} GB"


def line(r):
    spread = f" ({r['low']:.2f}-{r['high']:.2f}, {r['runs']} runs)" if r["runs"] > 1 else " (1 run)"
    extra = ""
    if r.get("cache") is not None:
        extra = f"  cache {r['cache'] / 1024**2:.0f} MB"
        if r.get("program"):
            extra += f"  program {r['program'] / 1024**2:.1f} MB"
    state = "" if r["ok"] else "  FAILED"
    return (f"{r['shape']:8} {r['lines']:7} lines {r['packages']:3} pkg  {r['op']:9} {r['step']:12} "
            f"{r['seconds']:8.2f} s{spread:24} {memory(r):>11}{extra}{state}")


def stop(signum, frame):
    raise KeyboardInterrupt


def main():
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGHUP, stop)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", type=Path, required=True, help="scratch folder for sources and the cache")
    ap.add_argument("--blood", default="blood")
    ap.add_argument("--json", type=Path)
    ap.add_argument("--lines", default="100000,300000")
    ap.add_argument("--packages", default="1,10,30")
    ap.add_argument("--shapes", default="mixed")
    ap.add_argument("--ops", default="check,debug,release,test,test-part")
    ap.add_argument("--steps", default=",".join(STEPS))
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--long", type=float, default=45, help="do not repeat a pass longer than this many seconds")
    ap.add_argument("--jobs", type=int, default=THREADS)
    ap.add_argument("--limit-gb", type=float, default=8, help="the alarm")
    ap.add_argument("--hard-gb", type=float, default=10, help="stop the run here")
    ap.add_argument("--slow-function", help="only time one function of these many blocks, such as 30,60,90")
    ap.add_argument("--plant-type-error", action="store_true", help="break the program, to see that it is reported")
    ap.add_argument("--timeout", type=float, default=1800)
    ap.add_argument("--seed", type=int, default=6)
    ap.add_argument("--reach", type=int, default=0, help="add tests that run the whole program, each under other layers")
    a = ap.parse_args()
    if not 0 < a.hard_gb <= 10:
        ap.error("--hard-gb must be above 0 and at most 10")
    bench = Bench(a)
    if a.slow_function:
        bench.slow_function([int(n) for n in a.slow_function.split(",")])
    else:
        for shape in a.shapes.split(","):
            for lines in map(int, a.lines.split(",")):
                for packages in map(int, a.packages.split(",")):
                    for op in a.ops.split(","):
                        bench.passes(lines, packages, shape, op, a.steps.split(","))
    for failure in bench.failures:
        print(failure)
    if not bench.results:
        print("FAILED: nothing was measured")
        return 1
    return 1 if bench.failures else 0


if __name__ == "__main__":
    sys.exit(main())
