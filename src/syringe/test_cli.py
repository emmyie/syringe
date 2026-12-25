#!/usr/bin/env python3
"""Every form of the command line.

usage: python3 tools/build.py build syringe
       python3 src/syringe/test_cli.py          (SYRINGE names the program; default build/bin/syringe)

The programs are stand-ins written as text (see standin.blood) until the engine is there.
"""
import os
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SYRINGE = os.environ.get("SYRINGE", str(ROOT / "build" / "bin" / "syringe"))
BANNER = "/* STAND-IN ENGINE: this is not a decompilation of any program. */\n"

PROGRAM = """SYRINGE-STANDIN 1
fn 0x1000 32 main
c 0x1000 int main(void) {
c - }
warn a doubt
fn 0x1020 16 helper
c 0x1020 int helper(void) {
c - }
fn 0x1030 16 vector
refuse not supported yet: vpgatherdd at 0x1030
fn 0x1040 16 twin
c - first
fn 0x1050 16 twin
c - second
fn 0x1060 16 odd\x1b[31mname
c - odd
import 0x2000 puts
"""


class Cli(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.program = os.path.join(self.temporary.name, "program")
        pathlib.Path(self.program).write_text(PROGRAM)

    def run_it(self, *arguments, **how):
        how.setdefault("stdout", subprocess.PIPE)
        return subprocess.run([SYRINGE, *arguments], stderr=subprocess.PIPE, text=True, timeout=30, **how)

    def code(self, *bodies):
        return "\n".join(BANNER + body for body in bodies)

    def test_help(self):
        for word in ("help", "--help", "-h"):
            done = self.run_it(word)
            self.assertEqual((done.returncode, done.stderr), (0, ""))
            for command in ("decompile FILE", "functions FILE", "mcp --allow", "exit status"):
                self.assertIn(command, done.stdout)
        done = self.run_it()
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("usage:", done.stderr)

    def test_functions(self):
        done = self.run_it("functions", self.program)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        rows = [line.split("\t") for line in done.stdout.splitlines()]
        self.assertEqual(rows[0], ["0x1000", "32", "function", "main"])
        self.assertEqual(rows[-1], ["0x2000", "0", "import", "puts"])
        self.assertEqual(len(rows), 7)
        self.assertNotIn("\x1b", done.stdout, "a name cannot drive the terminal")

    def test_decompile_all(self):
        done = self.run_it("decompile", self.program)
        self.assertEqual(done.returncode, 1, "one function is refused")
        self.assertEqual(done.stdout, self.code("int main(void) {\n}\n", "int helper(void) {\n}\n", "first\n",
                                                "second\n", "odd\n"))
        self.assertEqual(done.stderr.splitlines(), [
            "syringe: warning: main at 0x1000: at 0x1000: a doubt",
            "syringe: refused: vector at 0x1030: not supported yet: vpgatherdd at 0x1030"])

    def test_decompile_chosen(self):
        for word in ("helper", "0x1020", "0x102f"):
            done = self.run_it("decompile", self.program, word)
            self.assertEqual((done.returncode, done.stderr, done.stdout),
                             (0, "", self.code("int helper(void) {\n}\n")), word)
        done = self.run_it("decompile", self.program, "helper", "main")
        self.assertEqual(done.stdout, self.code("int helper(void) {\n}\n", "int main(void) {\n}\n"), "as asked")
        self.assertEqual(done.returncode, 0, "a warning is not a failure")
        done = self.run_it("decompile", self.program, "twin")
        self.assertEqual(done.stdout, self.code("first\n", "second\n"), "every function of that name")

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
        self.assertEqual(done.stdout, self.code("int helper(void) {\n}\n"), "what can be done is done")

    def test_bad_input(self):
        real = os.path.join(self.temporary.name, "elf")
        pathlib.Path(real).write_bytes(b"\x7fELF\x02\x01\x01" + bytes(range(256)))
        for command in ("decompile", "functions"):
            done = self.run_it(command, real)
            self.assertEqual((done.returncode, done.stdout), (2, ""))
            self.assertIn("STAND-IN", done.stderr)
            done = self.run_it(command, "/nowhere/at/all")
            self.assertEqual(done.returncode, 2)
            self.assertIn("cannot read", done.stderr)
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
        folder = self.temporary.name
        done = self.run_it("mcp", "--allow", folder, stdin=subprocess.DEVNULL)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""), "input ends at once")
        for arguments, word in ((("--allow",), "needs a value"), (("--port", "1"), "unknown option"),
                                (("--allow", "/nowhere"), "existing folder"),
                                (("--allow", self.program), "existing folder"), (("--wait", "x"), "number of seconds")):
            done = self.run_it("mcp", *arguments, stdin=subprocess.DEVNULL)
            self.assertEqual((done.returncode, done.stdout), (2, ""), arguments)
            self.assertIn(word, done.stderr)

    def test_parts_not_built_yet(self):
        for command in ("host", "worker"):
            done = self.run_it(command, self.program)
            self.assertEqual((done.returncode, done.stdout), (2, ""))
            self.assertIn("not built in", done.stderr)


if __name__ == "__main__":
    unittest.main()
