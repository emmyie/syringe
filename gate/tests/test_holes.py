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
import re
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

from judge import adapter, build, common, compare, gatefile, generate, harness, runner, sandbox, truth  # noqa: E402
from judge.generate import Function, Global, Module, Param  # noqa: E402

import frozen_module  # noqa: E402
import frozen_modules2  # noqa: E402
import mistakes  # noqa: E402
import mistakes2  # noqa: E402

LIMITS = {"run_cpu_s": 5, "run_wall_s": 60, "run_memory_mb": 512, "compile_cpu_s": 60, "compile_memory_mb": 2048}
# Seven of every eight hand-written mistakes must be noticed, and a little more: 86 are counted.
MISTAKES_FLOOR = 82
SECOND_FLOOR = 84      # of 89
DEAD_CEILING = 0.10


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

    def case(self, function, spec=None):
        return next(c for c in self.inputs.cases if c.function == function and spec in (None, f"{c.compiler}-{c.opt}"))

    def answer(self, function, spec=None):
        return self.inputs.reference_answer(self.case(function, spec))

    def judge(self, function, code=None, spec=None):
        answer = self.answer(function, spec)
        if code is not None:
            answer["code"] = code.replace("NAME", answer["name"])
        return self.inputs.judge_answer(self.case(function, spec), answer)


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


def narrow_module():
    """Functions whose parameters or results are narrow, and two plain ones for the other direction."""
    functions = []
    for key, result, params, text in (
            ("f0", "i32", ("i8", "u16"), "return $0 + $1;"),
            ("f1", "u32", ("u8",), "return $0;"),
            ("f2", None, ("i16",), None),
            ("f3", "u8", ("i8", "i8"), "return (uint8_t)($0 + $1);"),
            ("f4", "i16", ("u16",), "return (int16_t)($0 >> 3);"),
            ("f5", "i32", ("u8", "i8"), "return $0 == 200 ? $1 : 7;"),
            ("f6", "i32", ("i16", "u8"), "return $0 < 0;"),
            ("f7", "i32", ("i32",), "return $0;")):
        named = [Param(f"{key}_p{i}", "val", t) for i, t in enumerate(params)]
        keys = tuple(p.key for p in named)
        body = [("raw", text, keys)] if text else []
        if key in ("f2", "f6"):     # a store of the low bits of a parameter into a global
            body.insert(0, ("assign", ("glob", "u16", "g0"), ("cast", "u16", ("name", keys[0]))))
        functions.append(Function(key, result, named, 0, body))
    return Module([Global("g0", "scalar", "u16")], functions)


# Types that hold every value of the narrow one, or that C converts it to as a register holds it. An answer with
# such a type means the same to every caller, so where the machine code is that of the original, it is right.
WIDER = {"i8": ("int16_t", "int", "unsigned", "long"), "u8": ("uint16_t", "int16_t", "int", "unsigned", "long"),
         "i16": ("int", "unsigned", "long"), "u16": ("int", "unsigned", "long"),
         "i32": (), "u32": (), None: ()}


