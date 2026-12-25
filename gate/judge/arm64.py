"""The second processor. Every answer that passes on x86-64 must also pass on ARM64: the original source and the
answer are both compiled for ARM64 and run under an emulator. Machine code copied out of the x86-64 program, in
whatever form an answer carries it, cannot run there.

No ARM64 system files are needed: Clang compiles for ARM64 by itself, and the test programs bring their own few
library functions (runtime/free). The emulator is pinned in gate/deps.json and is unpacked from the checked
archive for every run.
"""
import json
import pathlib
import shutil
import tarfile

from . import build, common, layout, sandbox
from .common import GATE_DIR, JudgeError, sha256_bytes, sha256_file

TARGET = "--target=aarch64-linux-gnu"
# -fsigned-char: plain char means what it means on x86-64.
COMPILE = [TARGET, "-ffreestanding", "-fsigned-char", "-fno-pie", "-fno-stack-protector", "-mno-outline-atomics"]
LINK = [TARGET, "-nostdlib", "-static", "-fuse-ld=lld", "-Wl,--build-id=none"]
OBJECTS = ("driver.o", "gate_rt.o", "observers.o", "libc.o", "globals.o")
EMULATOR = "qemu-aarch64"
SLOWER = 4  # how much longer an emulated program may take than a native one


def archive_path(item):
    return common.SOURCE_DIR / "out" / "deps" / item["sha256"][:16] / item["url"].rsplit("/", 1)[1]


def pin():
    return json.loads((GATE_DIR / "deps.json").read_text())["qemu"]


class Emulator:
    """qemu-aarch64 from the pinned archive, unpacked into the work folder of one run."""

    def __init__(self, work):
        item = pin()
        path = archive_path(item)
        if not path.exists():
            raise JudgeError("the ARM64 emulator is not there; run gate/fetch.py")
        if sha256_file(path) != item["sha256"]:
            raise JudgeError(f"{path.name} does not have the pinned hash; delete it and run gate/fetch.py")
        folder = pathlib.Path(work) / "emulator"
        folder.mkdir()
        with tarfile.open(path) as archive:
            member = archive.extractfile(EMULATOR)
            if member is None:
                raise JudgeError(f"{path.name} holds no {EMULATOR}")
            with open(folder / EMULATOR, "wb") as out:
                shutil.copyfileobj(member, out)
        (folder / EMULATOR).chmod(0o555)
        self.binds = [(folder, "/emulator")]

    def argv(self, program, arguments):
        # This build of the emulator takes the word after the program as the program's own name.
        return [f"/emulator/{EMULATOR}", program, "program", *map(str, arguments)]

    def limits(self, limits):
        # The emulator reserves a large range of addresses for itself, so no limit on address space.
        return sandbox.Limits(cpu_s=limits.cpu_s * SLOWER, wall_s=limits.wall_s * SLOWER, memory_mb=None,
                              processes=limits.processes, output_mb=limits.output_mb)


def free_files(directory):
    """Our own small C library, placed beside the sources."""
    shutil.copytree(GATE_DIR / "runtime" / "free", directory / "free")


def system_flags(where):
    return ["-nostdlibinc", "-isystem", where]


class Reference:
    """The original source, built for ARM64, with its globals laid out anew (see layout.py).

    The module is built with optimisation as high as that of any original. Where a Clang original does not use an
    argument, its callers never set it, and an answer can only pass anything. A build of the source that still reads
    the argument there would turn a right answer down."""

    def __init__(self, toolchain, emulator, directory, module, names):
        directory.mkdir(parents=True)
        build.write_sources(directory, module, names, "plain", "")
        layout.lay_apart(directory, module, names)
        free_files(directory)
        clang = toolchain.cc["clang"]
        compile_ = [clang, "-std=gnu17", *COMPILE, *system_flags("free"), "-w"]
        lines = [build.command(*compile_, "-O3" if source == "module" else "-O1",
                               *(build.observer_defines(names) if source == "observers" else []),
                               "-c", f"{source}.c", "-o", f"{source}.o")
                 for source in ("module", "driver", "gate_rt", "observers")]
        lines.append(build.command(*compile_, "-c", "globals.s", "-o", "globals.o"))
        lines.append(build.command(*compile_, "-O2", "-fno-builtin", "-c", "free/libc.c", "-o", "libc.o"))
        lines.append(build.command(clang, *LINK, *OBJECTS, "module.o", "-o", "program"))
        toolchain.must(directory, "\n".join(lines), f"building {directory.name} for ARM64")
        self.directory, self.emulator, self.program = directory, emulator, directory / "program"
        self.tapes = {}

    def run_all(self, seeds, count, limits):
        """{function key: SHA-256 of its trace}, as build.run_all gives it for the x86-64 builds."""
        build.place_tapes(self.directory, self.tapes)
        limits = self.emulator.limits(limits)
        traces = {}
        for key, seed in seeds.items():
            result = self.execute("/build/program", self.program, key, seed, count, limits)
            lines = result.stdout.rstrip(b"\n").split(b"\n")
            if result.code != 0 or result.timed_out or lines[-1] != f"E {count}".encode():
                raise JudgeError(f"the ARM64 test program failed by itself ({self.directory.name}, {key}, exit "
                                 f"{result.code}): {result.stderr.decode(errors='replace')[:1000]}")
            traces[key] = sha256_bytes(b"\n".join(lines))
        return traces

    def execute(self, inside, program, key, seed, count, limits, env=None):
        binds = [*self.emulator.binds, (program, inside)]
        if key in self.tapes:
            binds.append((self.directory / f"tapes-{build.function_index(key)}", "/build/tapes"))
            env = {**(env or {}), "GATE_TAPES": "/build/tapes"}
        return sandbox.run(self.emulator.argv(inside, (build.function_index(key), seed, count)), limits=limits,
                           read_only=binds, env=env)
