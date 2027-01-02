#!/usr/bin/env python3
"""Every form of the command line, on small programs that GCC makes here.

usage: python3 tools/build.py build syringe
       python3 src/syringe/test_cli.py          (SYRINGE names the program; default build/bin/syringe)

Whether the C is right is not looked at here: gate/ does that.
"""
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src/host/harness"))
from client import addr, provisional  # noqa: E402
from lab import Lab  # noqa: E402

SYRINGE = os.environ.get("SYRINGE", str(ROOT / "build" / "bin" / "syringe"))

MAIN = r"""
int puts(const char *);
unsigned given(void);
__attribute__((noinline)) int helper(int a, int b) { return a * 3 + b; }
__attribute__((noinline)) int vector(int a) { __asm__ volatile("vpgatherdd %xmm1,(%rax,%xmm2,4),%xmm0"); return a; }
__attribute__((noinline)) static int twin(int a) { return a ^ 5; }
__attribute__((noinline)) int odd(int a) { return a - 9; }
/* What an unknown function takes can only be guessed. */
__attribute__((noinline)) int doubt(int (*f)(int), int a) { return f(a + 1) + 2; }
int main(int n, char **v) { puts(v[0]); return helper(n, 2) + vector(n) + twin(n) + given() + odd(n) + doubt(helper == 0 ? 0 : odd, n); }
"""
OTHER = "__attribute__((noinline)) static int twin(int a) { return a | 64; }\nunsigned given(void) { return twin(3); }\n"

# span counts in the second register for results and leaves the number there. Only `sum` shows that this is a part of what it
# gives, and between them is one that jumps on. Nobody asks `other` for the same thing. `spoilt` is asked and has none.
PAIRS = r"""
struct two { long first, second; };
struct two over(const char *);
struct two spoilt(const char *);
long other(const char *);
__asm__(".text\n.type span,@function\nspan: mov %rdi,%rax\nxor %edx,%edx\n1: cmpb $0,(%rdi,%rdx)\nje 2f\ninc %rdx\njmp 1b\n2: ret\n.size span,.-span\n"
        ".globl over\n.type over,@function\nover: inc %rdi\njmp span\n.size over,.-over\n"
        ".globl other\n.type other,@function\nother: mov %rdi,%rax\nmov $9,%edx\n1: cmp %rsi,%rdx\nje 2f\ndec %rdx\njne 1b\n2: ret\n.size other,.-other\n"
        ".globl spoilt\n.type spoilt,@function\nspoilt: push %rbx\nmov %rdi,%rbx\ncall getpid\nmov %rbx,%rax\npop %rbx\nret\n.size spoilt,.-spoilt\n");
__attribute__((noinline)) long sum(const char *s) { struct two t = over(s); return t.first + t.second * 3; }
__attribute__((noinline)) long half(const char *s) { return over(s).first + 1; }
__attribute__((noinline)) long deep(const char *s) { return half(s) + other(s); }
__attribute__((noinline)) long wrong(const char *s) { struct two t = spoilt(s); return t.first ^ t.second; }
int main(int n, char **v) { return sum(v[0]) + deep(v[0]) + wrong(v[0]) + n; }
"""

# Nothing tells whether the second number of `tally` is a part of what it gives: it is called here, and through a pointer.
# WANTS decides whether any call through a pointer takes two numbers.
POINTED = r"""
struct two { long first, second; };
struct two tally(const char *);
__asm__(".text\n.type tally,@function\ntally: mov %rdi,%rax\nxor %edx,%edx\n1: cmpb $0,(%rdi,%rdx)\nje 2f\ninc %rdx\njmp 1b\n2: ret\n.size tally,.-tally\n");
void *volatile table[2] = { tally, 0 };
__attribute__((noinline)) long direct(const char *s) { return tally(s).first ^ 5; }
__attribute__((noinline)) long through(const char *s) {
    struct two t = ((struct two (*)(const char *))table[1])(s);
    return WANTS ? t.first + t.second * 3 : t.first;
}
int main(int n, char **v) { return direct(v[0]) + (n > 5 ? through(v[0]) : 0); }
"""