class SameCode(unittest.TestCase):
    """Two sources that a compiler turns into the same bytes cannot be told apart in its program, so the judge
    must not prefer the one that happened to be written."""

    @classmethod
    def setUpClass(cls):
        cls.module = narrow_module()
        cls.specs = ("gcc-O2", "clang-O2")
        cls.lab = Bench(cls.module, len(cls.module.functions), "same", "holes", 1024, cls.specs)
        cls.toolchain = cls.lab.inputs.toolchain

    def widened(self, function, source, name):
        """(label, text) for every way of declaring one or all narrow things of a perfect answer wider."""
        f = self.module.function(function)
        changes = []
        for p in f.params:
            changes += [(f"{harness.ctype(p.type)} {p.key}", f"{new} {p.key}") for new in WIDER[p.type]]
        if f.ret is not None:
            changes += [(f"{harness.ctype(f.ret)} {name}(", f"{new} {name}(") for new in WIDER[f.ret]]
        everything = source
        for p in f.params:
            if WIDER[p.type]:
                everything = everything.replace(f"{harness.ctype(p.type)} {p.key}", f"int {p.key}")
        for old, new in changes:
            self.assertIn(old, source)
            yield f"{function}: {old} -> {new}", source.replace(old, new)
        yield f"{function}: all parameters int", everything

    def machine_code(self, compiler, texts):
        """The instructions and relocations of each text, compiled alone as an original would be."""
        with tempfile.TemporaryDirectory(prefix="gate-same-") as temporary:
            folder = pathlib.Path(temporary).resolve()
            lines = []
            for i, text in enumerate(texts):
                (folder / f"{i}.c").write_text(text)
                flags = ["-std=gnu17", "-O2", *build.compiler_faults(compiler, "O2"), "-fno-common", "-w", "-fno-pie"]
                lines.append(build.command(self.toolchain.cc[compiler], *flags, "-c", f"{i}.c", "-o", f"{i}.o"))
                lines.append(f"echo @{i}; objdump -dr --no-show-raw-insn {i}.o | tail -n +7")
            out = self.toolchain.must(folder, "\n".join(lines), "compiling variants").stdout.decode()
        return [part.partition("\n")[2] for part in out.split("@")[1:]]

    def test_widened_types_with_the_same_code_are_accepted(self):
        jobs = []
        for spec in self.specs:
            compiler = spec.split("-")[0]
            same = 0
            for f in self.module.functions:
                original = generate.function_source(self.module, f, generate.Names())
                variants = list(self.widened(f.key, original, f.key))
                codes = self.machine_code(compiler, [original] + [text for _, text in variants])
                self.assertIn("ret", codes[0])
                answer = self.lab.answer(f.key, spec)
                answered = dict(self.widened(f.key, answer["code"], answer["name"]))
                for (label, _), code in zip(variants, codes[1:]):
                    if code == codes[0]:
                        # The same change, to the answer that names things by their addresses.
                        jobs.append((spec, label, f.key, answered[label.replace(f" {f.key}(", f" {answer['name']}(")]))
                        same += 1
            # Without pairs of the same code this shows nothing.
            self.assertGreaterEqual(same, 25 if compiler == "clang" else 3, spec)

        def one(job):
            spec, label, function, text = job
            answer = {**self.lab.answer(function, spec), "code": text}
            return f"{spec} {label}", self.lab.inputs.judge_answer(self.lab.case(function, spec), answer)

        for label, (verdict, why) in self.lab.pool.map(one, jobs):
            with self.subTest(label):
                self.assertEqual(verdict, "passed", why)
        print(f"\n    widened types with the same code as the original: {len(jobs)} pairs", end=" ", flush=True)

    def test_the_same_code_can_still_be_another_function(self):
        """The other direction is not the same: Clang gives `return x;` the same bytes with an int8_t parameter as
        with an int, but a caller of the int8_t one would cut 300 to 44. Such a narrowing stays wrong."""
        answer = self.lab.answer("f7", "clang-O2")
        for label, old, new in (("parameter", "int32_t NAME(int32_t", "int32_t NAME(int8_t"),
                                ("signedness", "int32_t NAME(int32_t", "int32_t NAME(uint16_t"),
                                ("result", "int32_t NAME(", "uint8_t NAME(")):
            with self.subTest(label):
                old, new = (t.replace("NAME", answer["name"]) for t in (old, new))
                self.assertIn(old, answer["code"])
                verdict, why = self.lab.judge("f7", answer["code"].replace(old, new), "clang-O2")
                self.assertEqual(verdict, "wrong", why)


class OutsideResults(unittest.TestCase):
    """What the functions outside hand back must be able to be anything, or an answer can rely on what it never is."""

    @classmethod
    def setUpClass(cls):
        def asks(key, params, argument):
            body = [("ext", "ext_get", [argument], (("glob", "u32", "g0"), "u32"))]
            return Function(key, None, params, 0, body)

        functions = [asks("f0", [Param("f0_p0", "val", "u32")], ("name", "f0_p0")),
                     asks("f1", [], ("const", "u32", 7))]
        cls.lab = Bench(Module([Global("g0", "scalar", "u32")], functions), 2, "outside", "holes", 2048)

    def turned_down(self, function, old, new):
        answer = self.lab.answer(function)
        self.assertEqual(self.lab.judge(function)[0], "passed")
        changed = answer["code"].replace(old, new)
        self.assertNotEqual(changed, answer["code"])
        verdict, why = self.lab.judge(function, changed.replace(answer["name"] + "(", "NAME("))
        self.assertEqual(verdict, "wrong", why)

    def test_all_32_bits_of_a_result_take_part(self):
        line = next(line for line in self.lab.answer("f0")["code"].split("\n") if "f0_p0)" in line and "=" in line)
        self.turned_down("f0", line, line.replace(";", " & 0x7fffffffu;"))

    def test_the_same_question_does_not_always_get_the_same_answer(self):
        # What the judge of before handed back when asked for 7 first: the same for every input.
        def first_answer_about(argument):
            mask = (1 << 64) - 1
            x = (argument << 8) + 1
            x = ((x ^ (x >> 31)) * 0x7fb5d329728ea185) & mask
            x = ((x ^ (x >> 27)) * 0x81dadef4bc2dd44d) & mask
            return x >> 33

        line = next(line for line in self.lab.answer("f1")["code"].split("\n") if "=" in line and "7" in line)
        name = line.split("=")[0]
        self.turned_down("f1", line, f"{line}\n{name}= {first_answer_about(7)}u;")


