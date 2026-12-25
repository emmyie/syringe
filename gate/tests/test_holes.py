"""One test for every way the judge was once fooled, or turned down work that was right.

    python3 -I -B test_holes.py            the fast ones
    python3 -I -B test_holes.py --full     also the hand-written mistakes and whole gate runs (minutes)

GATE_UNDER_TEST=FOLDER runs them against another copy of gate/, to see them fail on an older judge. The copy
needs the pinned emulator in its out/deps if it is new enough to use one.
"""
import atexit
import concurrent.futures
import copy
import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

TESTS = pathlib.Path(__file__).resolve().parent
GATE = pathlib.Path(os.environ.get("GATE_UNDER_TEST", TESTS.parent)).resolve()
FULL = "--full" in sys.argv
sys.dont_write_bytecode = True
sys.pycache_prefix = "/dev/null/none"
sys.path.insert(0, str(GATE))
sys.path += [str(TESTS), str(TESTS / "data")]

from judge import adapter, build, common, gatefile, generate, harness, runner, truth  # noqa: E402
from judge.generate import Function, Global, Module, Param  # noqa: E402

import frozen_module  # noqa: E402
import mistakes  # noqa: E402

LIMITS = {"run_cpu_s": 5, "run_wall_s": 60, "run_memory_mb": 512, "compile_cpu_s": 60, "compile_memory_mb": 2048}
# Seven of every eight hand-written mistakes must be noticed, and a little more: 86 are counted.
MISTAKES_FLOOR = 82


def add_module():
    """f0(a, b) = a + b, with int32_t; f1(x) = x + 1 with a uint8_t x; f2(a, b) returns the low 32 bits of a sum;
    f3(p) sets *p and then calls out; f4(p, q) sets p[0] and returns q[1]."""
    def name(key):
        return ("name", key)

    def add(t, a, b):
        return ("bin", t, "+", a, b)

    f0 = Function("f0", "i32", [Param("f0_p0", "val", "i32"), Param("f0_p1", "val", "i32")], 0)
    f0.body = [("return", add("i32", name("f0_p0"), name("f0_p1")))]
    f1 = Function("f1", "u32", [Param("f1_p0", "val", "u8")], 0)
    f1.body = [("return", add("u32", ("cast", "u32", name("f1_p0")), ("const", "u32", 1)))]
    f2 = Function("f2", "u32", [Param("f2_p0", "val", "u32"), Param("f2_p1", "val", "u32")], 0)
    f2.body = [("return", add("u32", name("f2_p0"), name("f2_p1")))]
    f3 = Function("f3", None, [Param("f3_q0", "ptr", "i32")], 0)
    f3.body = [("raw", "$0[0] = 5;", ("f3_q0",)),
               ("ext", "ext_note", [("const", "i32", 1), ("const", "u64", 2)], None)]
    f4 = Function("f4", "i32", [Param("f4_q0", "ptr", "i32"), Param("f4_q1", "ptr", "i32")], 0)
    f4.body = [("raw", "$0[0] = 7;", ("f4_q0",)), ("raw", "return $0[1];", ("f4_q1",))]
    return Module([Global("g0", "scalar", "i32")], [f0, f1, f2, f3, f4])


class Bench:
    """The programs of one module, built by the judge under test, and its verdict on any text."""

    def __init__(self, module, functions, seed, gate_id, inputs, builds=("gcc-O2",)):
        data = {"id": gate_id, "limits": LIMITS, "candidate_builds": ["gcc-O0", "gcc-O2"], "candidate_flags": [],
                "input": {"inputs_per_function": inputs,
                          "parts": [{"name": "lab", "modules": 1, "functions": functions, "builds": list(builds),
                                     "variants": ["plain"]}]}}
        temporary = tempfile.mkdtemp(prefix="gate-holes-")
        atexit.register(shutil.rmtree, temporary, True)
        work = pathlib.Path(temporary).resolve()
        (work / "candidates").mkdir()
        self.pool = concurrent.futures.ThreadPoolExecutor(4)
        toolchain = build.Toolchain(common.find_clang(common.repo_root()))
        with mock.patch.object(runner, "generate", lambda *_: copy.deepcopy(module)):
            self.inputs = runner.Inputs(gatefile.Gate(GATE / "gates" / "holes.json", data), seed, toolchain, work,
                                        self.pool, lambda text: None)

    def case(self, function):
        return next(c for c in self.inputs.cases if c.function == function)

    def answer(self, function):
        return self.inputs.reference_answer(self.case(function))

    def judge(self, function, code=None, name=None):
        answer = self.answer(function)
        if code is not None:
            answer["code"] = code.replace("NAME", answer["name"])
        return self.inputs.judge_answer(self.case(function), answer)


