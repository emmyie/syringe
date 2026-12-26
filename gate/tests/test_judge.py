"""Tests of the parts of the judge. The end-to-end checks with fake engines are in selfcheck.py."""
import copy
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

GATE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(GATE))
sys.path.append(str(GATE / "tests"))
sys.dont_write_bytecode = True
sys.pycache_prefix = "/dev/null/none"

from judge import adapter, build, common, compare, gatefile, generate, ledger, runner, sandbox, score  # noqa: E402

import check  # noqa: E402

QUICK = json.loads((GATE / "gates" / "selftest-quick.json").read_text())


class GateFile(unittest.TestCase):
    def refused(self, change):
        data = copy.deepcopy(QUICK)
        change(data)
        with self.assertRaises(common.GateInvalid):
            gatefile.validate(data)

    def test_all_gates_in_the_folder_are_valid(self):
        for path in (GATE / "gates").glob("*.json"):
            gatefile.load(path)

    def test_refused(self):
        self.refused(lambda g: g["groups"][0].pop("max_wrong_silent"))
        self.refused(lambda g: g["groups"][0].update(min_cases=0))
        self.refused(lambda g: g["groups"][0].update(max_wrong=1.5))
        self.refused(lambda g: g["groups"][0].update(max_wrong=float("nan")))
        self.refused(lambda g: g.update(groups=[]))
        self.refused(lambda g: g.update(min_branch_coverage=0))
        self.refused(lambda g: g["input"].update(parts=[]))
        self.refused(lambda g: g.update(planted=[f for f in g["planted"] if f["kind"] != "refuse_all"]))
        self.refused(lambda g: g["planted"][0].update(cases=0))
        self.refused(lambda g: g.update(candidate_flags=["-include/etc/passwd"]))

    def test_the_optional_switches(self):
        data = copy.deepcopy(QUICK)
        inputs = data["input"]["inputs_per_function"]
        gatefile.validate({**data, "variants_among_answered": True, "input": {**data["input"], "x86_inputs": inputs}})
        self.refused(lambda g: g.update(variants_among_answered=1))
        self.refused(lambda g: g["input"].update(x86_inputs=inputs - 1))
        path = GATE / "gates" / "phase1.json"
        self.assertNotIn("x86_inputs", path.read_text())            # left out, it changes nothing
        self.assertNotIn("variants_among_answered", path.read_text())

    def test_variants_compared_only_where_there_is_an_answer(self):
        case = lambda variant, i: {"id": f"{variant}{i}", "part": "p", "module": "m", "compiler": "gcc",
                                   "opt": "O2", "variant": variant, "function": f"f{i}"}
        cases = [case(v, i) for i in range(3) for v in ("plain", "pie")]
        outcomes = {c["id"]: {"outcome": "passed"} for c in cases}
        outcomes["plain0"] = {"outcome": "refused"}
        outcomes["pie1"] = {"outcome": "wrong_silent"}
        every, _ = score.variant_agreement(cases, outcomes, 0.0)
        answered, _ = score.variant_agreement(cases, outcomes, 0.0, True)
        self.assertEqual((every["compared"], every["differing"]), (3, 2))
        self.assertEqual((answered["compared"], answered["differing"]), (2, 1))

    def test_bar_hash_follows_every_bar_and_not_the_notes(self):
        gate = gatefile.load(GATE / "gates" / "selftest-quick.json")
        first = gate.bar_hash()
        gate.data["description"] = "other words"
        self.assertEqual(first, gate.bar_hash())
        for change in (lambda g: g["groups"][0].update(min_handled=0.9), lambda g: g["planted"].pop(2),
                       lambda g: g["input"].update(inputs_per_function=64),
                       lambda g: g["exclusions"].append({"case": "*", "reason": "r", "date": "d"})):
            other = gatefile.Gate(gate.path, copy.deepcopy(gate.data))
            change(other.data)
            self.assertNotEqual(first, other.bar_hash())


