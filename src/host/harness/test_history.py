"""Groups of edits: all or nothing, undo and redo (also after a restart), two clients, outdated edits."""
from client import addr, comment, function, rename
from lab import SMALL

A, B, C = 0x1100, 0x1200, 0x1300


def names(c):
    rows = c.ask({"_": "Functions", "filter": "", "from": 0, "count": 100})["functions"]
    return {r["at"]["offset"]: r["name"] for r in rows if r["from"]["_"] == "User"}


def history(c):
    a = c.ask({"_": "History", "from": 0, "count": 1000})
    assert a["total"] == len(a["groups"])
    return [(g["number"], g["author"]["_"], g["undone"]) for g in a["groups"]]


def accepted(a):
    assert a["_"] == "Accepted", a
    return a


def give(c, at, name, seen=None):
    return accepted(c.edit([rename(function(at), name)], c.status()["version"] if seen is None else seen))


def undo(c, group=None):
    return c.ask({"_": "Undo", "group": group})


def test_all_or_nothing(lab):
    _, c = lab.open(lab.program(SMALL))
    v = c.status()["version"]
    a = c.edit([rename(function(A), "good"), comment(0x1000, "words"), rename(function(B), "not good")], v)
    assert a["_"] == "Failed", a
    assert names(c) == {} and history(c) == [] and c.status()["version"] == v
    listing = c.ask({"_": "Listing", "from": 0, "count": 15})["lines"]
    assert not any("words" in t["text"] for line in listing for t in line["tokens"])


def test_undo_redo(lab):
    _, c = lab.open(lab.program(SMALL))
    one = give(c, A, "one")
    two = give(c, B, "two")
    three = give(c, A, "three")
    assert one["group"] < two["group"] < three["group"] and three["version"] == three["group"]
    a = undo(c, one["group"])
    assert a["_"] == "Failed" and "changed the same thing" in a["why"], a
    assert accepted(undo(c))["group"] == three["group"]
    assert names(c) == {A: "one", B: "two"}
    assert accepted(undo(c))["group"] == two["group"]
    assert accepted(undo(c))["group"] == one["group"]
    assert names(c) == {} and undo(c)["_"] == "Failed"
    # Back in the order opposite to the undoing.
    assert accepted(c.ask("Redo"))["group"] == one["group"]
    assert accepted(c.ask("Redo"))["group"] == two["group"]
    assert names(c) == {A: "one", B: "two"}
    # A new edit: what is still undone is not redone any more.
    give(c, C, "new")
    assert c.ask("Redo")["_"] == "Failed"
    assert [undone for _, _, undone in history(c)] == [False, False, True, False]
    # A group in the middle can be taken back if nothing later touched its things.
    accepted(undo(c, one["group"]))
    assert names(c) == {B: "two", C: "new"}
    again = undo(c, one["group"])
    assert again["_"] == "Failed" and "already" in again["why"], again


def test_two_clients(lab):
    prog = lab.program(SMALL)
    _, user = lab.open(prog)
    tool = lab.connect(prog, "Mcp")
    user.ask("Watch")
    seen = user.status()["version"]
    mine = give(tool, A, "from_tool")
    changed = user.event(lambda e: e["_"] == "Changed")
    assert changed["version"] == mine["version"] and addr(A) in changed["functions"], changed
    # The user was looking at the state before the tool's change.
    a = user.edit([rename(function(A), "mine")], seen)
    assert a == {"_": "Outdated", "version": mine["version"]}, a
    a = user.edit([comment(0x1000, "c"), rename(function(A), "mine")], seen)
    assert a["_"] == "Outdated" and history(user) == [(mine["group"], "Mcp", False)], a
    # Something else can be changed although the version has moved on.
    theirs = give(user, B, "from_user", seen)
    # Each takes back its own.
    assert accepted(undo(tool))["group"] == mine["group"]
    assert names(user) == {B: "from_user"}
    assert accepted(undo(user))["group"] == theirs["group"]
    assert undo(user)["_"] == "Failed" and undo(tool)["_"] == "Failed"
    accepted(tool.ask("Redo"))
    assert names(user) == {A: "from_tool"}
    assert [a for _, a, _ in history(user)] == ["Mcp", "User"]
    # An undo is a change: who looked before it is outdated.
    v = user.status()["version"]
    accepted(undo(tool))
    assert user.edit([rename(function(A), "x")], v)["_"] == "Outdated"
    # Taking a name back may not give two things one name.
    give(user, A, "twin")
    first = give(user, A, "other")
    give(tool, B, "twin")
    a = undo(user, first["group"])
    assert a["_"] == "Failed" and "twin" in a["why"], a


def test_restart(lab):
    prog = lab.program(SMALL)
    host, c = lab.open(prog, "--idle", "1")
    start = c.status()["version"]
    one = give(c, A, "one")
    two = give(c, B, "two")
    three = accepted(c.edit([comment(0x1000, "kept")], c.status()["version"]))
    accepted(undo(c, two["group"]))
    before = history(c)
    last = c.status()["version"]
    assert lab.stop(c, host) == {"_": "Done"}
    # Closed properly: the project is one file.
    import os
    assert sorted(os.listdir(lab.path("work"))) == ["prog", "prog.syringe"]

    host, c = lab.open(prog, "--idle", "1")
    now = c.status()["version"]
    assert now > last > start and now - last >= 1 << 31, (now, last)
    assert names(c) == {A: "one"} and history(c) == before
    assert c.decompile(addr(0x1000))["comments"] == [(addr(0x1000), "kept")]
    # Versions from before the restart still mean what they meant.
    assert c.edit([rename(function(C), "late")], last)["_"] == "Accepted"
    assert c.edit([rename(function(A), "late2")], one["version"] - 1)["_"] == "Outdated"
    assert c.edit([rename(function(A), "late2")], c.status()["version"] + 1000)["_"] == "Outdated"
    # A version between the two runs was never written down.
    assert c.edit([rename(function(A), "late2")], last + 5)["_"] == "Outdated"
    # The edit above put an end to redoing what was undone before it, also across the restart.
    assert c.ask("Redo")["_"] == "Failed"
    accepted(undo(c, three["group"]))
    accepted(c.ask("Redo"))
    assert names(c) == {A: "one", C: "late"}
    lab.stop(c, host)


def test_close_waits_for_disk(lab):
    """Close comes after all that the client asked before, also what is held while the program is read."""
    prog = lab.program(SMALL + "load=slow\n")
    host, c = lab.open(prog, "--idle", "1")
    sent = [c.send({"_": "Edit", "edits": [rename(function(A), "n%d" % i)], "seen": 0}) for i in range(50)]
    # Only the first is not outdated: seen 0 is older than any change.
    done = c.send("Close")
    assert c.reply(done) == {"_": "Done"}
    version = c.replies[sent[0]]["version"]
    assert any(e["_"] == "OnDisk" and e["version"] >= version for e in c.events), (version, c.events)
    c.close()
    host.wait(20)
    _, c = lab.open(prog)
    assert names(c) == {A: "n0"}


TESTS = [test_all_or_nothing, test_undo_redo, test_two_clients, test_restart, test_close_waits_for_disk]
