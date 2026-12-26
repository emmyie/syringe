"""One program in one build: compile it, have it decompiled, put the C of one function at a time in the place of the
original, run it and compare what the two programs write. Also with the variables laid out in another order, so that
an access through the wrong neighbour is seen, and on ARM64.

Putting a function in place: the original definition is made weak (objcopy), and the C is linked beside it as a strong
one. Its caller and the functions it calls stay as the compiler made them."""
import collections
import dataclasses
import json
import os
import pathlib
import re
import resource
import shutil
import subprocess

import programs
from setup_tools import CLANG, HERE, LLVM_BIN, emulator

GCC = "gcc"
OPTS = ("0", "1", "2", "3", "s")
PRELUDE = "".join(f"#include <{n}.h>\n" for n in ("stdint", "stddef", "stdbool", "limits", "inttypes", "string"))
# How the C of the engine is compiled. It has to mean the same under each of these. The last one stops where the
# behaviour is undefined: what a compiler makes of that today can be right by luck.
TRAPS = [str(CLANG), "-O1", "-fsanitize=undefined", "-fsanitize-trap=all"]
JUDGES = {"gcc-O2": [GCC, "-O2"], "clang-O2": [str(CLANG), "-O2"], "traps": TRAPS}
ARM = [str(CLANG), "--target=aarch64-linux-gnu", "-ffreestanding", "-fno-builtin", "-fsigned-char", "-nostdlibinc",
       "-I", str(HERE / "include")]
OBJCOPY_ARM = LLVM_BIN / "llvm-objcopy"
ARM_LINK = [str(CLANG), "--target=aarch64-linux-gnu", "-nostdlib", "-static", f"--ld-path={LLVM_BIN}/ld.lld"]


@dataclasses.dataclass(frozen=True)
class Config:
    compiler: str
    opt: str
    pie: bool
    stripped: bool

    def __str__(self):
        return f"{self.compiler}-O{self.opt}-{'pie' if self.pie else 'fixed'}-{'stripped' if self.stripped else 'named'}"

    @classmethod
    def read(cls, text):
        compiler, opt, pie, stripped = text.split("-")
        return cls(compiler, opt[1:], pie == "pie", stripped == "stripped")

    def cc(self):
        return GCC if self.compiler == "gcc" else str(CLANG)

    def flags(self):
        flags = ["-std=gnu17", f"-O{self.opt}", "-fpie" if self.pie else "-fno-pie", "-fdata-sections", "-w"]
        if self.compiler == "gcc":
            # A replaced function must not be relied on for more than the calling convention gives.
            flags += ["-fno-ipa-ra", "-fno-ipa-cp", "-fno-ipa-sra", "-fno-partial-inlining", "-fno-ipa-icf",
                      "-fno-ipa-vrp", "-fno-ipa-bit-cp", "-fno-ipa-pure-const"]
            if self.opt == "3":
                flags.append("-fno-split-loops")        # GCC 14 ends such a loop wrongly
        return flags

    def link(self):
        return ["-pie" if self.pie else "-no-pie"]


ALL_CONFIGS = [Config(c, o, p, s) for c in ("gcc", "clang") for o in OPTS for p in (False, True) for s in (False, True)]


class Failed(Exception):
    pass