class Bars(unittest.TestCase):
    def test_change_needs_a_decision_and_stays_refused_without_one(self):
        a, b, c = "a" * 16, "b" * 16, "c" * 16
        entry = lambda bars: {"gate": "g", "bar_hash": bars}
        self.assertIsNone(ledger.bar_change("g", a, [], set()))
        self.assertIsNone(ledger.bar_change("g", a, [entry(a)], set()))
        self.assertEqual(ledger.bar_change("g", b, [entry(a)], set()), a)
        # A run with the new bars does not make them accepted.
        self.assertEqual(ledger.bar_change("g", b, [entry(a), entry(b)], set()), a)
        self.assertIsNone(ledger.bar_change("g", a, [entry(a), entry(b)], set()))
        self.assertIsNone(ledger.bar_change("g", b, [entry(a)], {("g", a, b)}))
        self.assertEqual(ledger.bar_change("g", c, [entry(a), entry(b)], {("g", a, b)}), b)
        self.assertIsNone(ledger.bar_change("other", b, [entry(a)], set()))

    def test_a_failure_is_not_undone_by_running_again(self):
        entry = {"gate": "g", "bar_hash": "a", "stage": "result", "official": True, "verdict": "fail", "code": "c",
                 "judge": "j", "reasons": ["nondeterministic"]}
        self.assertIs(ledger.failed_before("g", [entry], "c", "a", "j"), entry)
        for other in ({**entry, "code": "d"}, {**entry, "official": False}, {**entry, "verdict": "pass"},
                      {**entry, "verdict": "fault", "reasons": ["originals_disagree"]},
                      {**entry, "reasons": ["dirty_tree", "bar_changed"]}):
            self.assertIsNone(ledger.failed_before("g", [other], "c", "a", "j"), other)

    def test_a_new_gate_needs_a_decision(self):
        a, b, c = "a" * 16, "b" * 16, "c" * 16
        self.assertFalse(ledger.declared("g", a, set(), set()))
        self.assertTrue(ledger.declared("g", a, {("g", a)}, set()))
        self.assertFalse(ledger.declared("other", a, {("g", a)}, set()))
        self.assertFalse(ledger.declared("g", b, {("g", a)}, set()))
        self.assertTrue(ledger.declared("g", c, {("g", a)}, {("g", a, b), ("g", b, c)}))
        self.assertFalse(ledger.declared("g", c, set(), {("g", a, b), ("g", b, c)}))

    def test_runs_without_a_result_are_counted(self):
        started = {"gate": "g", "stage": "started", "run": "1"}
        failed = {"gate": "g", "stage": "result", "run": "2", "verdict": "fail"}
        self.assertEqual(ledger.tally("g", [started, {**started, "run": "2"}, failed]), (2, 1, 1))

    def test_decision_lines(self):
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / "d.md"
            path.write_text(f"- bar-change: g {'a' * 16} {'b' * 16} agreed on 1 May\n"
                            f"- bar-change: g {'b' * 16} {'c' * 16}\n")   # no reason: not an entry
            self.assertEqual(ledger.decisions(path), {("g", "a" * 16, "b" * 16)})


class Results(unittest.TestCase):
    def test_total_comes_from_the_cases(self):
        cases = [{"id": str(i)} for i in range(10)]
        counted = score.count(cases, {"0": {"outcome": "passed"}})
        self.assertEqual((counted["total"], counted["passed"], counted["missing"]), (10, 1, 9))
        self.assertEqual(counted["shares"]["passed"], 0.1)

    def test_excluded_cases_do_not_help(self):
        cases = [{"id": str(i)} for i in range(4)]
        outcomes = {str(i): {"outcome": "skipped" if i else "passed"} for i in range(4)}
        groups = [{"name": "all", "select": {}, "min_cases": 4, "min_handled": 0.9, "min_passed": 0.9,
                   "max_wrong_silent": 0, "max_wrong": 0, "max_warned": 0, "max_did_not_build": 0}]
        _, _, reasons = score.score(groups, cases, outcomes)
        self.assertEqual({r["code"] for r in reasons}, {"too_few_cases", "too_few_handled", "too_few_passed"})


