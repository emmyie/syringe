"""Compile test programs and their variants, inside the sandbox, at fixed paths so that builds repeat exactly."""
import dataclasses
import os
import pathlib
import shlex

from . import sandbox, truth
from .common import GATE_DIR, JudgeError, sha256_bytes, sha256_file
from .generate import EXTERNS, Names, ctype, module_source, renamed_names
from .harness import driver_source, function_constants

RUNTIME = GATE_DIR / "runtime"
VARIANTS = ("plain", "renamed", "stripped", "reordered", "rebased", "pie")
COMPILERS = ("gcc", "clang")
OPT_LEVELS = ("O0", "O1", "O2", "O3", "Os")

COMPILE_LIMITS = sandbox.Limits(cpu_s=120, wall_s=600, memory_mb=4096, processes=256, output_mb=256)


class Toolchain:
    def __init__(self, clang):
        clang = pathlib.Path(clang)
        if clang.is_relative_to("/usr"):
            self.binds, inside = [], clang
        else:
            # Clang outside /usr: show its own tree to the sandbox, and nothing else.
            parts = clang.parts
            root = pathlib.Path(*parts[:parts.index("llvm") + 1]) if "llvm" in parts else clang.parent.parent
            self.binds, inside = [(root, "/opt/llvm")], pathlib.Path("/opt/llvm") / clang.relative_to(root)
        self.cc = {"gcc": "/usr/bin/gcc", "clang": str(inside)}
        self.llvm_bin = inside.parent

    def run(self, directory, script, limits=COMPILE_LIMITS, env=None):
        """Run a shell script with the directory as /build."""
        return sandbox.run(["/usr/bin/sh", "-c", "set -e\n" + script], limits=limits, read_only=self.binds,
                           writable=[(directory, "/build")], cwd="/build", env=env)

    def must(self, directory, script, what, **kwargs):
        result = self.run(directory, script, **kwargs)
        if result.code != 0 or result.timed_out:
            raise JudgeError(f"{what} failed (exit {result.code}): {result.stderr.decode(errors='replace')[-2000:]}")
        return result


def command(*parts):
    return shlex.join(map(str, parts))


def link_flags(variant):
    if variant == "pie":
        return ["-pie"]
    flags = ["-no-pie"]
    if variant == "rebased":
        flags.append("-Wl,-Ttext-segment=0x20000000")
    return flags


@dataclasses.dataclass
class Build:
    """One program: a module, compiled by one compiler at one level, in one variant."""
    directory: pathlib.Path
    compiler: str
    opt: str
    variant: str
    names: Names
    link: list
    program: pathlib.Path = None        # with debug info; never shown to an engine
    engine_input: pathlib.Path = None   # what the engine gets
    truth: dict = None
    visible: set = None                 # symbols a reader of engine_input can see in the program part
    functions_at: dict = None           # start address -> symbol name (module and outside functions)
    objects: list = None                # (address, size, name) of module globals
    hashes: dict = None
    traces: dict = None                 # function key -> SHA-256 of the original's trace
    tapes: dict = dataclasses.field(default_factory=dict)   # function key -> the file of its chosen inputs


def write_sources(directory, module, names, variant, seed):
    order = f"{seed}|order" if variant == "reordered" else None
    (directory / "module.c").write_text(module_source(module, names, order))
    (directory / "driver.c").write_text(driver_source(module, names, function_constants(module)))
    for name in ("gate_rt.c", "gate_rt.h", "guide.c", "observers.c"):
        (directory / name).write_bytes((RUNTIME / name).read_bytes())


def observer_defines(names):
    return [f"-D{key}={names(key)}" for key in EXTERNS if names(key) != key]


def compiler_faults(compiler, opt):
    """Flags that keep a compiler away from a fault of its own. An original that does not do what its source says
    cannot be a reference."""
    # GCC 14.2 splits a do-while loop on a comparison in its body and then loses the loop's own end: it runs ten
    # times where the source says once. tests/data/gcc_split_loops.c shows it.
    return ["-fno-split-loops"] if compiler == "gcc" and opt == "O3" else []


