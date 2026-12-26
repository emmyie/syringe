#!/usr/bin/env python3
"""A name given in the window shows up over MCP and survives a restart, and the other way round.

usage: python3 tools/build.py build syringe
       python3 src/window/test_together.py [-v]          (SYRINGE names the program; default build/bin/syringe)

The real parts together, on a copy of a small program of the system: `syringe host` with its workers and project
file, `syringe mcp`, and the window's own code without a display (together_tests.blood, put together by
tools/build.py and run by `blood test`). Nothing is shown on any screen. PROGRAM names another program to copy (default /usr/bin/tty).
"""
import os
import pathlib
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import warnings

ROOT = pathlib.Path(__file__).resolve().parents[2]
os.environ.setdefault("SYRINGE", str(ROOT / "build" / "bin" / "syringe"))
sys.path.insert(0, str(ROOT / "src" / "mcp"))
from test_server import Server, framed, packed_text, read_frame, socket_name, text_of, unix_socket  # noqa: E402

SYRINGE = os.environ["SYRINGE"]
ORIGINAL = os.environ.get("PROGRAM", "/usr/bin/tty")
# The window's half needs the real home folder for its build; host and MCP server get folders of the test.
OUTER = dict(os.environ)


def unpacked_text(body):
    n = shift = i = 0
    while True:
        n |= (body[i] & 127) << shift
        shift += 7
        i += 1
        if body[i - 1] < 128:
            break
    assert len(body) == i + n
    return body[i:].decode()


def build(*arguments):
    subprocess.run([sys.executable, str(ROOT / "tools" / "build.py"), *arguments], env=OUTER, check=True,
                   stdout=subprocess.DEVNULL)


def packages():
    """Where tools/build.py keeps Blood's packages."""
    cache = OUTER.get("XDG_CACHE_HOME") or pathlib.Path(OUTER["HOME"]) / ".cache"
    return pathlib.Path(cache) / "syringe" / "blood-packages"


def word(name, text):
    return re.search(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(name), text) is not None


class Seen:
    """What the window showed when it answered."""

    def __init__(self, answer):
        lines = answer.split("\n")
        of = lambda letter: [line[2:] for line in lines if line.startswith(letter + " ")]
        self.listed, self.c, self.asm = of("L")[0], "\n".join(of("C")), "\n".join(of("A"))
        self.error, self.saved = of("E")[0], of("S")[0] == "saved"
        self.at = int(of("@")[0]) if of("@") else None


class Window:
    def __init__(self, folder, program, runtime):
        self.path = folder / "window.sock"
        self.path.unlink(missing_ok=True)
        self.listener = unix_socket(folder, "window.sock", listen=True)
        environment = dict(OUTER, XDG_RUNTIME_DIR=str(runtime), TOGETHER_FOLDER=str(folder),
                           TOGETHER_PROGRAM=str(program), BLOOD_NO_VERDICT_CACHE="1")
        self.log = open(folder / "window.log", "w+")
        # Not `build.py test`: that builds the stand-in for the window's other tests first, every time anew.
        environment.setdefault("BLOOD_PKG_CACHE", str(packages()))
        self.process = subprocess.Popen(
            ["sh", "-c", '. "$1"; cd "$2"; exec blood test window -k "together with the real host" --timeout 600',
             "sh", str(ROOT / ".tools" / "env.sh"), str(ROOT / "build" / "ws")],
            env=environment, stdout=self.log, stderr=subprocess.STDOUT, start_new_session=True)
        # Building can take minutes; a build that fails is seen at once.
        self.listener.settimeout(1)
        until = time.monotonic() + 600
        while True:
            try:
                self.sock, _ = self.listener.accept()
                break
            except socket.timeout:
                assert self.process.poll() is None and time.monotonic() < until, self.output()
        self.sock.settimeout(180)
        assert self.receive() == "ready"

    def output(self):
        self.log.seek(0)
        return self.log.read()[-4000:]

    def send(self, command):
        self.sock.sendall(framed(packed_text(command)))

    def receive(self):
        try:
            return unpacked_text(read_frame(self.sock))
        except (ConnectionError, socket.timeout) as error:
            self.process.wait(timeout=60)
            raise AssertionError(f"the window's half stopped ({error}):\n{self.output()}")

    def __call__(self, command):
        self.send(command)
        return Seen(self.receive())

    def quit(self):
        self.send("quit")
        assert self.process.wait(timeout=60) == 0, self.output()
        assert "executed=1 passed=1" in self.output(), self.output()

    def kill(self):
        if self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGKILL)
            self.process.wait()
        for closing in (getattr(self, "sock", None), self.listener, self.log):
            if closing:
                closing.close()
        self.path.unlink(missing_ok=True)


