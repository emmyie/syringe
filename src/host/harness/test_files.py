"""The project file and the cache: deleted, damaged, too new, somebody else's, not writable."""
import glob
import hashlib
import os
import random
import shutil
import sqlite3
import time

from client import addr, c_text, comment, function, rename
from lab import SMALL


def read(path):
    with open(path, "rb") as f:
        return f.read()


def write(path, data):
    with open(path, "wb") as f:
        f.write(data)


def cache_files(lab):
    return glob.glob(lab.path("cache", "syringe", "*.cache*"))


def made(lab, prog, *options):
    """A project with a name and a comment in it, closed. Returns the C of main as it was."""
    host, c = lab.open(prog, "--idle", "1", *options)
    assert c.edit([rename(function(0x1100), "helper"), comment(0x1000, "note")], 0)["_"] == "Accepted"
    code = c_text(c.decompile(addr(0x1000)))
    lab.stop(c, host)
    return code


def test_cache(lab):
    """The cache holds only what can be made again: losing or damaging it changes no answer."""
    prog = lab.program(SMALL)
    code = made(lab, prog)
    name = hashlib.sha256(read(prog)).hexdigest() + ".cache"
    path = lab.path("cache", "syringe", name)
    assert os.path.isfile(path), cache_files(lab)
    db = sqlite3.connect(path)
    rows = db.execute("SELECT count(*) FROM results").fetchone()[0]
    assert rows >= 5, rows
    db.close()
    good = read(path)

    def again(expect_rows=True):
        host, c = lab.open(prog, "--idle", "1")
        assert c_text(c.decompile(addr(0x1000))) == code
        assert c.status()["notes"] == [] and c.status()["given_up"] == []
        lab.stop(c, host)
        if expect_rows:
            db = sqlite3.connect(path)
            assert db.execute("SELECT count(*) FROM results").fetchone()[0] >= 5
            db.close()

    os.unlink(path)
    again()
    random.seed(4)
    for damage in (b"", b"junk" * 1000, good[:len(good) // 2], good[:100] + os.urandom(len(good) - 100)):
        for f in cache_files(lab):
            os.unlink(f)
        write(path, damage)
        again()
    for _ in range(3 if os.environ.get("HOST_TESTS_QUICK") else 25):
        data = bytearray(good)
        for _ in range(random.choice((1, 20, 400))):
            data[random.randrange(100, len(data))] ^= 1 << random.randrange(8)
        for f in cache_files(lab):
            os.unlink(f)
        write(path, bytes(data))
        again(False)
    # A row that is well formed but changed: its sum says so.
    for f in cache_files(lab):
        os.unlink(f)
    write(path, good)
    db = sqlite3.connect(path)
    for rowid, value in db.execute("SELECT rowid, value FROM results WHERE kind = 2").fetchall():
        db.execute("UPDATE results SET value = ? WHERE rowid = ?", (value.replace(b"return", b"retorn"), rowid))
    db.commit()
    db.close()
    again()
    # What one build of the program derived, another does not use: the file says whose it holds, by the hash.
    def built_by():
        db = sqlite3.connect(path)
        found = db.execute("SELECT value FROM meta WHERE key = 'engine'").fetchone()[0]
        db.close()
        return found

    assert built_by() == hashlib.sha256(read(lab.exe)).hexdigest()
    lab.exe = lab.path("rebuilt")
    shutil.copy(os.environ["HOST_TESTS_EXE"], lab.exe)
    with open(lab.exe, "ab") as f:
        f.write(b"another build")
    db = sqlite3.connect(path)
    db.execute("UPDATE results SET value = x'00' WHERE kind = 2")
    db.commit()
    db.close()
    again()
    assert built_by() == hashlib.sha256(read(lab.exe)).hexdigest()


def refused(lab, prog, path, words):
    """The host says why it cannot use the project, and leaves the file as it is."""
    before = read(path)
    host, c = lab.open(prog, "--idle", "1")
    for ask in ("Status", {"_": "Edit", "edits": [comment(1, "x")], "seen": 0}):
        a = c.ask(ask)
        assert a["_"] == "Failed" and words in a["why"], (words, a)
    lab.stop(c, host)
    assert read(path) == before, "the refused file was changed"


def test_damaged_project(lab):
    prog = lab.program(SMALL)
    made(lab, prog)
    project = prog + ".syringe"
    good = read(project)
    assert good[:16] == b"SQLite format 3\x00" and good[68:72] == b"SyR1", good[:100]

    write(project, good[:100] + b"\x5a" * (len(good) - 100))
    refused(lab, prog, project, "damaged")
    write(project, good[:len(good) // 2])
    refused(lab, prog, project, "damaged")
    for change, what in (("UPDATE groups SET body = x'00'", "history"), ("UPDATE groups SET sum = sum + 1", "history"),
                         ("UPDATE facts SET body = body || x'00'", "name or comment"),
                         ("DROP TABLE facts", "damaged")):
        write(project, good)
        db = sqlite3.connect(project)
        db.execute(change)
        db.commit()
        db.close()
        refused(lab, prog, project, what)
    write(project, good)
    db = sqlite3.connect(project)
    db.execute("PRAGMA user_version = 2")
    db.commit()
    db.close()
    refused(lab, prog, project, "newer version")
    write(project, good)
    host, c = lab.open(prog)
    assert c.status()["notes"] == []


def test_not_ours(lab):
    """A file of someone else's where the project would be is left alone."""
    for name, content in (("text", b"my notes about prog\n" * 20), ("empty", b"")):
        prog = lab.program(SMALL, name=name)
        write(prog + ".syringe", content)
        host, c = lab.open(prog, "--idle", "1")
        notes = " ".join(c.status()["notes"])
        assert "not a Syringe project" in notes, notes
        assert c.edit([rename(function(0x1100), "helper")], 0)["_"] == "Accepted"
        lab.stop(c, host)
        assert read(prog + ".syringe") == content
    # Another database is not ours either.
    prog = lab.program(SMALL, name="db")
    db = sqlite3.connect(prog + ".syringe")
    db.execute("CREATE TABLE t(x)")
    db.commit()
    db.close()
    before = read(prog + ".syringe")
    host, c = lab.open(prog, "--idle", "1")
    assert "left alone" in " ".join(c.status()["notes"])
    lab.stop(c, host)
    assert read(prog + ".syringe") == before
    projects = os.listdir(lab.path("data", "syringe", "projects")) if os.path.isdir(
        lab.path("data", "syringe", "projects")) else os.listdir(lab.path("data", "syringe"))
    # Nothing was changed in the third, so nothing was made for it.
    assert len([p for p in projects if p.endswith(".syringe")]) == 2, projects


def test_folder_not_writable(lab):
    prog = lab.program(SMALL, folder="closed")
    os.chmod(lab.path("closed"), 0o500)
    host, c = lab.open(prog, "--idle", "1")
    notes = " ".join(c.status()["notes"])
    assert "changes are saved in " + lab.path("data") in notes, notes
    assert c.edit([rename(function(0x1100), "helper")], 0)["_"] == "Accepted"
    lab.stop(c, host)
    host, c = lab.open(prog, "--idle", "1")
    assert "the project is in " + lab.path("data") in " ".join(c.status()["notes"]), c.status()
    assert "helper(" in c_text(c.decompile(addr(0x1000)))
    lab.stop(c, host)
    assert os.listdir(lab.path("closed")) == ["prog"]


def projects_under(folder):
    return [f for _, _, files in os.walk(folder) for f in files if ".syringe" in f]


def test_looking_leaves_nothing(lab):
    """A project file is made by the first change, not by opening a program."""
    prog = lab.program(SMALL)
    host, c = lab.open(prog, "--idle", "1")
    start = c.status()["version"]
    c.decompile(addr(0x1000))
    assert c.ask({"_": "History", "from": 0, "count": 10})["total"] == 0
    assert c.ask({"_": "Undo", "group": None})["_"] == "Failed"
    assert c.edit([], start)["_"] in ("Accepted", "Failed")
    assert os.listdir(lab.path("work")) == ["prog"] and projects_under(lab.path("data")) == []
    lab.stop(c, host)
    assert os.listdir(lab.path("work")) == ["prog"] and projects_under(lab.path("data")) == []
    # The first change makes it, and the change is in it when that is said.
    host, c = lab.open(prog, "--idle", "1")
    a = c.edit([rename(function(0x1100), "helper")], c.status()["version"])
    assert a["_"] == "Accepted", a
    c.on_disk(a["version"])
    assert sorted(os.listdir(lab.path("work")))[:2] == ["prog", "prog.syringe"]
    lab.stop(c, host)
    assert sorted(os.listdir(lab.path("work"))) == ["prog", "prog.syringe"]


def test_no_place_at_first_change(lab):
    """The folders are looked at again when the file is made: they may not be what they were when it was opened."""
    prog = lab.program(SMALL, folder="closing")
    host, c = lab.open(prog, "--idle", "1")
    c.status()
    os.chmod(lab.path("closing"), 0o500)
    a = c.edit([rename(function(0x1100), "helper")], 0)
    assert a["_"] == "Accepted", a
    c.on_disk(a["version"])
    assert "it is in " + lab.path("data") in " ".join(c.status()["notes"]), c.status()
    lab.stop(c, host)
    assert os.listdir(lab.path("closing")) == ["prog"] and len(projects_under(lab.path("data"))) == 1
    host, c = lab.open(prog, "--idle", "1")
    assert "helper(" in c_text(c.decompile(addr(0x1000)))


def test_nowhere_to_write(lab):
    """Neither place can be written: the change is not lost while the host runs, and is written when it can be."""
    prog = lab.program(SMALL, folder="shut")
    host, c = lab.open(prog, "--idle", "1")
    c.status()
    c.ask("Watch")
    data = lab.path("data", "syringe")
    os.makedirs(data, exist_ok=True)
    for folder in (lab.path("shut"), data):
        os.chmod(folder, 0o500)
    a = c.edit([rename(function(0x1100), "helper")], 0)
    assert a["_"] == "Accepted", a
    c.event(lambda e: e["_"] == "SaveFailed")
    assert c.edit([comment(0x1001, "x")], a["version"])["_"] == "Failed"
    assert "cannot be made" in " ".join(c.status()["notes"]), c.status()
    os.chmod(data, 0o700)
    c.on_disk(a["version"])
    assert c.edit([comment(0x1001, "x")], a["version"])["_"] == "Accepted"
    lab.stop(c, host)
    assert len(projects_under(lab.path("data"))) == 1


def test_read_only_project(lab):
    prog = lab.program(SMALL)
    code = made(lab, prog)
    os.chmod(prog + ".syringe", 0o400)
    before = read(prog + ".syringe")
    host, c = lab.open(prog, "--idle", "1")
    assert "read only" in " ".join(c.status()["notes"]), c.status()
    assert c_text(c.decompile(addr(0x1000))) == code
    a = c.edit([comment(0x1001, "x")], c.status()["version"])
    assert a["_"] == "Failed" and "cannot be written" in a["why"], a
    lab.stop(c, host)
    assert read(prog + ".syringe") == before


def test_program(lab):
    """The program is known by its hash: a change is said, both at the start and while the host runs."""
    prog = lab.program(SMALL)
    made(lab, prog)
    host, c = lab.open(prog)
    assert c.status()["notes"] == []
    write(prog, read(prog) + b"note changed while open\n")
    until = time.monotonic() + 15
    while "has changed since it was read" not in " ".join(c.status()["notes"]):
        assert time.monotonic() < until, c.status()
        time.sleep(0.2)
    # What is shown is still the program that was read.
    assert "helper(" in c_text(c.decompile(addr(0x1000)))
    lab.kill(host)
    host, c = lab.open(prog)
    notes = c.status()["notes"]
    assert any("has changed since this project was made" in n for n in notes), notes
    missing = lab.start(lab.path("work", "nothing"))
    assert missing.wait(10) == 2


TESTS = [test_cache, test_damaged_project, test_not_ours, test_folder_not_writable, test_read_only_project,
         test_looking_leaves_nothing, test_no_place_at_first_change, test_nowhere_to_write, test_program]
