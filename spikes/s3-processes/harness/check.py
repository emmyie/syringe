"""Runs the S3 experiment and says whether the pass mark is met.

    check.sh            the full run
    check.sh --quick    the same checks with smaller numbers, about two minutes
    check.sh --only NAME[,NAME]
"""
import argparse
import atexit
import collections
import os
import random
import shutil
import signal
import statistics
import struct
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import client as cl  # noqa: E402
import judge         # noqa: E402
import model         # noqa: E402

ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "out")
BIN = os.path.join(OUT, "s3")
# where the project log of each test goes, and so which disk the confirmations wait for
RUNS = os.environ.get("S3_RUNS") or os.path.join(OUT, "run")

PLANTS = {"early-ack": 1, "skip-validate": 2, "wrong-blame": 3, "no-fsync": 4,
          "no-antistarve": 5, "republish-all": 6, "copy-snapshot": 7, "early-age": 8,
          "no-replay-sync": 9, "stale-local": 10, "first-wins": 11, "wait-on-loop": 12}
# the ways a group can be solved: rounds over it in two orders, and a worklist
# taken first in first out, last in first out, or at random
SOLVERS = ("rounds, post order", "rounds, number order", "worklist", "worklist, newest first", "worklist, random")
ORACLE_SOLVERS = ("post", "asc", "worklist", "lifo", "random")
ONE_JOB = 1000000        # split_at: no group is split
ANY_LIMIT = 1000000      # rounds need as many as the circle is long

QUICK = False
failures = []
summary = []


def say(*a):
    print(*a, flush=True)


