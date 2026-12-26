"""Another layout of the globals, for builds of the original source that only have to behave the same.

An answer is linked with the original's globals. Where the linker put them next to each other, an answer can reach
one through the name of another: out of bounds in C, and right only as long as the distance stays. Here the globals
come from a file of their own, in the reverse order, each at another multiple of SLOT, so that no two of them keep a
distance that a build by GCC or Clang has.
"""
import copy

from . import build
from .common import JudgeError
from .generate import bits, ctype, _Printer

SLOT = 1 << 16   # one global's share: more than all globals of a module take in a build made as usual
PAGE = 4096      # what follows a global in its slot


def size_of(g):
    return 8 if g.kind == "ptr" else bits(g.type) // 8 * g.length


def behind(module, names, addresses):
    """(array, the global that lies right behind it), as keys, where addresses says where each global is."""
    at = {addresses[names(g.key)]["address"]: g.key for g in module.globals}
    ends = [(g.key, addresses[names(g.key)]["address"] + size_of(g)) for g in module.globals if g.kind == "array"]
    return [(key, at[end]) for key, end in ends if end in at]


def lay_apart(directory, module, names):
    """In a folder that write_sources filled: module.c only declares the globals, and globals.s defines them."""
    printer = _Printer(module, names)
    source = (directory / "module.c").read_text()
    declarations = [printer.global_declaration(g) for g in module.globals]
    defined = "".join(f"{d};\n" for d in declarations)
    if source.count(defined) != 1:
        raise JudgeError("module.c does not define its globals where they are expected")
    (directory / "module.c").write_text(source.replace(defined, "".join(f"extern {d};\n" for d in declarations)))
    text = ['.section .note.GNU-stack,"",%progbits\n', '.section .bss.gate,"aw",%nobits\n']
    for g in reversed(module.globals):
        name, size = names(g.key), size_of(g)
        if size > SLOT - PAGE:
            raise JudgeError(f"{g.key} is too large to be laid apart")
        # The global ends where its last page begins.
        text.append(f".balign {SLOT}\n.zero {SLOT - PAGE - size}\n.globl {name}\n.type {name}, %object\n"
                    f".size {name}, {size}\n{name}:\n.zero {size + PAGE}\n")
    (directory / "globals.s").write_text("".join(text))


OBJECTS = ("driver.o", "gate_rt.o", "observers.o", "globals.o")


class Reference:
    """The original source built once more: its globals apart, and the pages behind them and behind the pointer
    arguments closed.

    The module is built with optimisation as high as that of any original. Where a Clang original does not use an
    argument, its callers never set it, and an answer can only pass anything. A build of the source that still reads
    the argument there would turn a right answer down."""

    def __init__(self, directory, module, names):
        directory.mkdir(parents=True)
        build.write_sources(directory, module, names, "plain", "")
        lay_apart(directory, module, names)
        self.directory, self.program = directory, directory / "program"
        self.tapes = {}

    def build_program(self, toolchain, names, compiler, flags, link, objects=OBJECTS, more=()):
        compile_ = [compiler, "-std=gnu17", *flags, "-DGATE_FENCES", "-w"]
        lines = [build.command(*compile_, "-O3" if source == "module" else "-O1",
                               *(build.observer_defines(names) if source == "observers" else []),
                               "-c", f"{source}.c", "-o", f"{source}.o")
                 for source in ("module", "driver", "gate_rt", "observers")]
        lines.append(build.command(*compile_, "-c", "globals.s", "-o", "globals.o"))
        lines += [build.command(*compile_, *line) for line in more]
        lines.append(build.command(compiler, *link, *objects, "module.o", "-o", "program"))
        toolchain.must(self.directory, "\n".join(lines), f"building {self.directory.name} with its globals apart")


def _extend_narrow_parameters(module):
    """A copy of the module whose functions take only the narrow part of a narrow parameter from the caller. Clang
    on x86-64 counts on the caller to have extended it, GCC does not, and ARM64 promises nothing. An answer that
    calls one of these functions declares it with whatever signedness or width it could tell from the program, so
    a build that counts on the extension would turn down right answers about programs that GCC built. The builds by
    Clang themselves still count on it."""
    module = copy.deepcopy(module)
    for function in module.functions:
        narrow = [p for p in function.params if p.kind == "val" and bits(p.type) < 32]
        function.body[:0] = [("raw", f"{{ volatile {ctype(p.type)} narrow = $0; $0 = narrow; }}", (p.key,))
                             for p in narrow]
    return module


def native(toolchain, directory, module, names):
    """For x86-64, where an answer is run a third time (see compare.py)."""
    reference = Reference(directory, _extend_narrow_parameters(module), names)
    reference.build_program(toolchain, names, toolchain.cc["clang"], ["-fno-pie", "-fno-stack-protector"],
                            ["-no-pie", "-Wl,--build-id=none"])
    return reference