def run(command, cwd, timeout=120, check=True):
    try:
        done = subprocess.run([str(c) for c in command], cwd=cwd, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        raise Failed(f"{command[0]}: took more than {timeout} s") from e
    if check and done.returncode:
        raise Failed(f"{command[0]}: {done.stderr.decode(errors='replace')[:1500]}")
    return done


def limits():
    resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


@dataclasses.dataclass
class Ran:
    status: object          # exit status, a negative signal, or "hang"
    out: bytes

    def same(self, other):
        return self.status == other.status and self.out == other.out

    def difference(self, expected):
        if self.status != expected.status:
            return f"status {self.status} instead of {expected.status}"
        got, want = self.out.decode(errors="replace").splitlines(), expected.out.decode(errors="replace").splitlines()
        for g, w in zip(got + [""] * len(want), want):
            if g != w:
                words, others = g.split(), w.split()
                at = next((i for i, (a, b) in enumerate(zip(words, others)) if a != b), min(len(words), len(others)))
                return f"{w.split(' ')[0]}[{at}]: {words[at:at + 2]} instead of {others[at:at + 2]}"
        return "more output"


def execute(binary, cwd, arm=False, timeout=4):
    command = [str(emulator()), str(binary)] if arm else [str(binary)]
    try:
        done = subprocess.run(command, cwd=cwd, capture_output=True, timeout=timeout, preexec_fn=limits)
    except subprocess.TimeoutExpired:
        return Ran("hang", b"")
    status = "hang" if done.returncode in (-24, -9) else done.returncode
    return Ran(status, done.stdout)


def symbols(binary, cwd, dynamic=False):
    """[(address or None, size, kind letter, name)]"""
    command = ["nm", "-S", "--defined-only", *(["-D"] if dynamic else []), binary]
    rows = []
    for line in run(command, cwd, check=not dynamic).stdout.decode().splitlines():
        parts = line.split()
        if len(parts) == 4:
            rows.append((int(parts[0], 16), int(parts[1], 16), parts[2], parts[3].split("@")[0]))
        elif len(parts) == 3:
            rows.append((int(parts[0], 16), 0, parts[1], parts[2].split("@")[0]))
    return rows


class Build:
    """The object files and the two programs of one source in one configuration."""

    def __init__(self, folder, program, config, seed):
        self.folder, self.config, self.seed = pathlib.Path(folder).resolve(), config, seed
        self.program, self.ways, self.anchors = program, {}, set()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.names = sorted(programs.functions(program.tree))
        cc, flags = config.cc(), config.flags()
        for name, text in (("program.c", program.source()), ("main.c", program.main()), ("stub.c", program.stub())):
            (self.folder / name).write_text(text)
        for name in ("program", "main", "stub"):
            self.run([cc, *flags, "-c", f"{name}.c", "-o", f"{name}.o"])
        self.run([GCC, "-O1", "-fpie" if config.pie else "-fno-pie", "-c", HERE / "runtime.c", "-o", "rt.o"])
        self.run([cc, "program.o", "stub.o", "rt.o", *config.link(), "-Wl,-Map=input.map", "-o", "input"])
        self.run([cc, "program.o", "main.o", "rt.o", *config.link(), "-o", "original"])
        self.table = symbols("input", self.folder)
        # What every program that is run has too: the code under test and the runtime.
        self.own = {name for part in ("program.o", "rt.o") for *_, name in symbols(part, self.folder)}
        # With the C library's functions, which the C calls by name: none of them is a place in the program.
        imported = {line.split()[-1].split("@")[0]
                    for line in self.run(["nm", "-D", "input"], check=False).stdout.decode().splitlines()}
        self.known = self.own | imported | {name for _, _, kind, name in self.table if kind.isupper()}
        local = [n for _, _, kind, n in symbols("program.o", self.folder) if kind.islower() and kind not in "wv"
                 and not n.startswith(".")]
        self.run(["objcopy", *[f"--globalize-symbol={n}" for n in local], "program.o", "linkable.o"])
        # The runtime's variables lie beside the program's. C that takes one of those for a base should link, so that
        # it is seen what it does when they lie elsewhere.
        hidden = [n for _, _, kind, n in symbols("rt.o", self.folder) if kind in "dbr" and not n.startswith(".")]
        if hidden:
            self.run(["objcopy", *[f"--globalize-symbol={n}" for n in hidden], "rt.o", "rt.o"])
        shutil.copyfile(self.folder / "input", self.folder / "engine_input")
        if config.stripped:
            self.run(["strip", "--strip-all", "engine_input"])
        self.expected = execute(self.folder / "original", self.folder)

    def run(self, command, **how):
        return run(command, self.folder, **how)

    def address(self, name):
        return next(a for a, _, _, n in self.table if n == name)

    def anchor(self, address):
        """A name for an address in data of the program that has no symbol, such as the initial value of a local array:
        a symbol at the start of the input section that holds it, added to the object that is linked."""
        listed = (self.folder / "input.map").read_text()
        for section, start, length in re.findall(r"^ (\.\S+)\s+0x([0-9a-f]+)\s+0x([0-9a-f]+) program\.o$", listed, re.M):
            start = int(start, 16)
            if start <= address < start + int(length, 16):
                name = f"fz_at_{start:x}"
                if name not in self.anchors:
                    self.anchors.add(name)
                    self.run(["objcopy", f"--add-symbol={name}={section}:0,global", "linkable.o", "linkable.o"])
                return name, address - start
        return None

    def place(self, address):
        """An address of the program that was shown, as a symbol and a distance from it: true in every layout."""
        best = None
        for start, size, _, name in self.table:
            if name in self.own and (start <= address < start + size or start == address):
                if best is None or start > best[0]:
                    best = (start, name)
        if best is None and not (best := self.anchor(address)):
            # Between two variables, as in front of an array: the variable before it, which is what a linker would
            # keep, or else the one behind it. The C library's __dso_handle is one that every program has.
            data = [(start, name) for start, _, kind, name in self.table
                    if kind in "dDbBrRgG" and (name in self.own or name == "__dso_handle")]
            below, above = [d for d in data if d[0] <= address], [d for d in data if d[0] > address]
            if not data:
                return None
            start, name = max(below) if below else min(above)
            return name, address - start
        return (best[1], address - best[0]) if isinstance(best[0], int) else best

    def decompile(self, engine):
        """{function: answer of the engine, or {"status": "engine", "reason": ...}}"""
        answers = {}
        addresses = {name: f"{self.address(name):#x}" for name in self.names}
        groups = [list(self.names)]
        while groups:
            group = groups.pop()
            request = {"protocol": 1, "program": str((self.folder / "engine_input").resolve()),
                       "functions": [addresses[n] for n in group]}
            (self.folder / "request.json").write_text(json.dumps(request))
            try:
                done = run([engine, "answer", "request.json"], self.folder, timeout=60 + 5 * len(group), check=False)
                if done.returncode:
                    raise Failed(f"status {done.returncode}: {done.stderr.decode(errors='replace')[-600:]}")
                results = json.loads(done.stdout)["results"]
            except (Failed, ValueError, KeyError) as e:
                if len(group) == 1:
                    answers[group[0]] = {"status": "engine", "reason": str(e)[:600]}
                else:
                    groups += [[n] for n in group]      # which one is it?
                continue
            answers.update(zip(group, results))
        return answers

    def definitions(self, answer):
        """--defsym for each name in the C that the program does not define, and the names that have no place."""
        links, lost = [], []
        for name, where in answer.get("refs", {}).items():
            if name in self.known or name == answer["name"]:
                continue
            # A function that the compiler brought along, such as __popcountdi2: the new program has it too, by name.
            helper = next((n for start, _, kind, n in self.table if start == int(where, 16) and kind in "tTW"
                           and n.startswith("__")), None) if name.startswith("fn_") else None
            if helper:
                links.append(f"-Wl,--defsym={name}={helper}")
                continue
            place = self.place(int(where, 16))
            if place is None:
                lost.append(f"{name}={where}")
            else:
                links.append(f"-Wl,--defsym={name}={place[0]}{place[1]:+}")
        return links, lost

    def compile_answer(self, function, answer, command, out, extra=()):
        source = out.removesuffix(".o") + ".c"
        original = programs.functions(self.program.tree)[function].decl.type.type
        code = as_called(answer["code"], answer["name"], programs.integer(original))
        (self.folder / source).write_text(PRELUDE + code)
        rename = [] if answer["name"] == function else [f"-D{answer['name']}={function}"]
        done = self.run([*command, "-std=gnu17", "-fpie" if self.config.pie else "-fno-pie", *extra, *rename, "-c",
                         source, "-o", out], check=False)
        return None if done.returncode == 0 else done.stderr.decode(errors="replace")

    def link(self, members, way, links, out, only=None):
        """A program with the functions of members replaced by the C for them; the linker's words if it fails.
        way: a name of JUDGES, or reordered, or apart, or arm64. only: replace this one, but link the C for all of them
        as before, so that everything lies where it lay with all replaced."""
        arm = way == "arm64"
        linkable = "linkable-arm.o" if arm else "linkable.o"
        self.run([OBJCOPY_ARM if arm else "objcopy", *[f"--weaken-symbol={f}" for f in ([only] if only else members)],
                  *(self.apart(linkable) if way == "apart" else []), linkable, f"swap-{way}.o"])
        linker = ARM_LINK if arm else self.lld(shuffled=way == "reordered")
        if way == "why":        # the sanitizer's library, which says what it found
            linker += ["-fsanitize=undefined"]
        tail = "-arm.o" if arm else ".o"
        kind = "gcc-O2" if way in ("reordered", "apart") else way
        defined = sorted({x for f in members for x in links[f]})
        answers = [f"answer-{kind}-{f}.o" for f in members]
        if only:        # the others' C gives way to the original
            for i, f in enumerate(members):
                if f != only:
                    weak = f"weak-{answers[i]}"
                    self.run([OBJCOPY_ARM if arm else "objcopy", f"--weaken-symbol={f}", answers[i], weak])
                    answers[i] = weak
        done = self.run([*linker, f"swap-{way}.o", "main" + tail, "rt" + tail, *answers, *defined, "-o", out],
                        check=False)
        return None if done.returncode == 0 else done.stderr.decode(errors="replace")

    def lld(self, shuffled=True):
        """How a program with a replacement is linked, if asked with the variables in another order. lld, because the
        GNU linker leaves an address unrelocated where --defsym names it for a position independent program. Its -O0
        keeps equal strings apart, where lld would otherwise have no address for a name inside one."""
        order = -1 if self.seed % 2 else self.seed % 1000 + 1
        shuffle = [f"-Wl,--shuffle-sections={s}={order}" for s in (".data*", ".bss*", ".rodata*")] if shuffled else []
        return [str(CLANG), f"--ld-path={LLVM_BIN}/ld.lld", *self.config.link(), "-Wl,-O0", *shuffle]

    def apart(self, obj):
        """What makes objcopy lay every variable on a page of its own, so that none is behind its neighbour."""
        listed = self.run(["objdump", "-h", "-w", obj]).stdout.decode()
        found = re.findall(r"^ *\d+ (\.(?:data|bss|rodata)\.\S+)", listed, re.M)
        return [f"--set-section-alignment={name}=4096" for name in found]

    def prepare_apart(self):
        self.run(["objcopy", *self.apart("program.o"), "program.o", "program-a.o"])
        self.run([*self.lld(shuffled=False), "program-a.o", "main.o", "rt.o", "-o", "original-a"])
        return execute(self.folder / "original-a", self.folder).same(self.expected)

    def prepare(self, way):
        """Whether the original does the same when built this way, so that a replacement can be judged by it."""
        if way not in self.ways:
            other = {"reordered": self.prepare_reordered, "apart": self.prepare_apart, "arm64": self.prepare_arm}
            try:
                self.ways[way] = way in JUDGES or other[way]()
            except Failed:
                if way != "arm64":      # which has no C library, only what runtime.c brings
                    raise
                self.ways[way] = False
        return self.ways[way]

    def prepare_reordered(self):
        self.run([*self.lld(), "program.o", "main.o", "rt.o", "-o", "original-r"])
        return execute(self.folder / "original-r", self.folder).same(self.expected)

    def prepare_arm(self):
        if emulator() is None or programs.aggregates_by_value(self.program.tree):
            return False
        flags = [f"-O{self.config.opt}", "-std=gnu17", "-w", "-fno-pic", "-fdata-sections"]
        (self.folder / "program-arm.c").write_text(self.program.source(wide=True))
        (self.folder / "main-arm.c").write_text(self.program.main(wide=True))
        for name, source in (("program", "program-arm.c"), ("main", "main-arm.c"), ("rt", HERE / "runtime.c")):
            self.run([*ARM, *flags, "-c", source, "-o", f"{name}-arm.o"])
        self.run([*ARM_LINK, "program-arm.o", "main-arm.o", "rt-arm.o", "-o", "original-arm"])
        if not execute(self.folder / "original-arm", self.folder, arm=True, timeout=10).same(self.expected):
            return False
        local = [n for _, _, kind, n in symbols("program-arm.o", self.folder) if kind.islower()
                 and kind not in "wv" and not n.startswith((".", "$"))]
        self.run([OBJCOPY_ARM, *[f"--globalize-symbol={n}" for n in local], "program-arm.o", "linkable-arm.o"])
        return True


def refusal(reason):
    """A reason without its numbers, to count by."""
    return re.sub(r"0x[0-9a-f]+|\b\d+\b", "N", reason)


def check_program(folder, program):
    """Leave out the calls from main() that have no defined meaning, and give the names of the functions that run.
    Raises Failed for a program that cannot be used."""
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    checks = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-ftrivial-auto-var-init=pattern"]
    while True:
        (folder / "program.c").write_text(program.source())
        (folder / "main.c").write_text(program.main())
        run([CLANG, "-O1", "-w", *checks, "-c", "program.c", "-o", "program.o"], folder)
        run([CLANG, "-O1", "-w", *checks, "-c", "main.c", "-o", "main.o"], folder)
        run([CLANG, "-O1", "-w", "-DFZ_TRACE", "-c", HERE / "runtime.c", "-o", "rt.o"], folder)
        run([CLANG, *checks, "program.o", "main.o", "rt.o", "-o", "checked"], folder)
        try:
            done = subprocess.run([str(folder / "checked")], capture_output=True, timeout=10,
                                  env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
        except subprocess.TimeoutExpired as e:
            marks = re.findall(rb"^M ([0-9a-f]+)", e.stderr or b"", re.M)
            done = None
        else:
            marks = re.findall(rb"^M ([0-9a-f]+)", done.stderr, re.M)
        if done is not None and done.returncode == 0:
            break
        step = int(marks[-1], 16) if marks else 0
        if step == 0:
            raise Failed("the program itself does not run cleanly")
        guilty = program.steps()[step][0]
        program.calls = [c for c in program.calls if c[0] != guilty]
    run([GCC, "-O0", "-w", "-finstrument-functions", "-c", "program.c", "-o", "program.o"], folder)
    run([GCC, "-O0", "-w", "-c", "main.c", "-o", "main.o"], folder)
    run([GCC, "-O1", "-w", "-DFZ_TRACE", "-c", HERE / "runtime.c", "-o", "rt.o"], folder)
    run([GCC, "-no-pie", "program.o", "main.o", "rt.o", "-o", "traced"], folder)
    traced = subprocess.run([str(folder / "traced")], capture_output=True, timeout=4, preexec_fn=limits)
    if traced.returncode or traced.stdout != done.stdout:
        raise Failed("gcc -O0 and clang with sanitizers do not agree")
    called = {int(a, 16) for a in re.findall(rb"^([0-9a-f]{16})$", traced.stderr, re.M)}
    return {name for address, _, _, name in symbols("traced", folder) if address in called}


def groups(program, members):
    """Parts of members in which no function names another, so that each is called by the original code and calls it,
    as if it alone were replaced."""
    have = programs.functions(program.tree)
    mentions = {f: set(re.findall(r"\w+", programs.write(have[f].body))) for f in members}
    found = []
    for f in members:
        for group in found:
            if not any(other in mentions[f] or f in mentions[other] for other in group):
                group.append(f)
                break
        else:
            found.append([f])
    return found


def run_way(build, members, way, links, only=None):
    """{function: what is different}, for the functions of members replaced, in this way of building."""
    out = f"swapped-{way}"
    said = build.link(members, way, links, out, only)
    if said is None:
        ran = execute(build.folder / out, build.folder, arm=way == "arm64", timeout=10 if way == "arm64" else 4)
        if ran.same(build.expected):
            return {}
        found = ran.difference(build.expected)
    else:
        if way == "arm64":
            return {}       # it needs a part of the x86-64 program that this build does not have
        lines = [l for l in said.splitlines() if "undefined" in l or "error" in l or "multiple" in l]
        found = "does not link: " + (lines or [said])[0][:300]
    if only or len(members) == 1:
        return {only or members[0]: found}
    each = {}
    for f in members:
        # One after the other; where the program ran, in the same layout, which a difference may depend on.
        each |= run_way(build, [f], way, links) if said is not None else run_way(build, members, way, links, f)
    if each or said is not None:       # names of two answers may clash, which is no fault of either
        return each
    return {f: "only together with others: " + found for f in members}


def bits(kind):
    """The width of an integer type named in C, or None."""
    found = re.fullmatch(r"(?:u?int(8|16|32|64)_t|bool|_Bool)", kind.removeprefix("const ").strip())
    return None if found is None else int(found[1] or 1)


def needed(build, members, way, links):
    """Of functions that fail only together, those without which it would not. They fail together; the others only
    stood by."""
    kept = list(members)
    for f in members:
        rest = [x for x in kept if x != f]
        if rest and (build.link(rest, way, links, "swapped-needed") is not None
                     or not execute(build.folder / "swapped-needed", build.folder, timeout=4).same(build.expected)):
            kept = rest
    return kept


def as_called(code, name, wanted):
    """C whose `name` can be called by the original code. The engine may declare a type narrower than the original's:
    for a parameter, because only its low part is used; for the result, because it always fits. A C caller of the answer
    would convert the values, but the original caller passes and reads whole registers, and the compiler of the answer
    may count on the other side of a narrow one having widened it. So a function that takes the registers as they are
    and converts them stands in front, as the judge does it. wanted: the integer type of the original's result, or None.
    """
    found = re.search(rf"^([\w ]+?) {name}\((.*)\) \{{$", code, re.M)
    if not found:
        return code
    result, listed = found[1], [] if found[2] in ("", "void") else found[2].split(", ")
    names = [p.split()[-1].lstrip("*") for p in listed]
    types = [p.rsplit(" ", 1)[0] for p in listed]
    narrow = [bool(bits(t)) and bits(t) < 32 and "*" not in p for t, p in zip(types, listed)]
    short = wanted is not None and bits(result) is not None and bits(result) < bits(wanted)
    if not (any(narrow) or short) or not all(re.fullmatch(r"\w+", n) for n in names):
        return code
    taken = ", ".join(f"uint64_t {n}" if small else p for n, p, small in zip(names, listed, narrow)) or "void"
    passed = ", ".join(f"({t}){n}" if small else n for n, t, small in zip(names, types, narrow))
    inner = code[:found.start()] + code[found.start():].replace(f" {name}(", f" fz_answer_{name}(", 1)
    body = ("" if result == "void" else "return ") + f"fz_answer_{name}({passed});"
    return f"{inner}\n{wanted if short else result} {name}({taken}) {{\n    {body}\n}}\n"


def narrow_prototype(code):
    """Whether a callee is declared with a parameter narrower than int. GCC and Clang then differ in who widens the
    value, so C built by one and calling code of the other may differ without being wrong."""
    for line in code.splitlines():
        found = re.match(r"^extern [\w ]*?[ *]\w+\((.*)\);$", line)
        if found and re.search(r"(^|, )(const )?(u?int(8|16)_t|u?char|u?short|bool|_Bool)\b(?! ?\*)", found[1]):
            return True
    return False


def why_it_stops(build, members, answers, links):
    """What the sanitizer says about the C of these functions in place: the first thing it finds undefined, "" if
    nothing."""
    for function in members:
        if build.compile_answer(function, answers[function], [str(CLANG), "-O1", "-fsanitize=undefined"],
                                f"answer-why-{function}.o"):
            return "does not compile with the sanitizer"
    if build.link(members, "why", links, "swapped-why") is not None:
        return "does not link with the sanitizer"
    try:
        said = subprocess.run([str(build.folder / "swapped-why")], cwd=build.folder, capture_output=True, timeout=20,
                              preexec_fn=limits).stderr.decode(errors="replace")
    except subprocess.TimeoutExpired as e:
        said = (e.stderr or b"").decode(errors="replace")
    found = re.search(r"runtime error: (.*)", said)
    return found[1][:200] if found else ""


def undefined_kind(said):
    """The sorts of undefined behaviour that are counted."""
    if re.search(r"signed integer overflow|negation of .* cannot be represented|division of .* cannot be represented",
                 said):
        return "signed overflow"
    if "through pointer to incorrect function type" in said:
        return "call with another type"
    if re.search(r"shift", said):
        return "shift"
    if re.search(r"pointer (index|overflow)|offset .*pointer|pointer expression|to null pointer|applying (non-)?zero offset|"
                 r"(addition|subtraction) of unsigned offset", said):
        return "pointer arithmetic"
    return "other"


def judge(build, answers, called, arm=True, only=None):
    """One result for each function of build.names. only: the ways of building that are to be tried."""
    results, links, candidates = {}, {}, []
    tried = [*JUDGES, "reordered", "apart", "arm64"] if only is None else only
    compilers = {w: c for w, c in JUDGES.items()
                 if w in tried or (w == "gcc-O2" and {"reordered", "apart"} & set(tried)) or not tried}
    arm = arm and build.prepare("arm64")
    for f in build.names:
        answer = answers[f]
        result = results[f] = {"function": f, "warnings": answer.get("warnings", []), "kind": "right", "detail": ""}
        if answer["status"] != "ok":
            result["detail"] = answer.get("reason", answer["status"])
            refused = answer["status"] == "refused" and "fault in Syringe" not in result["detail"]
            result["kind"] = "refused" if refused else "engine"
            continue
        links[f], lost = build.definitions(answer)
        if lost:
            result.update(kind="unlinked", detail=f"no place for {', '.join(lost)}")
            continue
        for way, command in compilers.items():
            said = build.compile_answer(f, answer, command, f"answer-{way}-{f}.o")
            if said:
                errors = [l for l in said.splitlines() if "error" in l]
                result.update(kind="nobuild", detail=f"{way}: {(errors or [said])[0][:300]}")
                break
        if result["kind"] != "right":
            continue
        if f not in called:
            result["kind"] = "unreached"
        else:
            candidates.append(f)
    if arm:
        for f in list(candidates):
            said = build.compile_answer(f, answers[f], [*ARM, "-O2"], f"answer-arm64-{f}.o", extra=["-fno-pie"])
            results[f]["arm"] = not said
    wrong, stopped = collections.defaultdict(dict), {}
    for group in groups(build.program, candidates):
        for way in tried:
            members = [f for f in group if way != "arm64" or results[f].get("arm")]
            # The other ways of building are for what the first two cannot show.
            if way not in JUDGES:
                members = [f for f in members if f not in wrong]
            if members and build.prepare(way):
                failed = run_way(build, members, way, links)
                together = [f for f, found in failed.items() if found.startswith("only together")]
                culprits = needed(build, together, way, links) if together and way != "arm64" else together
                # What fails only together is warned about if one of them is.
                beside = [f"with {g}: {w}" for g in culprits for w in answers[g].get("warnings", [])]
                for f in culprits:
                    if not results[f]["warnings"]:
                        results[f]["warnings"] = beside[:3]
                for f, found in failed.items():
                    if f in together and f not in culprits:
                        continue
                    wrong[f][way] = found
                    if way == "traps":      # what was in place when it stopped
                        stopped[f] = culprits if f in together else [f]
    for f, found in wrong.items():
        other = "clang-O2" if build.config.compiler == "gcc" else "gcc-O2"
        others = {"clang-O2", "traps"} if other == "clang-O2" else {other}
        kind = "unlinked" if all(d.startswith("does not link") for d in found.values()) else "wrong"
        if "traps" in found and not found["traps"].startswith("does not link"):
            said = why_it_stops(build, stopped[f], answers, links)
            if said:
                results[f]["undefined"] = said
        if set(found) <= others and other in found and narrow_prototype(answers[f]["code"]):
            kind = "convention"
        results[f].update(kind=kind, detail="; ".join(f"{k}: {v}" for k, v in found.items()), ways=sorted(found))
    return [results[f] for f in build.names]