def disk_probe(n=200):
    """How long this disk takes to make 32 appended bytes durable, right now."""
    path = os.path.join(RUNS, "probe")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    took = []
    for _ in range(n):
        t = time.monotonic()
        os.write(fd, b"x" * 32)
        os.fdatasync(fd)
        took.append(1000 * (time.monotonic() - t))
        time.sleep(0.002)
    os.close(fd)
    os.unlink(path)
    took.sort()
    return "the disk under the project log: %d syncs, median %.1f ms, p99 %.1f, max %.1f" % (
        n, took[n // 2], took[int(n * 0.99)], took[-1])


def check(ok, what):
    say(("  PASS " if ok else "  FAIL ") + what)
    if not ok:
        failures.append(what)
    return ok


# Where the test's own records go (the black box and the trace): in memory, so
# that the instruments do not load the disk whose delays are being measured.
SCRATCH = "/dev/shm/s3-check-%d" % os.getpid()
atexit.register(shutil.rmtree, SCRATCH, True)


def fresh(name):
    path = os.path.join(RUNS, name)
    shutil.rmtree(path, ignore_errors=True)
    os.makedirs(path)
    scratch = os.path.join(SCRATCH, name)
    shutil.rmtree(scratch, ignore_errors=True)
    os.makedirs(scratch)
    return path


def records(rundir):
    return os.path.join(SCRATCH, os.path.basename(rundir))


class Index:
    cache = {}

    def __init__(self, name, **how):
        self.recs, self.ring = model.generate(**how)
        self.path = os.path.join(OUT, name + ".idx")
        model.write_index(self.path, self.recs)
        self.stats = {}
        self._expected = None

    @property
    def expected(self):
        if self._expected is None:
            self._expected = model.result_bytes(model.analyse(self.recs, stats=self.stats))
        return self._expected

    @classmethod
    def get(cls, name, **how):
        if name not in cls.cache:
            cls.cache[name] = cls(name, **how)
        return cls.cache[name]


def standard():
    """The index of the pass mark: 35,000 functions, one circle of 5,000."""
    return Index.get("standard", n=35000, circle=5000, seed=1, poison=3)


class Host:
    def __init__(self, index, rundir, quiet=False, prefix=(), connect=True, **opts):
        self.rundir = rundir
        args = list(prefix) + [BIN, "host", index.path if isinstance(index, Index) else index, rundir]
        args += ["%s=%d" % (k, v) for k, v in opts.items()]
        args.append("records=%s" % records(rundir))
        err = subprocess.DEVNULL if quiet else open(os.path.join(rundir, "host.err"), "ab")
        sock = os.path.join(rundir, "host.sock")
        if os.path.exists(sock):
            os.unlink(sock)
        self.proc = subprocess.Popen(args, stdout=err, stderr=err)
        if err is not subprocess.DEVNULL:
            err.close()
        self.client = None
        if connect:
            self.connect()

    def connect(self, limit=30.0):
        sock = os.path.join(self.rundir, "host.sock")
        end = time.monotonic() + limit
        while time.monotonic() < end:
            if self.proc.poll() is not None:
                break
            if os.path.exists(sock):
                try:
                    self.client = cl.Client(sock)
                    return
                except OSError:
                    pass
            time.sleep(0.005)
        raise cl.HostGone("the host did not come up (%s)" % self.proc.poll())

    def pid(self):
        # strace in front: the host is its child
        if os.path.basename(self.proc.args[0]) == "strace":
            return judge.children(self.proc.pid)[0]
        return self.proc.pid

    def stop(self):
        try:
            if self.client and self.proc.poll() is None:
                self.client.shutdown()
            self.proc.wait(10)
        except (cl.HostGone, subprocess.TimeoutExpired):
            self.proc.kill()
            self.proc.wait()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.stop()

    def result(self):
        self.client.dump()
        with open(os.path.join(self.rundir, "final.bin"), "rb") as f:
            return f.read()

    def log(self):
        return model.read_log(os.path.join(self.rundir, "commands.log"))[0]


def differences(a, b):
    if len(a) != len(b):
        return "lengths %d and %d" % (len(a), len(b))
    bad = [(i - 4) // 16 for i in range(4, len(a), 16) if a[i:i + 16] != b[i:i + 16]]
    return "%d functions differ, first %s" % (len(bad), bad[:5])


def expected_after(index, log):
    return model.result_bytes(model.analyse(model.replay(index.recs, log)))


class Killer(threading.Thread):
    """Kills random workers of one host with SIGKILL, from outside. It leaves
    alone a worker that is already failing for another reason, so that each
    injected fault is still seen for what it is."""

    def __init__(self, host_pid, rundir, every, seed=7):
        super().__init__(daemon=True)
        self.host_pid, self.every = host_pid, every
        self.box = os.path.join(records(rundir), "blackbox.bin")
        self.box_at, self.doomed = 0, set()
        self.rng = random.Random(seed)
        self.done = threading.Event()
        self.sent = 0

    def run(self):
        while not self.done.wait(self.rng.uniform(0.2, 1.8) * self.every):
            kids = judge.children(self.host_pid)
            if not kids:
                continue
            pid = self.rng.choice(kids)
            try:
                with open("/proc/%d/stat" % pid) as f:
                    if int(f.read().rsplit(")", 1)[1].split()[1]) != self.host_pid:
                        continue
                if self.failing(pid):
                    continue
                os.kill(pid, signal.SIGKILL)
                self.sent += 1
            except OSError:
                pass

    def failing(self, pid):
        try:
            with open(self.box, "rb") as f:
                f.seek(self.box_at)
                data = f.read()
            for at in range(0, len(data) - 15, 16):
                kind, inc = struct.unpack_from("<2I", data, at)
                if kind == 3:
                    self.doomed.add(inc)
            self.box_at += len(data) - len(data) % 16
            with open("/proc/%d/cmdline" % pid, "rb") as f:
                return int(f.read().split(b"\0")[2]) in self.doomed
        except (OSError, IndexError, ValueError):
            return False

    def stop(self):
        self.done.set()
        self.join()


def percentiles(samples):
    s = sorted(samples)

    def at(q):
        return 1000 * s[min(len(s) - 1, int(q * len(s)))]

    return "%d answers, median %.3f ms, p99 %.3f, p99.9 %.3f, max %.3f" % (
        len(s), at(0.5), at(0.99), at(0.999), 1000 * s[-1])


def turns(st):
    return ("host: longest loop turn %.1f ms (processor time in it %.1f ms), longest from accepted to on disk "
            "%.1f ms, longest sync %.1f ms" % (st["max_loop_us"] / 1000, st["turn_cpu_us"] / 1000,
                                               st["max_disk_us"] / 1000, st["max_sync_us"] / 1000))


# ---- results do not depend on who did the work ----------------------------

def run_first_analysis(plant=0):
    """The first analysis with a very short age. A group must not be promoted
    before everything it calls has had an answer, or the bottom-up order turns
    into guessing and groups are analysed again and again."""
    rd = fresh("first")
    with Host(standard(), rd, connect=False, workers=16, age_ms=1, plant=plant) as h:
        h.connect()
        h.client.wait_idle()
        st = h.client.stats()
        got = h.result()
    # the poisoned functions take a job with them three times and are then set
    # aside. A split group's combining is run again when its members' own work
    # assumed something else.
    return (got, st["dispatched"] - st["deaths"] - st["local_jobs"] - st["combine_again"],
            st["groups"] - st["quarantines"])


def stage_results():
    say("\n== results: 1 and 16 workers, random order, deaths going on ==")
    index = standard()
    want = index.expected
    say("  circle of %d: %d rounds, %d evaluations by the oracle" % (
        index.stats["size"], index.stats["rounds"], index.stats["evals"]))
    runs = [("1 worker", dict(workers=1)), ("16 workers", dict(workers=16)),
            ("16, random order", dict(workers=16, shuffle=1, seed=2)),
            ("16, inputs sent inline", dict(workers=16, inline=1)),
            ("16, every group in one job", dict(workers=16, split_at=ONE_JOB)),
            ("16, one function in a job", dict(workers=16, batch=1))]
    if not QUICK:
        runs += [("16, random order again", dict(workers=16, shuffle=1, seed=3)), ("2 workers", dict(workers=2)), ("5 workers, random order", dict(workers=5, shuffle=1, seed=9)),
                 ("1 worker, random order", dict(workers=1, shuffle=1, seed=4))]
    for name, opts in runs:
        rd = fresh("results")
        with Host(index, rd, **opts) as h:
            h.client.wait_idle()
            got = h.result()
        check(got == want, "%s: identical to the oracle%s" % (name, "" if got == want else " (%s)" % differences(got, want)))
    poisoned = Index.get("poisoned-circle", n=8000, circle=5000, seed=1, poison_ring=3)
    for workers in (1, 16):
        rd = fresh("results")
        with Host(poisoned, rd, quiet=True, workers=workers) as h:
            h.client.wait_idle()
            got = h.result()
            st = h.client.stats()
        check(got == poisoned.expected and st["quarantines"] == 3,
              "three functions inside the circle that always crash, %d worker(s): %d set aside, the rest of the circle answered%s" % (
                  workers, st["quarantines"], "" if got == poisoned.expected else " (%s)" % differences(got, poisoned.expected)))
    once, jobs, groups = run_first_analysis()
    check(once == want and jobs == groups,
          "with every waiting group promoted at once, each is still analysed once (%d groups, %d jobs that ran to the end)" % (groups, jobs))
    # with deaths going on until the very end
    for name, opts in (("16 workers with deaths going on", dict(workers=16, job_ms=500, hard_ms=2000)),
                       ("1 worker with deaths going on", dict(workers=1, job_ms=500, hard_ms=2000))):
        rd = fresh("results-deaths")
        with Host(index, rd, quiet=True, silence_ms=300, **opts) as h:
            budget = (300 if QUICK else 1500) if opts["workers"] > 1 else (40 if QUICK else 200)
            h.client.chaos(100000, budget, 0b11111110)
            killer = Killer(h.pid(), rd, 0.05)
            killer.start()
            h.client.wait_idle()
            killer.stop()
            got = h.result()
            deaths = h.client.stats()["deaths"]
        check(got == want, "%s (%d deaths): identical%s" % (name, deaths, "" if got == want else " (%s)" % differences(got, want)))


# ---- commands arriving while the analysis runs ------------------------------

def run_changes(plant=0, seconds=None):
    index = standard()
    rd = fresh("changes")
    seconds = seconds or (2.5 if QUICK else 12.0)
    rng = random.Random(11)
    with Host(index, rd, workers=16, plant=plant, work=40000, age_ms=300) as h:
        c = h.client
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            c.random_command(rng, len(index.recs), index.ring, wait=False)
            c.query(rng.randrange(len(index.recs)))
            c.drain()
            time.sleep(0.002)
        c.drain(wait_all=True)
        c.wait_idle()
        got = h.result()
        st = c.stats()
        log = h.log()
    lost = judge.acked_in_log(c, log)
    want = expected_after(index, log)
    return {"got": got, "want": want, "lost": lost, "stats": st, "commands": len(c.acked), "lat": c.latencies,
            "reads_": c.reads, "confirm": c.confirmations, "disk": c.disk_times}


def run_change_in_flight(plant=0, split_at=ONE_JOB):
    """One change lands while the circle's job is out, and nothing comes after it:
    only checking the job's result can put the answer right."""
    index = standard()
    rd = fresh("inflight")
    a, b = index.ring[0], index.ring[100]
    with Host(index, rd, workers=16, plant=plant, work=200000, split_at=split_at) as h:
        c = h.client
        c.wait_idle()
        c.stats(reset=True)
        before = c.stats()["stale"]
        c.send_command(model.C_SET_SEED, a, 12345)      # not waiting: the disk must not matter
        time.sleep(0.03)
        out = c.query(b)[1] == 1 and c.stats()["busy"] > 0
        c.send_command(model.C_SET_FLAGS, b, model.F_EXITS)
        c.drain(wait_all=True)
        c.wait_idle()
        got = h.result()
        stale = c.stats()["stale"] - before
        log = h.log()
    return {"out": out, "stale": stale, "got": got, "want": expected_after(index, log),
            "lost": judge.acked_in_log(c, log)}


def run_change_when_idle(plant=0):
    """One change inside the circle, with nothing else going on: the stored own
    work of that function no longer holds and must be done again."""
    index = standard()
    rd = fresh("idle-change")
    with Host(index, rd, workers=16, plant=plant) as h:
        c = h.client
        c.wait_idle()
        for k, f in enumerate(index.ring[:5]):
            c.command(model.C_SET_SEED, f, 777 + k)
            c.wait_idle()
        got = h.result()
        log = h.log()
    return got, expected_after(index, log)


def run_redo(plant=0, work=0, fact=True):
    """A circle whose members all have one argument count, taken from a single
    function outside it. Changing that function's count changes what every member
    assumed, which only combining the circle can show. With `fact` false only the
    number of one member changes, and no assumption with it."""
    recs, ring = model.against_the_order()
    path = os.path.join(OUT, "against.idx")
    model.write_index(path, recs)
    rd = fresh("redo")
    with Host(path, rd, connect=False, workers=16, plant=plant, work=work) as h:
        h.connect()
        c = h.client
        c.wait_idle(pause=0.002)
        c.stats(reset=True)
        before = c.stats()
        t0 = time.monotonic()
        if fact:
            c.command(model.C_SET_FLAGS, len(recs) - 1, model.F_LEAF | (3 << 8))
        else:
            c.command(model.C_SET_SEED, ring[100], 99)
        c.wait_idle(pause=0.002)
        took = time.monotonic() - t0
        after = c.stats()
        got = h.result()
        log = h.log()
    return {"got": got, "want": model.result_bytes(model.analyse(model.replay(recs, log))), "took": took,
            "funcs": after["local_funcs"] - before["local_funcs"],
            "again": after["combine_again"] - before["combine_again"]}


def stage_changes():
    say("\n== changes: commands while analysing ==")
    r = run_change_in_flight()
    check(r["out"] and r["stale"] >= 1, "a change made while the circle's job was out: its result was rejected (%d)" % r["stale"])
    check(r["got"] == r["want"] and not r["lost"], "and the answers equal the oracle's")
    got, want = run_change_when_idle()
    check(got == want, "changes inside the circle, one at a time: the changed function's own work is redone%s" % (
        "" if got == want else " (%s)" % differences(got, want)))
    r = run_redo()
    check(r["got"] == r["want"] and r["funcs"] >= 5000 and r["again"] >= 1,
          "a change outside that alters what every member of a circle assumed: found when combining, "
          "%d functions' own work redone (combined again %d)" % (r["funcs"], r["again"]))
    r = run_redo(fact=False)
    check(r["got"] == r["want"] and r["funcs"] == 1,
          "a change to one member that alters no assumption: only its own work is redone (%d)" % r["funcs"])
    r = run_changes()
    st = r["stats"]
    say("  %d commands on disk; jobs: %d accepted, %d rejected as stale, %d given out as provisional, %d discarded" % (
        r["commands"], st["accepted"], st["stale"], st["provisional"], st["discarded"]))
    say("  call graph recomputed %d times, %.2f ms each" % (
        st["sccs_runs"], st["sccs_us"] / max(1, st["sccs_runs"]) / 1000))
    say("  " + turns(st))
    say("  " + percentiles(r["lat"]))
    check(st["stale"] > 0, "some results were out of date when they came back (the path was used)")
    check(not r["lost"], "every command said to be on disk is in the log")
    check(r["got"] == r["want"], "final answers equal the oracle's for the program as changed%s" % (
        "" if r["got"] == r["want"] else " (%s)" % differences(r["got"], r["want"])))


# ---- a change republishes only its segments ---------------------------------

def run_segments(plant=0):
    index = standard()
    rd = fresh("segments")
    recs = [list(r) for r in index.recs]
    base = model.analyse(recs)
    callers = collections.defaultdict(list)
    for f, r in enumerate(recs):
        for c in r[4::2]:
            callers[c].append(f)
    ring = set(index.ring)
    groups = model.components(recs)
    single = [g[0] for g in groups if len(g) == 1 and not recs[g[0]][1] & model.F_POISON]
    picks = [next(f for f in single if not callers[f]),                      # nobody calls it
             next(f for f in single if 0 < len(callers[f]) <= 3 and f not in ring),
             index.ring[7],                                                  # inside the circle
             max(single, key=lambda f: len(callers[f]))]                     # called by very many
    nseg = (len(recs) + 254) // 255
    results = []
    with Host(index, rd, workers=16, plant=plant) as h:
        c = h.client
        c.wait_idle()
        for i, f in enumerate(picks):
            before = model.analyse(recs)
            model.apply(recs, model.C_SET_SEED, f, 0x1234 + i, 0)
            after = model.analyse(recs)
            changed = [x for x in range(len(recs)) if before[x] != after[x]]
            want = {("body", f // 255)} | {("sum", x // 255) for x in changed}
            c.seglog(reset=True)
            ran = c.stats()["dispatched"]
            c.command(model.C_SET_SEED, f, 0x1234 + i)
            c.wait_idle()
            log = c.seglog()
            got = set(log)
            results.append((f, len(changed), want, got, len(log), c.stats()["dispatched"] - ran))
        c.seglog(reset=True)
        ran = c.stats()["dispatched"]
        c.command(model.C_RENAME, picks[1], 99)
        c.wait_idle()
        renamed = (c.seglog(), c.stats()["dispatched"] - ran)
    return results, renamed, nseg


def stage_segments():
    say("\n== segments: one change republishes only its own ==")
    results, renamed, nseg = run_segments()
    say("  %d body and %d answer segments in all" % (nseg, nseg))
    for f, changed, want, got, writes, jobs in results:
        check(got == want, "function %d changed: %d answers changed, %d segments expected, %d republished (%d writes, %d jobs)" % (
            f, changed, len(want), len(got), writes, jobs))
    check(renamed == ([], 0), "a rename republishes nothing and runs no job")


# ---- nothing starves --------------------------------------------------------

def run_starve(plant=0, seconds=None):
    """A steady stream of changes to members of the circle, each arriving much
    faster than the circle's job can finish."""
    index = standard()
    rd = fresh("starve")
    seconds = seconds or (6.0 if QUICK else 30.0)
    rng = random.Random(5)
    watch = index.ring[0]
    with Host(index, rd, workers=16, plant=plant, work=1000000, age_ms=300) as h:
        c = h.client
        c.wait_idle()
        c.stats(reset=True)
        before = c.stats()
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            # redoing one function and combining the circle takes some
            # milliseconds; a change inside the circle arrives every half of one
            f = index.ring[rng.randrange(len(index.ring))]
            c.send_command(model.C_SET_SEED, f, rng.getrandbits(32))
            c.query(watch)
            c.drain()
            time.sleep(0.0005)
        after = c.stats()
        c.drain(wait_all=True)
        c.wait_idle()
        got = h.result()
        log = h.log()
    return {"provisional": after["provisional"] - before["provisional"],
            "accepted": after["accepted"] - before["accepted"],
            "stale": after["stale"] - before["stale"], "wait_us": after["max_starve_us"],
            "answers": after["big_answers"] - before["big_answers"], "big_wait_us": after["big_wait_us"], "seconds": seconds, "got": got, "want": expected_after(index, log), "lat": c.latencies}


STARVE_BOUND_US = 3000000


def starve_holds(r):
    # the circle cannot be answered at all if no answer was counted for it
    return r["wait_us"] < STARVE_BOUND_US and r["answers"] >= 2


def stage_starve():
    say("\n== starvation: a steady stream of changes inside the circle of 5,000 ==")
    r = run_starve()
    say("  %d stale results, %d provisional ones given out, %d other jobs accepted" % (
        r["stale"], r["provisional"], r["accepted"]))
    say("  longest any group went without an answer: %.0f ms, the circle of 5,000: %.0f ms; the circle was answered %d times" % (
        r["wait_us"] / 1000, r["big_wait_us"] / 1000, r["answers"]))
    check(r["stale"] >= 10, "the stream did outrun the circle's job: %d of its results were already out of date" % r["stale"])
    check(starve_holds(r), "no group went more than %d ms without an answer" % (STARVE_BOUND_US // 1000))
    check(r["got"] == r["want"], "final answers correct once the stream stopped")


# ---- forced worker deaths ----------------------------------------------------

def run_deaths(target, plant=0, latency=True):
    index = standard()
    rd = fresh("deaths")
    rng = random.Random(23)
    t0 = time.monotonic()
    # a fraction of a millisecond of work for each function, so that workers are
    # really in the middle of something when they die
    with Host(index, rd, quiet=True, workers=16, plant=plant, work=2000000, silence_ms=400, job_ms=500, hard_ms=5000, age_ms=1000) as h:
        c = h.client
        c.stats(reset=True)
        c.chaos(150000, target * 2, 0b11111110)
        killer = Killer(h.pid(), rd, 0.02)
        killer.start()
        last = 0
        while True:
            done, dirty, _ = c.idle()
            if c.stats()["deaths_blamed"] >= target + target // 50 + 10:
                break
            if done or dirty < 2000:
                c.command(model.C_TOUCH_ALL)
                last += 1
            c.random_command(rng, len(index.recs), index.ring, structure=0.02)
            c.query(rng.randrange(len(index.recs)))
            time.sleep(0.004)
            if time.monotonic() - t0 > 900:
                break
        killer.stop()
        c.chaos(0, 0, 0)
        c.drain(wait_all=True)
        lat, confirm, reads = list(c.latencies), list(c.confirmations), list(c.reads)
        disk = list(c.disk_times)
        c.wait_idle()
        st = c.stats()
        got = h.result()
        log = h.log()
        alive = h.proc.poll() is None
    j = judge.blame(records(rd))
    j.update(lost=judge.acked_in_log(c, log), got=got, want=expected_after(index, log), lat=lat, alive=alive,
             confirm=confirm, reads=reads, disk=disk,
             stats=st, killer=killer.sent, seconds=time.monotonic() - t0, commands=len(c.acked), touches=last,
             strays=judge.stray_workers({h.proc.pid}))
    return j


def stage_deaths():
    target = 700 if QUICK else 10000
    say("\n== deaths: %d forced worker deaths with 16 jobs running ==" % target)
    r = run_deaths(target)
    st = r["stats"]
    say("  %.0f s; %d worker deaths, %d with a job lost, %d idle; %d kills sent from outside" % (
        r["seconds"], r["deaths"], r["with_job"], r["idle"], r["killer"]))
    say("  lost jobs by fault: " + ", ".join("%s %d" % kv for kv in sorted(r["by_kind"].items())))
    say("  how the host saw them: " + ", ".join("%s %d" % kv for kv in sorted(r["cause"].items())))
    busy = sorted(r["busy"])
    say("  jobs running at each death: median %d, mean %.1f, 10th percentile %d" % (
        busy[len(busy) // 2], sum(busy) / len(busy), busy[len(busy) // 10]))
    say("  local jobs %d with %d functions; combined again %d times" % (
        st["local_jobs"], st["local_funcs"], st["combine_again"]))
    say("  commands on disk %d; jobs accepted %d, stale %d, provisional %d, discarded %d; quarantines %d" % (
        r["commands"], st["accepted"], st["stale"], st["provisional"], st["discarded"], st["quarantines"]))
    say("  attacks on the snapshot from a worker: %d, of which wrote: %d" % (r["attacks"], r["attacks_that_wrote"]))
    say("  deaths after the start was reported but before it was noted: %d" % r["window"])
    say("  queries:       " + percentiles(r["reads"]))
    say('  "accepted":    ' + percentiles(r["confirm"]))
    say('  "on disk":     %s; slowest sync %.1f ms' % (percentiles(r["disk"]), st["max_sync_us"] / 1000))
    say("  " + turns(st))
    say("  hangs by kind: " + ", ".join("%s %d" % kv for kv in sorted(r["hang_ways"].items())))
    if r["slow"]:
        say("  %d turns of the host's loop took over 100 ms; the worst: %s" % (
            len(r["slow"]), "; ".join(sorted(r["slow"], key=lambda x: -max(int(v) for v in x.split()[1:] if v.isdigit()))[:4])))
    if not QUICK:
        check(len(r["hang_ways"]) == 3, "workers hung in all three ways: spinning silently, spinning and reporting, asleep")
    check(r["with_job"] >= target, "%d deaths that took a job with them (wanted %d)" % (r["with_job"], target))
    floor = target // 20
    kills = r["by_kind"]["kill-outside"] + r["by_kind"]["kill-self"]
    spread = {"index traps": r["by_kind"]["trap"], "stack overflow": r["by_kind"]["stack"],
              "memory exhaustion": r["by_kind"]["memory"], "hangs": r["by_kind"]["hang"], "kill -9": kills}
    check(all(v >= floor for v in spread.values()), "every kind at least %d: %s" % (
        floor, ", ".join("%s %d" % kv for kv in spread.items())))
    check(not r["wrong"], "the right job blamed every time (%d wrong%s)" % (len(r["wrong"]), ": " + "; ".join(r["wrong"][:3]) if r["wrong"] else ""))
    check(r["survivors"] == 0, "every faulted worker was noticed (%d were not)" % r["survivors"])
    check(r["false_hangs"] == 0, "no worker was killed as hung without hanging (%d)" % r["false_hangs"])
    check(r["attacks"] > 0 and r["attacks_that_wrote"] == 0, "no worker could change the snapshot")
    check(not r["lost"], "no command said to be on disk is lost")
    check(r["alive"] and not r["strays"], "the host survived and no worker was left over")
    check(r["got"] == r["want"], "final answers equal the oracle's%s" % ("" if r["got"] == r["want"] else " (%s)" % differences(r["got"], r["want"])))
    check(max(r["reads"]) < 0.1, "no answer to a query slower than 100 ms (slowest %.1f ms)" % (1000 * max(r["reads"])))
    check(max(r["confirm"]) < 0.1, 'no "accepted" slower than 100 ms (slowest %.1f ms)' % (1000 * max(r["confirm"])))


# ---- killing the host ---------------------------------------------------------

def host_cycle(index, rd, c_id, rng, plant=0, crash=0, crash_at=0, kill_after=None, starting=False,
               owed=None, **opts):
    """Start a host, send commands until it dies. Returns the host, the client and
    what the new host said about the runs still asked after.

    `kill_after` counts from the start of the process when `starting`, so that the
    kill can land while the host is loading, and otherwise from the first command
    said to be on disk, however long a slow disk made that take."""
    h = Host(index, rd, quiet=True, connect=False, workers=16, plant=plant, crash=crash, crash_at=crash_at,
             work=2000, **opts)
    timer = None
    if kill_after is not None and starting:
        timer = threading.Timer(kill_after, h.proc.kill)
        timer.start()
    c = None
    told = []
    try:
        h.connect()
        c = h.client
        c.id = c_id
        for old in owed or ():
            told.append((old, c.survivors(old["id"], old["epoch"])))
        for k in range(100000):
            if crash:
                # one at a time, so that the chosen command is the one in flight
                c.random_command(rng, len(index.recs), index.ring)
            else:
                while len(c.pending) >= 16:
                    c.drain()
                    time.sleep(0.0002)
                c.random_command(rng, len(index.recs), index.ring, wait=False)
                c.drain()
                if timer is None and c.acked:
                    timer = threading.Timer(kill_after, h.proc.kill)
                    timer.start()
            if k % 7 == 6:
                c.query(rng.randrange(len(index.recs)))
    except cl.HostGone:
        pass
    finally:
        if c:
            try:
                c.drain()       # what left the host before it died
            except cl.HostGone:
                pass
        if timer:
            timer.join()
        h.proc.kill()
        h.proc.wait()
        if c:
            c.close()
    return h, c, told


def power_loss(rd, rng, worst=False):
    """Cut off some or all of what the log holds beyond the last sync, as a power
    failure would. Returns the bytes cut."""
    log_path = os.path.join(rd, "commands.log")
    if not os.path.exists(log_path):
        return 0
    try:
        with open(os.path.join(records(rd), "synced"), "rb") as f:
            synced = struct.unpack("<Q", f.read(8).ljust(8, b"\0"))[0]
    except OSError:
        synced = 0
    size = os.path.getsize(log_path)
    synced = min(synced, size)
    keep = synced if worst or rng.random() < 0.5 else rng.randrange(synced, size + 1)
    os.truncate(log_path, keep)
    return size - keep


class Ledger:
    """What the clients of hosts that have died were told, and whether it holds."""

    def __init__(self):
        self.on_disk = {}      # (client, seq) -> command said to be on disk
        self.broken = 0        # numbers said to be on disk that the log does not reach
        self.owed = []         # runs whose survivors are still to be asked for
        self.accepted = self.lost = self.asked = 0
        self.wrong = []        # answers about survivors that do not match the log

    def take(self, c, log):
        if not c:
            return
        for s, kind, func, a1, a2 in c.acked:
            self.on_disk[(c.id, s)] = (kind, func, a1, a2)
        if len(log) < c.disk:
            self.broken += 1
        if c.accepted:
            self.accepted += len(c.accepted)
            self.owed.append({"id": c.id, "epoch": c.epoch, "accepted": list(c.accepted), "lsn": dict(c.lsn),
                              "unanswered": {s: v[1:] for s, v in c.pending.items()}})

    def judge(self, told, log):
        """The new host's account of an old run, against the log itself."""
        have = {}
        for x in log:
            have.setdefault(x["client"], {})[x["seq"]] = (x["kind"], x["func"], x["a1"], x["a2"])
        for old, (last, cseq) in told:
            self.asked += 1
            found = have.get(old["id"], {})
            sent = {s: (k, f, a, b) for s, k, f, a, b in old["accepted"]}
            sent.update(old["unanswered"])
            # all of them up to the number the host gave, and none after it
            if found != {s: v for s, v in sent.items() if s <= cseq}:
                self.wrong.append("client %d: the log has %d commands, the host's answer says up to %d" % (
                    old["id"], len(found), cseq))
            for s, *_ in old["accepted"]:
                survived = old["lsn"][s] <= last
                self.lost += not survived
                if survived != (s in found):
                    self.wrong.append("client %d command %d: record %d, host says survivors end at %d" % (
                        old["id"], s, old["lsn"][s], last))
            self.owed.remove(old)


def run_host_kills(cycles, plant=0, crash=0, rd_name="hostkill", power=True):
    index = standard()
    rd = fresh(rd_name)
    rng = random.Random(31)
    book = Ledger()
    pids, torn, ready, cut = set(), 0, 0, 0
    log_path = os.path.join(rd, "commands.log")

    def read():
        return model.read_log(log_path)[0] if os.path.exists(log_path) else []

    for i in range(cycles):
        before = read()
        owed = book.owed[:4]
        if crash:
            h, c, told = host_cycle(index, rd, i + 1, rng, plant=plant, crash=crash, owed=owed,
                                    crash_at=rng.randrange(1, 40))
        elif i % 5 == 0:
            h, c, told = host_cycle(index, rd, i + 1, rng, plant=plant, starting=True, owed=owed,
                                    kill_after=rng.uniform(0.0, 0.1))
        else:
            h, c, told = host_cycle(index, rd, i + 1, rng, plant=plant, owed=owed,
                                    kill_after=rng.uniform(0.0, 0.25))
        pids.add(h.proc.pid)
        # an old run's records do not change, so the log from before this cycle
        # or from after it will do
        book.judge(told, before)
        if power:
            cut += power_loss(rd, rng)
        if c:
            ready += 1
            book.take(c, read())
        # a write cut off half way: rubbish after the last good record
        if not crash and rng.random() < 0.3 and os.path.exists(log_path):
            with open(log_path, "ab") as f:
                f.write(os.urandom(rng.randrange(1, 31)))
            torn += 1
    # at the end: everything said to be on disk in any cycle is still there, the
    # last runs are accounted for, and the state is right
    got = want = None
    if plant == 0:
        with Host(index, rd, workers=16) as h:
            told = [(old, h.client.survivors(old["id"], old["epoch"])) for old in book.owed[:]]
            book.judge(told, read())
            h.client.wait_idle()
            got = h.result()
        want = expected_after(index, read())
    log = read()
    have = {(x["client"], x["seq"]): (x["kind"], x["func"], x["a1"], x["a2"]) for x in log}
    missing = sum(1 for k, v in book.on_disk.items() if have.get(k) != v)
    time.sleep(0.3)
    return {"cycles": cycles, "ready": ready, "missing": missing, "broken": book.broken, "torn": torn,
            "acked": len(book.on_disk), "accepted": book.accepted, "lost_accepted": book.lost,
            "asked": book.asked, "wrong": book.wrong, "cut": cut, "records": len(log), "got": got, "want": want,
            "strays": judge.stray_workers(pids)}


def run_replay_sync(plant=0):
    """A host dies with a record written and not synced. The next one reports it
    as on disk without accepting anything, and the power fails."""
    index = standard()
    rd = fresh("replay-sync")
    rng = random.Random(8)
    host_cycle(index, rd, 1, rng, crash=1, crash_at=5)
    log_path = os.path.join(rd, "commands.log")
    unsynced = os.path.getsize(log_path)
    with Host(index, rd, quiet=True, workers=2, plant=plant) as h:
        claim = h.client.query(0)[7]
        h.proc.kill()
        h.proc.wait()
    cut = power_loss(rd, rng, worst=True)
    have = len(model.read_log(log_path)[0])
    return {"claim": claim, "have": have, "cut": cut, "size": unsynced}


def stage_hostkill():
    cycles = 25 if QUICK else 1000
    say("\n== host kills: kill -9 on the host %d times, each followed by a power failure's loss ==" % cycles)
    t0 = time.monotonic()
    r = run_host_kills(cycles)
    say("  %.0f s; %d cycles reached a connection; %d commands accepted, %d said to be on disk, %d records in the log" % (
        time.monotonic() - t0, r["ready"], r["accepted"], r["acked"], r["records"]))
    say("  power failures cut %d bytes of unsynced log; %d torn tails added" % (r["cut"], r["torn"]))
    check(r["ready"] >= cycles // 2 and r["acked"] >= cycles * 5,
          "enough happened for the test to mean something: %d of %d kills hit a connected host, %d commands on disk" % (
              r["ready"], cycles, r["acked"]))
    check(r["missing"] == 0 and r["broken"] == 0, "nothing said to be on disk was ever lost (%d commands, %d numbers)" % (
        r["missing"], r["broken"]))
    check(r["asked"] > 0 and not r["wrong"],
          "a later host said exactly which accepted commands did not survive (%d runs asked about, %d lost, %d wrong%s)" % (
              r["asked"], r["lost_accepted"], len(r["wrong"]), ": " + r["wrong"][0] if r["wrong"] else ""))
    check(r["got"] == r["want"], "after the last restart the answers equal the oracle's")
    check(not r["strays"], "no worker outlived its host")
    index = standard()
    rd = fresh("twice")
    with Host(index, rd) as h:
        second = subprocess.run([BIN, "host", index.path, rd], capture_output=True, timeout=30)
        h.client.query(1)
    check(second.returncode != 0 and b"another host" in second.stderr, "a second host on the same project is refused")
    say("  at chosen points:")
    lost = 0
    for point, name in ((4, "before writing"), (3, "halfway through writing"), (1, "after writing, before syncing"),
                        (2, "right after saying on disk")):
        r = run_host_kills(2 if QUICK else 40, crash=point)
        lost += r["lost_accepted"]
        check(r["missing"] == 0 and r["broken"] == 0 and not r["wrong"],
              "killed %s, %d times: %d on disk, none of them lost; %d accepted ones lost and each reported" % (
                  name, r["cycles"], r["acked"], r["lost_accepted"]))
    check(lost > 0, "accepted commands really were lost in these (%d), so the account of them was tested" % lost)
    r = run_replay_sync()
    check(r["claim"] > 0 and r["have"] >= r["claim"],
          "what a restarted host reports as on disk survives a power failure (claimed %d, log has %d)" % (
              r["claim"], r["have"]))


# ---- confirmation only after the data is on disk ------------------------------

def run_fsync(plant=0):
    index = Index.get("small", n=2000, circle=200, seed=4)
    rd = fresh("fsync")
    trace = os.path.join(rd, "strace.txt")
    prefix = ["strace", "-f", "-o", trace, "-y", "-xx", "-s", "512", "-e", "trace=write,fdatasync,sendto"]
    rng = random.Random(2)
    with Host(index, rd, prefix=prefix, workers=4, plant=plant) as h:
        for i in range(100):
            h.client.random_command(rng, len(index.recs))
            h.client.query(i)
            h.client.drain(wait_all=True)
        h.client.wait_idle()
    return judge.fsync_order(trace)


def stage_fsync():
    say('\n== order of writing, syncing and saying "on disk" (system call trace) ==')
    r = run_fsync()
    check(r["claims"] >= 180 and r["records"] >= r["highest"] >= 80 and r["before_sync"] == 0,
          "%d messages saying what is on disk (up to record %d of %d written), %d of them before the sync" % (
              r["claims"], r["highest"], r["records"], r["before_sync"]))


# ---- two replies -------------------------------------------------------------

def run_slow_disk():
    index = standard()
    rd = fresh("slow-disk")
    rng = random.Random(13)
    behind = 0
    with Host(index, rd, workers=16, sync_delay_ms=400) as h:
        c = h.client
        end = time.monotonic() + (2.0 if QUICK else 8.0)
        while time.monotonic() < end:
            c.random_command(rng, len(index.recs), index.ring)
            q = c.query(rng.randrange(len(index.recs)))
            behind += q[7] < q[6]
            time.sleep(0.01)
        c.drain(wait_all=True)
        return list(c.confirmations), list(c.reads), list(c.disk_times), behind


def stage_replies():
    say("\n== two replies, on a disk made to take 400 ms for every sync ==")
    accepted, reads, disk, behind = run_slow_disk()
    say('  "accepted": ' + percentiles(accepted))
    say('  "on disk":  ' + percentiles(disk))
    say("  queries:    " + percentiles(reads))
    check(max(accepted) < 0.1 and max(reads) < 0.1,
          '"accepted" and queries do not wait for the disk (slowest %.1f and %.1f ms)' % (
              1000 * max(accepted), 1000 * max(reads)))
    check(min(disk) >= 0.4 and behind > 0,
          '"on disk" does wait for it, and answers say what is not on disk yet (quickest %.0f ms; %d answers ahead of the disk)' % (
              1000 * min(disk), behind))


# ---- workers that are slow to die --------------------------------------------

def run_slow_deaths(plant=0, rounds=None):
    """All 16 workers are killed at once, again and again, and each takes 150 ms
    to die, as a low priority process may on a busy machine."""
    index = standard()
    rd = fresh("slow-deaths")
    rng = random.Random(19)
    rounds = rounds or (8 if QUICK else 40)
    with Host(index, rd, quiet=True, workers=16, plant=plant, work=200000, slow_death_ms=150) as h:
        c = h.client
        for _ in range(rounds):
            for pid in judge.children(h.pid()):
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
            end = time.monotonic() + 0.25
            while time.monotonic() < end:
                c.random_command(rng, len(index.recs), index.ring, structure=0.02)
                c.query(rng.randrange(len(index.recs)))
                time.sleep(0.003)
        c.drain(wait_all=True)
        c.wait_idle()
        got = h.result()
        st = c.stats()
        log = h.log()
    return {"accepted": list(c.confirmations), "reads": list(c.reads), "stats": st, "got": got,
            "want": expected_after(index, log)}


def stage_slowdeaths():
    say("\n== workers that take 150 ms to die, all 16 killed at once ==")
    r = run_slow_deaths()
    say("  %d deaths; queries: %s" % (r["stats"]["deaths"], percentiles(r["reads"])))
    say("  " + turns(r["stats"]))
    check(r["stats"]["deaths"] >= 80, "the workers did die (%d)" % r["stats"]["deaths"])
    check(max(r["reads"]) < 0.1 and max(r["accepted"]) < 0.1,
          "the host never waits for one (slowest query %.1f ms, slowest \"accepted\" %.1f ms)" % (
              1000 * max(r["reads"]), 1000 * max(r["accepted"])))
    check(r["got"] == r["want"], "final answers equal the oracle's")


# ---- memory -------------------------------------------------------------------

PRIVATE_BOUND_KB = 1536


def measure_memory(index, workers, plant=0, inline=0):
    rd = fresh("memory")
    with Host(index, rd, workers=workers, plant=plant, work=20000, inline=inline) as h:
        c = h.client
        c.wait_idle()
        c.command(model.C_TOUCH_ALL)
        c.wait_idle()
        time.sleep(0.1)
        pid = h.pid()
        kids = judge.children(pid)
        limits = [judge.data_limit(pid)] + [judge.data_limit(k) for k in kids]
        out = {"limits": limits, "host": judge.rollup(pid), "workers": [judge.rollup(k) for k in kids],
               "peak": [judge.peak_rss(k) for k in kids], "map": [judge.snapshot_mapping(k) for k in kids],
               "arena": c.stats()["arena_bytes"], "live_pages": c.stats()["live_pages"]}
    return out


def describe_memory(m, label):
    w = m["workers"]
    private = sorted(x["private"] for x in w)
    total = m["host"]["pss"] + sum(x["pss"] for x in w)
    say("  %-24s host: private %d KB, shared %d KB | workers: private median %d KB, largest %d KB; "
        "shared median %d KB; all processes (PSS) %d KB" % (
            label, m["host"]["private"], m["host"]["shared"], statistics.median(private), private[-1],
            statistics.median(x["shared"] for x in w), total))
    mapped = sorted(r for r, _ in m["map"])
    if mapped and mapped[-1]:
        say("  %-24s snapshot resident per worker: median %d KB, of which private %d KB" % (
            "", statistics.median(mapped), sum(p for _, p in m["map"])))
    return private, total


def memory_holds(small, big):
    """Ordinary workers stay small whatever their number and the size of the index."""
    fine = True
    for m in (small, big):
        private = sorted(x["private"] for x in m["workers"])
        # all but the one that happened to do the circle
        fine = fine and max(private[:-1]) <= PRIVATE_BOUND_KB
    return fine


def stage_memory():
    say("\n== memory: shared and private, from /proc smaps ==")
    index = standard()
    double = Index.get("double", n=70000, circle=5000, seed=1)
    counts = (1, 16) if QUICK else (1, 4, 8, 16)
    seen = {}
    for n in counts:
        seen[n] = measure_memory(index, n)
        describe_memory(seen[n], "35,000, %d workers" % n)
    big = measure_memory(double, 16)
    describe_memory(big, "70,000, 16 workers")
    say("  snapshot arena: %.1f MB for 35,000 functions, %.1f MB for 70,000" % (seen[16]["arena"] / 1e6, big["arena"] / 1e6))
    say("  most memory any worker ever held (resident): %d KB" % max(seen[16]["peak"] + big["peak"]))
    priv16 = sorted(x["private"] for x in seen[16]["workers"])
    total1 = seen[1]["host"]["pss"] + sum(x["pss"] for x in seen[1]["workers"])
    total16 = seen[16]["host"]["pss"] + sum(x["pss"] for x in seen[16]["workers"])
    say("  16 workers use %d KB more than 1: %.0f KB for each extra worker" % (total16 - total1, (total16 - total1) / 15))
    limits = seen[16]["limits"]
    check(limits[0] == "unlimited" and set(limits[1:]) == {str(128 * 1048576)},
          "the data limit is on every worker (128 MB) and not on the host (%s)" % limits[0])
    check(memory_holds(seen[16], big), "every worker but the one that did the circle holds at most %d KB private (largest of those %d KB)" % (
        PRIVATE_BOUND_KB, priv16[-2]))
    check(statistics.median(x["private"] for x in big["workers"]) <= statistics.median(priv16) * 1.25 + 256,
          "private memory per worker does not grow when the index doubles")
    check(sum(p for _, p in seen[16]["map"]) == 0, "no page of the snapshot is private to a worker")


# ---- what it costs --------------------------------------------------------------

def timed(index, **opts):
    rd = fresh("speed")
    with Host(index, rd, connect=False, **opts) as h:
        h.connect()
        t0 = time.monotonic()
        h.client.wait_idle(pause=0.002)
        wall = time.monotonic() - t0
        st = h.client.stats()
    return wall, st


def stage_speed():
    say("\n== cost: analysing 35,000 functions from nothing (timings are noisy: other load) ==")
    say("  load average now: %.1f" % os.getloadavg()[0])
    index = standard()
    repeats = 1 if QUICK else 5
    works = (0,) if QUICK else (0, 100000, 4000000)
    for work in works:
        for label, opts in (("1 worker, shared memory", dict(workers=1)), ("16 workers, shared memory", dict(workers=16)),
                            ("1 worker, inline", dict(workers=1, inline=1)), ("16 workers, inline", dict(workers=16, inline=1))):
            if QUICK and opts["workers"] == 1:
                continue
            if work >= 4000000 and opts["workers"] == 1 and opts.get("inline"):
                continue
            walls, st = [], None
            for _ in range(repeats if not (work >= 4000000 and opts["workers"] == 1) else 1):
                wall, st = timed(index, work=work, **opts)
                walls.append(wall)
            say("  work %7d, %-26s %.3f s (%.3f to %.3f, %d runs); host CPU %.0f ms = %.1f us a job; "
                "job messages %.1f MB, results %.1f MB, snapshot writes %.1f MB" % (
                    work, label + ":", statistics.median(walls), min(walls), max(walls), len(walls),
                    st["cpu_us"] / 1000, st["cpu_us"] / max(1, st["dispatched"]),
                    st["job_bytes"] / 1e6, st["result_bytes"] / 1e6, st["bytes_published"] / 1e6))


# ---- latency, repeated -------------------------------------------------------------

def stage_split():
    # measurements only; the checks on redoing own work are in "changes"
    if QUICK:
        return
    say("\n== the circle of 5,000 at 0.43 ms of work a function: 16 workers against 1 ==")
    say("  load average now: %.1f" % os.getloadavg()[0])
    alone = Index.get("circle-shortcuts", n=5000, circle=5000, seed=1, back=0.2, chords=0.02, gateways=0.01)
    cases = [("the circle of 5,000 and nothing else", alone), ("all 35,000 functions", standard())]
    for label, index in cases:
        took = {}
        for how, opts in (("1 worker", dict(workers=1)), ("16 workers", dict(workers=16)),
                          ("16 workers, circle in one job", dict(workers=16, split_at=ONE_JOB))):
            walls = []
            for _ in range(2 if how == "1 worker" else 5):
                wall, st = timed(index, work=4000000, **opts)
                walls.append(wall)
            took[how] = statistics.median(walls)
            say("  %s, %-30s %.3f s (%.3f to %.3f, %d runs); %d local jobs with %d functions, combined again %d times" % (
                label, how + ":", took[how], min(walls), max(walls), len(walls),
                st["local_jobs"], st["local_funcs"], st["combine_again"]))
        say("  %s: 16 workers are %.1f times as fast as 1, and %.1f times as fast as with the circle in one job" % (
            label, took["1 worker"] / took["16 workers"], took["16 workers, circle in one job"] / took["16 workers"]))
    # what a change costs once everything is analysed
    for label, fact in (("one member changed, no assumption altered", False),
                        ("every member's assumption altered from outside", True)):
        runs = [run_redo(work=4000000, fact=fact) for _ in range(5)]
        say("  a change in a circle of 5,000, %s: settled in %.0f ms (%.0f to %.0f), %d functions redone" % (
            label, 1000 * statistics.median(r["took"] for r in runs), 1000 * min(r["took"] for r in runs),
            1000 * max(r["took"] for r in runs), runs[0]["funcs"]))
        check(all(r["got"] == r["want"] for r in runs), "and the answers equal the oracle's")


def stage_latency():
    if QUICK:
        return
    say("\n== latency while analysing and taking commands, five runs ==")
    rows = []
    for i in range(5):
        r = run_changes(seconds=8.0)
        st = r["stats"]
        say('  run %d, load %.1f: queries max %.1f ms, "accepted" max %.1f ms, "on disk" max %.1f ms, slowest sync '
            "%.1f ms, longest loop turn %.1f ms (processor %.1f ms), %d commands" % (
                i + 1, os.getloadavg()[0], 1000 * max(r["reads_"]), 1000 * max(r["confirm"]), 1000 * max(r["disk"]),
                st["max_sync_us"] / 1000, st["max_loop_us"] / 1000, st["turn_cpu_us"] / 1000, len(r["confirm"])))
        rows.append((max(r["reads_"]), max(r["confirm"])))
    check(all(q < 0.1 for q, _ in rows), "no query slower than 100 ms in any run")
    check(all(c < 0.1 for _, c in rows), 'no "accepted" slower than 100 ms in any run')


# ---- the same design with a larger program ------------------------------------------

def stage_scale():
    if QUICK:
        return
    say("\n== larger programs: what a change and a job cost (16 workers, no made-up work) ==")
    for n in (35000, 140000, 560000):
        index = Index.get("scale-%d" % n, n=n, circle=5000, seed=1)
        for label, inline in (("shared memory", 0), ("inline", 1)):
            rd = fresh("scale")
            t0 = time.monotonic()
            with Host(index, rd, connect=False, workers=16, inline=inline) as h:
                h.connect(limit=120)
                up = time.monotonic() - t0
                h.client.wait_idle(limit=900, pause=0.01)
                total = time.monotonic() - t0
                st = h.client.stats(reset=True)
                before_lat = len(h.client.latencies)
                rng = random.Random(3)
                for _ in range(40):
                    h.client.command(model.C_ADD_CALL, rng.randrange(n), rng.randrange(n), model.ALL << 4)
                    h.client.query(rng.randrange(n))
                h.client.wait_idle(limit=900)
                after = h.client.stats()
                worst = max(h.client.latencies[before_lat:])
                mem = judge.rollup(h.pid())
            say("  %7d functions, %-14s ready %.2f s, analysed %.2f s, %.0f MB written to the snapshot (%.0f KB a job), "
                "host %.1f us a job, %d MB private; a new call costs %.1f ms of regrouping, worst answer %.1f ms" % (
                    n, label + ":", up, total, st["bytes_published"] / 1e6, st["bytes_published"] / 1e3 / max(1, st["dispatched"]),
                    st["cpu_us"] / max(1, st["dispatched"]), mem["private"] // 1024,
                    (after["sccs_us"] - st["sccs_us"]) / max(1, after["sccs_runs"] - st["sccs_runs"]) / 1000, worst * 1000))


# ---- answers do not depend on the order of work --------------------------------

def one_fact(n=5001):
    """Every function of the circle calls the next and the one before, and one
    of them, half way round, calls the single function outside."""
    recs, ring = model.generate(n=n, circle=n - 1, seed=1, back=1.0, chords=0.0, gateways=0.0)
    inside = set(ring)
    outside = next(f for f in range(n) if f not in inside)
    f = ring[len(ring) // 2]
    recs[f][3] += 1
    recs[f] += [outside, model.ALL << 4]
    return recs, ring


class Shape:
    def __init__(self, label, name, recs):
        self.label, self.recs = label, recs
        self.path = os.path.join(OUT, name + ".idx")
        model.write_index(self.path, recs)


def shapes():
    out = []
    for label, name, how in (("ring, shortcuts, some calls back", "shape-shortcuts", dict(back=0.2, chords=0.02, gateways=0.01)),
                             ("ring only", "shape-ring", dict(back=0.0, chords=0.0, gateways=0.001)),
                             ("each calls the next and back", "shape-back", dict(back=1.0, chords=0.0, gateways=0.001))):
        out.append(Shape(label, name, model.generate(n=8000, circle=5000, seed=1, **how)[0]))
    out.append(Shape("one fact in a next-and-back circle", "shape-fact", one_fact()[0]))
    out.append(Shape("every function calls the one before first", "against", model.against_the_order()[0]))
    return out


def run_order(shape, plant=0, **opts):
    rd = fresh("orders")
    with Host(shape.path, rd, connect=False, plant=plant, **opts) as h:
        h.connect()
        h.client.wait_idle(pause=0.002)
        st = h.client.stats()
        got = h.result()
    return got, st


def stage_orders():
    say("\n== orders: the same answers from every solver and every number of workers ==")
    for shape in shapes():
        most, sums = {}, {}
        # sweeping a long circle again and again is slow in Python: full run only
        orders = ORACLE_SOLVERS[2:] if QUICK else ORACLE_SOLVERS
        for name in orders:
            st = {}
            sums[name] = model.analyse(shape.recs, name, limit=ANY_LIMIT, stats=st)
            most[name] = st["rounds"]
        want = model.result_bytes(sums["worklist"])
        check(all(s == sums["worklist"] for s in sums.values()),
              "%s: the oracle's %d orders agree (most evaluations of one function: %s)" % (
                  shape.label, len(orders), ", ".join("%s %d" % (k, v) for k, v in most.items())))
        bad, runs, seen = [], 0, {}
        for solver, label in enumerate(SOLVERS):
            for workers, split in ((1, 2), (16, 2), (16, ONE_JOB)):
                if QUICK and workers == 1 and solver not in (2, 4):
                    continue
                got, st = run_order(shape, workers=workers, solver=solver, split_at=split,
                                    limit=4096 if solver >= 2 else ANY_LIMIT, shuffle=solver % 2)
                runs += 1
                seen[label] = st["max_member_evals"]
                if got != want or st["limit_hits"]:
                    bad.append("%s, %d workers: %s, limit hit %d" % (label, workers, differences(got, want), st["limit_hits"]))
        check(not bad, "%s: %d host runs identical to the oracle%s" % (shape.label, runs, "" if not bad else " - " + bad[0]))
        say("    in the host: " + ", ".join("%s %d" % (k, v) for k, v in seen.items()))
    # the limit, when something does reach it: reported, the group given up whole
    shape = shapes()[0]
    want = model.result_bytes(model.analyse(shape.recs, "worklist", limit=1))
    got = []
    for solver in (2, 3, 4):
        answers, st = run_order(shape, workers=16, solver=solver, limit=1)
        got.append(answers)
        check(answers == want and st["limit_hits"] >= 1,
              "limit of 1 evaluation a function, %s: reported (%d groups), answers cautious and as the oracle's" % (
                  SOLVERS[solver], st["limit_hits"]))


# ---- broken versions that must be caught --------------------------------------------

def stage_plants():
    say("\n== planted faults: each of these must be caught ==")

    def caught(name, fn):
        try:
            found, why = fn(PLANTS[name])
        except cl.HostGone as e:
            found, why = False, "the run broke instead: %s" % e
        check(found, "%-14s caught: %s" % (name, why))

    def early(p):
        r = run_host_kills(2 if QUICK else 10, plant=p, crash=2, rd_name="plant-ack")
        return r["missing"] > 0 or r["broken"] > 0, "%d commands said to be on disk are not in the log" % r["missing"]

    def nofsync(p):
        r = run_fsync(p)
        return r["before_sync"] > 0, '%d of %d "on disk" messages came before a sync' % (r["before_sync"], r["claims"])

    def validate(p):
        r = run_change_in_flight(plant=p)
        if not r["out"]:
            return False, "the scenario did not happen: the job was not out when the change arrived"
        return r["got"] != r["want"], "final answers: %s" % (differences(r["got"], r["want"]) if r["got"] != r["want"] else "still right")

    def blame(p):
        r = run_deaths(150 if QUICK else 500, plant=p)
        return bool(r["wrong"]), "%d of %d deaths blamed on the wrong job" % (len(r["wrong"]), r["with_job"])

    def starve(p):
        r = run_starve(plant=p, seconds=5.0)
        return not starve_holds(r), "a group waited %.0f ms; the circle was answered %d times" % (r["wait_us"] / 1000, r["answers"])

    def republish(p):
        results, _, _ = run_segments(plant=p)
        bad = [(len(want), len(got)) for _, _, want, got, _, _ in results if want != got]
        return bool(bad), "expected/republished segments: %s" % bad[:4]

    def copy(p):
        index = standard()
        double = Index.get("double", n=70000, circle=5000, seed=1)
        a = measure_memory(index, 16, plant=p)
        b = measure_memory(double, 16, plant=p)
        big = sorted(x["private"] for x in b["workers"])
        return not memory_holds(a, b), "a worker holds %d KB private" % big[-2]

    caught("early-ack", early)
    caught("no-fsync", nofsync)
    caught("skip-validate", validate)
    caught("wrong-blame", blame)
    caught("no-antistarve", starve)
    caught("republish-all", republish)
    def early_age(p):
        _, jobs, groups = run_first_analysis(plant=p)
        return jobs != groups, "%d jobs that ran to the end for %d groups" % (jobs, groups)

    def replay_sync(p):
        r = run_replay_sync(p)
        return r["have"] < r["claim"], "claimed on disk up to %d, after the power failure the log has %d" % (r["claim"], r["have"])

    def stale_local(p):
        got, want = run_change_when_idle(p)
        return got != want, "final answers: %s" % (differences(got, want) if got != want else "still right")

    def first_wins(p):
        shape = shapes()[0]
        want = model.result_bytes(model.analyse(shape.recs))
        answers = [run_order(shape, plant=p, workers=16, solver=k, limit=ANY_LIMIT)[0] for k in (0, 1, 2)]
        return len(set(answers)) > 1 and any(a != want for a in answers), "three orders gave %d different results" % len(set(answers))

    def wait_on_loop(p):
        r = run_slow_deaths(plant=p, rounds=3)
        return max(r["reads"]) >= 0.1, "slowest query %.0f ms" % (1000 * max(r["reads"]))

    caught("copy-snapshot", copy)
    caught("early-age", early_age)
    caught("no-replay-sync", replay_sync)
    caught("stale-local", stale_local)
    caught("first-wins", first_wins)
    caught("wait-on-loop", wait_on_loop)


STAGES = [("results", stage_results), ("changes", stage_changes), ("replies", stage_replies),
          ("slowdeaths", stage_slowdeaths), ("segments", stage_segments),
          ("starve", stage_starve), ("deaths", stage_deaths), ("hostkill", stage_hostkill),
          ("fsync", stage_fsync), ("memory", stage_memory), ("speed", stage_speed), ("split", stage_split),
          ("latency", stage_latency), ("scale", stage_scale),
          ("orders", stage_orders), ("plants", stage_plants)]


def main():
    global QUICK
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    QUICK = args.quick
    os.makedirs(RUNS, exist_ok=True)
    only = [x for x in args.only.split(",") if x]
    unknown = set(only) - {n for n, _ in STAGES}
    if unknown:
        sys.exit("unknown stage: %s" % ", ".join(sorted(unknown)))
    t0 = time.monotonic()
    say(disk_probe())
    say("S3 process design, %s run, %d processors, load %.1f" % (
        "quick" if QUICK else "full", os.cpu_count(), os.getloadavg()[0]))
    for name, stage in STAGES:
        if only and name not in only:
            continue
        t = time.monotonic()
        try:
            stage()
        except Exception as e:  # a stage that breaks has not passed
            check(False, "stage %s broke: %r" % (name, e))
        say("  (%.0f s)" % (time.monotonic() - t))
    say("\n%.0f s in all; at the end %s" % (time.monotonic() - t0, disk_probe()))
    if failures:
        say("FAIL: %d check(s)" % len(failures))
        for f in failures:
            say("  - " + f)
        sys.exit(1)
    say("PASS" if not only else "PASS (selected stages only)")


if __name__ == "__main__":
    main()
