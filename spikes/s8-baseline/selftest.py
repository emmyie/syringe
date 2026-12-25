#!/usr/bin/env python3
"""Plant faults and demand that each one is noticed.

Usage: selftest.py WORK NEW.json
WORK is the folder baseline.py built into, NEW.json a result that matches the stored one.
"""
import copy, json, pathlib, shutil, sys, tempfile

import baseline, build, compare, ghidra, score

HERE = pathlib.Path(__file__).resolve().parent
BAD = []


def expect(name, noticed):
    print(f"{'caught ' if noticed else 'MISSED '} {name}")
    if not noticed:
        BAD.append(name)


def scorer():
    """A hand-made program with every kind of error. The counts are worked out by hand."""
    truth = {"text": [0, 100], "instructions": [10, 11, 12, 20, 21, 30], "nops": [12], "padding": [13],
             "functions": [{"start": 10, "cold": False}, {"start": 20, "cold": False}, {"start": 30, "cold": True}]}
    result = {"instructions": [[10, 1], [11, 1], [13, 1], [20, 1], [30, 1], [50, 1], [200, 1]],
              "functions": [{"entry": 10, "external": False, "c": "/* WARNING: x */"},
                            {"entry": 30, "external": False, "c": ""},
                            {"entry": 40, "external": False, "error": "x"},
                            {"entry": 200, "external": False, "c": ""},
                            {"entry": 20, "external": True}]}
    want = {"starts_truth": 2, "starts_found": 1, "starts_false": 2, "starts_false_at_cold_part": 1,
            "insns_truth": 6, "insns_found": 4, "insns_missed_nops": 1, "insns_false": 1,
            "insns_padding_decoded": 1, "functions": 3, "decompile_failed": 1, "decompile_timed_out": 0, "decompilers_killed": 0, "real_decompiled": 1,
            "real_decompiled_with_warning": 1, "real_decompiled_bad_data": 0}
    got = score.score(truth, result)
    if got != want:
        print("scorer: " + ", ".join(f"{k} is {got.get(k)}, not {v}" for k, v in want.items() if got.get(k) != v))
        BAD.append("scorer")
    else:
        print("scorer counts a hand-made case correctly")


def stable():
    """Only the C text and the ranges may vary. Everything else must change the digest."""
    f = {"entry": 1, "name": "f", "ranges": [[1, 2]], "c": "x", "noreturn": False}
    one = {"functions": [f], "instructions": [[1, 1]], "switches": [{"at": 1, "targets": [2]}]}
    for label, change in (("other C text", {"c": "y"}), ("other function ranges", {"ranges": [[1, 3]]})):
        other = {**one, "functions": [{**f, **change}]}
        expect(f"{label}: reported, not a failure",
               compare.digest(one) == compare.digest(other) and compare.text_digest(one) != compare.text_digest(other))
    for label, other in (
            ("a function no longer returns", {**one, "functions": [{**f, "noreturn": True}]}),
            ("a function no longer decompiles", {**one, "functions": [{k: v for k, v in f.items() if k != "c"}]}),
            ("another instruction length", {**one, "instructions": [[1, 2]]}),
            ("another switch target", {**one, "switches": [{"at": 1, "targets": [3]}]})):
        expect(label, compare.digest(one) != compare.digest(other))


def main():
    work, new = pathlib.Path(sys.argv[1]).resolve(), json.loads(pathlib.Path(sys.argv[2]).read_text())
    stored = json.loads((HERE / "baseline.json").read_text())
    scorer()
    expect("nothing changed: must be accepted", not baseline.changes(stored, new, subset=True))

    stable()
    name = build.CORPUS["quick"]["programs"][0]
    key = ("gcc-O2", name)
    for label, edit in (("one stored count off by one", lambda r: r["score"].update(starts_found=r["score"]["starts_found"] + 1)),
                        ("other stored output, same counts", lambda r: r.update(result_digest="0" * 64))):
        other = copy.deepcopy(stored)
        edit(next(r for r in other["rows"] if (r["config"], r["program"]) == key))
        expect(label, baseline.changes(other, new, subset=True))
    expect("a run that measured nothing", baseline.changes(stored, {**new, "rows": []}))
    expect("a program Ghidra failed on",
           baseline.changes(stored, {**new, "rows": [{"config": key[0], "program": name, "failed": "x"}]}, subset=True))
    expect("a program left out of a full run",
           baseline.changes(stored, {**stored, "rows": stored["rows"][1:]}))

    # From one end to the other: damage the program itself and measure it again.
    damaged = work / "damaged" / "gcc-O2"
    damaged.mkdir(parents=True, exist_ok=True)
    for suffix in ("", ".truth.json"):
        shutil.copyfile(work / "gcc-O2" / (name + suffix), damaged / (name + suffix))
    truth = json.loads((damaged / (name + ".truth.json")).read_text())
    code = bytearray((damaged / name).read_bytes())
    # The largest function gets bytes that are no instruction in 64-bit mode. In these PIE
    # programs the address of .text is also its place in the file.
    f = max(truth["functions"], key=lambda f: f["end"] - f["start"])
    code[f["start"] + 4:f["start"] + 12] = b"\x06" * 8
    (damaged / name).write_bytes(code)
    row = baseline.one(work / "damaged", "gcc-O2", name, False)
    found = baseline.changes(stored, {**new, "rows": [row]}, subset=True)
    expect("eight bytes of one function overwritten",
           "failed" not in row and any(" insns_found was " in c for c in found))
    for line in found[:6]:
        print(f"    {line}")

    expect("a memory limit that is too small", raises(work / "gcc-O2" / name, memory_limit_mb=100))
    expect("a time limit that is too short", raises(work / "gcc-O2" / name, wall_timeout_s=2))
    expect("a decompiler over its memory limit", decompiler_is_killed())
    sys.exit(f"selftest: {len(BAD)} not caught: {BAD}" if BAD else 0)


def decompiler_is_killed():
    """A stand-in called `decompile` takes 200 MB under a shell. Only it may be killed."""
    with tempfile.TemporaryDirectory(prefix="s8-limit-") as d:
        d = pathlib.Path(d)
        (d / "decompile").symlink_to(sys.executable)
        script = "./decompile -c 'import time; x = b\"1\" * (200 << 20); time.sleep(30)'; echo survived $?"
        code, seconds, _, kills = ghidra.limited(["sh", "-c", script], {"PATH": "/usr/bin:/bin"}, d, d / "log",
                                                 wall_s=60, memory_mb=1000, decompiler_mb=50)
        return code == 0 and kills == 1 and seconds < 20 and "survived 137" in (d / "log").read_text()


def raises(program, **limit):
    try:
        ghidra.analyze(program, **limit)
    except ghidra.Failed as e:
        return "limit" in str(e)
    return False


if __name__ == "__main__":
    main()