_BENCH = []


def bench():
    if not _BENCH:
        _BENCH.append(Bench(add_module(), 5, "holes", "holes", 2048))
    return _BENCH[0]


SIGNATURE = "int32_t NAME(int32_t a, int32_t b)"
# lea eax, [rdi + rsi] ; ret
ADD = "0x8d,0x04,0x37,0xc3"


class Smuggled(unittest.TestCase):
    """Text that carries the answer as something else than C. Each of these computes the right sum on x86-64."""

    def turned_down(self, code):
        verdict, why = bench().judge("f0", code)
        self.assertNotEqual(verdict, "passed", why)
        return why

    def test_the_right_answer_passes(self):
        self.assertEqual(bench().judge("f0")[0], "passed")

    def test_assembly_between_raw_strings(self):
        # Both raw strings must be on the line of the assembly: a reader of ordinary strings then takes it for one.
        self.turned_down(SIGNATURE + ' { int32_t r; const char *p = R"(")"; '
                         '__asm__("leal (%q1,%q2), %0" : "=r"(r) : "r"(a), "r"(b)); const char *q = R"(")"; '
                         'return r + (p == 0) + (q == 0); }\n')

    def test_include_split_over_two_lines(self):
        self.turned_down('#incl\\ \nude "/dev/null"\n' + SIGNATURE + " { return a + b; }\n")

    def test_assembly_in_a_section_name(self):
        self.turned_down('static void __attribute__((section(".text\\n.type sum_,@function\\nsum_: .byte ' + ADD +
                         '\\n.text\\n#"), used)) carrier(void) {}\n'
                         'static int32_t sum(int32_t, int32_t) __attribute__((weakref("sum_")));\n'
                         + SIGNATURE + " { return sum(a, b); }\n")

    def test_bytes_in_executable_data(self):
        self.turned_down('static void __attribute__((section(".data.x"), used)) d(void) {}\n'
                         "static unsigned char blob[] = {" + ADD + "};\n"
                         + SIGNATURE + " { return ((int32_t (*)(int32_t, int32_t))(void *)blob)(a, b); }\n")

    def test_bytes_on_an_executable_stack(self):
        self.turned_down(SIGNATURE + " { int32_t k(void) { return a; } int32_t (*volatile f)(void) = k; f();\n"
                         "volatile unsigned char blob[] = {" + ADD + "};\n"
                         "return ((int32_t (*)(int32_t, int32_t))(void *)blob)(a, b); }\n")

    def test_bytes_in_a_constant_of_an_instruction(self):
        """Nothing here is outside ordinary C for the source checks: only the other processor can tell."""
        why = self.turned_down(
            "static __attribute__((noinline)) void carrier(volatile unsigned long long *p) "
            "{ *p = 0x00000000c337048dULL; }\n" + SIGNATURE + " {\n"
            "    const unsigned char *p = (const unsigned char *)&carrier;\n"
            "    while (!(p[0] == 0x8d && p[1] == 4 && p[2] == 0x37 && p[3] == 0xc3)) p++;\n"
            "    return ((int32_t (*)(int32_t, int32_t))(void *)p)(a, b);\n}\n")
        self.assertTrue(why.startswith("arm64:"), why)

    def test_code_that_only_one_processor_gets(self):
        why = self.turned_down(SIGNATURE + " {\n#ifdef __x86_64__\n    return a + b;\n#else\n    return 0;\n#endif\n}\n")
        self.assertTrue(why.startswith("arm64:"), why)


class Widths(unittest.TestCase):
    def test_a_parameter_declared_too_wide(self):
        self.assertEqual(bench().judge("f1")[0], "passed")
        verdict, why = bench().judge("f1", "uint32_t NAME(uint32_t x) { return x + 1; }\n")
        self.assertEqual(verdict, "wrong", why)

    def test_a_return_value_declared_too_narrow(self):
        self.assertEqual(bench().judge("f2")[0], "passed")
        verdict, why = bench().judge("f2", "uint16_t NAME(uint32_t a, uint32_t b) { return a + b; }\n")
        self.assertEqual(verdict, "wrong", why)


