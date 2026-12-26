"""Given a function of an original program and C text that claims to do the same: does it?

The text is compiled and linked into the otherwise original program, in place of the original function, whose
machine code is overwritten. Both programs are run on the same inputs and what they record must be identical:
the return value, every global, the memory that pointer arguments reach (with guard zones around it), and every
call to a function outside the module, with its arguments, the globals and the buffers at that moment.

The candidate is not called as politely as the original: the bits of an argument register that hold nothing are
filled with anything. Which bits those are depends on the compiler of the original. For a program that GCC built,
they are all the bits above the parameter's width, so a parameter declared too wide is noticed. A program that
Clang built may rely on the low 32 bits holding the widened value, so only the bits above those are filled: there a
parameter may be declared as wide as int. A return type declared narrower than the original's is cut to that width,
as a caller of the decompiled function would see it, whatever the compiler happened to leave above it.

All of it is done twice: on x86-64, and on ARM64 under an emulator. Machine code copied from the program into
the text cannot run there. A third build, on x86-64, asks what the two cannot show: GCC without optimisation, with
a trap at everything its sanitizer knows to be undefined, and linked with the original's globals laid apart, each
before a closed page, so that reading further than an object goes ends the run.

The text is untrusted. It gets no system header, no inline assembly and only the attributes listed below, may
define only the one function, may refer only to names that could be read from the program or that it gives an
address for, and is compiled, linked and run in the sandbox.
"""
import dataclasses
import pathlib
import re
import shutil
import struct
import subprocess
import tempfile

from . import arm64, layout, sandbox, truth
from .build import command, function_index
from .common import GATE_DIR, JudgeError, OwnFault, sha256_bytes
from .generate import EXTERNS

PRELUDE = GATE_DIR / "runtime" / "gate_prelude.h"
# Both compilers turn a loop that counts up to a zero into a call of strlen, which an answer may not call.
NO_CALLS_FOR_LOOPS = {"gcc": ["-fno-tree-loop-distribute-patterns"],
                      "clang": ["-fno-builtin-strlen", "-fno-builtin-wcslen"]}
# Alignment is left out: both processors load from any address, and compilers put stores together that way. So are
# shifts of a signed number into or past its sign bit, which the GNU dialect of both compilers defines.
TRAPS = ["-fsanitize=undefined", "-fsanitize-trap=all", "-fno-sanitize=alignment,shift-base"]
ALLOWED_INCLUDES = ("stdint.h", "stddef.h", "stdbool.h", "limits.h", "string.h", "inttypes.h")
ALLOWED_UNDEFINED = {"memcpy", "memset", "memmove", "memcmp", "_GLOBAL_OFFSET_TABLE_", "__popcountdi2",
                     "__popcountsi2", "__udivti3", "__divti3", "__umodti3", "__modti3", "__multi3", "__stack_chk_fail"}
ALLOWED_BUILTINS = {"__builtin_" + name for name in (
    "expect", "unreachable", "trap", "memcpy", "memset", "memmove", "offsetof", "popcount", "popcountl", "popcountll",
    "parity", "parityl", "parityll", "clz", "clzl", "clzll", "ctz", "ctzl", "ctzll", "bswap16", "bswap32", "bswap64",
    "add_overflow", "sub_overflow", "mul_overflow", "va_list", "va_start", "va_arg", "va_end", "va_copy")}
# Everything else is refused. Several attributes put text of the candidate into the assembler's input, choose
# where bytes end up, or run code at other times.
ALLOWED_ATTRIBUTES = {
    "aligned", "always_inline", "artificial", "cold", "const", "deprecated", "fallthrough", "flatten", "format",
    "gnu_inline", "hot", "leaf", "malloc", "may_alias", "mode", "noclone", "noinline", "noipa", "nonnull",
    "noreturn", "nothrow", "packed", "pure", "returns_nonnull", "unused", "vector_size", "warn_unused_result"}
