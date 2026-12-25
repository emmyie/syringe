"""Clients that send nonsense, too much or nothing, and hosts started side by side."""
import os
import random
import struct
import subprocess
import time

from client import Client, Gone, addr, comment, raw_connect, rename, function, socket_files
from lab import SMALL, alive, text
from wire import Hello, Request, VERSION, frame

QUICK = os.environ.get("HOST_TESTS_QUICK")


def rss(pid):
    with open("/proc/%d/status" % pid) as f:
        for line in f:
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) * 1024
    return 0


def closed(client, data):
    """Send data; the host must close the connection."""
    try:
        client.send_raw(data)
        while True:
            client.read_frame(20)
    except Gone:
        client.close()


def test_hostile_frames(lab):
    prog = lab.program(SMALL)
    host, good = lab.open(prog)
    good.status()
    folder, name, _, _ = socket_files(lab.env["XDG_RUNTIME_DIR"], prog)

    def bare():
        return Client(raw_connect(folder, name), greet=False)

    hello = frame(Hello, {"version": VERSION, "who": "User"})
    # Before the Hello, and in its place.
    closed(bare(), struct.pack("<I", 0))
    closed(bare(), struct.pack("<I", 0xffffffff))
    closed(bare(), struct.pack("<I", 1048577))
    closed(bare(), struct.pack("<I", 3) + b"\xff\xff\xff")
    closed(bare(), frame(Hello, {"version": VERSION + 1, "who": "User"}))
    # After it.
    random.seed(5)
    for i in range(40 if QUICK else 400):
        kind = i % 4
        if kind == 0:
            body = os.urandom(random.randint(1, 200))
            data = struct.pack("<I", len(body)) + body
        elif kind == 1:
            ask = {"_": "Edit", "edits": [rename(function(0x1100), "n%d" % i), comment(0x1000, "c")], "seen": 0}
            data = bytearray(frame(Request, {"id": 1, "ask": ask}))
            for _ in range(random.randint(1, 6)):
                data[random.randrange(4, len(data))] ^= 1 << random.randrange(8)
            data = bytes(data)
        elif kind == 2:
            # A list that claims to be far longer than the frame.
            body = bytes([1, 7]) + b"\xff\xff\xff\xff\x0f" * 3
            data = struct.pack("<I", len(body)) + body
        else:
            data = struct.pack("<I", 5000) + b"half"
        c = bare()
        try:
            c.send_raw(hello + data)
        except Gone:
            pass
        c.sock.settimeout(0.02)
        try:
            c.sock.recv(65536)
        except OSError:
            pass
        c.close()
    assert alive(host.pid), host.poll()
    # Whatever got through changed things the lawful way or not at all.
    assert good.status()["functions"] == 5
    for g in good.ask({"_": "History", "from": 0, "count": 1000})["groups"]:
        assert g["author"]["_"] == "User"
    for ask in ({"_": "At", "at": {"space": 65535, "offset": 2 ** 64 - 1}},
                {"_": "Uses", "of": {"space": 9, "offset": 2 ** 64 - 1}},
                {"_": "Listing", "from": 2 ** 64 - 1, "count": 2 ** 32 - 1},
                {"_": "Functions", "filter": "x" * 500000, "from": 2 ** 64 - 1, "count": 2 ** 32 - 1},
                {"_": "History", "from": 2 ** 64 - 1, "count": 2 ** 32 - 1},
                {"_": "Undo", "group": 2 ** 64 - 1},
                {"_": "Edit", "edits": [comment(1, "x")], "seen": 2 ** 64 - 1},
                {"_": "Edit", "edits": [{"_": "Comment", "at": {"space": 3, "offset": 1}, "text": "x"}], "seen": 0},
                {"_": "Open", "path": "/" * 100000}):
        assert good.ask(ask)["_"] in ("Failed", "Listing", "Uses", "Functions", "History", "Outdated"), ask
    assert rss(host.pid) < 200 * 2 ** 20, rss(host.pid)