class Session:
    """One start of everything: host, MCP server, window."""

    def __init__(self, test):
        self.test = test
        self.host = subprocess.Popen([SYRINGE, "host", str(test.program), "--idle", "1", "--workers", "2"],
                                     env=dict(os.environ, XDG_RUNTIME_DIR=str(test.runtime)), stdout=subprocess.DEVNULL)
        test.addCleanup(self.stop_host)
        # A bare connection holds the host until MCP has its own, however late that starts.
        listening = test.runtime / "syringe" / socket_name(test.program)
        until = time.monotonic() + 30
        # A try between the socket's appearing and its being listened on leaves a socket for Python to collect.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", ResourceWarning)
            while True:
                try:
                    if not listening.exists():
                        raise FileNotFoundError
                    held = unix_socket(test.runtime / "syringe", listening.name)
                    break
                except OSError:
                    assert self.host.poll() is None and time.monotonic() < until, "the host does not listen"
                    time.sleep(0.01)
        with held:
            self.server = Server([test.folder], runtime=test.runtime)
            test.addCleanup(self.server.process.kill)
            self.call("project", {"action": "open"})
        self.window = Window(test.top, test.program, test.runtime)
        test.addCleanup(self.window.kill)

    def stop_host(self):
        if self.host.poll() is None:
            self.host.kill()
            self.host.wait()

    def end(self, kill_host=False):
        """Orderly: the host goes by itself once it is alone. Or it is killed where it stands, first of all."""
        if kill_host:
            self.host.send_signal(signal.SIGKILL)
            assert self.host.wait(timeout=10) == -signal.SIGKILL
        self.window.quit()
        status, errors = self.server.close()
        assert status == 0, errors
        if not kill_host:
            assert self.host.wait(timeout=30) == 0

    # ---- over MCP -----------------------------------------------------------------------

    def call(self, tool, arguments, failed=False):
        result = self.server.call(tool, dict(arguments, program=str(self.test.program)), timeout=90)
        assert result.get("isError", False) == failed, text_of(result)
        return result

    def version(self):
        return self.call("project", {"action": "status"})["structuredContent"]["version"]

    def functions(self):
        rows, start = [], 0
        while start is not None:
            got = self.call("project", {"action": "functions", "from": start, "count": 500})["structuredContent"]
            rows, start = rows + got["functions"], got.get("next_from")
        return rows

    def read(self, kind, at):
        return text_of(self.call("get", {"items": [{"kind": kind, "at": at}], "max_chars": 100000}))

    def code(self, at):
        """The C alone, and the comments in it: not the lines that only say where names are."""
        return "\n".join(line for line in self.read("c", at).splitlines()
                         if line.startswith("| ") and not line.startswith("| name: "))

    def rename(self, at, name, seen, failed=False):
        edit = {"seen": seen, "edits": [{"op": "rename", "at": at, "name": name}]}
        return self.call("edit", edit, failed)["structuredContent"]


class Function:
    def __init__(self, rows, row):
        self.row, self.at, self.name = row, rows[row]["at"], rows[row]["name"]