# Nobody looks at what quiet gives, 32 bits of half are, also through on, and all of what a pointer leads to.
LOOKED = r"""
#define N __attribute__((noinline))
long kept[4];
N long quiet(long v) { kept[v & 3] = v; return v * 3; }
N long half(long a, long b) { return a * b + (a >> 3); }
N long on(long a) { return half(a, 9); }
N long down(long n) { return n < 2 ? quiet(n) : down(n - 1); }
// They write too, or a call whose result is not wanted would be left out.
N long pointed(long a) { kept[1] = a; return a << 33; }
long (*volatile table[1])(long) = { pointed };
N long unseen(long a) { kept[2] = a; return a * 5; }
// Code that no function covers, and that names one.
__asm__(".text\n ud2\n lea unseen(%rip), %rax\n jmp *%rax\n");
N int user(int n) { quiet(n); down(n); pointed(n); unseen(n); return (int)half(n, 5) + (int)on(n); }
int main(int n, char **v) { return user(n) + (table[0](n) != 0); }
"""


# A weak definition may be replaced, so local callers are not all the callers its result has to serve.
WEAK_LOOKED = r"""
#define N __attribute__((noinline))
long kept[2];
#pragma weak weak_quiet
N long weak_quiet(long v) { kept[0] = v; return v * 3; }
N long strong_quiet(long v) { kept[1] = v; return v * 5; }
N void user(long n) { weak_quiet(n); strong_quiet(n); }
int main(int n, char **v) { user(n); return 0; }
"""


# Nobody looks at the results of these, as far as main tells. HIDDEN is code that nothing leads to.
HIDING = r"""
#define N __attribute__((noinline))
long kept[8];
N long by_call(long a) { kept[0] = a; return a * 3; }
N long by_jump(long a) { kept[1] = a; return a * 5; }
N long by_address(long a) { kept[2] = a; return a * 6; }
N long by_number(long a) { kept[3] = a; return a * 7; }
N long by_distance(long a) { kept[4] = a; return a * 9; }
N long control(long a) { kept[5] = a; return a * 11; }
__asm__(".text\n ud2\n" HIDDEN "\n ud2\n");
N void user(int n) { by_call(n); by_jump(n); by_address(n); by_number(n); by_distance(n); control(n); }
int main(int n, char **v) { user(n); return 0; }
"""
HIDDEN = {
    "by_call": "call by_call; mov %rax, kept(%rip); ret",
    "by_jump": "jmp by_jump",
    "by_address": "lea by_address(%rip), %rax; mov %rax, kept(%rip); ret",
    "by_number": "mov $by_number, %eax; mov %rax, kept(%rip); ret",
    "by_distance": "lea 2f(%rip), %rax; movslq (%rax,%rdi,4), %rcx; add %rax, %rcx; jmp *%rcx; "
                   ".section .rodata; .balign 4; 2: .long by_distance - 2b, by_distance - 2b; .text",
}


