"""Every question to the fake host of the package standin, and its knobs.

usage: try_standin.py STANDIN
"""
import os
import subprocess
import sys
import tempfile

from client import Client, Gone, addr, c_text, comment, function, rename

EXE = sys.argv[1]


def start(runtime, program, *knobs):
    return subprocess.Popen([EXE, "fake", *knobs, "host", program], env=dict(os.environ, XDG_RUNTIME_DIR=runtime))


def main():
    with tempfile.TemporaryDirectory() as tmp:
        program = os.path.join(tmp, "program")
        open(program, "w").close()
        host = start(tmp, program, "--functions", "200", "--event-ms", "20")
        try:
            c = Client.connect(tmp, program)
            s = c.ask({"_": "Open", "path": os.path.realpath(program)})
            assert s["_"] == "Status" and s["status"]["functions"] == 200 and s["status"]["lines"] == 2000, s
            version = s["status"]["version"]
            f = c.ask({"_": "Functions", "filter": "MAIN", "from": 0, "count": 5})
            assert f["total"] == 1 and f["functions"][0]["name"] == "main", f
            everything = c.ask({"_": "Functions", "filter": "", "from": 190, "count": 50})
            assert everything["total"] == 200 and len(everything["functions"]) == 10
            listing = c.ask({"_": "Listing", "from": 0, "count": 30})
            assert listing["total"] == 2000 and len(listing["lines"]) == 30
            at = listing["lines"][12]["at"]
            assert c.ask({"_": "At", "at": at})["line"] == 12
            entry = s["status"]["entry"]
            assert c.ask({"_": "Decompile", "at": entry})["_"] == "Working"
            a = c.decompile(entry)
            assert "main(uint64_t a1" in c_text(a), c_text(a)
            assert c.ask({"_": "Watch"})["_"] == "Done"
            r = c.edit([rename(function(entry["offset"]), "start_here"), comment(entry["offset"], "hi")], version)
            assert r["_"] == "Accepted", r
            c.on_disk(r["version"])
            assert c.edit([rename(function(entry["offset"]), "x")], version)["_"] == "Outdated"
            a = c.decompile(entry)
            assert "start_here(" in c_text(a) and a["comments"], a
            assert c.ask({"_": "Undo", "group": None})["_"] == "Accepted"
            assert "main(" in c_text(c.decompile(entry))
            assert c.ask("Redo")["_"] == "Accepted"
            assert "start_here(" in c_text(c.decompile(entry))
            h = c.ask({"_": "History", "from": 0, "count": 10})
            assert h["total"] == 1 and not h["groups"][0]["undone"], h
            u = c.ask({"_": "Uses", "of": addr(entry["offset"] + 0x80)})
            assert u["uses"], u
            c.event(lambda e: e["_"] == "Progress")
            assert c.ask({"_": "Decompile", "at": addr(1)})["_"] == "Failed"
            assert c.ask("Close")["_"] == "Done"
        finally:
            host.kill()
            host.wait()
        host = start(tmp, program, "--die-after", "2", "--delay-ms", "100")
        c = Client.connect(tmp, program)
        c.status()
        c.status()
        try:
            c.status()
            raise AssertionError("still there")
        except Gone:
            pass
        assert host.wait(10) != 0
        probed = subprocess.run([EXE, "probe", os.path.relpath(program)], capture_output=True, text=True, timeout=60,
                                env=dict(os.environ, XDG_RUNTIME_DIR=tmp))
        assert probed.returncode == 0, probed.stdout + probed.stderr
        assert probed.stdout.split("\n")[:3] == ["started 77 77 true", "died true true", "restarted 77"], probed.stdout
    print("stand-in: ok")


main()