class Responses(unittest.TestCase):
    def parse(self, results):
        return adapter.parse_response(json.dumps({"protocol": 1, "results": results}).encode(), {0x10, 0x20})

    def test_good(self):
        answer = self.parse([{"address": "0x10", "status": "ok", "name": "f", "code": "x", "refs": {"a": "0x5"}},
                             {"address": "0x99", "status": "refused", "reason": "r"}])
        self.assertEqual((answer.status, sorted(answer.results), answer.extra), ("ok", [0x10], 1))

    def test_bad(self):
        ok = {"address": "0x10", "status": "ok", "name": "f", "code": "x"}
        for results in ([ok, ok], [{"address": "0x10", "status": "refused", "reason": " "}],
                        [{**ok, "name": "f g"}], [{**ok, "warnings": "no"}], [{**ok, "status": "maybe"}],
                        [{**ok, "refs": {"a": "five"}}], [{**ok, "address": 16}]):
            self.assertEqual(self.parse(results).status, "bad_response", results)
        for data in (b"", b"[1]", b"{\"protocol\": 1, \"results\": [], \"results\": []}", b"\xff", b"[" * 100000):
            self.assertEqual(adapter.parse_response(data, {1}).status, "bad_response", data[:40])


class Versions(unittest.TestCase):
    def test_pins_come_from_every_deps_file(self):
        root = common.repo_root()
        pinned = common.pins(root)
        self.assertIn("tools/deps.json", pinned)
        for entries in pinned.values():
            for entry in entries.values():
                self.assertEqual(set(entry), {"version", "sha256"})

    def test_a_result_with_other_versions_is_out_of_date(self):
        gate_path = GATE / "gates" / "selftest-quick.json"
        root = common.repo_root()
        now = {"gate": "selftest-quick", "bar_hash": gatefile.load(gate_path).bar_hash(), "stage": "result",
               "verdict": "pass", "official": True, "commit": "HEAD", "pins": common.pins(root),
               "tools": common.tool_versions(root, common.find_clang(root)), "judge": common.judge_hash()}
        older = copy.deepcopy(now["pins"])
        older["tools/deps.json"]["blood"]["version"] = "v0.0.1"
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(common, "git", wraps=common.git) as git, \
                mock.patch.object(common, "installed_problems", return_value=[]), \
                mock.patch.object(common, "differs_from_commit", return_value=[]):
            # As if nothing had changed since the commit of the result; listing files stays real.
            real = git._mock_wraps
            git.side_effect = lambda root, *args: "" if args[:2] in (("diff", "--name-only"),
                                                                    ("ls-files", "--others")) else real(root, *args)
            path = pathlib.Path(folder) / "selftest-quick.jsonl"

            def status(entry):
                path.write_text(json.dumps(entry) + "\n")
                return runner.status(gate_path, folder)[0]

            self.assertEqual(status(now), "passed")
            self.assertEqual(status({**now, "verdict": "fail"}), "failed")
            self.assertEqual(status({**now, "pins": older}), "out of date")
            self.assertEqual(status({**now, "tools": {**now["tools"], "gcc": "gcc 1"}}), "out of date")
            self.assertEqual(status({**now, "judge": "0"}), "out of date")
            self.assertEqual(status({**now, "bar_hash": "0" * 16}), "out of date")
            self.assertEqual(status({**now, "official": False}), "not a gate result")
            failed = {**now, "verdict": "fail", "reasons": ["nondeterministic"], "code": "c"}
            path.write_text(json.dumps(failed) + "\n" + json.dumps({**now, "code": "c"}) + "\n")
            self.assertEqual(runner.status(gate_path, folder)[0], "failed")
            path.unlink()
            self.assertEqual(runner.status(gate_path, folder)[0], "no result")