class Together(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.top = pathlib.Path(temporary.name).resolve()
        self.folder, self.runtime = self.top / "program", self.top / "runtime"
        for folder in (self.folder, self.runtime, self.runtime / "syringe"):
            folder.mkdir(mode=0o700)
        for name in ("HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME"):
            (self.top / name).mkdir()
            os.environ[name] = str(self.top / name)
            self.addCleanup(os.environ.__setitem__, name, OUTER.get(name, OUTER["HOME"]))
        self.program = self.folder / "copy"
        shutil.copyfile(ORIGINAL, self.program)
        self.original = self.program.read_bytes()

    def files(self):
        return sorted(p.name for p in self.folder.iterdir())

    def choose(self, session):
        """Two functions that have C, each with a small caller of its own whose C names it. The first has a line to
        comment on, which a void function with nothing in it has not."""
        rows = session.functions()
        index = {row["at"]: i for i, row in enumerate(rows)}
        pairs, taken = [], set()
        for i, row in enumerate(rows):
            if row["import"] or row["at"] in taken or not 16 <= row["size"] <= 160 or "refused" in session.code(row["at"]):
                continue
            uses = session.call("get", {"items": [{"kind": "uses", "at": row["at"]}]})
            for found in re.findall(r"  call in .* \((0x[0-9a-f]+)\)$", text_of(uses), re.M):
                caller = rows[index[found]]
                if found == row["at"] or found in taken or caller["import"] or caller["size"] > 160:
                    continue
                if word(row["name"], session.code(found)):
                    pairs.append((Function(rows, i), Function(rows, index[found])))
                    taken |= {row["at"], found}
                    break
            with_a_line = [p for p in pairs if re.search(r"^\| 0x", session.code(p[0].at), re.M)]
            if len(pairs) > 1 and with_a_line:
                other = next(p for p in pairs if p is not with_a_line[0])
                return [*with_a_line[0], *other]
        self.fail("the program has no two small functions with small callers of their own")

    def show(self, session, function):
        return session.window(f"show {function.at} {function.row}")

    def all_agree(self, session, function, caller, name, absent=()):
        """Over MCP and in the window: function is called name, in the list, in its C and in its caller's C."""
        row = next(r for r in session.functions() if r["at"] == function.at)
        self.assertEqual(row["name"], name)
        for at in (function.at, caller.at):
            code = session.code(at)
            self.assertTrue(word(name, code), f"{name} is not in the C at {at} over MCP:\n{code}")
            for old in absent:
                self.assertFalse(word(old, code), f"{old} is still in the C at {at} over MCP:\n{code}")
        for shown in (function, caller):
            seen = self.show(session, shown)
            if shown is function:
                self.assertEqual(seen.listed, name, "the window's list")
            for where, text in (("C", seen.c), ("listing", seen.asm)):
                self.assertTrue(word(name, text), f"{name} is not in the window's {where} of {shown.at}:\n{text}")
                for old in absent:
                    self.assertFalse(word(old, text), f"{old} is still in the window's {where}:\n{text}")

    def check_kept(self, session, kept):
        for function, caller, name, absent in kept["names"]:
            self.all_agree(session, function, caller, name, absent)
        function, at, text = kept["comment"]
        self.assertIn(f"// comment: {text}", session.code(function.at))
        self.assertIn(f"{at}  {text}", session.read("comments", function.at))
        seen = self.show(session, function)
        self.assertIn(text, seen.c, "the comment in the window's C")

    def test_names_travel_and_stay(self):
        session = Session(self)
        window = session.window
        first, caller, second, other = self.choose(session)
        for function, its_caller in ((first, caller), (second, other)):
            self.show(session, its_caller)
            self.show(session, function)
        self.assertEqual(self.files(), ["copy"], "looking has left something beside the program")

        # In the window: a name, a comment, a second name that is taken back.
        self.show(session, first)
        seen = window(f"rename {first.name} from_window")
        self.assertEqual(seen.error, "")
        self.assertTrue(seen.saved, "the window was not told that the name is on disk")
        text = "written in the window"
        seen = window(f"comment {text}")
        self.assertIn(text, seen.c)
        comment_at = f"0x{seen.at:x}"
        self.show(session, second)
        seen = window(f"rename {second.name} taken_back")
        self.assertTrue(word("taken_back", seen.c), seen.c)
        self.assertTrue(word("taken_back", session.code(other.at)), "the second name never reached the caller")
        window("undo")
        kept = {"names": [(first, caller, "from_window", [first.name]),
                          (second, other, second.name, ["taken_back"])],
                "comment": (first, comment_at, text)}
        self.check_kept(session, kept)
        self.assertEqual([n for n in self.files() if not n.startswith("copy.syringe")], ["copy"])

        # The other way round, with the window looking at the function and doing nothing.
        self.show(session, first)
        session.rename(first.at, "from_mcp", session.version())
        seen = window("await from_mcp")
        self.assertEqual(seen.listed, "from_mcp", "the window's list, without being asked")
        for where, shown in (("C", seen.c), ("listing", seen.asm)):
            self.assertTrue(word("from_mcp", shown), f"the window's {where}, without being asked:\n{shown}")
        # A caller that is on screen follows too.
        self.show(session, caller)
        session.rename(first.at, "seen_in_caller", session.version())
        seen = self.await_name(session, "seen_in_caller")
        for where, shown in (("C", seen.c), ("listing", seen.asm)):
            self.assertTrue(word("seen_in_caller", shown), f"the caller's {where}, without being asked:\n{shown}")
            self.assertFalse(word("from_mcp", shown), shown)
        kept["names"][0] = (first, caller, "seen_in_caller", [first.name, "from_window", "from_mcp"])

        winners = self.races(session, first, caller, kept)
        self.check_kept(session, kept)
        session.end()
        self.assertEqual(self.files(), ["copy", "copy.syringe"])

        # After an orderly end. Then a name over MCP, and the host is killed as soon as it is reported as saved.
        session = Session(self)
        self.check_kept(session, kept)
        answer = session.rename(second.at, "killed_after_mcp", session.version())
        self.assertIs(answer["on_disk"], True)
        session.end(kill_host=True)
        kept["names"][1] = (second, other, "killed_after_mcp", [second.name, "taken_back"])

        # The same for a name given in the window.
        session = Session(self)
        self.check_kept(session, kept)
        self.show(session, second)
        session.window.send("rename-now killed_after_mcp killed_after_window")
        seen = Seen(session.window.receive())
        self.assertTrue(seen.saved and not seen.error, seen.error)
        session.end(kill_host=True)
        kept["names"][1] = (second, other, "killed_after_window", [second.name, "killed_after_mcp"])

        session = Session(self)
        self.check_kept(session, kept)
        session.end()
        self.assertEqual(self.files(), ["copy", "copy.syringe"])
        self.assertEqual(self.program.read_bytes(), self.original, "the program itself was changed")
        print(f"\nraces won: {winners}", file=sys.stderr)

    def await_name(self, session, name):
        """The window, left alone, on a caller of the renamed function: "await" also waits for the list row,
        which is the caller's own, so the screen is looked at until its C and listing have the name."""
        until = time.monotonic() + 60
        while True:
            seen = session.window("see")
            if word(name, seen.c) and word(name, seen.asm) or time.monotonic() > until:
                return seen

    def races(self, session, first, caller, kept):
        """Both sides rename one function: one wins, both show the winner, and the other is told."""
        window, winners = session.window, {"window": 0, "mcp": 0}
        name = kept["names"][0][2]

        def settled(winner, loser):
            nonlocal name
            self.all_agree(session, first, caller, winner, [loser, name])
            name = winner

        # The window's field is open while MCP is faster.
        self.show(session, first)
        window(f"type-name {name} window_late")
        session.rename(first.at, "mcp_early", session.version())
        seen = window("enter")
        self.assertIn("Changed by someone else", seen.error, "the window was not told that it lost")
        window("escape")
        settled("mcp_early", "window_late")

        # MCP read before the window's change arrived.
        read = session.version()
        self.show(session, first)
        self.assertEqual(window(f"rename {name} window_early").error, "")
        answer = session.rename(first.at, "mcp_late", read, failed=True)
        self.assertIs(answer.get("outdated"), True, "MCP was not told that it lost")
        settled("window_early", "mcp_late")

        # Both at once, neither waiting for the other. MCP holds its edit back by a different number of its own
        # questions each time, so that the two cross at different points. Either may win.
        for turn, ahead in enumerate((0, 1, 2, 4, 8, 16, 32, 64)):
            mine, theirs = f"window_{turn}", f"mcp_{turn}"
            read = session.version()
            self.show(session, first)
            window(f"type-name {name} {mine}")
            edit = {"program": str(self.program), "seen": read,
                    "edits": [{"op": "rename", "at": first.at, "name": theirs}]}
            window.send("enter")
            for _ in range(ahead):
                session.version()
            ident = session.server.start("tools/call", {"name": "edit", "arguments": edit})
            seen = Seen(window.receive())
            answer = session.server.receive(timeout=90)
            self.assertEqual(answer["id"], ident)
            result = answer["result"]
            window_lost, mcp_lost = bool(seen.error), result.get("isError", False)
            self.assertNotEqual(window_lost, mcp_lost, f"exactly one must be told it lost: {seen.error!r}, "
                                                       f"{text_of(result)}")
            if window_lost:
                self.assertIn("Changed by someone else", seen.error)
                window("escape")
                winners["mcp"] += 1
                settled(theirs, mine)
            else:
                self.assertIs(result["structuredContent"].get("outdated"), True, text_of(result))
                winners["window"] += 1
                settled(mine, theirs)
        kept["names"][0] = (first, caller, name, [first.name, "from_window"])
        return winners


if __name__ == "__main__":
    # Once, not for each start of the window.
    build("assemble", "--window")
    unittest.main()
