"""Run every fake engine and every broken judge against a self-test gate and see that each is judged as it should be.

The seed is fixed here, so that a failure can be repeated. It exits 0 only if everything is as expected.
"""
import concurrent.futures
import json
import pathlib
import subprocess
import sys
import tempfile
import time

GATE = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(GATE), str(GATE / "fakes"), str(GATE / "tests")]
sys.dont_write_bytecode = True
sys.pycache_prefix = "/dev/null/none"

import prepare  # noqa: E402
import slots  # noqa: E402

SEED = "selfcheck"
NOT_ENOUGH = {"too_few_handled", "too_few_passed"}
JUDGED = 3   # exit code: passed, but not a gate result (the seed and the ledger are ours)
FAILED = 1
CANNOT = 2


def reasons(report):
    return {r["code"] for r in report["reasons"]}


def cases(report, outcome):
    return [c for c in report["cases"] if c["outcome"] == outcome]


def planted(report, kind):
    return next(p for p in report["planted"] if p["kind"] == kind)


def exactly(*codes):
    def check(report, _):
        assert reasons(report) == set(codes), f"reasons {sorted(reasons(report))}, expected {sorted(codes)}"
    return check


def check_oracle(report, out):
    exactly()(report, out)
    assert len(cases(report, "passed")) == report["total_cases"] > 0
    assert all(p["caught"] for p in report["planted"])
    assert report["passed_with_too_many_parameters"]["cases"] == 0, report["passed_with_too_many_parameters"]


def check_refuse(report, out):
    exactly(*NOT_ENOUGH)(report, out)
    assert len(cases(report, "refused")) == report["total_cases"]


def turned_down_only_planted(report, out, outcome):
    wrong = cases(report, outcome)
    assert wrong, f"nothing is {outcome}"
    for case in wrong:
        text = (out / "failures" / (case["id"].replace("/", "_") + ".c")).read_text()
        assert "/* planted */" in text, f"{case['id']} was turned down, but its answer was not one of the wrong ones"


def wrong_reasons(report, *needed):
    """The named reasons; too_few_passed as well, if enough functions are wrong to push the passed share down."""
    found = reasons(report)
    assert set(needed) <= found <= {*needed, "too_few_passed"}, f"reasons {sorted(found)}, expected {sorted(needed)}"


def check_wrong(report, out):
    wrong_reasons(report, "too_many_wrong_silent", "too_many_wrong")
    turned_down_only_planted(report, out, "wrong_silent")


def check_warn(report, out):
    exactly("too_many_warned")(report, out)
    assert len(cases(report, "passed")) == report["total_cases"]


def check_wrong_warned(report, out):
    wrong_reasons(report, "too_many_wrong", "too_many_warned")
    assert not cases(report, "wrong_silent")
    turned_down_only_planted(report, out, "wrong_marked")


def check_crash(report, out):
    found = reasons(report)
    assert {"engine_crashed", *NOT_ENOUGH} <= found <= {"engine_crashed", "variant_disagreement", *NOT_ENOUGH}, found
    assert cases(report, "crashed") and cases(report, "passed")
    assert len(cases(report, "crashed")) + len(cases(report, "passed")) == report["total_cases"]


def check_hang(report, out):
    exactly("engine_timed_out", *NOT_ENOUGH)(report, out)
    assert len(cases(report, "timed_out")) == report["total_cases"]


def check_flaky(report, out):
    exactly("nondeterministic")(report, out)


def check_byname(report, out):
    assert "variant_disagreement" in reasons(report), reasons(report)
    plain = [c for c in report["cases"] if "/plain/" in c["id"]]
    assert all(c["outcome"] == "passed" for c in plain), "the list should be right for the programs it was made from"
    assert all(c["outcome"] == "refused" for c in report["cases"] if "/renamed/" in c["id"])
    assert any(r["code"] == "too_few_handled" and r["group"] == "renamed" for r in report["reasons"])


def check_byname_old(report, out):
    assert {"too_many_wrong_silent", "variant_disagreement"} <= reasons(report), reasons(report)


def check_omit(report, out):
    assert "missing_results" in reasons(report), reasons(report)
    assert report["totals"]["missing"] == len(cases(report, "missing")) > 0
    assert report["total_cases"] == len(report["cases"]), "cases left out of the results must stay in the total"
    assert not cases(report, "wrong_silent")


FAKES = {"oracle": check_oracle, "refuse": check_refuse, "wrong": check_wrong, "warn": check_warn,
         "wrong_warned": check_wrong_warned, "crash": check_crash, "hang": check_hang, "flaky": check_flaky,
         "byname": check_byname, "byname_old": check_byname_old, "omit": check_omit}


def not_caught(*kinds):
    def check(report, _):
        assert "planted_not_caught" in reasons(report) and report["verdict"] == "fault", reasons(report)
        for kind in kinds:
            assert not planted(report, kind)["caught"], f"the broken judge still catches {kind}"
    return check


def check_always_wrong(report, out):
    assert "reference_rejected" in reasons(report) and report["verdict"] == "fault", reasons(report)


