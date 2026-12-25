"""Talks to the host over its Unix socket and measures how long answers take.

A command is answered twice: "accepted", with its number in the log, at once;
and "on disk" when the log is synced that far. This client keeps the two apart:
`accepted` is what the host took in, `acked` is what it has said is on disk.
"""
import collections
import random
import select
import socket
import struct
import time

import model

M_CMD, M_QUERY, M_DUMP, M_STATS, M_SEGLOG, M_CHAOS, M_SHUTDOWN, M_IDLE, M_SURVIVED = range(100, 109)
M_ACCEPTED, M_QREPLY, M_DONE, M_STATS_REPLY, M_SEGLOG_REPLY = 200, 201, 202, 203, 204
M_ON_DISK, M_SURVIVED_REPLY, M_IDLE_REPLY = 205, 206, 207

STAT_NAMES = """dispatched accepted stale provisional discarded deaths deaths_blamed died_exit died_signal
died_hang died_corrupt quarantines injected commands limit_hits max_loop_us max_disk_us max_starve_us
max_rejects max_member_evals evals sccs_us sccs_runs job_bytes result_bytes publications body_segments
sum_segments bytes_published live_pages peak_live_pages live_snapshots arena_bytes cpu_us dirty busy
groups max_sync_us turn_cpu_us big_wait_us big_answers big_job_us local_jobs local_funcs
combine_again""".split()


class HostGone(Exception):
    pass