def build(toolchain, directory, module, compiler, opt, variant, seed):
    directory.mkdir(parents=True)
    names = renamed_names(module, seed) if variant == "renamed" else Names()
    write_sources(directory, module, names, variant, seed)
    cc, helper = toolchain.cc[compiler], toolchain.cc["clang"]
    pic = "-fpie" if variant == "pie" else "-fno-pie"
    link = link_flags(variant)
    strip = "--strip-all" if variant == "stripped" else "--strip-debug"
    script = "\n".join([
        command(cc, "-std=gnu17", "-g", f"-{opt}", *compiler_faults(compiler, opt), "-fno-common", "-w", pic, "-c",
                "module.c", "-o", "module.o"),
        # The driver is always built by Clang: callers must widen narrow arguments the way Clang's callees expect.
        command(helper, "-std=gnu17", "-O1", "-fpie", "-c", "driver.c", "-o", "driver.o"),
        command(helper, "-std=gnu17", "-O1", "-fpie", "-c", "gate_rt.c", "-o", "gate_rt.o"),
        command(cc, "-std=gnu17", "-O1", "-fpie", *observer_defines(names), "-c", "observers.c", "-o", "observers.o"),
        command(cc, "driver.o", "gate_rt.o", "observers.o", "module.o", *link, "-Wl,--build-id=none", "-o", "program"),
        command("cp", "program", "engine_input"),
        command("strip", strip, "engine_input"),
    ])
    toolchain.must(directory, script, f"building {directory.name}")
    result = Build(directory, compiler, opt, variant, names, link,
                   program=directory / "program", engine_input=directory / "engine_input")

    function_names = {f.key: names(f.key) for f in module.functions}
    global_names = {g.key: names(g.key) for g in module.globals}
    result.truth = truth.extract(result.program, "module.c", list(function_names.values()),
                                 list(global_names.values()))
    check_truth(module, names, result.truth)

    program_part = set(function_names.values()) | set(global_names.values()) | {names(key) for key in EXTERNS}
    table = truth.symbols(result.program)
    result.functions_at = {row["value"]: row["name"] for row in table
                           if row["type"] == "FUNC" and row["name"] in program_part}
    result.objects = sorted((t["address"], t["size"], name) for name, t in result.truth["globals"].items())
    shown = truth.symbols(result.engine_input) + truth.symbols(result.engine_input, ".dynsym")
    result.visible = {row["name"] for row in shown} & program_part
    result.hashes = {name: sha256_file(directory / name)
                     for name in ("module.c", "driver.c", "program", "engine_input")}
    return result


def check_truth(module, names, found):
    """Debug info must agree with the source that was generated, or it is not truth."""
    for f in module.functions:
        got = found["functions"][names(f.key)]
        want = [f"ptr({p.type})" if p.kind == "ptr" else p.type for p in f.params]
        if [p["type"] for p in got["parameters"]] != want:
            raise JudgeError(f"{f.key}: debug info gives parameters {got['parameters']}, the source has {want}")
        returns = "void" if f.ret is None else f"ptr({f.ret[4:]})" if f.ret.startswith("ptr:") else f.ret
        if got["return"] != returns:
            raise JudgeError(f"{f.key}: debug info gives return type {got['return']}, the source has {returns}")
    for g in module.globals:
        want = {"scalar": g.type, "array": f"arr({g.type},{g.length})", "ptr": f"ptr({g.type})"}[g.kind]
        got = found["globals"][names(g.key)]["type"]
        if got != want:
            raise JudgeError(f"{g.key}: debug info gives type {got}, the source has {want}")


# -- running the originals ----------------------------------------------------------------------------------

def function_index(key):
    return int(key[1:])


# How many inputs are tried in the search for ones that reach something new.
GUIDED_TRIES = 20000


def remove(directory, *patterns):
    """Delete what a step left behind and nothing later reads: a whole gate has thousands of builds."""
    for pattern in patterns:
        for path in directory.glob(pattern):
            path.unlink()


# What write_sources puts in a build folder. Proving the originals needs them in one folder of a module.
SOURCES = ("*.c", "*.h", "*.s")


def guide(toolchain, build_, seeds, count, limits, shared):
    """Inputs that reach something new in one of the original programs: {key: file}. It is done on the source of
    the original and before any engine is asked, so it says nothing about an answer and gives nothing away."""
    clang = toolchain.cc["clang"]
    toolchain.must(build_.directory, "\n".join([
        command(clang, "-std=gnu17", "-O0", "-w", "-fsanitize-coverage=trace-pc-guard,trace-cmp", "-c", "module.c",
                "-o", "guided.o"),
        command(clang, "-std=gnu17", "-O2", "-c", "guide.c", "-o", "guide.o"),
        command(clang, "driver.o", "gate_rt.o", "observers.o", "guided.o", "guide.o", "-no-pie", "-o", "guide"),
        *[f"GATE_GUIDE={GUIDED_TRIES} ./guide {function_index(key)} {seed} {count} > tapes-{function_index(key)}"
          for key, seed in seeds.items()],
        # The search runs a function far more often than a test run does: its limits are wider.
    ]), "looking for inputs", limits=dataclasses.replace(limits, cpu_s=limits.cpu_s * 4,
                                                         wall_s=limits.wall_s * 4 * len(seeds)))
    # Kept in one place for all builds of the module: they are the larger part of what a build folder would hold.
    shared.mkdir(parents=True)
    kept = {key: shared / f"tapes-{function_index(key)}" for key in seeds}
    for path in kept.values():
        (build_.directory / path.name).replace(path)
    remove(build_.directory, "guide", "guide.o", "guided.o")
    return kept