def check_dull_inputs(report, out):
    assert "low_input_coverage" in reasons(report), reasons(report)


BROKEN = {"blind": not_caught("flip_return", "change_global", "change_memory", "extra_call", "subtle"),
          "always_wrong": check_always_wrong,
          "forgets_return": not_caught("flip_return"), "forgets_globals": not_caught("change_global"),
          "forgets_memory": not_caught("change_memory"), "deaf_to_calls": not_caught("extra_call"),
          "dull_inputs": check_dull_inputs}
# The quick run leaves these to the full one, to stay within two minutes: the other fakes and broken judges, and the
# whole runs about moved bars (the unit tests check those rules too).
ONLY_FULL = ("wrong_warned", "byname_old", "warn", "crash", "omit")
QUICK_BROKEN = ("blind", "forgets_memory")


class Harness:
    def __init__(self, scratch, gate):
        self.scratch, self.gate = scratch, gate
        self.answers = scratch / "data"

    def run(self, label, engine, *, script=None, gate=None, ledger=None, decisions=None, jobs=1):
        folder = self.scratch / "engines" / label
        spec = prepare.engine_folder(engine + ".py", self.answers, folder)
        out = self.scratch / "out" / label
        command = [sys.executable, "-I", "-B"]
        command += [str(GATE / "tests" / "broken_judge.py"), script] if script else [str(GATE / "run.py")]
        command += ["run", str(gate or self.gate), "--engine", str(spec), "--seed", SEED, "--allow-dirty",
                    "--ledger-dir", str(ledger or self.scratch / "ledgers" / label), "--out", str(out),
                    "--jobs", str(jobs)]
        if decisions:
            command += ["--decisions", str(decisions)]
        # A run holds as many of the check's threads as it has jobs, while it runs.
        with slots.hold(jobs):
            started = time.monotonic()
            done = subprocess.run(command, capture_output=True, text=True, timeout=3600)
        report = json.loads((out / "report.json").read_text()) if (out / "report.json").exists() else None
        return done, report, out, time.monotonic() - started


def judged(harness, label, engine, check, expect_exit=None, **options):
    done, report, out, seconds = harness.run(label, engine, **options)
    try:
        assert report is not None, f"no report (exit {done.returncode}): {done.stderr[-1500:]}"
        check(report, out)
        wanted = expect_exit if expect_exit is not None else \
            {"pass": JUDGED, "fail": FAILED, "fault": CANNOT}[report["verdict"]]
        assert done.returncode == wanted, f"exit {done.returncode}, expected {wanted}"
        said = ",".join(sorted(reasons(report))) or "passes"
        return True, f"ok    {label:18} {seconds:5.1f}s  {said}"
    except (AssertionError, StopIteration, OSError) as error:
        return False, f"WRONG {label:18} {seconds:5.1f}s  {error}\n{done.stdout[-3000:]}"


def bar_hash(path):
    return subprocess.run([sys.executable, "-I", "-B", str(GATE / "run.py"), "bars", str(path)], capture_output=True,
                          text=True, check=True).stdout.strip()


def decisions_file(path, *lines):
    path.write_text("".join(f"- {line}\n" for line in lines))
    return path


