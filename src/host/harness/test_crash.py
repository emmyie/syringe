"""The host killed at any moment, with the loss of everything that was not synced, and a disk that is full."""
import os
import random
import resource
import shutil
import time

from client import Gone, addr, comment, rename
from lab import SMALL, alive

QUICK = os.environ.get("HOST_TESTS_QUICK")


class Model:
    """What the history must be after each of a client's requests."""

    def __init__(self):
        self.groups = []        # (edits, undone, dead)
        self.when = []          # order of undoing

    def edit(self, edits):
        self.groups = [(e, u, d or u) for e, u, d in self.groups]
        self.when = []
        self.groups.append((edits, False, False))

    def undo(self):
        for i in reversed(range(len(self.groups))):
            e, undone, d = self.groups[i]
            if not undone:
                self.groups[i] = (e, True, d)
                self.when.append(i)
                return True
        return False

    def redo(self):
        if not self.when:
            return False
        i = self.when.pop()
        e, _, d = self.groups[i]
        self.groups[i] = (e, False, d)
        return True

    def view(self):
        return [(e, u) for e, u, _ in self.groups]

    def copy(self):
        m = Model()
        m.groups, m.when = list(self.groups), list(self.when)
        return m


def fresh_edits(counter):
    edits = []
    for _ in range(random.randint(1, 3)):
        counter[0] += 1
        n = counter[0]
        if n % 2:
            edits.append(rename({"_": "Global", "at": addr(0x200000 + n)}, "g%d" % n))
        else:
            edits.append(comment(0x300000 + n, "c%d" % n + "x" * random.choice((0, 10, 3000))))
    return edits


def cut_power(work, shadow):
    """Put every file of the project back to what was last synced."""
    for name in os.listdir(work):
        if not name.startswith("prog.syringe"):
            continue
        kept = os.path.join(shadow, name)
        if os.path.exists(kept):
            shutil.copyfile(kept, os.path.join(work, name))
        else:
            os.unlink(os.path.join(work, name))


def history(c):
    groups, at = [], 0
    while True:
        a = c.ask({"_": "History", "from": at, "count": 1000})
        groups += a["groups"]
        at = len(groups)
        if at >= a["total"]:
            return groups


def shim(lab):
    os.makedirs(lab.path("shadow"), exist_ok=True)
    return {"LD_PRELOAD": os.environ["HOST_TESTS_POWERCUT"], "POWERCUT_DIR": lab.path("work"),
            "POWERCUT_SHADOW": lab.path("shadow")}