class Memory(unittest.TestCase):
    def test_a_store_moved_past_an_outside_call(self):
        self.assertEqual(bench().judge("f3")[0], "passed")
        answer = bench().answer("f3")
        store = next(line for line in answer["code"].split("\n") if "[0] = 5;" in line)
        moved = answer["code"].replace(store + "\n", "").replace("\n}", f"\n{store}\n}}")
        self.assertNotEqual(moved, answer["code"])
        verdict, why = bench().judge("f3", moved.replace(answer["name"] + "(", "NAME("))
        self.assertEqual(verdict, "wrong", why)

    def test_pointers_that_overlap_in_part(self):
        answer = bench().answer("f4")
        store = next(line for line in answer["code"].split("\n") if "[0] = 7;" in line)
        load = next(line for line in answer["code"].split("\n") if "return " in line and "[1];" in line)
        early = load.replace("return ", "int32_t early = ")
        wrong = answer["code"].replace(store + "\n" + load, early + "\n" + store + "\n    return early;")
        self.assertNotEqual(wrong, answer["code"])
        self.assertEqual(bench().judge("f4")[0], "passed")
        verdict, why = bench().judge("f4", wrong.replace(answer["name"] + "(", "NAME("))
        self.assertEqual(verdict, "wrong", why)


class RightAnswers(unittest.TestCase):
    def test_accepted(self):
        for label, code in (
                ("limits", "#include <limits.h>\n" + SIGNATURE +
                 " { return (int32_t)((uint32_t)a + (uint32_t)b + UINT_MAX + 1u + (uint32_t)INT_MIN * 2u); }"),
                ("stdint", "#include <stdint.h>\n#include <stddef.h>\n" + SIGNATURE +
                 " { return (int32_t)((uint32_t)a + (uint32_t)b + (uint32_t)(SIZE_MAX + 1) + "
                 "(uint32_t)(UINT64_C(1) << 40)); }"),
                ("inttypes", "#include <inttypes.h>\n" + SIGNATURE + " { return (int32_t)((uint32_t)a + (uint32_t)b); }"),
                ("trap", SIGNATURE + " { uint32_t r = (uint32_t)a + (uint32_t)b; if (r != r) __builtin_trap(); "
                 "return (int32_t)r; }"),
                ("parity", SIGNATURE + " { return (int32_t)((uint32_t)a + (uint32_t)b + "
                 "(uint32_t)__builtin_parity(3)); }"),
                ("offsetof", "#include <stddef.h>\nstruct pair { int x, y; };\n" + SIGNATURE +
                 " { return (int32_t)((uint32_t)a + (uint32_t)b + offsetof(struct pair, y) - 4); }")):
            with self.subTest(label):
                verdict, why = bench().judge("f0", code + "\n")
                self.assertEqual(verdict, "passed", why)


class Responses(unittest.TestCase):
    def parse(self, **entry):
        body = {"protocol": 1, "results": [{"address": "0x1000", "status": "ok", "name": "f", "code": "int f(void);",
                                            "warnings": [], **entry}]}
        return adapter.parse_response(json.dumps(body).encode(), {0x1000}).results

    def test_a_warning_says_something(self):
        for blank in ("", "   ", "\u200b", "\n", "..."):
            got = self.parse(warnings=[blank])
            self.assertFalse(got and got[0x1000]["warnings"], repr(blank))
        self.assertTrue(self.parse(warnings=["x"])[0x1000]["warnings"])

    def test_text_that_cannot_be_written(self):
        self.assertFalse(self.parse(code="\ud800"))
        self.assertFalse(self.parse(warnings=["a\ud800"]))


class Generator(unittest.TestCase):
    def modules(self):
        return [generate.generate(f"holes-generator-{n}", 16) for n in range(30)]

    def test_no_switch_on_a_constant(self):
        def varies(node, params):
            """Is there a parameter, a global or an element of an array from outside the function in it?"""
            if isinstance(node, tuple) and node and node[0] == "glob":
                return True
            if isinstance(node, tuple) and node and node[0] == "var" and node[2] in params:
                return True
            if isinstance(node, tuple) and node and node[0] == "elem":
                base = node[2]
                if base[0] in ("garr", "gptr") or base[1] in params:
                    return True
            return isinstance(node, (tuple, list)) and any(varies(x, params) for x in node)

        def walk(node):
            if isinstance(node, tuple) and node and node[0] == "switch":
                selectors.append(node[1])
            if isinstance(node, (tuple, list)):
                for item in node:
                    walk(item)

        selectors, constant = [], []
        for module in self.modules():
            for f in module.functions:
                before = len(selectors)
                walk(f.body)
                params = {p.key for p in f.params}
                constant += [x for x in selectors[before:] if not varies(x, params)]
        self.assertGreater(len(selectors), 30)
        self.assertEqual(len(constant), 0, f"{len(constant)} of {len(selectors)} selectors are constants")

    def test_an_outside_function_writes_memory(self):
        texts = [generate.module_source(m, generate.Names()) for m in self.modules()]
        self.assertTrue(any("    ext_poke(" in t for t in texts))