class GuidedInputs(unittest.TestCase):
    def test_code_behind_several_comparisons_is_reached(self):
        """Four values in a row must be what the program compares them with: no drawn input does that."""
        named = [Param(f"f0_p{i}", "val", "i32") for i in range(4)]
        body = [("raw", "if ($0 == 123456789) if ($1 == 987654321) if ($2 == 55555) if ($3 == 7777777) return 1; "
                        "return 0;", tuple(p.key for p in named))]
        lab = Bench(Module([Global("g0", "scalar", "u32")], [Function("f0", "i32", named, 0, body)]), 1, "guided",
                    "holes", 2048)
        self.assertEqual(lab.judge("f0")[0], "passed")
        verdict, why = lab.judge("f0", "int32_t NAME(int32_t a, int32_t b, int32_t c, int32_t d) { return 0; }\n")
        self.assertEqual(verdict, "wrong", why)


    def test_a_function_that_does_much_for_every_input_does_not_stop_the_search(self):
        value = Param("f0_p0", "val", "u32")
        body = [("raw", "uint32_t x = $0; for (int i = 0; i < 100000; i++) { x = x * 31u + 1u; "
                        "if (x & 64u) x ^= x >> 7; else x += 3u; if (x & 512u) x ^= 5u; } return x;", (value.key,))]
        with mock.patch.dict(LIMITS, {"run_cpu_s": 2}):
            lab = Bench(Module([Global("g0", "scalar", "u32")], [Function("f0", "u32", [value], 0, body)]), 1,
                        "much-work", "holes", 2048)
            self.assertEqual(lab.judge("f0")[0], "passed")


def neighbours_module():
    """Three arrays and a scalar, and a function that works on one of the arrays."""
    arrays = [Global("g1", "array", "u16", 16), Global("g2", "array", "u16", 16), Global("g3", "array", "u32", 16)]
    f = Function("f0", "u32", [Param("f0_p0", "val", "u32")], 0)
    f.body = [("raw", "$0[$1 & 15u] += 3;", ("g1", "f0_p0")), ("raw", "return $0[($1 >> 4) & 15u];", ("g1", "f0_p0"))]
    return Module([Global("g0", "scalar", "i32"), *arrays], [f])


class NeighbourNames(unittest.TestCase):
    """An answer is linked with the original's globals. Through the name of one array an answer can reach the one
    beside it: out of bounds in C, and right only as long as both lie where the original had them."""

    BUILDS = ("gcc-O0", "gcc-O2", "clang-O0", "clang-O2")

    @classmethod
    def setUpClass(cls):
        cls.lab = Bench(neighbours_module(), 1, "neighbours", "holes", 1024, cls.BUILDS)

    def through(self, spec, other):
        """The right answer for one build, with g1 reached through another global at that build's distance."""
        made = self.lab.inputs.builds[self.lab.case("f0", spec).program]
        where = made.truth["globals"]
        answer = self.lab.answer("f0", spec)
        names = {address: name for name, address in answer["refs"].items()}
        element = "uint32_t" if other in ("g0", "g3") else "uint16_t"
        kind = f"{element} {names[where[other]['address']]}"
        kind += "" if other == "g0" else "[]"
        base = names[where[other]["address"]]
        base = f"&{base}" if other == "g0" else base
        offset = where["g1"]["address"] - where[other]["address"]
        return (f"extern {kind};\nuint32_t NAME(uint32_t a) {{ uint16_t *w = (uint16_t *)((uintptr_t){base} "
                f"+ ({offset})); w[a & 15u] += 3; return w[(a >> 4) & 15u]; }}\n")

    def test_the_right_answer_passes(self):
        for spec in self.BUILDS:
            with self.subTest(spec):
                verdict, why = self.lab.judge("f0", spec=spec)
                self.assertEqual(verdict, "passed", why)

    def test_an_array_is_not_where_it_was_as_seen_from_another(self):
        for spec in self.BUILDS:
            for other in ("g0", "g2", "g3"):
                with self.subTest(f"{spec} through {other}"):
                    verdict, why = self.lab.judge("f0", self.through(spec, other), spec)
                    self.assertEqual(verdict, "wrong", why)

    def test_no_distance_of_a_build_is_met_again_on_arm64(self):
        def places(program):
            return {row["name"]: row["value"] for row in truth.symbols(program) if row["name"] in "g0 g1 g2 g3".split()}

        for reference, _ in self.lab.inputs.references.values():
            there = places(reference.program)
            for program, made in self.lab.inputs.builds.items():
                here = places(made.program)
                for a in here:
                    for b in here:
                        if a != b:
                            self.assertNotEqual(there[a] - there[b], here[a] - here[b], f"{program}: {a} and {b}")