# Matched as a whole name. Anything else, such as .init_array for constructors, is refused.
ALLOWED_SECTIONS = re.compile(r"(\.text|\.rodata|\.data|\.bss|\.lrodata|\.ldata|\.lbss|\.tbss|\.tdata)(\..*)?|"
                              r"\.rela?\..*|\.note\..*|\.comment|\.eh_frame|\.symtab|\.strtab|\.shstrtab|\.debug_.*|"
                              r"\.symtab_shndx|\.group|\.llvm_addrsig|")

# The patterns take an unclosed comment to the end of the text and an unclosed literal to the end of its line, as
# the compiler does before it gives up. Trying each such place again would take time that grows with its square.
_LITERAL = r'"(?:\\.|[^"\\\n])*+"?|\'(?:\\.|[^\'\\\n])*+\'?'
_COMMENT = r'/\*(?:.*?\*/|.*)|//[^\n]*'
_TOKEN = re.compile(rf'({_COMMENT}|{_LITERAL})|(?<![\w$])(?:u8|u|U|L)?R"', re.S)
# Text that macros blow up beyond any use. The prelude is a few thousand bytes of it.
PREPROCESSED_LIMIT = 4 << 20


def _strip_literals(text):
    return re.sub(_LITERAL, '""', text)


def check_source(code):
    """Return (code without the allowed includes, None) or (None, why it is not accepted)."""
    # Lines are joined as GCC joins them: blanks may stand between the backslash and the end of the line.
    joined = re.sub(r"\\[ \t\f\v]*\n", "", code.replace("\r", ""))
    # GNU raw strings are read differently by the patterns below than by the compiler.
    if any(token.group(1) is None for token in _TOKEN.finditer(joined)):
        return None, "raw string literals are not accepted"
    without_comments = re.sub(rf"({_LITERAL})|{_COMMENT}", lambda m: m.group(1) or " ", joined, flags=re.S)
    kept = []
    for line in without_comments.split("\n"):
        found = re.match(r"\s*(?:#|%:)\s*(\w+)\s*(.*)", line)
        if found and (found.group(1) in ("include", "include_next", "embed", "import", "pragma", "line")
                      or found.group(1).isdigit()):
            target = re.fullmatch(r"<([\w.]+)>\s*", found.group(2))
            if found.group(1) == "include" and target and target.group(1) in ALLOWED_INCLUDES:
                continue
            return None, f"directive not accepted: {line.strip()[:80]}"
        kept.append(line)
    return "\n".join(kept), None


def _closers(text):
    """{position of an opening bracket: position of the one that closes it}, round and square ones counted apart,
    in one pass: looking for each one's end separately takes time that grows with the square of the text."""
    found, open_ = {}, {"(": [], "[": []}
    for at, c in enumerate(text):
        if c in open_:
            open_[c].append(at)
        elif c in ")]":
            stack = open_["(" if c == ")" else "["]
            if stack:
                found[stack.pop()] = at
    return found


def _items(text):
    depth, start = 0, 0
    for at, c in enumerate(text):
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == "," and not depth:
            yield text[start:at]
            start = at + 1
    yield text[start:]


def check_attributes(bare):
    """Every attribute, in either spelling, must be on the list."""
    closers, lists, read = _closers(bare), [], 0

    def take(at):
        """The text between the doubled brackets that open at bare[at]."""
        nonlocal read
        end = closers.get(at)
        # One list inside another would be read again for every level.
        if end is None or at < read:
            return None
        read = end
        outer = bare[at + 1:end].strip()
        return outer[1:-1] if outer.startswith(bare[at]) and outer.endswith(bare[end]) else None

    found = sorted([*re.finditer(r"\b__attribute(?:__)?\b\s*", bare), *re.finditer(r"\[\s*\[", bare)],
                   key=lambda m: m.start())
    for match in found:
        opening = "[" if match.group()[0] == "[" else "("
        at = match.start() if opening == "[" else match.end()
        lists.append(take(at) if bare[at:at + 1] == opening else None)
        if lists[-1] is None:
            return "an attribute that cannot be read"
    for items in lists:
        for item in _items(items):
            if not item.strip():
                continue
            name = re.match(r"\s*(?:(?:__)?gnu(?:__)?\s*::\s*)?([A-Za-z_]\w*)\s*(?:\(|\Z)", item)
            if not name:
                return f"an attribute that cannot be read: {item.strip()[:40]}"
            plain = name.group(1)
            if plain.startswith("__") and plain.endswith("__"):
                plain = plain[2:-2]
            if plain not in ALLOWED_ATTRIBUTES:
                return f"the attribute {plain} is not accepted"
    return None


