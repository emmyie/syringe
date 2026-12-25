"""A client of the project host for the tests."""
import os
import select
import socket
import struct
import time

from wire import LONGEST, VERSION, Answer, Bad, Hello, Message, Request, frame, pack, unpack


def path_hash(path):
    h = 14695981039346656037
    for b in path.encode():
        h = (h ^ b) * 1099511628211 & (1 << 64) - 1
    return h


def socket_files(runtime, program):
    """(folder, socket name, lock name, log name) of a program's host."""
    stem = "h-%016x" % path_hash(os.path.realpath(program))
    return os.path.join(runtime, "syringe"), stem + ".sock", stem + ".lock", stem + ".log"


def raw_connect(folder, name):
    """A connected socket. The folder goes through /proc/self/fd, since a socket path may only be 107 bytes."""
    at = os.open(folder, os.O_PATH | os.O_DIRECTORY)
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.connect("/proc/self/fd/%d/%s" % (at, name))
        except OSError:
            s.close()
            raise
        return s
    finally:
        os.close(at)


class Gone(Exception):
    """The host closed the connection."""


class Client:
    def __init__(self, sock, who="User", greet=True):
        self.sock = sock
        self.data = bytearray()
        self.events = []
        self.replies = {}
        self.next_id = 1
        self.sock.setblocking(True)
        if greet:
            self.send_raw(frame(Hello, {"version": VERSION, "who": who}))
            hello = unpack(Hello, self.read_frame(30))
            assert hello["version"] == VERSION and hello["who"]["_"] == "Engine", hello

    @classmethod
    def connect(cls, runtime, program, who="User", timeout=30, **kw):
        folder, name, _, _ = socket_files(runtime, program)
        until = time.monotonic() + timeout
        while True:
            try:
                return cls(raw_connect(folder, name), who, **kw)
            except (OSError, Gone):
                if time.monotonic() > until:
                    raise
                time.sleep(0.01)

    def close(self):
        self.sock.close()

    def send_raw(self, data):
        try:
            self.sock.sendall(data)
        except OSError:
            raise Gone()

    def read_frame(self, timeout):
        until = time.monotonic() + timeout
        while True:
            if len(self.data) >= 4:
                n = struct.unpack_from("<I", self.data)[0]
                if n == 0 or n > LONGEST:
                    raise Bad("length %d" % n)
                if len(self.data) >= 4 + n:
                    body = bytes(self.data[4:4 + n])
                    del self.data[:4 + n]
                    return body
            left = until - time.monotonic()
            if left <= 0 or not select.select([self.sock], [], [], left)[0]:
                raise TimeoutError("no frame in %ss" % timeout)
            try:
                chunk = self.sock.recv(1 << 16)
            except OSError:
                raise Gone()
            if not chunk:
                raise Gone()
            self.data += chunk

    def message(self, timeout=30):
        m = unpack(Message, self.read_frame(timeout))
        if m["_"] == "Event":
            self.events.append(m["event"])
        else:
            assert m["id"] not in self.replies, "two replies to %d" % m["id"]
            self.replies[m["id"]] = m["answer"]
        return m

    def send(self, ask):
        n = self.next_id
        self.next_id += 1
        self.send_raw(frame(Request, {"id": n, "ask": ask}))
        return n

    def reply(self, n, timeout=30):
        until = time.monotonic() + timeout
        while n not in self.replies:
            self.message(max(0.001, until - time.monotonic()))
        return self.replies.pop(n)

    def ask(self, ask, timeout=30):
        return self.reply(self.send(ask), timeout)

    def event(self, pred, timeout=30):
        """The first event, seen or to come, for which pred holds. It is taken off the list."""
        until = time.monotonic() + timeout
        at = 0
        while True:
            while at < len(self.events):
                if pred(self.events[at]):
                    return self.events.pop(at)
                at += 1
            self.message(max(0.001, until - time.monotonic()))

    def on_disk(self, version, timeout=30):
        return self.event(lambda e: e["_"] == "OnDisk" and e["version"] >= version, timeout)

    # -- shorthands --

    def status(self):
        a = self.ask("Status")
        assert a["_"] == "Status", a
        return a["status"]

    def decompile(self, at, timeout=60):
        """The final C answer for the function at: asks again after each Decompiled event."""
        while True:
            a = self.ask({"_": "Decompile", "at": at}, timeout)
            if a["_"] == "Decompiled" and not provisional(a):
                return a
            if a["_"] not in ("Working", "Decompiled"):
                return a
            self.event(lambda e: e["_"] == "Decompiled" and e["at"] == at, timeout)

    def edit(self, edits, seen):
        return self.ask({"_": "Edit", "edits": edits, "seen": seen})


def provisional(a):
    out = a["outcome"]
    return out["_"] == "Code" and any(w["text"].startswith("provisional") for w in out["code"]["warnings"])


def addr(offset):
    return {"space": 0, "offset": offset}


def function(at):
    return {"_": "Function", "at": addr(at)}


def rename(what, name):
    return {"_": "Rename", "what": what, "name": name}


def comment(at, words):
    return {"_": "Comment", "at": addr(at), "text": words}


def c_text(a):
    assert a["_"] == "Decompiled" and a["outcome"]["_"] == "Code", a
    return "".join(t["text"] for t in a["outcome"]["code"]["tokens"])