def test_many_and_slow_clients(lab):
    """A client that never reads and a hundred at once: the others are served and nothing piles up."""
    lines = ["f %x %s" % (0x1000 + i * 16, "a_long_name_" * 20 + str(i)) for i in range(3000)]
    prog = lab.program(text(*lines))
    host, good = lab.open(prog)
    good.status()
    deaf = lab.connect(prog)
    deaf.sock.setblocking(False)
    ask = {"_": "Functions", "filter": "", "from": 0, "count": 5000}
    pile = b"".join(frame(Request, {"id": i, "ask": ask}) for i in range(1, 3000))
    try:
        for _ in range(20):
            deaf.sock.send(pile)
            time.sleep(0.05)
    except (BlockingIOError, BrokenPipeError, ConnectionResetError):
        pass
    start = time.monotonic()
    for _ in range(20):
        assert good.status()["functions"] == 3000
    assert time.monotonic() - start < 10
    assert rss(host.pid) < 600 * 2 ** 20, rss(host.pid)
    folder, name, _, _ = socket_files(lab.env["XDG_RUNTIME_DIR"], prog)
    many = []
    for _ in range(100):
        many.append(raw_connect(folder, name))
    time.sleep(0.3)
    turned_away = 0
    for s in many:
        s.setblocking(False)
        try:
            turned_away += s.recv(1) == b""
        except BlockingIOError:
            pass
    assert 36 <= turned_away < 100, turned_away
    assert good.status()["functions"] == 3000
    for s in many:
        s.close()
    time.sleep(0.3)
    assert lab.connect(prog).status()["functions"] == 3000


def test_questions_before_loaded(lab):
    """While the program is being read, a client can only have so many questions waiting."""
    prog = lab.program(text("load=hang"))
    _, c = lab.open(prog, "--job-seconds", "60")
    sent = [c.send("Status") for _ in range(300)]
    for n in sent[256:]:
        a = c.reply(n)
        assert a["_"] == "Failed" and "waiting" in a["why"], a
    assert not any(n in c.replies for n in sent[:256])
    assert c.ask("Watch") == {"_": "Done"}


def test_two_at_once(lab):
    prog = lab.program(SMALL)
    for _ in range(3 if QUICK else 15):
        a, b = lab.start(prog), lab.start(prog)
        c = lab.connect(prog)
        c.status()
        until = time.monotonic() + 10
        while a.poll() is None and b.poll() is None:
            assert time.monotonic() < until, "two hosts of one program"
            time.sleep(0.005)
        loser, winner = (a, b) if a.poll() is not None else (b, a)
        assert loser.returncode == 0 and winner.poll() is None, (loser.returncode, winner.poll())
        assert c.status()["notes"] == []
        # A dead host leaves its socket behind: it is no obstacle to the next one.
        c.close()
        lab.kill(winner)
        assert os.path.exists(lab.socket_path(prog))


def test_goes_when_alone(lab):
    prog = lab.program(SMALL)
    host = lab.start(prog, "--idle", "2")
    c = lab.connect(prog)
    c.status()
    time.sleep(3)
    assert host.poll() is None, "it left a client behind"
    c.close()
    start = time.monotonic()
    assert host.wait(15) == 0
    assert 1.0 < time.monotonic() - start < 8, time.monotonic() - start
    assert not os.path.exists(lab.socket_path(prog))
    assert os.listdir(lab.path("work")) == ["prog"], "looking at a program left something beside it"


def test_client_starts_host(lab):
    """proto.Client starts the host if there is none, and the second client finds it."""
    prog = lab.program(SMALL)
    for _ in range(2):
        out = subprocess.run([lab.exe, "start", prog], env=lab.env, capture_output=True, text=True, timeout=30)
        assert out.returncode == 0 and out.stdout == "functions 5\n", (out.returncode, out.stdout, out.stderr)


TESTS = [test_hostile_frames, test_many_and_slow_clients, test_questions_before_loaded, test_two_at_once,
         test_goes_when_alone, test_client_starts_host]