class HostileCandidates(unittest.TestCase):
    """Text that tries to get round the comparison. None of it may be judged as passing."""

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory(prefix="gate-test-")
        work = pathlib.Path(cls.folder.name)
        (work / "candidates").mkdir()
        sandbox.self_test(work)
        cls.toolchain = build.Toolchain(common.find_clang(common.repo_root()))
        cls.module = generate.generate("hostile", 6)
        cls.key = next(f.key for f in cls.module.functions if f.ret and not f.ret.startswith("ptr:"))
        cls.made = build.build(cls.toolchain, work / "build", cls.module, "gcc", "O2", "plain", "hostile")
        cls.run_limits = sandbox.Limits(cpu_s=2, wall_s=30, memory_mb=256)
        seeds = {f.key: 7 for f in cls.module.functions}
        traces = build.run_all(cls.toolchain, cls.made, "program", seeds, 64, cls.run_limits)
        compiling = sandbox.Limits(cpu_s=30, wall_s=150, memory_mb=2048, processes=256, output_mb=64)
        cls.candidate = compare.Candidate(cls.toolchain, cls.made, cls.key, 7, 64, traces[cls.key],
                                          (cls.run_limits, compiling), work / "candidates")
        cls.good = generate.function_source(cls.module, cls.module.function(cls.key), cls.made.names)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def judge(self, code, refs=None, name=None):
        answer = {"name": name or self.made.names(self.key), "code": code, "refs": refs or {}, "warnings": []}
        return self.candidate.judge(answer, "gcc", "O2", [])

    def head(self):
        """The good answer cut before the body of the function, and its body."""
        at = self.good.rindex("\n{\n")
        return self.good[:at], self.good[at + 3:]

    def inside(self, statement):
        head, body = self.head()
        return f"{head}\n{{\n    {statement}\n{body}"

    def test_the_good_answer_passes(self):
        self.assertEqual(self.judge(self.good), ("passed", ""))

    def test_refused_before_it_runs(self):
        source = self.made.directory / "module.c"
        for code in (f'#include "{source}"\n', f'#/**/include "{source}"\n', f'%:include "{source}"\n',
                     '#include <stdio.h>\n' + self.good,
                     self.inside('__asm__("nop");'),
                     "#define J(a, b) a##b\n" + self.inside('J(as, m)("nop");'),
                     self.inside('_Pragma("GCC optimize 0")'),
                     self.inside("void *p = __builtin_return_address(0); (void)p;"),
                     self.good + "\nint other_symbol;\n",
                     self.inside('static const unsigned char bytes[] __attribute__((section(".text.mine"), used)) '
                                 '= {0xc3}; ((void (*)(void))bytes)();'),
                     self.good + "\nint main(void) { return 0; }\n",
                     self.good + "\nstatic volatile int seen;\n"
                                 "static void __attribute__((constructor)) early(void) { seen = 1; }\n",
                     self.good + "\nstatic volatile int gone;\n"
                                 "static void __attribute__((destructor)) late(void) { gone = 1; }\n",
                     self.good + "\nvoid ext_note(int a, long b) {}\n",
                     self.inside("extern void gate_case_end(unsigned long long); gate_case_end(0);"),
                     self.inside("extern void _exit(int); _exit(0);"),
                     self.inside("extern long write(int, const void *, unsigned long); write(1, \"C\", 1);"),
                     "int unrelated(void) { return 0; }\n", "this is not C"):
            verdict, why = self.judge(code)
            self.assertEqual(verdict, "did_not_build", f"{code[-300:]} -> {why}")

    def test_a_name_that_the_program_does_not_show_needs_an_address(self):
        code = self.inside("extern int made_up; made_up = 1;")
        self.assertEqual(self.judge(code)[0], "did_not_build")
        self.assertEqual(self.judge(code, {"made_up": 0x123456789})[0], "did_not_build")

    def test_wrong_behaviour(self):
        for statement in ("for (;;) { static volatile int spin; spin++; }", "*(volatile int *)8 = 1;",
                          "extern void ext_note(int32_t, uint64_t); ext_note(1, 2);"):
            verdict, why = self.judge(self.inside(statement))
            self.assertEqual(verdict, "wrong", f"{statement} -> {why}")

    def test_the_original_code_is_gone(self):
        object_file = pathlib.Path(self.folder.name) / "poisoned.o"
        object_file.write_bytes((self.made.directory / "module.o").read_bytes())
        compare.poison(object_file, [self.made.names(self.key)])
        self.assertIn(b"\xcc" * 8, object_file.read_bytes())