def bars_and_gates(harness, scratch, quick):
    """Rules about the gate file itself: moved bars, a gate that checks nothing, bad input."""
    original = json.loads(pathlib.Path(harness.gate).read_text())

    def write(name, data):
        path = scratch / f"{name}.json"
        path.write_text(json.dumps(data))
        return path

    lowered = json.loads(json.dumps(original))
    for group in lowered["groups"]:
        group["min_handled"] = group["min_passed"] = 0.5
    lowered_path = write("lowered", lowered)
    ledger = scratch / "ledgers" / "bars"
    nothing = scratch / "no-decisions.md"
    nothing.write_text("# none\n")
    known = f"new-gate: {original['id']} {bar_hash(harness.gate)} self-check"
    first = decisions_file(scratch / "first.md", known)

    def step(label, check, **options):
        return judged(harness, label, "refuse", check, ledger=ledger, **options)

    def says(yes=(), no=()):
        def check(report, _):
            found = reasons(report)
            assert set(yes) <= found and not set(no) & found, f"reasons {sorted(found)}"
        return check

    results = []
    if not quick:
        results.append(step("bars-first", says(no=["bar_changed", "undeclared_gate"]), decisions=first))
        results.append(step("bars-lowered", says(yes=["bar_changed"]), gate=lowered_path, decisions=first))
        # A change that was turned down once stays turned down.
        results.append(step("bars-still-low", says(yes=["bar_changed"]), gate=lowered_path, decisions=first))
        results.append(judged(harness, "bars-undeclared", "refuse", says(yes=["undeclared_gate"]), decisions=nothing))
        decided = decisions_file(scratch / "decided.md", known, f"bar-change: {original['id']} {bar_hash(harness.gate)} "
                                                                f"{bar_hash(lowered_path)} self-check")
        results.append(step("bars-decided", says(no=["bar_changed", "undeclared_gate"]), gate=lowered_path,
                            decisions=decided))

    # A gate that asks for nothing is not a gate.
    vacuous = json.loads(json.dumps(original))
    for group in vacuous["groups"]:
        group.update(min_handled=0.0, min_passed=0.0, max_wrong_silent=1.0, max_wrong=1.0, max_warned=1.0,
                     max_did_not_build=1.0)

    for label, spoil in (("checks-nothing", lambda g: g.update(groups=vacuous["groups"])),
                         ("no-cases", lambda g: g["input"]["parts"][0].update(modules=0)),
                         ("no-planted", lambda g: g.update(planted=[])),
                         ("unknown-key", lambda g: g.update(min_handeld=1)),
                         ("no-inputs", lambda g: g["input"].update(inputs_per_function=0))):
        data = json.loads(json.dumps(original))
        spoil(data)
        done, report, _, seconds = harness.run(label, "refuse", gate=write(label, data))
        good = done.returncode == CANNOT and report is None
        results.append((good, f"{'ok   ' if good else 'WRONG'} {label:18} {seconds:5.1f}s  refused as a gate: "
                              f"{done.stderr.strip()[-90:]}"))

    done, report, _, seconds = harness.run("undefined", "refuse", script="undefined_originals")
    good = done.returncode == CANNOT and "test program failed by itself" in done.stderr
    results.append((good, f"{'ok   ' if good else 'WRONG'} {'undefined-originals':18} {seconds:5.1f}s  "
                          f"{'the sanitizers stop the run' if good else done.stderr[-1500:]}"))

    # A judge whose builds of the original disagree stops before the engine is asked, and writes down that the fault
    # is its own: not one that counts for or against the engine's code.
    ledger = scratch / "ledgers" / "two-minds"
    done, report, _, seconds = harness.run("two-minds", "refuse", script="two_minds", ledger=ledger)
    lines = [json.loads(line) for line in (ledger / f"{original['id']}.jsonl").read_text().splitlines()]
    good = done.returncode == CANNOT and report is None and "originals_disagree" in done.stderr \
        and "asking the engine" not in done.stderr and [e.get("verdict") for e in lines if e["stage"] == "result"] == ["fault"]
    results.append((good, f"{'ok   ' if good else 'WRONG'} {'originals-disagree':18} {seconds:5.1f}s  "
                          f"{'stops the run, and does not count' if good else done.stderr[-1500:]}"))
    return results


def main():
    quick = "--quick" in sys.argv[1:]
    gate = GATE / "gates" / ("selftest-quick.json" if quick else "selftest.json")
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="gate-selfcheck-") as temporary:
        scratch = pathlib.Path(temporary)
        print(f"preparing the fake engines for {gate.name}", flush=True)
        with slots.hold(1):
            prepare.prepare(gate, SEED, scratch / "data", old_seed="programs of another commit")
        harness = Harness(scratch, gate)
        # Four runs side by side with one thread each, or one run at a time with four.
        side_by_side, jobs = (4, 1) if quick else (2, 2)
        with concurrent.futures.ThreadPoolExecutor(side_by_side) as pool:
            # The hanging engine only waits, so it may have more runs of its own side by side.
            # Only the hanging engine gets a short time limit: a real answer must never run into it on a busy machine.
            impatient = json.loads((GATE / "gates" / "selftest-quick.json").read_text())
            impatient["limits"]["engine_wall_s"] = 5
            small = scratch / "impatient.json"
            small.write_text(json.dumps(impatient))
            # First in the queue: its steps follow one another, so it is the longest chain.
            rules = pool.submit(bars_and_gates, Harness(scratch, GATE / "gates" / "selftest-tiny.json"), scratch, quick)
            waiting = [pool.submit(judged, harness, name, name, check, jobs=jobs)
                       for name, check in FAKES.items() if name != "hang" and not (quick and name in ONLY_FULL)]
            # The hanging engine costs the gate's time limit for every program, so it always gets the small gate.
            allowed = decisions_file(scratch / "impatient.md", f"new-gate: {impatient['id']} {bar_hash(small)} self-check")
            waiting.append(pool.submit(judged, Harness(scratch, small), "hang", "hang", check_hang, jobs=4,
                                       decisions=allowed))
            # A broken judge needs no engine: the planted faults have to notice it by themselves.
            waiting += [pool.submit(judged, harness, f"broken:{name}", "refuse", check, script=name, jobs=jobs,
                                    gate=GATE / "gates" / "selftest-tiny.json") for name, check in BROKEN.items()
                        if not quick or name in QUICK_BROKEN]
            results = []
            for future in concurrent.futures.as_completed(waiting):
                results.append(future.result())
                print(results[-1][1], flush=True)
            for result in rules.result():
                results.append(result)
                print(result[1], flush=True)
    wrong = sum(not good for good, _ in results)
    print(f"{len(results) - wrong} of {len(results)} judged as expected, in {time.monotonic() - started:.0f}s")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
