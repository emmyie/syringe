"""Judges. None of them asks the host what it did right: they read the workers'
own black box, the command log, the system call trace and /proc."""
import collections
import os
import struct

import model


def black_box(path):
    """incarnation -> list of (kind, job, extra): 1 started, 2 finished, 3 about
    to misbehave, 4 result of an attack on the snapshot."""
    out = collections.defaultdict(list)
    with open(path, "rb") as f:
        data = f.read()
    for at in range(0, len(data) - 15, 16):
        kind, inc, seq, extra = struct.unpack_from("<4I", data, at)
        out[inc].append((kind, seq, extra))
    return out


def blame(rundir):
    """For every dead worker: did the host blame the job it was really doing?"""
    box = black_box(os.path.join(rundir, "blackbox.bin"))
    sent = collections.defaultdict(list)     # inc -> jobs handed to it
    got = collections.defaultdict(set)       # inc -> jobs it delivered
    deaths = []
    slow = []                                # turns of the host's loop over 100 ms
    with open(os.path.join(rundir, "trace.txt")) as f:
        for line in f:
            w = line.split()
            if w[0] == "J":
                sent[int(w[1])].append(int(w[2]))
            elif w[0] == "R":
                got[int(w[1])].add(int(w[2]))
            elif w[0] == "D":
                deaths.append([int(x) for x in w[1:]])
            elif w[0] in ("S", "B"):
                slow.append(line.strip())
    out = {"deaths": len(deaths), "with_job": 0, "idle": 0, "window": 0, "wrong": [],
           "by_kind": collections.Counter(), "cause": collections.Counter(),
           "false_hangs": 0, "attacks": 0, "attacks_that_wrote": 0, "busy": [],
           "slow": slow, "hang_ways": collections.Counter()}
    seen = set()
    for inc, blamed, status, cause, busy in deaths:
        seen.add(inc)
        events = box.get(inc, [])
        finished = {s for k, s, _ in events if k == 2}
        started = [s for k, s, _ in events if k == 1 and s not in finished]
        dying = [e for k, _, e in events if k == 3]
        doing = started[-1] if started else None
        if doing in got[inc]:
            doing = None            # the answer arrived before the death
        waiting = [s for s in sent[inc] if s not in got[inc]]
        kind = dying[-1] if dying else 0
        if doing is not None:
            if blamed != doing:
                out["wrong"].append(("inc %d was doing job %d, host blamed %d" % (inc, doing, blamed)))
        elif blamed:
            # the worker reported the start and died before writing it down
            if waiting and blamed == waiting[-1]:
                out["window"] += 1
            else:
                out["wrong"].append("inc %d had no unfinished job, host blamed %d" % (inc, blamed))
        outside = cause == 1 and status == 1009 and kind != 5
        if blamed:
            out["with_job"] += 1
            out["busy"].append(busy)
            if kind and not outside:
                out["by_kind"][{1: "trap", 2: "stack", 3: "memory", 4: "hang", 5: "kill-self",
                                6: "corrupt", 7: "scribble"}[kind]] += 1
            elif status == 1009:
                out["by_kind"]["kill-outside"] += 1
            else:
                out["by_kind"]["unplanned status %d cause %d" % (status, cause)] += 1
        else:
            out["idle"] += 1
        out["cause"][("exit", "signal", "hang", "protocol")[cause]] += 1
        if cause == 2 and kind == 4:
            job = [s for k, s, e in events if k == 3][-1]
            out["hang_ways"]["asleep" if job % 64 == 5 else "still reporting" if job % 2 == 0 else "silent"] += 1
        if cause == 2 and kind not in (4, 6):
            out["false_hangs"] += 1
        # how each forced fault must look from outside
        expected = {1: status == 101, 2: status == 1011, 3: status == 101, 4: cause == 2,
                    5: status == 1009, 7: status == 1011}
        if kind in expected and not expected[kind] and status != 1009:
            out["wrong"].append("inc %d: fault %d ended with status %d cause %d" % (inc, kind, status, cause))
    for inc, events in box.items():
        for k, s, e in events:
            if k == 4:
                out["attacks"] += 1
                out["attacks_that_wrote"] += 1 if e else 0
    # a fault that should have ended a worker but did not show up as a death
    out["survivors"] = sum(1 for inc, ev in box.items() if inc not in seen
                           and any(k == 3 and e not in (6,) for k, _, e in ev))
    return out


def acked_in_log(client, log):
    """Commands the host said are on disk that the log does not have. The answer
    must be none."""
    have = {(c["client"], c["seq"]): (c["kind"], c["func"], c["a1"], c["a2"]) for c in log}
    return [s for s, kind, func, a1, a2 in client.acked if have.get((client.id, s)) != (kind, func, a1, a2)]