class Cli(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.folder = temporary.name
        cls.program = os.path.join(cls.folder, "program")
        for name, text in (("main.c", MAIN), ("other.c", OTHER)):
            pathlib.Path(cls.folder, name).write_text(text)
        subprocess.run(["gcc", "-O1", "-no-pie", "-fno-inline", "-o", "program", "main.c", "other.c"], cwd=cls.folder,
                       check=True)
        subprocess.run(["objcopy", "--redefine-sym", "odd=odd\x1b[31mname", cls.program], check=True)

    def run_it(self, *arguments, **how):
        how.setdefault("stdout", subprocess.PIPE)
        return subprocess.run([SYRINGE, *arguments], stderr=subprocess.PIPE, text=True, timeout=30, **how)

    def rows(self):
        return [line.split("\t") for line in self.run_it("functions", self.program).stdout.splitlines()]

    def address(self, name):
        return next(row[0] for row in self.rows() if row[3] == name)

    def defined(self, code):
        """The functions that a C text defines, in order."""
        return re.findall(r"^[a-z_0-9 *]*?\*?([A-Za-z_]\w*)\([^;]*\) \{$", code, re.M)

    def test_help(self):
        for word in ("help", "--help", "-h"):
            done = self.run_it(word)
            self.assertEqual((done.returncode, done.stderr), (0, ""))
            for command in ("decompile FILE", "functions FILE", "mcp --allow", "answer REQUEST", "exit status"):
                self.assertIn(command, done.stdout)
        done = self.run_it()
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("usage:", done.stderr)

    def test_functions(self):
        done = self.run_it("functions", self.program)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        rows = self.rows()
        symbols = subprocess.run(["nm", "--defined-only", self.program], check=True, capture_output=True, text=True)
        places = {name: hex(int(at, 16)) for at, _, name in (line.split(" ", 2) for line in symbols.stdout.splitlines())}
        for name in ("main", "helper", "vector", "given", "doubt"):
            self.assertEqual([row[0] for row in rows if row[3] == name], [places[name]], name)
        self.assertEqual(len([row for row in rows if row[3] == "twin"]), 2)
        self.assertEqual([row[2] for row in rows if row[3] == "puts"], ["import"])
        self.assertEqual(rows, sorted(rows, key=lambda row: int(row[0], 16)))
        self.assertNotIn("\x1b", done.stdout, "a name cannot drive the terminal")

    def test_decompile_all(self):
        done = self.run_it("decompile", self.program)
        self.assertEqual(done.returncode, 1, "one function is refused")
        names = self.defined(done.stdout)
        for name in ("main", "helper", "given", "doubt"):
            self.assertEqual(names.count(name), 1, name)
        self.assertNotIn("vector", names)
        self.assertNotIn("\x1b", done.stdout + done.stderr)
        self.assertRegex(done.stderr, r"(?m)^syringe: refused: vector at 0x[0-9a-f]+: .*vpgatherdd")
        self.assertRegex(done.stderr, r"(?m)^syringe: warning: doubt at 0x[0-9a-f]+: .*guess")

    def test_decompile_chosen(self):
        at = self.address("helper")
        inside = hex(int(at, 16) + 1)
        texts = set()
        for word in ("helper", at, inside):
            done = self.run_it("decompile", self.program, word)
            self.assertEqual((done.returncode, done.stderr, self.defined(done.stdout)), (0, "", ["helper"]), word)
            texts.add(done.stdout)
        self.assertEqual(len(texts), 1)
        done = self.run_it("decompile", self.program, "helper", "given")
        self.assertEqual(self.defined(done.stdout), ["helper", "given"], "as asked")
        done = self.run_it("decompile", self.program, "doubt")
        self.assertEqual(done.returncode, 0, "a warning is not a failure")
        done = self.run_it("decompile", self.program, "twin")
        self.assertEqual(len(self.defined(done.stdout)), 2, "every function of that name")

    def test_decompile_failures(self):
        done = self.run_it("decompile", self.program, "vector")
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        done = self.run_it("decompile", self.program, "puts")
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("imported", done.stderr)
        for word in ("absent", "0x9000", "MAIN"):
            done = self.run_it("decompile", self.program, word)
            self.assertEqual((done.returncode, done.stdout), (2, ""), word)
            self.assertIn(f"no function {word}", done.stderr)
        done = self.run_it("decompile", self.program, "absent", "vector", "helper")
        self.assertEqual(done.returncode, 2, "the worst outcome counts")
        self.assertEqual(self.defined(done.stdout), ["helper"], "what can be done is done")

    def test_answer(self):
        request = os.path.join(self.folder, "request.json")
        asked = [self.address("helper"), self.address("vector"), self.address("doubt"), "0x9000", "main"]
        pathlib.Path(request).write_text(json.dumps({"protocol": 1, "program": self.program, "functions": asked}))
        done = self.run_it("answer", request)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        answer = json.loads(done.stdout)
        self.assertEqual(answer["protocol"], 1)
        self.assertEqual([r["address"] for r in answer["results"]], asked)
        self.assertEqual([r["status"] for r in answer["results"]], ["ok", "refused", "ok", "refused", "refused"])
        helper, vector, doubt = answer["results"][:3]
        self.assertEqual((helper["name"], self.defined(helper["code"]), helper["warnings"]), ("helper", ["helper"], []))
        self.assertIn("vpgatherdd", vector["reason"])
        self.assertTrue(doubt["warnings"])
        for text in ("", "{}", '{"protocol": 2, "program": "x", "functions": []}'):
            pathlib.Path(request).write_text(text)
            done = self.run_it("answer", request)
            self.assertEqual((done.returncode, done.stdout), (2, ""), text)
        self.assertEqual(self.run_it("answer", "/nowhere/at/all").returncode, 2)

    def answers(self, program, functions):
        request = os.path.join(self.folder, "pairs.json")
        pathlib.Path(request).write_text(json.dumps({"protocol": 1, "program": program, "functions": functions}))
        found = json.loads(self.run_it("answer", request).stdout)["results"]
        return [(r.get("code"), r.get("warnings"), r.get("reason")) for r in found]

    def test_alone_and_together(self):
        """A function gets the same C whether it is asked for alone, with others, or from a host that has just been started."""
        program = os.path.join(self.folder, "pairs")
        pathlib.Path(self.folder, "pairs.c").write_text(PAIRS)
        subprocess.run(["gcc", "-O2", "-fno-inline", "-fno-ipa-ra", "-no-pie", "-o", program, program + ".c"], check=True)
        rows = [line.split("\t") for line in self.run_it("functions", program).stdout.splitlines()]
        named = {row[3]: row[0] for row in rows if row[2] == "function"}
        all_c = self.run_it("decompile", program)
        together = dict(zip(named, self.answers(program, list(named.values()))))
        backwards = dict(zip(reversed(named), self.answers(program, list(reversed(named.values())))))
        self.assertEqual(together, backwards)
        for name in ("span", "over"):
            self.assertRegex(together[name][0], r"(?m)^struct pair \w+\(.*\{$", name)
            self.assertEqual(together[name][1], [], name)
        self.assertNotIn("struct", together["other"][0])
        self.assertEqual(together["sum"][1:], ([], None))
        self.assertIn("second part", " ".join(together["spoilt"][1]))
        self.assertIn("rdx", " ".join(together["wrong"][1]))
        self.same_alone(program, named, together, all_c)

    def same_alone(self, program, named, together, all_c):
        for name, at in named.items():
            # The JSON API must give the same answer alone as together; this is the real check.
            # The decompile text output differs by design in one-file mode (shared head, casts at uses).
            self.assertEqual(self.answers(program, [at])[0], together[name], name)
            if together[name][0] is None:
                continue
            one = self.run_it("decompile", program, at)
            for line in one.stderr.splitlines():
                self.assertIn(line, all_c.stderr.splitlines(), name)
            lab = Lab(SYRINGE)
            try:
                _, c = lab.open(program)
                c.ask("Watch")
                got = c.decompile(addr(int(at, 16)))
                self.assertFalse(provisional(got))
                self.assertEqual(self.text_of(got), together[name][0], name)
                c.event(lambda e: e["_"] == "Progress" and e["done"] == e["of"])
                got = c.decompile(addr(int(at, 16)))
                self.assertEqual(self.text_of(got), together[name][0], name)
                texts = [w["text"] for w in got["outcome"]["code"]["warnings"]]
                self.assertEqual(texts, [w.split(": ", 1)[1] for w in together[name][1]], name)
            finally:
                lab.close()

    @staticmethod
    def text_of(answer):
        return "".join(t["text"] for t in answer["outcome"]["code"]["tokens"])

    def test_unseen_callers(self):
        """A number that is left in the second register is warned about if a call through some pointer wants one."""
        for wants in (0, 1):
            program = os.path.join(self.folder, f"pointed{wants}")
            pathlib.Path(self.folder, "pointed.c").write_text(POINTED)
            subprocess.run(["gcc", "-O1", "-no-pie", f"-DWANTS={wants}", "-o", program, "pointed.c"], cwd=self.folder, check=True)
            rows = [line.split("\t") for line in self.run_it("functions", program).stdout.splitlines()]
            named = {row[3]: row[0] for row in rows if row[3] in ("tally", "direct", "through")}
            self.assertEqual(len(named), 3)
            together = dict(zip(named, self.answers(program, list(named.values()))))
            said = " ".join(together["tally"][1])
            self.assertEqual("leaves a number in rdx at every return" in said, bool(wants), said)
            self.same_alone(program, named, together, self.run_it("decompile", program))

    def test_results_nobody_looks_at(self):
        """A result is as wide as the callers look at it, whether one function is asked for or all."""
        program = os.path.join(self.folder, "looked")
        pathlib.Path(self.folder, "looked.c").write_text(LOOKED)
        subprocess.run(["gcc", "-O1", "-no-pie", "-o", program, "looked.c"], cwd=self.folder, check=True)
        expected = {"quiet": "void", "down": "void", "half": "uint32_t", "on": "uint32_t", "pointed": "uint64_t",
                    "unseen": "uint64_t"}
        rows = [line.split("\t") for line in self.run_it("functions", program).stdout.splitlines()]
        named = {row[3]: row[0] for row in rows if row[3] in expected or row[3] == "user"}
        together = dict(zip(named, self.answers(program, list(named.values()))))
        for name, result in expected.items():
            self.assertRegex(together[name][0], f"(?m)^{result} {name}\\(.*{{$")
        self.assertIn("extern void quiet(", together["user"][0])
        self.same_alone(program, named, together, self.run_it("decompile", program))

    def test_weak_result_nobody_looks_at(self):
        """A weak definition keeps its result; a strong one with the same local callers may still drop it."""
        program = os.path.join(self.folder, "weak-looked")
        pathlib.Path(self.folder, "weak-looked.c").write_text(WEAK_LOOKED)
        subprocess.run(["gcc", "-O1", "-no-pie", "-o", program, "weak-looked.c"], cwd=self.folder, check=True)
        rows = [line.split("\t") for line in self.run_it("functions", program).stdout.splitlines()]
        named = {row[3]: row[0] for row in rows if row[3] in ("weak_quiet", "strong_quiet", "user")}
        together = dict(zip(named, self.answers(program, list(named.values()))))
        self.assertRegex(together["weak_quiet"][0], r"(?m)^uint64_t weak_quiet\(.*{$")
        self.assertRegex(together["strong_quiet"][0], r"(?m)^void strong_quiet\(.*{$")
        self.same_alone(program, named, together, self.run_it("decompile", program))

    def test_callers_that_are_not_found(self):
        """In a stripped file, a function that code names which nothing leads to keeps the result that it sets."""
        program = os.path.join(self.folder, "hiding")
        pathlib.Path(self.folder, "hiding.c").write_text(HIDING)
        # Each alone, none, all, and one that is no instruction: that may name anything.
        pieces = {name: ({name}, code) for name, code in HIDDEN.items()}
        pieces["none"] = (set(), "nop")
        pieces["unknown"] = (set(HIDDEN) | {"control"}, ".byte 0x06; ret")
        for name, (wide, code) in pieces.items():
            subprocess.run(["gcc", "-O1", "-fno-pie", "-no-pie", f'-DHIDDEN="{code}"', "-o", program, "hiding.c"], cwd=self.folder, check=True)
            symbols = subprocess.run(["nm", program], capture_output=True, text=True, check=True).stdout.split("\n")
            at = {line.split()[2]: "0x" + line.split()[0] for line in symbols if len(line.split()) == 3}
            subprocess.run(["strip", program], check=True)
            names = [*HIDDEN, "control"]
            found = self.answers(program, [at[n] for n in names])
            self.assertEqual({n for n, a in zip(names, found) if not re.search(r"(?m)^void \w+\(.*\{$", a[0])}, wide, name)

    def test_stage(self):
        for stage in ("machine", "ssa", "simple"):
            done = self.run_it("stage", stage, self.program, "helper")
            self.assertEqual((done.returncode, done.stderr), (0, ""), stage)
            self.assertTrue(done.stdout.startswith("func " + self.address("helper")), stage)
        self.assertEqual(self.run_it("stage", "raw", self.program, "helper").returncode, 2)

    def test_bad_input(self):
        broken = os.path.join(self.folder, "broken")
        pathlib.Path(broken).write_bytes(b"\x7fELF\x02\x01\x01" + bytes(range(256)))
        text = os.path.join(self.folder, "main.c")
        for command in ("decompile", "functions"):
            for name in (broken, text):
                done = self.run_it(command, name)
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertTrue(done.stderr.startswith("syringe: "), done.stderr)
            done = self.run_it(command, "/nowhere/at/all")
            self.assertEqual(done.returncode, 2)
            self.assertIn("cannot be read", done.stderr)
        for arguments in (("decompile",), ("functions",), ("functions", self.program, "x"), ("compile", self.program)):
            done = self.run_it(*arguments)
            self.assertEqual((done.returncode, done.stdout), (2, ""), arguments)
            self.assertIn("see syringe help", done.stderr)

    def test_output_that_cannot_be_written(self):
        with open("/dev/full", "w") as full:
            done = self.run_it("decompile", self.program, "main", stdout=full)
        self.assertEqual(done.returncode, 2)
        self.assertIn("cannot write", done.stderr)
        read, write = os.pipe()
        os.close(read)
        done = self.run_it("functions", self.program, stdout=write)
        os.close(write)
        self.assertEqual(done.returncode, 2, "no death by signal")

    def test_mcp_options(self):
        done = self.run_it("mcp", "--allow", self.folder, stdin=subprocess.DEVNULL)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""), "input ends at once")
        for arguments, word in ((("--allow",), "needs a value"), (("--port", "1"), "unknown option"),
                                (("--allow", "/nowhere"), "existing folder"),
                                (("--allow", self.program), "existing folder"), (("--wait", "x"), "number of seconds")):
            done = self.run_it("mcp", *arguments, stdin=subprocess.DEVNULL)
            self.assertEqual((done.returncode, done.stdout), (2, ""), arguments)
            self.assertIn(word, done.stderr)


if __name__ == "__main__":
    unittest.main()