def check_preprocessed(text):
    """text is the preprocessor's output, with its line markers."""
    kept = []
    for line in text.split("\n"):
        marker = re.match(r'# \d+ "((?:\\.|[^"\\])*)"((?: \d)*)$', line)
        if marker:
            # Flag 1: a file is entered. Whatever the text of the candidate says, only the prelude may be.
            own = ("gate_prelude.h", "./gate_prelude.h", "<built-in>", "<command line>", "<command-line>")
            if " 1" in marker.group(2) and marker.group(1) not in own:
                return f"includes the file {marker.group(1)}"
            continue
        if line.lstrip().startswith("#"):
            return "a pragma is not accepted"
        kept.append(line)
    bare = _strip_literals("\n".join(kept))
    found = re.search(r"\b(asm|__asm|__asm__|_Pragma|__pragma)\b", bare)
    if found:
        return f"inline assembly or pragma ({found.group(1)}) is not accepted"
    for name in re.findall(r"\b__builtin_\w+", bare):
        if name not in ALLOWED_BUILTINS:
            return f"{name} is not accepted"
    return check_attributes(bare)


def _sections(path):
    """{index: (name, flags)} of an object file."""
    done = subprocess.run(["readelf", "-SW", str(path)], capture_output=True, text=True, errors="replace")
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


def poison(object_file, names, fill=b"\xcc"):
    """Overwrite the machine code of the named functions, so that nothing can reach the original. On ARM64
    zeros are used, which are not an instruction."""
    data = bytearray(pathlib.Path(object_file).read_bytes())
    if data[:6] != b"\x7fELF\x02\x01":
        raise OwnFault("the original object is not a 64-bit little-endian ELF file")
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
        raise OwnFault(f"the original object has no function {names[0]}")
    for _, _, shndx, value, size in mine:
        shared = any(s[0] not in names and s[1] == 2 and s[2] == shndx and s[3] < value + size and value < s[3] + s[4]
                     for s in symbols)
        if not shared:
            start = sections[shndx][4] + value
            data[start:start + size] = (fill * size)[:size]
    pathlib.Path(object_file).write_bytes(data)


def declared_parameters(text):
    """{function: how many parameters it is declared with, or None for none said} from GCC's -aux-info."""
    found = {}
    for line in text.split("\n"):
        declaration = line.partition("*/ ")[2].partition(";")[0]
        start = re.search(r"(\w+) \((?!\*)", declaration)
        if not start:
            continue
        depth, count, inside = 0, 1, []
        for character in declaration[start.end():]:
            depth += (character == "(") - (character == ")")
            if depth < 0:
                break
            count += depth == 0 and character == ","
            inside.append(character)
        inside = "".join(inside).strip()
        if inside.startswith("/*"):
            found.setdefault(start.group(1), None)
        else:
            fixed = count - inside.endswith("...")
            found[start.group(1)] = 0 if inside == "void" else fixed
    return found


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


@dataclasses.dataclass
class Target:
    """How one compiler builds and runs a candidate for one processor."""
    compile: list               # the compiler with the flags that every step needs
    link: list                  # and the command that links
    objects: list               # object files of the test program besides the module
    directory: pathlib.Path     # where they and module.o are
    original: pathlib.Path      # the original program
    objcopy: str
    fill: bytes
    upper: str                  # GATE_UPPER, see runtime/gate_rt.c
    binds: list = dataclasses.field(default_factory=list)   # shown to the compiler
    emulator: object = None
    declare: list = dataclasses.field(default_factory=list)     # added where the answer is compiled
    expected: str = None                                        # the original's trace, if not the x86-64 one
    env: dict = dataclasses.field(default_factory=dict)         # for every run of either program