class Client:
    def __init__(self, path, client_id=None, timeout=30.0):
        self.id = client_id if client_id is not None else random.getrandbits(32)
        self.seq = 0
        self.buf = b""
        self.accepted = []       # (seq, kind, func, a1, a2) of every command the host took
        self.lsn = {}            # seq -> its number in the log
        self.epoch = None        # which run of the host took them
        self.acked = []          # those the host has said are on disk
        self.disk = 0            # the highest number it has said is on disk
        self.latencies = []      # seconds: "accepted", queries and idle requests
        self.confirmations = []  # seconds until "accepted"
        self.disk_times = []     # seconds until known to be on disk
        self.reads = []          # seconds, everything else
        self.pending = {}        # seq -> (sent at, command), not yet accepted
        self.unsynced = collections.deque()   # (lsn, sent at, command)
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(timeout)
        self.sock.connect(path)

    def close(self):
        self.sock.close()

    def _write(self, kind, words):
        try:
            self.sock.sendall(struct.pack("<II%dI" % len(words), len(words), kind, *words))
        except (OSError, socket.timeout) as e:
            raise HostGone(str(e))

    def _frame(self, wait):
        """The next frame, or None when not waiting and none has arrived whole."""
        while True:
            if len(self.buf) >= 8:
                n, got = struct.unpack_from("<II", self.buf)
                if len(self.buf) >= 8 + 4 * n:
                    out = struct.unpack_from("<%dI" % n, self.buf, 8)
                    self.buf = self.buf[8 + 4 * n:]
                    return got, out
            try:
                if not wait and not select.select([self.sock], [], [], 0)[0]:
                    return None
                more = self.sock.recv(1 << 20)
            except (OSError, socket.timeout) as e:
                raise HostGone(str(e))
            if not more:
                raise HostGone("closed")
            self.buf += more

    def _on_disk(self, upto):
        """The host says every record up to `upto` is on disk."""
        self.disk = max(self.disk, upto)
        now = time.monotonic()
        while self.unsynced and self.unsynced[0][0] <= self.disk:
            _, start, command = self.unsynced.popleft()
            self.disk_times.append(now - start)
            self.acked.append(command)

    def _note(self, got, out):
        """Take in what the host says about commands. False: something else."""
        if got == M_ON_DISK:
            self._on_disk(out[0])
            return True
        if got != M_ACCEPTED:
            return False
        seq, ok, lsn, low, high = out
        entry = self.pending.pop(seq, None)
        if entry is None:
            raise HostGone("answer to another command")
        start, kind, func, a1, a2 = entry
        took = time.monotonic() - start
        self.latencies.append(took)
        self.confirmations.append(took)
        self.epoch = (low, high)
        if ok == 1:
            command = (seq, kind, func, a1, a2)
            self.accepted.append(command)
            self.lsn[seq] = lsn
            self.unsynced.append((lsn, start, command))
            self._on_disk(self.disk)
        return True

    def request(self, kind, words, expect):
        start = time.monotonic()
        self._write(kind, words)
        while True:
            got, out = self._frame(True)
            if self._note(got, out):
                continue
            if got != expect:
                raise HostGone("unexpected reply %d" % got)
            if kind in (M_QUERY, M_IDLE):
                took = time.monotonic() - start
                self.latencies.append(took)
                self.reads.append(took)
            return out

    def send_command(self, kind, func=0, a1=0, a2=0):
        """Send a command and do not wait."""
        self.seq += 1
        self.pending[self.seq] = (time.monotonic(), kind, func, a1, a2)
        self._write(M_CMD, (self.id, self.seq, kind, func, a1, a2))
        return self.seq

    def drain(self, wait_all=False):
        """Take in what has arrived, or wait until every command sent is
        accepted and on disk."""
        while True:
            frame = self._frame(wait_all and bool(self.pending or self.unsynced))
            if frame is None:
                return
            if not self._note(*frame):
                raise HostGone("unexpected reply %d" % frame[0])

    def command(self, kind, func=0, a1=0, a2=0):
        """Send a command and wait for "accepted"."""
        seq = self.send_command(kind, func, a1, a2)
        while seq in self.pending:
            got, out = self._frame(True)
            if not self._note(got, out):
                raise HostGone("unexpected reply %d" % got)
        return seq in self.lsn

    def random_command(self, rng, n, targets=None, structure=0.05, wait=True):
        send = self.command if wait else self.send_command
        f = rng.choice(targets) if targets and rng.random() < 0.7 else rng.randrange(n)
        roll = rng.random()
        if roll < structure / 2:
            return send(model.C_ADD_CALL, f, rng.randrange(n), rng.randrange(7) | (model.ALL << 4))
        if roll < structure:
            return send(model.C_DEL_CALL, f, rng.randrange(64))
        if roll < structure + 0.15:
            return send(model.C_RENAME, f, rng.getrandbits(32))
        if roll < structure + 0.25:
            return send(model.C_SET_FLAGS, f, (rng.randrange(7) << 8) | rng.choice((0, 0, 0, 1, 2)))
        return send(model.C_SET_SEED, f, rng.getrandbits(32))

    def query(self, f):
        """(func, dirty, clobbered, args, type, status, shown up to, on disk up to)"""
        out = self.request(M_QUERY, (f,), M_QREPLY)
        if out[7] > out[6]:
            raise HostGone("more on disk than shown")
        self._on_disk(out[7])
        return out

    def survivors(self, client_id, epoch):
        """What a run of the host that is over left behind: the highest log number
        of that run that is part of the project, and this client's last command
        number in it."""
        out = self.request(M_SURVIVED, (client_id,) + tuple(epoch), M_SURVIVED_REPLY)
        return out[2], out[3]

    def idle(self):
        r = self.request(M_IDLE, (), M_IDLE_REPLY)
        return r[0] == 1, r[1], r[2]

    def wait_idle(self, limit=600.0, pause=0.02, each=None):
        end = time.monotonic() + limit
        while True:
            done, dirty, _ = self.idle()
            if done:
                return
            if time.monotonic() > end:
                raise HostGone("still %d groups out of date after %.0f s" % (dirty, limit))
            if each:
                each()
            time.sleep(pause)

    def stats(self, reset=False):
        w = self.request(M_STATS, (1 if reset else 0,), M_STATS_REPLY)
        v = [w[i] | (w[i + 1] << 32) for i in range(0, len(w), 2)]
        out = dict(zip(STAT_NAMES, v))
        out["busy_time_us"] = v[len(STAT_NAMES):]
        return out

    def seglog(self, reset=False):
        w = self.request(M_SEGLOG, (1 if reset else 0,), M_SEGLOG_REPLY)
        return [("sum" if x >> 31 else "body", x & 0x7FFFFFFF) for x in w]

    def chaos(self, ppm, budget, mask):
        self.request(M_CHAOS, (ppm, budget, mask), M_DONE)

    def dump(self):
        if self.request(M_DUMP, (), M_DONE)[0] != 1:
            raise HostGone("dump failed")

    def shutdown(self):
        self.request(M_SHUTDOWN, (), M_DONE)