class ArgumentsNeverSet(unittest.TestCase):
    """Where a function that Clang built does not use an argument, its callers leave the register alone: the program
    has no such argument there, and an answer for the caller can only pass anything."""

    def test_a_right_answer_that_passes_anything_is_accepted(self):
        many = [("ext", "ext_note", [("const", "i32", i), ("name", "f0_p0")], None) for i in range(10)]
        first = Function("f0", "u32", [Param("f0_p0", "val", "u32"), Param("f0_p1", "val", "u64"),
                                       Param("f0_q0", "ptr", "u8")], 0)
        first.body = [("raw", "for (uint32_t i = 0; i < ($0 & 15u); i++) { for (uint32_t j = 0; j < 10u; j++) { "
                       "if ((uint16_t)($1 - $2[14]) > 9u) break; $1 = $3 <= $4; } ext_note(9, i); }",
                       ("f0_p0", "f0_p1", "f0_q0", "g1", "g0")), *many, ("return", ("name", "f0_p0"))]
        caller = Function("f1", "u32", [Param("f1_p0", "val", "u32")], 1)
        caller.body = [("raw", "return $0($1, 5u, &$2[3]) + 1u;", ("f0", "f1_p0", "g2"))]
        module = Module([Global("g0", "scalar", "i32"), Global("g1", "scalar", "i16"),
                         Global("g2", "array", "u8", 32)], [first, caller])
        lab = Bench(module, 2, "never-set", "holes", 1024, ("clang-O2",))
        self.assertEqual(lab.judge("f1")[0], "passed")
        answer = lab.answer("f1")
        code = answer["code"]
        declared = re.search(r"uint32_t (\w+)\(uint32_t \w+, uint64_t \w+, uint8_t \*\w+\);", code)
        changed = code.replace(declared.group(0), f"uint32_t {declared.group(1)}(uint32_t, uint64_t, uint64_t);")
        changed, count = re.subn(rf"5u, &\w+\[3\]\)", "5u, 0)", changed)
        self.assertEqual(count, 1, code)
        verdict, why = lab.judge("f1", changed.replace(answer["name"] + "(", "NAME("))
        self.assertEqual(verdict, "passed", why)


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


class LoopsThatStayLoops(unittest.TestCase):
    def test_a_loop_up_to_a_zero_is_not_a_call_of_strlen(self):
        for label, loop in (("index", "size_t n = 0; while (text[n]) n++;"),
                            ("pointer", "const char *p = text; while (*p) p++; size_t n = (size_t)(p - text);")):
            # f3 stores 5 through its pointer and calls out. The bytes of that 5 are a string of length 1.
            code = ("#include <stddef.h>\nextern void ext_note(int32_t a, uint64_t b);\n"
                    "void NAME(int32_t *q) { q[0] = 5; const char *text = (const char *)q; " + loop +
                    " q[0] = 5 + (n > 100); CALL(1, 2); }\n")
            answer = {**bench().answer("f3")}
            made = bench().inputs.builds[bench().case("f3").program]
            call = next(name for name, address in answer["refs"].items()
                        if made.functions_at.get(address) == "ext_note")
            answer["code"] = code.replace("NAME", answer["name"]).replace("CALL", call).replace("ext_note", call)
            candidate = bench().inputs.candidate(bench().case("f3"))
            for compiler in ("gcc", "clang"):
                with self.subTest(f"{label}, {compiler}"):
                    self.assertEqual(candidate.judge(answer, compiler, "O2", []), ("passed", ""))


