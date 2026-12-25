"""Given a function of an original program and C text that claims to do the same: does it?

The text is compiled and linked into the otherwise original program, in place of the original function, whose
machine code is overwritten. Both programs are run on the same inputs and what they record must be identical:
the return value, every global, the memory that pointer arguments reach (with guard zones around it), and every
call to a function outside the module, with its arguments and the globals at that moment.

The text is untrusted. It gets no system header and no inline assembly, may define only the one function, may
refer only to names that could be read from the program or that it gives an address for, and is compiled, linked
and run in the sandbox.
"""
import pathlib
import re
import shutil
import struct
import subprocess
import tempfile

from . import sandbox, truth
from .build import command, function_index
from .common import GATE_DIR, JudgeError, sha256_bytes

PRELUDE = GATE_DIR / "runtime" / "gate_prelude.h"
ALLOWED_INCLUDES = ("stdint.h", "stddef.h", "stdbool.h", "limits.h", "string.h")
ALLOWED_UNDEFINED = {"memcpy", "memset", "memmove", "memcmp", "_GLOBAL_OFFSET_TABLE_", "__popcountdi2",
                     "__popcountsi2", "__udivti3", "__divti3", "__umodti3", "__modti3", "__multi3", "__stack_chk_fail"}
ALLOWED_BUILTINS = {"__builtin_" + name for name in (
    "expect", "unreachable", "memcpy", "memset", "memmove", "popcount", "popcountl", "popcountll", "clz", "clzl",
    "clzll", "ctz", "ctzl", "ctzll", "bswap16", "bswap32", "bswap64", "add_overflow", "sub_overflow",
    "mul_overflow", "va_list", "va_start", "va_arg", "va_end", "va_copy")}
# Matched as a whole name. Anything else, such as .init_array for constructors, is refused.
ALLOWED_SECTIONS = re.compile(r"(\.text|\.rodata|\.data|\.bss|\.lrodata|\.ldata|\.lbss|\.tbss|\.tdata)(\..*)?|"
                              r"\.rela?\..*|\.note\..*|\.comment|\.eh_frame|\.symtab|\.strtab|\.shstrtab|"
                              r"\.symtab_shndx|\.group|\.llvm_addrsig|")


def _strip_literals(text):
    return re.sub(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'', '""', text)


def check_source(code):
    """Return (code without the allowed includes, None) or (None, why it is not accepted)."""
    joined = code.replace("\r", "").replace("\\\n", "")
    without_comments = re.sub(r'("(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\')|/\*.*?\*/|//[^\n]*',
                              lambda m: m.group(1) or " ", joined, flags=re.S)
    kept = []
    for line in without_comments.split("\n"):
        found = re.match(r"\s*(?:#|%:)\s*(\w+)\s*(.*)", line)
        if found and found.group(1) in ("include", "include_next", "embed", "import", "pragma", "line"):
            target = re.fullmatch(r"<([\w.]+)>\s*", found.group(2))
            if found.group(1) == "include" and target and target.group(1) in ALLOWED_INCLUDES:
                continue
            return None, f"directive not accepted: {line.strip()[:80]}"
        kept.append(line)
    return "\n".join(kept), None


def check_preprocessed(text):
    if any(line.lstrip().startswith("#") for line in text.split("\n")):
        return "a pragma is not accepted"
    bare = _strip_literals(text)
    found = re.search(r"\b(asm|__asm|__asm__|_Pragma|__pragma)\b", bare)
    if found:
        return f"inline assembly or pragma ({found.group(1)}) is not accepted"
    for name in re.findall(r"\b__builtin_\w+", bare):
        if name not in ALLOWED_BUILTINS:
            return f"{name} is not accepted"
    return None


def _sections(path):
    """{index: (name, flags)} of an object file."""
    done = subprocess.run(["readelf", "-SW", str(path)], capture_output=True, text=True)
    if done.returncode != 0:
        raise JudgeError(f"readelf failed on a candidate object: {done.stderr[:300]}")
    found = {}
    for m in re.finditer(r"^\s*\[\s*(\d+)\]\s(.*)$", done.stdout, re.M):
        # Name Type Address Offset Size EntrySize [Flags] Link Info Align; the name of section 0 is empty.
        parts = m.group(2).split()
        number = int(m.group(1))
        name = parts[0] if number else ""
        found[number] = (name, parts[6] if number and len(parts) == 10 else "")
    return found