def test_power_cut(lab):
    seed = int(os.environ.get("HOST_TESTS_SEED", "1"))
    random.seed(seed)
    prog = lab.program(SMALL)
    counter = [0]
    model = Model()
    lost = kept = 0
    for round_ in range(40 if QUICK else 300):
        host, c = lab.open(prog, "--idle", "30", env=shim(lab))
        c.status()
        states = [model.copy()]
        kinds = {}
        for i in range(random.randint(1, 25)):
            what = random.choices(("edit", "undo", "redo"), (6, 2, 1))[0]
            if what == "edit":
                edits = fresh_edits(counter)
                model.edit(edits)
                kinds[c.send({"_": "Edit", "edits": edits, "seen": 0})] = len(states)
            elif what == "undo":
                changed = model.undo()
                n = c.send({"_": "Undo", "group": None})
                if not changed:
                    continue
                kinds[n] = len(states)
            else:
                changed = model.redo()
                n = c.send("Redo")
                if not changed:
                    continue
                kinds[n] = len(states)
            states.append(model.copy())
            # Now and then a pause, so that the kill finds the host at different places in its work.
            if random.random() < 0.1:
                time.sleep(random.choice((0.0005, 0.003)))
        on_disk, accepted = 0, {}
        time.sleep(random.choice((0, 0, 0.0005, 0.002, 0.008, 0.03)))
        lab.kill(host)
        try:
            while True:
                c.message(5)
        except (Gone, TimeoutError):
            pass
        for e in c.events:
            if e["_"] == "OnDisk":
                on_disk = max(on_disk, e["version"])
        for n, a in c.replies.items():
            if n in kinds:
                assert a["_"] == "Accepted", (seed, round_, a)
                accepted[kinds[n]] = a["version"]
        c.close()
        least = max([i for i, v in accepted.items() if v <= on_disk], default=0)
        cut_power(lab.path("work"), lab.path("shadow"))

        host, c = lab.open(prog, "--idle", "30", env=shim(lab))
        s = c.status()
        assert s["notes"] == [], s["notes"]
        found = [(g["edits"], g["undone"]) for g in history(c)]
        matching = [i for i, m in enumerate(states) if m.view() == found]
        assert matching and max(matching) >= least, (
            "seed %d round %d: after the power cut there are %d groups; state %s of %d, at least %d was on disk"
            % (seed, round_, len(found), matching, len(states) - 1, least))
        k = max(matching)
        lost += len(states) - 1 - k
        kept += k
        # Carry on from what survived.
        model = states[k]
        # The log and the names agree: what has not been undone can be undone, one group after another.
        if round_ % 4 == 3:
            last = 0
            while model.undo():
                a = c.ask({"_": "Undo", "group": None})
                assert a["_"] == "Accepted", (seed, round_, a)
                last = a["version"]
            if last:
                c.on_disk(last)
        lab.kill(host)
        c.close()
        cut_power(lab.path("work"), lab.path("shadow"))
        # Nothing may be undone or lost by that second cut.
        host, c = lab.open(prog, "--idle", "30", env=shim(lab))
        again = [(g["edits"], g["undone"]) for g in history(c)]
        assert again == model.view(), (seed, round_, len(again), len(model.view()))
        lab.kill(host)
        c.close()
    if os.environ.get("HOST_TESTS_TELL"):
        print("power cut: %d requests kept, %d lost" % (kept, lost))
    assert kept > 0, "nothing was ever accepted before the kill: the test tests nothing"


def test_killed_while_starting(lab):
    random.seed(2)
    prog = lab.program(SMALL)
    for i in range(10 if QUICK else 60):
        host = lab.start(prog, env=shim(lab))
        time.sleep(random.uniform(0, 0.03))
        lab.kill(host)
        cut_power(lab.path("work"), lab.path("shadow"))
    host, c = lab.open(prog, "--idle", "1")
    assert c.status()["notes"] == []
    assert c.edit([comment(0x1000, "there")], c.status()["version"])["_"] == "Accepted"
    lab.stop(c, host)


def test_full_disk(lab):
    prog = lab.program(SMALL)
    host, c = lab.open(prog, "--idle", "1")
    c.status()
    unlimited = resource.RLIM_INFINITY
    resource.prlimit(host.pid, resource.RLIMIT_FSIZE, (131072, unlimited))
    accepted = 0
    failed = None
    for i in range(200):
        a = c.edit([comment(0x400000 + i, "y" * 4000)], 0)
        if a["_"] != "Accepted":
            failed = a
            break
        accepted += 1
        try:
            c.event(lambda e: e["_"] in ("SaveFailed", "OnDisk"), 10)
        except TimeoutError:
            raise AssertionError("neither saved nor said that it was not")
    assert failed and failed["_"] == "Failed" and "until the earlier changes are saved" in failed["why"], failed
    s = c.status()
    assert any("cannot be written" in n for n in s["notes"]), s["notes"]
    assert len(history(c)) == accepted, (len(history(c)), accepted)
    a = c.ask("Close")
    assert a["_"] == "Failed" and a["why"].startswith("not saved"), a
    c.close()
    # It does not give up what it has not written.
    time.sleep(2.5)
    assert alive(host.pid), "the host left with unsaved changes: %s" % host.poll()
    c = lab.connect(prog)
    assert len(history(c)) == accepted
    resource.prlimit(host.pid, resource.RLIMIT_FSIZE, (unlimited, unlimited))
    c.event(lambda e: e["_"] == "OnDisk", 20)
    assert c.edit([comment(0x500000, "more")], 0)["_"] == "Accepted"
    lab.stop(c, host)
    _, c = lab.open(prog)
    assert len(history(c)) == accepted + 1
    assert c.status()["notes"] == []


TESTS = [test_power_cut, test_killed_while_starting, test_full_disk]
