"""Every question a client can ask, and what names and comments are accepted and shown."""
from client import addr, c_text, comment, function, rename
from lab import SMALL


def failed(a, *words):
    assert a["_"] == "Failed" and all(w in a["why"] for w in words), (a, words)
    return a["why"]


def texts(line):
    return "".join(t["text"] for t in line["tokens"])


def local(of, key):
    return {"_": "Local", "of": addr(of), "key": key}


def test_every_ask(lab):
    prog = lab.program(SMALL)
    host, c = lab.open(prog, "--idle", "1")
    s = c.status()
    assert (s["functions"], s["lines"], s["entry"], s["arch"]) == (5, 15, addr(0x1000), "x86-64"), s
    assert s["path"] == prog and s["given_up"] == [] and s["notes"] == [], s
    assert c.ask({"_": "Open", "path": prog})["_"] == "Status"
    failed(c.ask({"_": "Open", "path": prog + "x"}), "this host is for")
    assert c.ask("Watch") == {"_": "Done"}

    def functions(words, start, count):
        a = c.ask({"_": "Functions", "filter": words, "from": start, "count": count})
        return a["total"], [f["name"] for f in a["functions"]]

    assert functions("", 0, 100) == (5, ["main", "FUN_1100", "FUN_1200", "odd", "even"])
    assert functions("fun_", 1, 1) == (2, ["FUN_1200"])
    assert functions("EVE", 0, 9) == (1, ["even"])
    assert functions("", 9, 100) == (5, [])

    def listing(start, count):
        a = c.ask({"_": "Listing", "from": start, "count": count})
        assert a["total"] == 15, a
        return [texts(x) for x in a["lines"]]

    assert listing(0, 3) == ["main:", "0x1000 e8 00 00 00 00 call FUN_1100", "0x1008 c3 ret"]
    assert len(listing(0, 4294967295)) == 15 and listing(15, 5) == [] and listing(10 ** 12, 1) == []
    for at, line in ((0x1000, 0), (0x1004, 0), (0x1008, 2), (0x1100, 3), (0x1408, 14)):
        assert c.ask({"_": "At", "at": addr(at)}) == {"_": "Position", "line": line}, hex(at)
    failed(c.ask({"_": "At", "at": addr(0xfff)}), "nothing is at")
    failed(c.ask({"_": "At", "at": addr(0x9000)}), "nothing is at")
    uses = c.ask({"_": "Uses", "of": addr(0x5000)})["uses"]
    assert [(u["at"], u["function"], u["name"], u["how"]["_"]) for u in uses] == [
        (addr(0x1104), addr(0x1100), "FUN_1100", "Write")], uses
    assert c.ask({"_": "Uses", "of": addr(0x5001)})["uses"] == []
    a = c.decompile(addr(0x1000))
    assert c_text(a) == ("int main(int a0) {\n    int v1 = 0;\n    v1 += FUN_1100(1);\n"
                         "    v1 += FUN_1200(2);\n    return v1;\n}\n"), c_text(a)
    failed(c.ask({"_": "Decompile", "at": addr(0x1001)}), "no function starts")
    assert c.ask({"_": "History", "from": 0, "count": 10}) == {"_": "History", "total": 0, "groups": []}
    failed(c.ask({"_": "Undo", "group": None}), "nothing to undo")
    failed(c.ask({"_": "Undo", "group": 7}), "no such group")
    failed(c.ask("Redo"), "nothing to redo")
    assert lab.stop(c, host) == {"_": "Done"}