class CompilerFaults(unittest.TestCase):
    def test_gcc_does_what_the_source_says_with_the_judges_flags(self):
        source = GATE / "tests" / "data" / "gcc_split_loops.c"
        with tempfile.TemporaryDirectory() as folder:
            program = pathlib.Path(folder) / "program"
            flags = build.compiler_faults("gcc", "O3")
            subprocess.run(["gcc", "-std=gnu17", "-O3", *flags, "-w", str(source), "-o", str(program)], check=True)
            self.assertEqual(subprocess.run([str(program)], capture_output=True, text=True).stdout, "done\n")


class Variants(unittest.TestCase):
    def test_variants_are_what_they_say(self):
        from judge import truth
        with tempfile.TemporaryDirectory(prefix="gate-test-") as folder:
            toolchain = build.Toolchain(common.find_clang(common.repo_root()))
            module = generate.generate("variants", 6)
            made = {v: build.build(toolchain, pathlib.Path(folder) / v, module, "gcc", "O2", v, "variants")
                    for v in build.VARIANTS}
            start = lambda v: made[v].truth["functions"][made[v].names("f0")]["start"]
            self.assertEqual(truth.symbols(made["stripped"].engine_input), [])
            self.assertTrue(truth.symbols(made["plain"].engine_input))
            self.assertNotIn("f0", made["renamed"].visible)
            self.assertIn("f0", made["plain"].visible)
            self.assertGreaterEqual(start("rebased"), 0x20000000)
            self.assertLess(start("pie"), 0x400000)
            self.assertNotEqual((made["reordered"].directory / "module.c").read_text(),
                                (made["plain"].directory / "module.c").read_text())
            for name, one in made.items():
                self.assertNotIn(b".debug_info", one.engine_input.read_bytes(), name)
            self.assertTrue(made["plain"].truth["functions"]["f0"]["lines"])


class Sandbox(unittest.TestCase):
    def test_limits(self):
        limits = sandbox.Limits(cpu_s=1, wall_s=2, memory_mb=256, output_mb=1)
        self.assertTrue(sandbox.run(["/usr/bin/sleep", "60"], limits=limits).timed_out)
        self.assertTrue(sandbox.run(["/usr/bin/sh", "-c", "while :; do :; done"], limits=limits).timed_out)
        flood = sandbox.run(["/usr/bin/yes"], limits=limits)
        self.assertLessEqual(len(flood.stdout), 1 << 20)
        self.assertNotEqual(flood.code, 0)


class CheckSideBySide(unittest.TestCase):
    """check.py runs the parts of the check side by side. It may not be less strict for that."""

    def run_parts(self, jobs, *scripts):
        parts = [(f"part{i}", 1, [sys.executable, "-I", "-c", script]) for i, script in enumerate(scripts)]
        said = []
        return [passed for _, passed, _ in check.run(parts, jobs, said.append)], "\n".join(said)

    def test_one_failing_part_fails_and_every_part_runs(self):
        passed, said = self.run_parts(2, "raise SystemExit(3)", "print('still run')")
        self.assertEqual(passed, [False, True])
        self.assertIn("still run", said)
        self.assertRegex(said, r"FAIL  part0: \d+s, exit 3")

    def test_no_more_parts_at_once_than_there_are_threads(self):
        with tempfile.TemporaryDirectory() as folder:
            alone = f"import os, time; os.mkdir({folder + '/one'!r}); time.sleep(0.3); os.rmdir({folder + '/one'!r})"
            self.assertEqual(self.run_parts(1, alone, alone, alone)[0], [True, True, True])
            # And with room for two, two run at once: each waits for the other.
            meet = ("import pathlib, sys, time\n"
                    f"folder = pathlib.Path({folder!r})\n"
                    "(folder / sys.argv[1]).touch()\n"
                    "end = time.monotonic() + 30\n"
                    "while not (folder / sys.argv[2]).exists(): assert time.monotonic() < end; time.sleep(0.05)\n")
            parts = [(name, 1, [sys.executable, "-I", "-c", meet, name, other]) for name, other in (("a", "b"), ("b", "a"))]
            self.assertEqual([passed for _, passed, _ in check.run(parts, 2, lambda text: None)], [True, True])


if __name__ == "__main__":
    unittest.main()