def place_tapes(directory, tapes):
    """Give a build folder the chosen inputs under their names, as links: no second copy."""
    for key, path in tapes.items():
        target = directory / f"tapes-{function_index(key)}"
        target.unlink(missing_ok=True)
        os.link(path, target)


def run_all(toolchain, build_, program, seeds, count, limits, env=None, profile=False, stop=None):
    """Run every function of a program; returns {key: SHA-256 of its trace}. A failure is the judge's fault. With
    stop, only that many of the run's inputs are made."""
    if stop and stop < count:
        env = {**(env or {}), "GATE_STOP": str(stop)}
    made = min(stop or count, count)
    place_tapes(build_.directory, build_.tapes)
    lines = []
    for key, seed in seeds.items():
        prefix = f"LLVM_PROFILE_FILE=/build/{key}.profraw " if profile else ""
        if key in build_.tapes:
            prefix += f"GATE_TAPES=tapes-{function_index(key)} "
        lines.append(f"echo F {key}\n{prefix}./{program} {function_index(key)} {seed} {count}")
    # CPU time is limited per process; the clock runs for all the functions together.
    limits = dataclasses.replace(limits, wall_s=limits.wall_s * len(seeds))
    result = toolchain.run(build_.directory, "\n".join(lines), limits=limits, env=env)
    if result.code != 0 or result.timed_out:
        raise JudgeError(f"a test program failed by itself ({build_.directory.name}/{program}, exit {result.code}): "
                         f"{result.stderr.decode(errors='replace')[:2000]}")
    traces, current = {}, None
    for line in result.stdout.split(b"\n"):
        if line.startswith(b"F "):
            current = line[2:].decode()
            traces[current] = []
        elif line and current:
            traces[current].append(line)
    for key in seeds:
        if len(traces.get(key, [])) != made + 1 or traces[key][-1] != f"E {made}".encode():
            raise JudgeError(f"{build_.directory.name}: the trace of {key} is incomplete")
    return {key: sha256_bytes(b"\n".join(value)) for key, value in traces.items()}


def sanitizer_traces(toolchain, build_, seeds, count, limits):
    """The same program under AddressSanitizer and UndefinedBehaviorSanitizer. It must say the same."""
    clang = toolchain.cc["clang"]
    toolchain.must(build_.directory,
                   command(clang, "-std=gnu17", "-O1", "-g", "-w", "-fsanitize=address,undefined",
                           # The driver calls functions through a wider prototype, on purpose.
                           "-fno-sanitize=function", "-fno-sanitize-recover=all", "-ftrivial-auto-var-init=pattern",
                           *observer_defines(build_.names), "module.c", "driver.c", "gate_rt.c", "observers.c",
                           "-o", "sanitized"), "building with sanitizers")
    unlimited = sandbox.Limits(cpu_s=limits.cpu_s * len(seeds) * 4, wall_s=600, memory_mb=None, processes=256,
                               output_mb=limits.output_mb)
    return run_all(toolchain, build_, "sanitized", seeds, count, unlimited,
                   env={"ASAN_OPTIONS": "detect_leaks=0", "UBSAN_OPTIONS": "print_stacktrace=1"})


def branch_coverage(toolchain, build_, seeds, count, limits):
    """How many of the source's branches the inputs reach: (covered, total)."""
    import json
    clang = toolchain.cc["clang"]
    toolchain.must(build_.directory, "\n".join([
        command(clang, "-std=gnu17", "-O0", "-w", "-fprofile-instr-generate", "-fcoverage-mapping",
                "-c", "module.c", "-o", "covered.o"),
        command(clang, "driver.o", "gate_rt.o", "observers.o", "covered.o", "-no-pie", "-fprofile-instr-generate",
                "-o", "covered"),
    ]), "building for coverage")
    run_all(toolchain, build_, "covered", seeds, count, limits, profile=True)
    profiles = [f"{key}.profraw" for key in seeds]
    result = toolchain.must(build_.directory, "\n".join([
        command(toolchain.llvm_bin / "llvm-profdata", "merge", "-o", "merged.profdata", *profiles),
        command(toolchain.llvm_bin / "llvm-cov", "export", "-summary-only", "./covered",
                "-instr-profile=merged.profdata", "/build/module.c"),
    ]), "reading coverage")
    branches = json.loads(result.stdout)["data"][0]["totals"]["branches"]
    return branches["covered"], branches["count"]
