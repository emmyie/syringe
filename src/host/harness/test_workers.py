"""Workers that crash, hang, eat memory, lie or are killed; and that their number changes no answer."""
import os
import random
import signal
import time

from client import addr, c_text, comment, function, provisional, rename
from lab import SMALL, children, many, text

QUICK = os.environ.get("HOST_TESTS_QUICK")


def at(i):
    return 0x1000 + i * 0x10


def all_c(c, n):
    return [c_text(c.decompile(addr(at(i)), 120)) for i in range(n)]


def wait_analysed(c, n, timeout=120):
    """Ask for the functions of the first circle's callers until everything has settled."""
    c.ask("Watch")
    a = c.decompile(addr(at(0)), timeout)
    assert a["_"] == "Decompiled", a


def refused(a, words):
    assert a["_"] == "Decompiled" and a["outcome"]["_"] == "Refused", a
    assert words in a["outcome"]["reason"], a["outcome"]


def test_bad_functions(lab):
    """Each way a function can bring a worker down: that function is given up, the rest is done."""
    modes = {0x1100: "crash", 0x1200: "crash-summarise", 0x1300: "crash-decompile", 0x1400: "spin",
             0x1500: "memory", 0x1600: "garbage", 0x1700: "refuse", 0x1800: "garbage-code"}
    lines = ["f 1000 main callees=%s args=1" % ",".join("%x" % a for a in modes), "f 2000 fine args=3"]
    lines += ["f %x - callees=2000 mode=%s" % (a, m) for a, m in modes.items()]
    prog = lab.program(text(*lines))
    _, c = lab.open(prog, "--workers", "3", "--job-seconds", "1", "--memory", "256")
    main = c.decompile(addr(0x1000), 90)
    assert "FUN_1100" in c_text(main), main
    assert "a2" in c_text(c.decompile(addr(0x2000)))
    for a in (0x1100, 0x1200, 0x1400, 0x1500, 0x1600):
        refused(c.decompile(addr(a), 90), "ended its worker")
    refused(c.decompile(addr(0x1700), 90), "not supported yet")
    # Only decompiling these goes wrong, and that is found out when they are asked for.
    refused(c.decompile(addr(0x1300), 90), "ended its worker")
    refused(c.decompile(addr(0x1800), 90), "ended its worker")
    given = [a["offset"] for a in c.status()["given_up"]]
    assert given == [0x1100, 0x1200, 0x1300, 0x1400, 0x1500, 0x1600, 0x1800], [hex(a) for a in given]


def test_bad_load(lab):
    for how, words in (("crash", "ends the worker"), ("refuse", "not supported yet"), ("hang", "ends the worker")):
        if how == "hang" and QUICK:
            continue
        prog = lab.program(text("load=" + how), name="p-" + how)
        _, c = lab.open(prog, "--job-seconds", "1")
        a = c.ask("Status", 90)
        assert a["_"] == "Failed" and words in a["why"], (how, a)
        a = c.ask({"_": "Edit", "edits": [comment(1, "x")], "seen": 0})
        assert a["_"] == "Failed" and words in a["why"], a
    prog = lab.program("no program at all\n", name="p-other")
    _, c = lab.open(prog)
    a = c.ask("Status", 30)
    assert a["_"] == "Failed" and "not a program" in a["why"], a


def test_answers_that_do_not_fit(lab):
    """A worker whose answer cannot be one to its job is not believed."""
    prog = lab.program(SMALL + "load=unsorted\n", name="p-unsorted")
    _, c = lab.open(prog)
    a = c.ask("Status", 60)
    assert a["_"] == "Failed" and "ends the worker" in a["why"], a
    prog = lab.program(SMALL + "lines=short\n", name="p-short")
    _, c = lab.open(prog)
    a = c.ask({"_": "Listing", "from": 0, "count": 5}, 60)
    assert a["_"] == "Failed" and "cannot be made" in a["why"], a
    a = c.ask({"_": "At", "at": addr(0x1100)}, 60)
    assert a["_"] == "Failed" and "cannot be made" in a["why"], a
    assert "main" in c_text(c.decompile(addr(0x1000))) and c.status()["given_up"] == []


def test_workers_killed(lab):
    """Kills from outside say nothing about a job: nothing is given up and every answer is the same."""
    n = 60
    prog = lab.program(many(n, modes={i: "slow" for i in range(0, n, 6)}))
    _, c = lab.open(prog, "--workers", "3")
    expected = all_c(c, n)
    lab.kill(lab.hosts[0])
    c.close()
    os.unlink(prog + ".syringe")
    for folder, _, files in os.walk(lab.path("cache")):
        for f in files:
            os.unlink(os.path.join(folder, f))
    random.seed(3)
    host, c = lab.open(prog, "--workers", "3")
    c.ask("Watch")
    last = c.send({"_": "Decompile", "at": addr(at(0))})
    killed = 0
    until = time.monotonic() + 60
    while killed < 14 and time.monotonic() < until:
        time.sleep(random.uniform(0.02, 0.15))
        workers = children(host.pid)
        if workers:
            try:
                os.kill(random.choice(workers), signal.SIGKILL)
                killed += 1
            except ProcessLookupError:
                pass
    assert killed >= 5, "only %d workers could be killed" % killed
    c.reply(last)
    assert all_c(c, n) == expected
    assert c.status()["given_up"] == []