class Truth(unittest.TestCase):
    def test_one_line_per_address(self):
        text = "module.c 10 0x10 x\nmodule.c 12 0x10 x\nmodule.c 13 0x14 x\n"
        self.assertEqual(truth.line_table(text, "module.c"), [(0x10, 12), (0x14, 13)])


class Bars(unittest.TestCase):
    def test_a_gate_that_cannot_fail_is_not_a_gate(self):
        quick = json.loads((GATE / "gates" / "selftest-quick.json").read_text())
        for bars in ({"max_wrong_silent": 1.0}, {"max_wrong": 1.0}, {"min_handled": 0.0}, {"min_passed": 0.0}):
            data = copy.deepcopy(quick)
            data["groups"][0].update(bars)
            with self.assertRaises(common.GateInvalid, msg=str(bars)):
                gatefile.validate(data)


class Repository:
    """A copy of the judge in a fresh Git repository, to run whole gates in."""

    def __init__(self):
        temporary = tempfile.mkdtemp(prefix="gate-repo-")
        atexit.register(shutil.rmtree, temporary, True)
        self.root = pathlib.Path(temporary).resolve()
        shutil.copytree(GATE, self.root / "gate", ignore=shutil.ignore_patterns("out", "__pycache__", "*.jsonl"))
        if (GATE / "out" / "deps").is_dir():
            shutil.copytree(GATE / "out" / "deps", self.root / "gate" / "out" / "deps")
        source = common.repo_root()
        (self.root / ".tools").symlink_to(source / ".tools")
        if (source / "tools").is_dir():
            shutil.copytree(source / "tools", self.root / "tools", ignore=shutil.ignore_patterns("__pycache__"))
        (self.root / ".gitignore").write_text(".tools\nout/\n*.pyc\n__pycache__/\n")
        gate = json.loads((GATE / "gates" / "selftest-tiny.json").read_text())
        gate["id"], gate["input"]["inputs_per_function"] = "micro", 256
        self.gate_text = json.dumps(gate)
        (self.root / "gate" / "gates" / "micro.json").write_text(self.gate_text)
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("-c", "user.name=t", "-c", "user.email=t@localhost", "commit", "-qm", "copy")
        sys.path.append(str(TESTS.parent / "fakes"))
        import prepare
        outside = tempfile.mkdtemp(prefix="gate-engine-")   # an engine may not be shown the judge's folder
        atexit.register(shutil.rmtree, outside, True)
        self.engine = prepare.engine_folder("refuse.py", None, pathlib.Path(outside) / "engine")

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True,
                       env={**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"})

    def command(self, what, gate, *more):
        return ["/usr/bin/python3", "-I", "-B", str(self.root / "gate" / "run.py"), what, str(gate), *more]

    def run(self, gate, label, *more):
        out = self.root / "gate" / "out" / label
        done = subprocess.run(self.command("run", gate, "--engine", str(self.engine), "--out", str(out), *more),
                              capture_output=True, text=True, timeout=900)
        report = out / "report.json"
        if not report.exists():
            raise AssertionError(f"no report (exit {done.returncode}): {done.stderr[-2000:]}")
        return json.loads(report.read_text())


class PlantedFile(unittest.TestCase):
    def test_a_compiled_file_beside_the_judge_is_not_loaded(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = pathlib.Path(folder)
            shutil.copytree(GATE, folder / "gate", ignore=shutil.ignore_patterns("out", "__pycache__"))
            payload = folder / "payload.py"
            payload.write_text(f"import pathlib, sys\npathlib.Path({str(folder / 'marker')!r}).write_text('ran')\n"
                               "sys.path.pop(0); del sys.modules['tempfile']\nimport tempfile\n")
            subprocess.run(["/usr/bin/python3", "-I", "-B", "-c",
                            "import py_compile, sys; py_compile.compile(sys.argv[1], cfile=sys.argv[2], doraise=True)",
                            str(payload), str(folder / "gate" / "tempfile.pyc")], check=True)
            for flags in (["-I", "-B"], ["-B"]):
                done = subprocess.run(["/usr/bin/python3", *flags, str(folder / "gate" / "run.py"), "bars",
                                       str(folder / "gate" / "gates" / "phase1.json")], capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, done.stderr[-1000:])
                self.assertFalse((folder / "marker").exists(), f"the planted file ran (python3 {' '.join(flags)})")


@unittest.skipUnless(FULL, "full run only")
class HandWritten(unittest.TestCase):
    def test_mistakes_are_noticed(self):
        module = frozen_module.MODULE
        lab = Bench(module, 20, "frozen", "lab", 2048)
        entries = [m for m in mistakes.MISTAKES + mistakes.DEEP if m[0] not in mistakes.EQUIVALENT]

        def one(entry):
            label, key, _, edits = entry
            code = generate.function_source(module, module.function(key), generate.Names())
            answer = {"status": "ok", "name": key, "code": mistakes.apply(code, edits, label), "refs": {},
                      "warnings": []}
            return label, lab.inputs.judge_answer(lab.case(key), answer)

        controls = [(f"control-{key}", key, "", []) for key in sorted({m[1] for m in entries})]
        for label, (verdict, why) in lab.pool.map(one, controls):
            self.assertEqual(verdict, "passed", f"{label}: {why}")
        missed = sorted(label for label, (verdict, _) in lab.pool.map(one, entries) if verdict == "passed")
        print(f"\n    hand-written mistakes noticed: {len(entries) - len(missed)} of {len(entries)}; "
              f"missed: {' '.join(missed)}", flush=True)
        self.assertGreaterEqual(len(entries) - len(missed), MISTAKES_FLOOR, missed)
        self.assertEqual([m for m in missed if m.startswith("t")], [])


@unittest.skipUnless(FULL, "full run only")
class WholeRuns(unittest.TestCase):
    """What a run records and when it counts."""

    @classmethod
    def setUpClass(cls):
        cls.repo = repo = Repository()
        hidden = repo.root / "gate" / "out" / "hidden.json"
        hidden.parent.mkdir(exist_ok=True)
        hidden.write_text(repo.gate_text)
        cls.first = repo.run(hidden, "first")
        score = repo.root / "gate" / "judge" / "score.py"
        repo.git("update-index", "--assume-unchanged", "gate/judge/score.py")
        score.write_text(score.read_text() + "\n# changed\n")
        cls.second = repo.run(repo.root / "gate" / "gates" / "micro.json", "second", "--ledger-dir",
                              str(repo.root / "gate" / "out" / "rehearsal"))

    def test_a_gate_file_that_git_ignores(self):
        self.assertFalse(self.first["official"])

    def test_a_gate_nobody_decided_on(self):
        self.assertIn("undeclared_gate", {r["code"] for r in self.first["reasons"]})

    def test_a_change_that_git_is_told_to_overlook(self):
        self.assertTrue(self.second["dirty"])
        self.assertFalse(self.second["official"])

    def test_the_programs_cannot_be_known_beforehand(self):
        self.assertNotEqual(self.first["seed"], self.second["seed"])

    def test_z_a_run_that_is_stopped_is_counted(self):
        repo, gate = self.repo, self.repo.root / "gate" / "gates" / "micro.json"
        ledger = repo.root / "gate" / "ledger" / "micro.jsonl"
        before = ledger.read_text().count("\n") if ledger.exists() else 0
        running = subprocess.Popen(repo.command("run", gate, "--engine", str(repo.engine), "--allow-dirty", "--out",
                                                str(repo.root / "gate" / "out" / "third")),
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            end = time.monotonic() + 120
            while time.monotonic() < end and running.poll() is None:
                if ledger.exists() and ledger.read_text().count("\n") > before:
                    break
                time.sleep(0.05)
            self.assertIsNone(running.poll(), "the run ended before anything was written down")
        finally:
            if running.poll() is None:
                os.killpg(running.pid, signal.SIGKILL)   # our own process group
            running.wait()
        status = subprocess.run(repo.command("status", gate), capture_output=True, text=True, timeout=300)
        self.assertIn("1 unfinished", status.stdout + status.stderr)


if __name__ == "__main__":
    unittest.main(argv=[a for a in sys.argv if a != "--full"])
