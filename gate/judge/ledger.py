"""The record of every gate result, and the rule that bars do not move once there are results."""
import json
import re

from .common import JudgeError, git


def history(path, root):
    """All entries ever written: those in committed versions first, then those in the file now."""
    lines = []
    if root is not None and path.is_relative_to(root):
        try:
            log = git(root, "log", "--all", "--reverse", "-p", "--format=", "--", str(path.relative_to(root)))
        except JudgeError:
            log = ""
        lines += [line[1:] for line in log.splitlines() if line.startswith("+{")]
    if path.exists():
        lines += path.read_text().splitlines()
    entries = []
    for line in dict.fromkeys(line for line in lines if line.strip()):
        try:
            entry = json.loads(line)
            entry["bar_hash"], entry["gate"]
        except (ValueError, KeyError, TypeError) as error:
            raise JudgeError(f"a ledger line in {path.name} cannot be read: {error!r}") from error
        entries.append(entry)
    return entries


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


def append(path, entry):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        f.write(json.dumps(entry, sort_keys=True) + "\n")