def within(seconds, work):
    """The result of work(), or an AssertionError if it takes longer."""
    def over(*_):
        raise AssertionError(f"still going after {seconds} s")

    before = signal.signal(signal.SIGALRM, over)
    signal.alarm(seconds)
    try:
        return work()
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, before)


class NoAnswerStopsTheJudge(unittest.TestCase):
    def test_a_type_behind_many_names(self):
        names = "typedef int32_t t0;\n" + "".join(f"typedef t{i} t{i + 1};\n" for i in range(60))
        verdict, why = bench().judge("f0", names + "t60 NAME(int32_t a, int32_t b) { return a + b; }\n")
        self.assertEqual(verdict, "passed", why)

    def test_an_error_while_an_answer_is_read_is_about_that_answer(self):
        with mock.patch.object(truth, "return_type", side_effect=common.JudgeError("not understood")):
            verdict, why = bench().judge("f0")
        self.assertEqual(verdict, "did_not_build", why)
        self.assertIn("not understood", why)

    def test_an_answer_that_says_what_the_sandbox_says(self):
        script = ["/usr/bin/sh", "-c", "echo 'bwrap: no' >&2; exit 1"]
        self.assertEqual(sandbox.run(script, limits=sandbox.Limits(cpu_s=5, wall_s=30, memory_mb=512)).code, 1)

    def test_text_that_takes_forever_to_read(self):   # measures time
        for label, text in (("comments that are not closed", "/*" * 100000),
                            ("literals that are not closed", '"' + '\\"' * 100000)):
            with self.subTest(label):
                within(20, lambda: compare.check_source(text))
        with self.subTest("attributes inside attributes"):
            nested = "__attribute__((format(" * 20000 + "))) " * 20000
            self.assertIsNotNone(within(20, lambda: compare.check_preprocessed(nested)))
        with self.subTest("macros that grow without end"):
            code = "".join(f"#define D{i + 1} D{i} D{i}\n" for i in range(24))
            code = '#define D0 __attribute__((unused)) \n' + code + SIGNATURE + " { D24 return a + b; }\n"
            verdict, why = within(60, lambda: bench().judge("f0", code))
            self.assertEqual(verdict, "did_not_build", why)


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
        self.scratch = tempfile.mkdtemp(prefix="gate-scratch-")
        atexit.register(shutil.rmtree, self.scratch, True)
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
        return subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, text=True,
                              env={**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null",
                                   "GIT_CONFIG_SYSTEM": "/dev/null"}).stdout.strip()

    def ask(self, expression):
        """What the copy of the judge says in a process of its own."""
        program = (f"import sys; sys.path.insert(0, {str(self.root / 'gate')!r}); from judge import common; "
                   f"root = common.repo_root(); print({expression})")
        return subprocess.run(["/usr/bin/python3", "-I", "-B", "-c", program], check=True, capture_output=True,
                              text=True).stdout.strip()

    def status(self):
        done = subprocess.run(self.command("status", self.root / "gate" / "gates" / "micro.json"),
                              capture_output=True, text=True, timeout=300)
        return done.returncode, done.stdout + done.stderr

    def entries(self):
        path = self.root / "gate" / "ledger" / "micro.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def start(self, label, meanwhile, *more):
        """Start an official run, wait until it has written down that it started, and call meanwhile(process).
        What is left of the process is stopped."""
        before = len(self.entries())
        running = subprocess.Popen(self.command("run", self.root / "gate" / "gates" / "micro.json", "--engine",
                                                str(self.engine), "--out", str(self.root / "gate" / "out" / label),
                                                *more),
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
                                   env={**os.environ, "TMPDIR": self.scratch})   # a killed run leaves its files
        try:
            end = time.monotonic() + 120
            while time.monotonic() < end and running.poll() is None \
                    and not any(e["stage"] == "started" for e in self.entries()[before:]):
                time.sleep(0.05)
            if running.poll() is not None:
                raise AssertionError("the run ended before anything was written down")
            meanwhile(running)
        finally:
            if running.poll() is None:
                os.killpg(running.pid, signal.SIGKILL)   # our own process group
            running.wait()
        return self.entries()[before:]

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
class DeadCode(unittest.TestCase):
    """A part of a program that no input can reach tests nothing: a mistake in it cannot be noticed."""

    def test_most_branches_of_the_generated_programs_can_be_reached(self):
        temporary = tempfile.mkdtemp(prefix="gate-dead-")
        atexit.register(shutil.rmtree, temporary, True)
        toolchain = build.Toolchain(common.find_clang(common.repo_root()))
        limits = sandbox.Limits(cpu_s=600, wall_s=600, memory_mb=1024)

        def one(number):
            module = generate.generate(f"dead|{number}", 20)
            made = build.build(toolchain, pathlib.Path(temporary).resolve() / str(number), module, "clang", "O0",
                               "plain", "")
            seeds = {f.key: common.Rng(f"dead|{number}|{f.key}").next() >> 1 for f in module.functions}
            return build.branch_coverage(toolchain, made, seeds, 4096, limits)

        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            counts = list(pool.map(one, range(6)))
        missed = 1 - sum(c for c, _ in counts) / sum(t for _, t in counts)
        print(f"\n    branches that 4096 drawn inputs do not reach: {missed:.1%}", end=" ", flush=True)
        self.assertLess(missed, DEAD_CEILING)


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

    def test_mistakes_of_the_second_set_are_noticed(self):
        missed, counted = [], 0
        for number, module in enumerate(frozen_modules2.MODULES):
            lab = Bench(module, 20, f"second-{number}", "lab", 2048)
            entries = [m for m in mistakes2.MISTAKES if m[1] == number and m[0] not in mistakes2.EQUIVALENT]

            def one(entry):
                label, _, key, _, edits = entry
                code = generate.function_source(module, module.function(key), generate.Names())
                answer = {"status": "ok", "name": key, "code": mistakes.apply(code, edits, label), "refs": {},
                          "warnings": []}
                return label, lab.inputs.judge_answer(lab.case(key), answer)

            controls = [(f"control-{key}", number, key, "", []) for key in sorted({m[2] for m in entries})]
            for label, (verdict, why) in lab.pool.map(one, controls):
                self.assertEqual(verdict, "passed", f"{label}: {why}")
            missed += [label for label, (verdict, _) in lab.pool.map(one, entries) if verdict == "passed"]
            counted += len(entries)
        print(f"\n    second set of mistakes noticed: {counted - len(missed)} of {counted}; "
              f"missed: {' '.join(sorted(missed))}", flush=True)
        self.assertGreaterEqual(counted - len(missed), SECOND_FLOOR, missed)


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
        repo.git("update-index", "--no-assume-unchanged", "gate/judge/score.py")
        repo.git("checkout", "--", "gate/judge/score.py")

        # The judge called from another program, so that it does not go through run.py.
        direct = repo.root / "gate" / "out" / "direct"
        program = (f"import sys; sys.pycache_prefix = '/dev/null/none'; sys.path.insert(0, {str(repo.root / 'gate')!r}); "
                   "from judge import runner; "
                   f"runner.run_gate({str(repo.root / 'gate' / 'gates' / 'micro.json')!r}, {str(repo.engine)!r}, "
                   f"runner.Options(out={str(direct)!r}, log=lambda text: None))")
        subprocess.run(["/usr/bin/python3", "-I", "-B", "-c", program], check=True, capture_output=True, timeout=900)
        cls.direct = json.loads((direct / "report.json").read_text())

        # An official run, during which a file of the judge is broken. It is put back only after the run.
        prelude = repo.root / "gate" / "runtime" / "gate_prelude.h"
        text = prelude.read_text()

        def break_and_wait(running):
            prelude.write_text(text + "\n#error changed during the run\n")
            running.wait(timeout=900)

        try:
            repo.start("third", break_and_wait)
        finally:
            prelude.write_text(text)
        cls.third = json.loads((repo.root / "gate" / "out" / "third" / "report.json").read_text())

    def test_a_gate_file_that_git_ignores(self):
        self.assertFalse(self.first["official"])

    def test_a_gate_nobody_decided_on(self):
        self.assertIn("undeclared_gate", {r["code"] for r in self.first["reasons"]})

    def test_a_change_that_git_is_told_to_overlook(self):
        self.assertTrue(self.second["dirty"])
        self.assertFalse(self.second["official"])

    def test_the_programs_cannot_be_known_beforehand(self):
        self.assertNotEqual(self.first["seed"], self.second["seed"])

    def test_a_run_that_does_not_go_through_run_py_is_not_official(self):
        self.assertFalse(self.direct["official"], self.direct["not_official_because"])

    def test_a_file_changed_while_the_run_goes_on_is_not_what_judges(self):
        self.assertTrue(self.third["official"], self.third["not_official_because"])
        self.assertNotIn("reference_rejected", {r["code"] for r in self.third["reasons"]})

    def test_y_lines_that_git_throws_away_are_missed(self):
        repo = self.repo
        self.assertEqual(repo.status()[0], 1, repo.status()[1])     # it failed: its bars were not decided on
        repo.git("stash", "push", "--include-untracked", "--", "gate/ledger")
        self.assertEqual(repo.entries(), [])
        code, said = repo.status()
        self.assertEqual(code, 3, said)
        self.assertIn("run.py restore", said)
        self.assertRegex(said, r"on record: [1-9]\d* runs, [1-9]\d* failed")     # the lost lines still count
        report = repo.run(repo.root / "gate" / "gates" / "micro.json", "fourth")
        self.assertFalse(report["official"])
        self.assertIn("failed_before", {r["code"] for r in report["reasons"]})
        done = subprocess.run(repo.command("restore", repo.root / "gate" / "gates" / "micro.json"),
                              capture_output=True, text=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("run.py restore", repo.status()[1])
        self.assertEqual([e.get("official") for e in repo.entries() if e["stage"] == "result"][-2:].count(True), 1)

    def test_z_a_run_that_is_stopped_is_made_up_for(self):
        repo = self.repo
        # A change that only the ledger sees: the code of the earlier runs has failed already.
        (repo.root / "new.txt").write_text("other code\n")
        repo.git("add", "new.txt")
        repo.git("-c", "user.name=t", "-c", "user.email=t@localhost", "commit", "-qm", "other code")
        first = repo.start("stopped", lambda running: None)[0]
        self.assertIn("unfinished", repo.status()[1])
        # A new commit of the same code must not bring other programs.
        repo.git("-c", "user.name=t", "-c", "user.email=t@localhost", "commit", "-q", "--amend", "-m", "reworded")
        second = repo.start("stopped-again", lambda running: None)[0]
        self.assertEqual(second["seed"], first["seed"])
        # Stopped at the same step twice: that is a failure.
        code, said = repo.status()
        self.assertEqual(code, 1, said)
        third = repo.start("after", lambda running: None)
        self.assertIn("stopped_twice", [r for e in repo.entries() for r in e.get("reasons", [])])
        third = next(e for e in third if e["stage"] == "started")
        self.assertNotEqual(third["seed"], first["seed"])
        # Other code after a stop: the salt is in the ledger for anyone to read, and with the commit alone it must
        # not give the programs away, or code could be changed until it passes them in secret.
        (repo.root / "new.txt").write_text("yet other code\n")
        repo.git("-c", "user.name=t", "-c", "user.email=t@localhost", "commit", "-qam", "yet other code")
        fourth = repo.start("other-code", lambda running: None)[0]
        self.assertEqual(fourth["salt"], third["salt"])
        self.assertNotIn(fourth["seed"], (third["seed"], f"{fourth['commit']}|{third['salt']}"))
        self.assertIn(fourth["run"], fourth["seed"])


@unittest.skipUnless(FULL, "full run only")
class GitSaysWhatIsThere(unittest.TestCase):
    def test_replaced_contents_are_not_believed(self):
        repo = Repository()
        score = repo.root / "gate" / "judge" / "score.py"
        self.assertEqual(repo.ask("common.differs_from_commit(root)"), "[]")
        head = repo.git("rev-parse", "HEAD")
        score.write_text(score.read_text() + "\n# changed\n")
        repo.git("add", "gate/judge/score.py")
        tree = repo.git("write-tree")
        other = repo.git("-c", "user.name=t", "-c", "user.email=t@localhost", "commit-tree", tree, "-m", "other")
        repo.git("replace", head, other)
        self.assertIn("score.py", repo.ask("common.differs_from_commit(root)"))
        self.assertIn("score.py", repo.ask("common.repo_state(root)['changed']"))


if __name__ == "__main__":
    unittest.main(argv=[a for a in sys.argv if a != "--full"])
