"""The record of every gate result, and the rule that bars do not move once there are results.

The record is kept twice: in gate/ledger/, which is committed and can be read by anyone, and in the folder Git
keeps to itself, which "git stash", "git checkout" and "git clean" leave alone. A line that is in one and not in
the other has been lost or added by hand, and no run counts until the two agree again.
"""
import contextlib
import fcntl
import json
import re

from .common import JudgeError, GateInvalid, git, git_common_dir

# The steps of a run, in order. Each is written down when it is reached.
STAGES = ("building", "proving", "first run", "second run", "planting")


def _file_lines(path):
    return [line for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def recorded(path, root):
    """All lines ever written to a ledger file: those in committed versions, and those in the file now."""
    lines = []
    if root is not None and path.is_relative_to(root):
        try:
            # --text: an attribute that calls the file binary, or a filter for showing it, must not hide lines.
            log = git(root, "log", "--all", "--reverse", "-p", "--text", "--no-textconv", "--no-ext-diff",
                      "--format=", "--", str(path.relative_to(root)))
        except JudgeError:
            log = ""
        lines += [line[1:] for line in log.splitlines() if line.startswith("+{")]
    return list(dict.fromkeys(lines + _file_lines(path)))


def history(path, root, copy=None):
    """All entries ever written, in either copy, in the order of the runs: a line that was lost still counts."""
    entries = []
    for line in dict.fromkeys(recorded(path, root) + (_file_lines(copy) if copy else [])):
        try:
            entry = json.loads(line)
            entry["bar_hash"], entry["gate"]
        except (ValueError, KeyError, TypeError) as error:
            raise JudgeError(f"a ledger line in {path.name} cannot be read: {error!r}") from error
        entries.append(entry)
    return sorted(entries, key=lambda e: str(e.get("time", "")))


def second_copy(root, gate_id):
    return git_common_dir(root) / "gate-ledger" / f"{gate_id}.jsonl"


def mismatch(path, root, copy):
    """(lines only the second copy has, lines only the ledger has)."""
    mine, other = recorded(path, root), list(dict.fromkeys(_file_lines(copy)))
    return [line for line in other if line not in set(mine)], [line for line in mine if line not in set(other)]


def restore(path, root, copy):
    """Give each of the two the lines it lacks. Nothing is ever taken out."""
    lacking_here, lacking_there = mismatch(path, root, copy)
    for target, lines in ((path, lacking_here), (copy, lacking_there)):
        if lines:
            target.parent.mkdir(parents=True, exist_ok=True)
            before = target.read_text() if target.exists() else ""
            with open(target, "a") as f:
                f.write(("\n" if before and not before.endswith("\n") else "") + "".join(f"{x}\n" for x in lines))
    return len(lacking_here), len(lacking_there)


@contextlib.contextmanager
def only_run(copy):
    """Held for as long as an official run of a gate lasts; the system lets go of it however the run ends."""
    copy.parent.mkdir(parents=True, exist_ok=True)
    with open(copy.with_suffix(".lock"), "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise GateInvalid("a run of this gate is going on") from error
        yield


def going_on(copy):
    try:
        with only_run(copy):
            return False
    except GateInvalid:
        return True


def open_attempts(gate_id, entries):
    """The official runs, oldest first, that share the salt of the last run that was stopped before it had a
    result. Until a run with that salt has finished, no other salt is drawn: the stopped ones stay on the books, and
    stopping does not bring the same code other programs."""
    mine = [e for e in entries if e["gate"] == gate_id]
    closed = {e.get("salt") for e in mine if e.get("stage") == "result"}
    waiting = [e for e in mine if e.get("stage") == "started" and e.get("official") and e.get("salt")
               and e["salt"] not in closed]
    return [e for e in waiting if e["salt"] == waiting[-1]["salt"]] if waiting else []


def stopped_at(attempt, entries):
    reached = [STAGES.index(e["at"]) for e in entries if e.get("stage") == "reached" and e.get("run") == attempt["run"]
               and e.get("at") in STAGES]
    return STAGES[max(reached, default=0)]


def stopped_twice(attempts, entries):
    """The result of a run that stopped again where an earlier one with the same salt had: it counts as a
    failure. None if the attempts stopped in different places."""
    places = [stopped_at(a, entries) for a in attempts]
    again = [p for p in places if places.count(p) > 1]
    if not again:
        return None
    last = {k: v for k, v in attempts[-1].items() if k not in ("seed", "stage")}
    return {**last, "stage": "result", "verdict": "fail", "official": True, "reasons": ["stopped_twice"],
            "at": again[0]}


def decisions(path):
    """Lines of the form:  - bar-change: GATE OLD NEW reason"""
    if not path.exists():
        return set()
    found = re.findall(r"^\s*(?:[-*]\s*)?bar-change:\s+(\S+)\s+([0-9a-f]{16})\s+([0-9a-f]{16})\s+\S.*$",
                       path.read_text(), re.M)
    return set(found)


def new_gates(path):
    """Lines of the form:  - new-gate: GATE BARS reason"""
    if not path.exists():
        return set()
    return set(re.findall(r"^\s*(?:[-*]\s*)?new-gate:\s+(\S+)\s+([0-9a-f]{16})\s+\S.*$", path.read_text(), re.M))


def declared(gate_id, current, new, changes):
    """Is there a written decision for these bars: a new-gate line, or changes that lead from one to them?"""
    reached = {bars for gate, bars in new if gate == gate_id}
    while True:
        more = {after for gate, before, after in changes if gate == gate_id and before in reached} - reached
        if not more:
            return current in reached
        reached |= more


def bar_change(gate_id, current, entries, allowed):
    """None if the bars may be used, else the bars that had results and were changed without a decision."""
    accepted = None
    for entry in entries:
        if entry["gate"] != gate_id:
            continue
        bars = entry["bar_hash"]
        if accepted is None or (gate_id, accepted, bars) in allowed:
            accepted = bars
    if accepted is None or accepted == current or (gate_id, accepted, current) in allowed:
        return None
    return accepted


# Failures that say something about how the gate was run, not about the engine.
PROCEDURAL = {"dirty_tree", "bar_changed", "tools_out_of_date", "failed_before"}


def failed_before(gate_id, entries, code, bars, judge):
    """An official failure of this gate, on this code, with these bars and this judge. Running again until it
    passes is a retry, and there are none."""
    for entry in entries:
        if (entry["gate"] == gate_id and entry.get("stage") == "result" and entry.get("official")
                and entry.get("verdict") == "fail" and entry.get("code") == code and entry["bar_hash"] == bars
                and entry.get("judge") == judge and set(entry.get("reasons", [])) - PROCEDURAL):
            return entry
    return None


def tally(gate_id, entries):
    """(runs, failed, unfinished) on record for a gate id. A run writes a line before it makes any program; one
    without a result line was stopped, or died."""
    mine = [e for e in entries if e["gate"] == gate_id]
    results = [e for e in mine if e.get("stage") == "result"]
    finished = {e.get("run") for e in results}
    unfinished = sum(e.get("stage") == "started" and e.get("run") not in finished for e in mine)
    failed = sum(e.get("verdict") == "fail" for e in results)
    return len(results) + unfinished, failed, unfinished


def append(path, entry, copy=None):
    line = json.dumps(entry, sort_keys=True) + "\n"
    for target in (copy, path):
        if target is not None:
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(target, "a") as f:
                f.write(line)