def test_stopped_worker(lab):
    """A worker that uses no processor at all is caught by the limit on time alone."""
    n = 8
    prog = lab.program(many(n, modes={i: "slow" for i in range(n)}))
    host, c = lab.open(prog, "--workers", "2", "--job-seconds", "1", "--hard-seconds", "1")
    c.ask("Watch")
    c.status()
    stopped = set()
    until = time.monotonic() + 20
    while len(stopped) < 2 and time.monotonic() < until:
        for pid in children(host.pid):
            if len(stopped) < 2 and pid not in stopped:
                try:
                    os.kill(pid, signal.SIGSTOP)
                    stopped.add(pid)
                except ProcessLookupError:
                    pass
        time.sleep(0.005)
    assert stopped, "no worker to stop"
    assert c_text(c.decompile(addr(at(0)), 60))
    while time.monotonic() < until and any(p in children(host.pid) for p in stopped):
        time.sleep(0.05)
    assert not any(p in children(host.pid) for p in stopped), "a stopped worker is still there"
    assert c.status()["given_up"] == []


def test_number_of_workers(lab):
    """The same answers with one worker and with six, on a program with circles, also some that never settle."""
    n = 70
    extra = "f 9000 alone callees=9000 mode=flip\n"
    prog = lab.program(many(n, modes={55: "crash-summarise"}) + extra)

    def answers(workers):
        host, c = lab.open(prog, "--workers", str(workers))
        out = []
        # From the top, so that most are asked before they have settled.
        for i in range(n):
            a = c.decompile(addr(at(i)), 120)
            out.append(c_text(a) if a["outcome"]["_"] == "Code" else a["outcome"])
        s = c.status()
        lab.kill(host)
        c.close()
        os.unlink(prog + ".syringe")
        for folder, _, files in os.walk(lab.path("cache")):
            for f in files:
                os.unlink(os.path.join(folder, f))
        return out, s["notes"], s["given_up"]

    one, six = answers(1), answers(6)
    assert any("would not settle" in note for note in one[1]), one[1]
    for i, (a, b) in enumerate(zip(one[0], six[0])):
        assert a == b, "function %d differs:\n%s\n---\n%s" % (i, a, b)
    assert one[1:] == six[1:], (one[1:], six[1:])
    assert len(one[2]) == 1, one[2]


def test_asked_goes_first(lab):
    """What is asked for comes before the rest of the program, first as far as it is known, then in full."""
    n = 400
    modes = {i: "slow" for i in range(100, n)}
    prog = lab.program(many(n, modes=modes))
    _, c = lab.open(prog, "--workers", "2")
    c.ask("Watch")
    start = time.monotonic()
    a = c.ask({"_": "Decompile", "at": addr(at(0))})
    seen = []
    while True:
        if a["_"] == "Decompiled":
            seen.append(a)
            break
        assert a["_"] == "Working", a
        c.event(lambda e: e["_"] == "Decompiled" and e["at"] == addr(at(0)), 60)
        a = c.ask({"_": "Decompile", "at": addr(at(0))})
    first = time.monotonic() - start
    assert provisional(seen[0]), "the whole program was waited for (%.1f s)" % first
    progress = [e for e in c.events if e["_"] == "Progress"]
    assert not progress or progress[-1]["done"] < n, progress[-1]
    # A function near the bottom of the graph does not wait for the slow ones above it.
    low = c.decompile(addr(at(n - 1)), 60)
    assert not provisional(low)


def test_first_then_in_full(lab):
    """The first answer is what can be said at once; the final one has all that the callees tell."""
    n = 10
    prog = lab.program(many(n, modes={i: "slow" for i in range(n)}, args_last=15))
    _, c = lab.open(prog, "--workers", "2")
    a = c.ask({"_": "Decompile", "at": addr(at(0))})
    while a["_"] == "Working":
        c.event(lambda e: e["_"] == "Decompiled", 60)
        a = c.ask({"_": "Decompile", "at": addr(at(0))})
    assert provisional(a) and "a0" not in c_text(a), c_text(a)
    full = c.decompile(addr(at(0)), 60)
    assert "int a5" in c_text(full) and "int a6" not in c_text(full), c_text(full)


TESTS = [test_bad_functions, test_bad_load, test_answers_that_do_not_fit, test_workers_killed, test_stopped_worker, test_number_of_workers,
         test_asked_goes_first, test_first_then_in_full]
SLOW = [test_asked_goes_first]