def fsync_order(strace_path):
    """Whatever the host says is on disk, in a message of its own or with the
    answer to a query, must have been written and synced before."""
    written = synced = claims = early = highest = 0
    pending = {}     # thread -> (call, what it covers), while another thread runs
    with open(strace_path) as f:
        for line in f:
            thread, _, line = line.partition(" ")
            line = line.strip()
            if line.startswith("<... "):
                call = pending.pop(thread, None)
                if call and call[0] == "write":
                    written += _length(line) // 32
                elif call and call[0] == "fdatasync" and line.endswith("= 0"):
                    synced = max(synced, call[1])
                continue
            unfinished = line.endswith("<unfinished ...>")
            if line.startswith("write(") and _on_log(line):
                if unfinished:
                    pending[thread] = ("write", 0)
                else:
                    written += _length(line) // 32
            elif line.startswith("fdatasync(") and _on_log(line):
                # it covers what had been written when it began
                if unfinished:
                    pending[thread] = ("fdatasync", written)
                elif line.endswith("= 0"):
                    synced = written
            elif line.startswith("sendto("):
                data = _bytes(line)
                at = 0
                while at + 8 <= len(data):
                    n, kind = struct.unpack_from("<II", data, at)
                    upto = None
                    if kind == 205 and n == 1 and at + 12 <= len(data):
                        upto = struct.unpack_from("<I", data, at + 8)[0]
                    elif kind == 201 and n == 8 and at + 40 <= len(data):
                        upto = struct.unpack_from("<I", data, at + 36)[0]
                    if upto is not None:
                        claims += 1
                        highest = max(highest, upto)
                        if upto > synced:
                            early += 1
                    at += 8 + 4 * n
    return {"claims": claims, "highest": highest, "before_sync": early, "records": written}


def _on_log(line):
    """Whether the call's file descriptor is the command log. With -xx the path
    strace puts after the number is written in hexadecimal too."""
    path = line[line.index("<") + 1:line.index(">")].replace("\\x", "")
    try:
        return bytes.fromhex(path).endswith(b"/commands.log")
    except ValueError:
        return False


def _bytes(line):
    a = line.index('"') + 1
    b = line.index('"', a)
    return bytes.fromhex(line[a:b].replace("\\x", ""))


def _length(line):
    return int(line.rsplit("=", 1)[1])


def rollup(pid):
    out = {}
    with open("/proc/%d/smaps_rollup" % pid) as f:
        for line in f:
            w = line.split()
            if len(w) == 3 and w[2] == "kB":
                out[w[0].rstrip(":")] = int(w[1])
    return {"rss": out["Rss"], "pss": out["Pss"],
            "shared": out["Shared_Clean"] + out["Shared_Dirty"],
            "private": out["Private_Clean"] + out["Private_Dirty"]}


def peak_rss(pid):
    with open("/proc/%d/status" % pid) as f:
        for line in f:
            if line.startswith("VmHWM:"):
                return int(line.split()[1])
    return 0


def data_limit(pid):
    with open("/proc/%d/limits" % pid) as f:
        for line in f:
            if line.startswith("Max data size"):
                return line.split()[3]
    return "?"


def snapshot_mapping(pid):
    """Resident kilobytes of the snapshot mapping in one process, and whether any
    of it is private."""
    rss = private = 0
    inside = False
    with open("/proc/%d/smaps" % pid) as f:
        for line in f:
            w = line.split()
            if "-" in w[0] and len(w) >= 5:
                inside = "s3-snapshot" in line
            elif inside and w[0] == "Rss:":
                rss += int(w[1])
            elif inside and w[0] in ("Private_Dirty:",):
                private += int(w[1])
    return rss, private


def children(pid):
    """Every child process, whichever of the process's threads started it."""
    out = []
    try:
        for task in os.listdir("/proc/%d/task" % pid):
            with open("/proc/%d/task/%s/children" % (pid, task)) as f:
                out += [int(x) for x in f.read().split()]
    except OSError:
        pass
    return out


def stray_workers(host_pids):
    """Workers still alive although the host that made them is gone."""
    out = []
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            with open("/proc/%s/cmdline" % name, "rb") as f:
                argv = f.read().split(b"\0")
            if len(argv) > 4 and argv[0] == b"s3-worker" and int(argv[4]) in host_pids:
                with open("/proc/%s/stat" % name) as f:
                    if f.read().rsplit(")", 1)[1].split()[0] != "Z":
                        out.append(int(name))
        except (OSError, ValueError):
            pass
    return out