def poison(object_file, names):
    """Overwrite the machine code of the named functions, so that nothing can reach the original."""
    data = bytearray(pathlib.Path(object_file).read_bytes())
    if data[:6] != b"\x7fELF\x02\x01":
        raise JudgeError("the original object is not a 64-bit little-endian ELF file")
    shoff = struct.unpack_from("<Q", data, 0x28)[0]
    shentsize, shnum = struct.unpack_from("<HH", data, 0x3A)
    sections = [struct.unpack_from("<IIQQQQIIQQ", data, shoff + i * shentsize) for i in range(shnum)]
    symbols = []
    for section in sections:
        if section[1] != 2:  # SHT_SYMTAB
            continue
        strings = sections[section[6]]
        for at in range(section[4], section[4] + section[5], section[9]):
            name_at, info, _, shndx, value, size = struct.unpack_from("<IBBHQQ", data, at)
            end = data.index(0, strings[4] + name_at)
            symbols.append((data[strings[4] + name_at:end].decode(), info & 15, shndx, value, size))
    mine = [s for s in symbols if s[0] in names and s[1] == 2]
    if not mine:
        raise JudgeError(f"the original object has no function {names[0]}")
    for _, _, shndx, value, size in mine:
        shared = any(s[0] not in names and s[1] == 2 and s[2] == shndx and s[3] < value + size and value < s[3] + s[4]
                     for s in symbols)
        if not shared:
            start = sections[shndx][4] + value
            data[start:start + size] = b"\xcc" * size
    pathlib.Path(object_file).write_bytes(data)


def resolve(build, address):
    """The linker expression for an address in the original program, or None."""
    if address in build.functions_at:
        return build.functions_at[address]
    for start, size, name in build.objects:
        if start <= address < start + size:
            return f"{name}+{address - start}" if address > start else name
    for start, size, name in build.objects:
        if address == start + size:
            return f"{name}+{size}"
    return None