def test_names(lab):
    prog = lab.program(SMALL)
    _, c = lab.open(prog)
    seen = c.status()["version"]
    c.decompile(addr(0x1000))

    def refused(what, name, *words):
        failed(c.edit([rename(what, name)], seen), *words)

    f = function(0x1100)
    refused(f, "two words", "letters")
    refused(f, "1st", "letters")
    refused(f, "a-b", "letters")
    refused(f, "while", "word of C")
    refused(f, "uint32_t", "word of C")
    refused(f, "__x", "compiler")
    refused(f, "_X", "compiler")
    refused(f, "FUN_1200", "addresses")
    refused(f, "DAT_5000", "addresses")
    refused(f, "a" * 201, "200")
    refused(f, "main", "already")
    refused(f, "counter", "already")
    refused({"_": "Global", "at": addr(0x5000)}, "odd", "already")
    refused(local(0x1000, 100), "a0", "already a variable")
    refused(local(0x1000, 100), "odd", "function or of data")
    refused(local(0x1000, 555), "x", "no such variable")
    refused(local(0x9999, 1), "x", "no function")
    refused("None", "x", "cannot be renamed")
    failed(c.edit([rename(f, "same"), rename(function(0x1200), "same")], seen), "two things")
    failed(c.edit([], seen), "nothing to change")
    failed(c.edit([comment(0x1000, "x" * 4001)], seen), "4000")
    failed(c.edit([comment(0x1000, "a\x07b")], seen), "control")
    failed(c.edit([rename(f, "a%d" % i) for i in range(10001)], seen), "10000")
    assert c.ask({"_": "History", "from": 0, "count": 10})["total"] == 0
    # Its own default is allowed, and two names can change places in one group.
    a = c.edit([rename(f, "FUN_1100"), rename(function(0x1200), "b")], seen)
    assert a["_"] == "Accepted", a
    a = c.edit([rename(f, "b"), rename(function(0x1200), "a")], c.status()["version"])
    assert a["_"] == "Accepted", a


def test_names_shown_everywhere(lab):
    prog = lab.program(SMALL)
    _, c = lab.open(prog)
    seen = c.status()["version"]
    c.ask("Watch")
    before = c.decompile(addr(0x1000))
    assert before["comments"] == []
    a = c.edit([rename(function(0x1100), "helper"), rename(local(0x1000, 100), "sum"),
                rename({"_": "Global", "at": addr(0x5000)}, "hits"), comment(0x1001, "first\nsecond"),
                comment(0x1008, "back\tagain")], seen)
    assert a["_"] == "Accepted", a
    changed = c.event(lambda e: e["_"] == "Changed")
    assert changed["version"] == a["version"] and not changed["everything"], changed
    assert changed["functions"] == [addr(0x1000), addr(0x1100)], changed
    after = c.decompile(addr(0x1000))
    assert "helper(1)" in c_text(after) and "int sum = 0" in c_text(after) and "v1" not in c_text(after)
    assert [r["name"] for r in after["outcome"]["code"]["refs"]] == ["helper", "FUN_1200"]
    assert after["comments"] == [(addr(0x1001), "first\nsecond")], after["comments"]
    lines = c.ask({"_": "Listing", "from": 0, "count": 6})["lines"]
    assert [texts(x) for x in lines[1:5]] == [
        "0x1000 e8 00 00 00 00 call helper", "0x1008 c3 ret ; back\tagain", "helper:",
        "0x1100 e8 00 00 00 00 call FUN_1200"], lines
    rows = c.ask({"_": "Functions", "filter": "help", "from": 0, "count": 9})["functions"]
    assert [(r["name"], r["from"]["_"]) for r in rows] == [("helper", "User")], rows
    assert c.ask({"_": "Uses", "of": addr(0x5000)})["uses"][0]["name"] == "helper"
    # An empty name takes it away again.
    c.edit([rename(function(0x1100), "")], c.status()["version"])
    assert "FUN_1100(1)" in c_text(c.decompile(addr(0x1000)))
    # A function named like a variable somewhere: shown apart, and marked.
    c.edit([rename(function(0x1100), "a0")], c.status()["version"])
    again = c.decompile(addr(0x1000))
    assert "a0_1100(1)" in c_text(again), c_text(again)
    assert any("a0" in w["text"] for w in again["outcome"]["code"]["warnings"])
    assert c.status()["notes"] == []


def test_orphaned_name(lab):
    """A variable that is gone after a new analysis: the name is kept and said to be without a variable."""
    prog = lab.program(SMALL)
    host, c = lab.open(prog, "--idle", "1")
    c.decompile(addr(0x1200))
    assert c.edit([rename(local(0x1200, 2), "second")], c.status()["version"])["_"] == "Accepted"
    assert "int second" in c_text(c.decompile(addr(0x1200)))
    lab.stop(c, host)
    # The function takes one argument less now.
    lab.program(SMALL.replace("f 1200 - args=2", "f 1200 - args=1"))
    _, c = lab.open(prog)
    c.decompile(addr(0x1200))
    notes = " | ".join(c.status()["notes"])
    assert "second" in notes and "no variable" in notes and "program has changed" in notes, notes
    assert c.ask({"_": "History", "from": 0, "count": 10})["total"] == 1


TESTS = [test_every_ask, test_names, test_names_shown_everywhere, test_orphaned_name]
