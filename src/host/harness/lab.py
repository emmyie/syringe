"""A place for one test: its own folders, the hosts it starts, and the programs they are started on."""
import os
import shutil
import signal
import subprocess
import tempfile
import time

from client import Client, socket_files


def text(*lines):
    """A program of the stand-in engine."""
    return "\n".join(("syringe-standin 1",) + lines) + "\n"


SMALL = text(
    "f 1000 main callees=1100,1200",
    "f 1100 - callees=1200,1300 args=1",
    "f 1200 - args=2",
    "f 1300 odd callees=1400",
    "f 1400 even callees=1300,1200",
    "g 5000 counter",
    "u 5000 1104 1100 write",
    "u 1200 1004 1000 call",
)


def many(n, modes=None, args_last=5):
    """n functions, each calling the next one and every seventh an earlier one, so there are circles."""
    lines = []
    for i in range(n):
        calls = []
        if i + 1 < n:
            calls.append(0x1000 + (i + 1) * 0x10)
        if i % 7 == 6:
            calls.append(0x1000 + (i - 4) * 0x10)
        words = "f %x fn%d" % (0x1000 + i * 0x10, i)
        if calls:
            words += " callees=" + ",".join("%x" % c for c in calls)
        if i == n - 1:
            words += " args=%d" % args_last
        if modes and i in modes:
            words += " mode=" + modes[i]
        lines.append(words)
    return text(*lines)


def children(pid):
    """The processes whose parent is pid and that have not ended."""
    found = []
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            with open("/proc/%s/stat" % name) as f:
                after = f.read().rsplit(") ", 1)[1].split()
        except OSError:
            continue
        if int(after[1]) == pid and after[0] != "Z":
            found.append(int(name))
    return found


def alive(pid):
    try:
        with open("/proc/%d/stat" % pid) as f:
            return f.read().rsplit(") ", 1)[1].split()[0] != "Z"
    except OSError:
        return False


class Lab:
    def __init__(self, exe):
        self.exe = exe
        self.dir = tempfile.mkdtemp(prefix="lab-")
        self.env = dict(os.environ)
        for name, var in (("run", "XDG_RUNTIME_DIR"), ("data", "XDG_DATA_HOME"), ("cache", "XDG_CACHE_HOME")):
            path = os.path.join(self.dir, name)
            os.mkdir(path, 0o700)
            self.env[var] = path
        self.hosts = []
        self.clients = []
        self.logs = []

    def path(self, *parts):
        return os.path.join(self.dir, *parts)

    def program(self, content, name="prog", folder="work"):
        os.makedirs(self.path(folder), exist_ok=True)
        path = self.path(folder, name)
        with open(path, "w") as f:
            f.write(content)
        return path

    def start(self, program, *options, env=None, **kw):
        log = self.path("host-%d.log" % len(self.logs))
        self.logs.append(log)
        with open(log, "w") as f:
            p = subprocess.Popen([self.exe, *options, "host", program], env=dict(self.env, **(env or {})),
                                 stdin=subprocess.DEVNULL, stdout=f, stderr=f, **kw)
        self.hosts.append(p)
        return p

    def connect(self, program, who="User", **kw):
        c = Client.connect(self.env["XDG_RUNTIME_DIR"], program, who, **kw)
        self.clients.append(c)
        return c

    def open(self, program, *options, who="User", env=None, **kw):
        """A host and a client of it."""
        host = self.start(program, *options, env=env, **kw)
        return host, self.connect(program, who)

    def socket_path(self, program):
        folder, name, _, _ = socket_files(self.env["XDG_RUNTIME_DIR"], program)
        return os.path.join(folder, name)

    def stop(self, client, host):
        """End a host the polite way: Close, and wait for it (it must have been started with a short --idle)."""
        a = client.ask("Close")
        client.close()
        assert host.wait(30) == 0, "host ended with %s" % host.returncode
        return a

    def kill(self, host):
        """End a host as a crash would. Its workers go with it."""
        workers = children(host.pid)
        host.send_signal(signal.SIGKILL)
        host.wait()
        until = time.monotonic() + 10
        while any(alive(w) for w in workers):
            assert time.monotonic() < until, "workers outlive their host: %s" % workers
            time.sleep(0.005)

    def log(self):
        out = []
        for path in self.logs:
            with open(path, errors="replace") as f:
                data = f.read()
            if data:
                out.append("--- %s\n%s" % (os.path.basename(path), data[-1500:]))
        return "".join(out)

    def close(self):
        for c in self.clients:
            c.close()
        for p in self.hosts:
            if p.poll() is None:
                self.kill(p)
        for folder, folders, _ in os.walk(self.dir):
            for f in folders:
                os.chmod(os.path.join(folder, f), 0o700)
        shutil.rmtree(self.dir, ignore_errors=True)