class Candidate:
    """One answer for one function of one build, under one compiler and level of the judge."""

    def __init__(self, toolchain, build, key, seed, count, expected, limits, work):
        self.toolchain, self.build, self.key = toolchain, build, key
        self.seed, self.count, self.expected = seed, count, expected
        self.run_limits, self.compile_limits = limits
        self.work = work
        self.target = build.names(key)

    def judge(self, answer, compiler, opt, flags):
        """("passed" | "wrong" | "did_not_build", why)"""
        with tempfile.TemporaryDirectory(dir=self.work) as temporary:
            folder = pathlib.Path(temporary)
            problem = self._link(answer, compiler, opt, flags, folder)
            if problem:
                return "did_not_build", problem
            return self._run(folder)

    def _step(self, folder, script, binds=()):
        result = sandbox.run(["/usr/bin/sh", "-c", "set -e\n" + script], limits=self.compile_limits,
                             read_only=[*self.toolchain.binds, *binds], writable=[(folder, "/build")], cwd="/build")
        if result.code == 0 and not result.timed_out:
            return None
        return "ran past the limit for compiling" if result.timed_out else \
            next((line for line in result.stderr.decode(errors="replace").split("\n") if "error" in line),
                 result.stderr.decode(errors="replace").strip()[:300])[:300]

    def _link(self, answer, compiler, opt, flags, folder):
        """Leave the program in folder/candidate, or return why that cannot be done."""
        code, problem = check_source(answer["code"])
        if problem:
            return problem
        cc = self.toolchain.cc[compiler]
        (folder / "candidate.c").write_text(code)
        shutil.copyfile(PRELUDE, folder / "gate_prelude.h")
        problem = self._step(folder, command(cc, "-std=gnu17", f"-{opt}", "-E", "-P", "-nostdinc", *flags,
                                             "-include", "gate_prelude.h", "candidate.c", "-o", "candidate.i"))
        if problem:
            return problem
        preprocessed = (folder / "candidate.i").read_text(errors="replace")
        problem = check_preprocessed(preprocessed)
        if problem:
            return problem
        problem = self._step(folder, command(cc, "-std=gnu17", f"-{opt}", "-fpie", "-fno-common", "-w", *flags,
                                             "-c", "candidate.i", "-o", "candidate.o"))
        if problem:
            return problem

        sections = _sections(folder / "candidate.o")
        bad = [name for name, _ in sections.values() if not ALLOWED_SECTIONS.fullmatch(name)]
        if bad:
            return f"defines something beyond code and data (section {bad[0]})"
        defined, undefined = set(), set()
        for row in truth.symbols(folder / "candidate.o"):
            # Data placed where it can be executed would let a candidate carry the original machine code.
            if row["type"] in ("OBJECT", "NOTYPE") and row["section"].isdigit() \
                    and "X" in sections[int(row["section"])][1]:
                return f"puts data ({row['name']}) into executable memory"
            if row["bind"] == "LOCAL":
                if row["type"] == "IFUNC":
                    return "defines an indirect function"
                continue
            if row["section"] == "UND":
                undefined.add(row["name"])
            else:
                defined.add((row["name"], row["type"], row["bind"]))
        name = answer["name"]
        if defined != {(name, "FUNC", "GLOBAL")}:
            return f"must define exactly the function {name}, but defines {sorted(d[0] for d in defined) or 'nothing'}"
        if name in ALLOWED_UNDEFINED:
            return f"{name} is a reserved name"

        renames, defsyms = {name: self.target}, []
        for i, symbol in enumerate(sorted(undefined)):
            if symbol in answer["refs"]:
                where = resolve(self.build, answer["refs"][symbol])
                if where is None:
                    return f"{symbol} is given as {answer['refs'][symbol]:#x}, which is no known function or object"
                renames[symbol] = f"__gate_ref_{i}"
                defsyms.append(f"-Wl,--defsym=__gate_ref_{i}={where}")
            elif symbol not in ALLOWED_UNDEFINED and symbol not in self.build.visible:
                return f"uses {symbol}, which cannot be read from the program and has no address in refs"
        (folder / "renames").write_text("".join(f"{a} {b}\n" for a, b in renames.items()))

        shutil.copyfile(self.build.directory / "module.o", folder / "module.o")
        table = truth.symbols(folder / "module.o")
        parts = [self.target, f"{self.target}.cold"]
        if not any(row["name"] == self.target for row in table):
            raise JudgeError(f"module.o has no {self.target}")
        poison(folder / "module.o", parts)
        others = [(self.build.directory / o, f"/original/{o}") for o in ("driver.o", "gate_rt.o", "observers.o")]
        return self._step(folder, "\n".join([
            command("objcopy", f"--weaken-symbol={self.target}", "module.o"),
            command("objcopy", "--redefine-syms=renames", "candidate.o", "renamed.o"),
            command(cc, *[inside for _, inside in others], "module.o", "renamed.o", *self.build.link, *defsyms,
                    "-Wl,--build-id=none", "-o", "candidate"),
        ]), binds=others)

    def _execute(self, folder, env=None):
        return sandbox.run(["/build/candidate", str(function_index(self.key)), str(self.seed), str(self.count)],
                           limits=self.run_limits, read_only=[(folder / "candidate", "/build/candidate")], env=env)

    def _original(self, env=None):
        return sandbox.run(["/build/program", str(function_index(self.key)), str(self.seed), str(self.count)],
                           limits=self.run_limits, read_only=[(self.build.program, "/build/program")],
                           env=env).stdout.rstrip(b"\n")

    def _run(self, folder):
        result = self._execute(folder)
        got = result.stdout.rstrip(b"\n")
        if result.code == 0 and not result.timed_out and sha256_bytes(got) == self.expected:
            return "passed", ""
        original = self._original()
        if sha256_bytes(original) != self.expected:
            raise JudgeError(f"{self.build.directory.name}: the original program of {self.key} did not repeat itself")
        want, have = original.split(b"\n"), got.split(b"\n")
        index = next((i for i, (a, b) in enumerate(zip(want, have)) if a != b), min(len(want), len(have)))
        if result.timed_out:
            return "wrong", f"ran past its time limit (input {index})"
        if result.code != 0:
            return "wrong", f"ended with exit status {result.code} at input {index}"
        return "wrong", f"input {index} of {self.count}: {self._explain(folder, index)}"

    def _explain(self, folder, index):
        """Which of the recorded things differ for one input."""
        if index >= self.count:
            return "the record is longer than it should be"
        env = {"GATE_DETAIL": str(index)}
        mine = self._execute(folder, env)
        a = [line for line in self._original(env).split(b"\n") if line.startswith(b"D ")]
        b = [line for line in mine.stdout.split(b"\n") if line.startswith(b"D ")]
        differing = [x.split()[2].decode() for x, y in zip(a, b) if x != y]
        if differing:
            return "differs in " + ", ".join(dict.fromkeys(differing[:6]))
        return f"{len(b)} things recorded instead of {len(a)}" if len(a) != len(b) else "difference did not repeat"