class Candidate:
    """One answer for one function of one build."""

    def __init__(self, toolchain, build, key, seed, count, expected, limits, work, reference=None, apart=None,
                 cut=None):
        self.toolchain, self.build, self.key = toolchain, build, key
        self.seed, self.count, self.expected = seed, count, expected
        self.run_limits, self.compile_limits = limits
        self.work = work
        self.reference = reference      # the same module built for ARM64, or None
        self.apart = apart              # and built for x86-64 with its globals apart, or None
        self.cut = cut                  # (inputs, trace) if ARM64 gets only the first of them, or None
        self.target = build.names(key)
        self.too_many = []              # set where an answer passes: see _too_many

    def upper(self, answering):
        """What may be junk in an argument register. It is the compiler of the original that decides: a binary that
        Clang built may rely on narrow arguments being widened to 32 bits, and its source cannot be told from one
        with wider parameters. An answer that Clang compiles relies on the same, whoever built the original."""
        return "2" if "clang" in (self.build.compiler, answering) else "1"

    def x86(self, compiler, opt):
        cc = self.toolchain.cc[compiler]
        return Target([cc, "-std=gnu17", f"-{opt}", *NO_CALLS_FOR_LOOPS[compiler]],
                      [cc, *self.build.link, "-Wl,--build-id=none"],
                      ["driver.o", "gate_rt.o", "observers.o"], self.build.directory, self.build.program, "objcopy",
                      b"\xcc", self.upper(compiler), self.toolchain.binds)

    def arm(self, opt):
        clang = self.toolchain.cc["clang"]
        stop, expected = self.cut or (None, None)
        return Target([clang, "-std=gnu17", f"-{opt}", *arm64.COMPILE], [clang, *arm64.LINK], list(arm64.OBJECTS),
                      self.reference.directory, self.reference.program, str(self.toolchain.llvm_bin / "llvm-objcopy"),
                      b"\0", "2" if self.build.compiler == "clang" else "1", self.toolchain.binds, self.reference.emulator,
                      expected=expected, env={"GATE_STOP": str(stop)} if stop else {})

    def strict(self):
        cc = self.toolchain.cc["gcc"]
        return Target([cc, "-std=gnu17", "-O0", *NO_CALLS_FOR_LOOPS["gcc"], *TRAPS],
                      [cc, "-no-pie", "-Wl,--build-id=none"], list(layout.OBJECTS), self.apart.directory,
                      self.apart.program, "objcopy", b"\xcc", self.upper("gcc"), self.toolchain.binds,
                      declare=["-aux-info", "declared"])

    def judge(self, answer, compiler, opt, flags):
        """("passed" | "wrong" | "did_not_build", why) on x86-64 with one compiler and level."""
        return self._judge(answer, self.x86(compiler, opt), flags)

    def judge_arm(self, answer, flags):
        """The same on ARM64."""
        return self._judge(answer, self.arm("O1"), flags)

    def judge_strict(self, answer, flags):
        """The same where undefined behaviour traps and nothing lies behind an object."""
        return self._judge(answer, self.strict(), flags)

    def _judge(self, answer, target, flags):
        """Whatever goes wrong while an answer is read, compiled, linked or run is a result for that answer. Only
        a fault of the judge or of the original program stops the judge (OwnFault)."""
        stage = "did_not_build"
        with tempfile.TemporaryDirectory(dir=self.work) as temporary:
            folder = pathlib.Path(temporary)
            try:
                problem = self._compile(answer, target, flags, folder)
                if problem:
                    return "did_not_build", problem
                returned = self._returned(answer["name"], folder / "candidate.o")
                if returned is None:
                    return "wrong", "returns nothing, the original returns a value"
                if target.declare:
                    self.too_many = self._too_many(answer, folder)
                problem = self._link(answer, target, folder)
                if problem:
                    return "did_not_build", problem
                stage = "wrong"
                return self._run(folder, target, {"GATE_UPPER": target.upper, "GATE_RETURN": returned})
            except OwnFault:
                raise
            except Exception as error:
                return stage, f"the answer could not be judged: {type(error).__name__}: {error}"[:300]

    def _too_many(self, answer, folder):
        """Where the answer declares more parameters than the original has: of its own function, or of one that it
        calls, which lets it pass arguments that the original does not. Neither changes what was compared, so it is
        counted and not judged. Arguments beyond the fixed ones of a variadic function are not looked at."""
        declared = declared_parameters((folder / "declared").read_text(errors="replace"))
        functions = self.build.truth["functions"]
        wanted = {name: len(info["parameters"]) for name, info in functions.items()}
        for key, (_, signature) in EXTERNS.items():
            inside = signature.partition("(")[2].rpartition(")")[0]
            wanted[self.build.names(key)] = len([part for part in inside.split(",") if part.strip() != "..."])
        called = {row["name"] for row in truth.symbols(folder / "candidate.o")
                  if row["bind"] != "LOCAL" and row["section"] == "UND"}
        found = []
        for name in [answer["name"], *sorted(called)]:
            if name == answer["name"]:
                original = self.target
            elif name in answer["refs"]:
                original = resolve(self.build, answer["refs"][name])
            else:
                original = name
            if original not in wanted or name not in declared:
                continue
            if declared[name] is None:
                found.append(f"{name} is declared without its parameters")
            elif declared[name] > wanted[original]:
                found.append(f"{name} has {declared[name]} parameters, the original {wanted[original]}")
        return found

    def _returned(self, name, object_file):
        """What the driver must do to a result so that it is what the candidate's declared type says: "" for
        nothing, "u16" and the like to cut it, None if there is no result at all."""
        original = self.build.truth["functions"][self.target]["return"]
        if original == "void":
            return ""
        declared = truth.return_type(object_file, name)
        if declared is None:
            raise JudgeError(f"the debug info of a candidate has no function {name}")
        kind, size = declared
        if not size:
            return None
        wanted = 8 if original.startswith("ptr(") else int(original.lstrip("iubf")) // 8
        return f"{'s' if kind.startswith('i') else 'u'}{size * 8}" if size < wanted else ""

    def _step(self, folder, script, binds):
        result = sandbox.run(["/usr/bin/sh", "-c", "set -e\n" + script], limits=self.compile_limits,
                             read_only=binds, writable=[(folder, "/build")], cwd="/build")
        if result.code == 0 and not result.timed_out:
            return None
        return "ran past the limit for compiling" if result.timed_out else \
            next((line for line in result.stderr.decode(errors="replace").split("\n") if "error" in line),
                 result.stderr.decode(errors="replace").strip()[:300])[:300]

    def _compile(self, answer, target, flags, folder):
        """Leave folder/candidate.o with debug info, or return why the text is not accepted."""
        code, problem = check_source(answer["code"])
        if problem:
            return problem
        (folder / "candidate.c").write_text(code)
        shutil.copyfile(PRELUDE, folder / "gate_prelude.h")
        problem = self._step(folder, command(*target.compile, "-E", "-nostdinc", *flags, "-include", "gate_prelude.h",
                                             "candidate.c", "-o", "candidate.i"), target.binds)
        if problem:
            return problem
        if (folder / "candidate.i").stat().st_size > PREPROCESSED_LIMIT:
            return f"is over {PREPROCESSED_LIMIT} bytes once its macros are expanded"
        problem = check_preprocessed((folder / "candidate.i").read_text(errors="replace"))
        if problem:
            return problem
        problem = self._step(folder, command(*target.compile, "-g", "-fpie", "-fno-common", "-w", *flags,
                                             "-c", "candidate.i", "-o", "candidate.o", *target.declare),
                             target.binds)
        if problem:
            return problem

        sections = _sections(folder / "candidate.o")
        # Executable data, and the executable stack that GCC's nested functions ask for, would let a candidate
        # run bytes that it carries.
        bad = [name for name, attributes in sections.values() if not ALLOWED_SECTIONS.fullmatch(name)
               or ("X" in attributes and name != ".text" and not name.startswith(".text."))]
        if bad:
            return f"defines something beyond code and data (section {bad[0]})"
        defined = set()
        for row in truth.symbols(folder / "candidate.o"):
            mapping = row["bind"] == "LOCAL" and row["name"].startswith("$") and not row["size"]    # ARM's $x, $d
            if not mapping and row["type"] in ("OBJECT", "NOTYPE") and row["section"].isdigit() \
                    and "X" in sections[int(row["section"])][1]:
                return f"puts data ({row['name']}) into executable memory"
            if row["type"] == "IFUNC":
                return "defines an indirect function"
            if row["bind"] != "LOCAL" and row["section"] != "UND":
                defined.add((row["name"], row["type"], row["bind"]))
        name = answer["name"]
        if defined != {(name, "FUNC", "GLOBAL")}:
            return f"must define exactly the function {name}, but defines {sorted(d[0] for d in defined) or 'nothing'}"
        if name in ALLOWED_UNDEFINED:
            return f"{name} is a reserved name"
        return None

    def _link(self, answer, target, folder):
        """Leave the program in folder/candidate, or return why that cannot be done."""
        undefined = {row["name"] for row in truth.symbols(folder / "candidate.o")
                     if row["bind"] != "LOCAL" and row["section"] == "UND"}
        renames, defsyms = {answer["name"]: self.target}, []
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

        shutil.copyfile(target.directory / "module.o", folder / "module.o")
        if not any(row["name"] == self.target for row in truth.symbols(folder / "module.o")):
            raise OwnFault(f"module.o has no {self.target}")
        poison(folder / "module.o", [self.target, f"{self.target}.cold"], target.fill)
        others = [(target.directory / o, f"/original/{o}") for o in target.objects]
        return self._step(folder, "\n".join([
            command(target.objcopy, f"--weaken-symbol={self.target}", "module.o"),
            command(target.objcopy, "--redefine-syms=renames", "candidate.o", "renamed.o"),
            command(*target.link, *[inside for _, inside in others], "module.o", "renamed.o", *defsyms,
                    "-o", "candidate"),
        ]), [*target.binds, *others])

    def _execute(self, target, program, inside, env):
        env = {**target.env, **env}
        if target.emulator:
            limits = target.emulator.limits(self.run_limits)
            return self.reference.execute(inside, program, self.key, self.seed, self.count, limits, env)
        binds = [(program, inside)]
        if self.key in self.build.tapes:
            binds.append((self.build.directory / f"tapes-{function_index(self.key)}", "/build/tapes"))
            env = {**env, "GATE_TAPES": "/build/tapes"}
        return sandbox.run([inside, str(function_index(self.key)), str(self.seed), str(self.count)],
                           limits=self.run_limits, read_only=binds, env=env)

    def _original(self, target, env):
        return self._execute(target, target.original, "/build/program", env).stdout.rstrip(b"\n")

    def _run(self, folder, target, how):
        result = self._execute(target, folder / "candidate", "/build/candidate", how)
        got = result.stdout.rstrip(b"\n")
        expected = target.expected or self.expected
        if result.code == 0 and not result.timed_out and sha256_bytes(got) == expected:
            return "passed", ""
        original = self._original(target, {})
        if sha256_bytes(original) != expected:
            raise OwnFault(f"{self.build.directory.name}: the original program of {self.key} did not repeat itself")
        want, have = original.split(b"\n"), got.split(b"\n")
        index = next((i for i, (a, b) in enumerate(zip(want, have)) if a != b), min(len(want), len(have)))
        if result.timed_out:
            return "wrong", f"ran past its time limit (input {index})"
        if result.code != 0:
            return "wrong", f"ended with exit status {result.code} at input {index}"
        return "wrong", f"input {index} of {self.count}: {self._explain(folder, target, how, index)}"

    def _explain(self, folder, target, how, index):
        """Which of the recorded things differ for one input."""
        if index >= self.count:
            return "the record is longer than it should be"
        env = {"GATE_DETAIL": str(index)}
        mine = self._execute(target, folder / "candidate", "/build/candidate", {**how, **env})
        a = [line for line in self._original(target, env).split(b"\n") if line.startswith(b"D ")]
        b = [line for line in mine.stdout.split(b"\n") if line.startswith(b"D ")]
        differing = [x.split()[2].decode() for x, y in zip(a, b) if x != y]
        if differing:
            return "differs in " + ", ".join(dict.fromkeys(differing[:6]))
        return f"{len(b)} things recorded instead of {len(a)}" if len(a) != len(b) else "difference did not repeat"
