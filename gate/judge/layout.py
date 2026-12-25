"""Another layout of the globals, for builds of the original source that only have to behave the same.

An answer is linked with the original's globals. Where the linker put them next to each other, an answer can reach
one through the name of another: out of bounds in C, and right only as long as the distance stays. Here the globals
come from a file of their own, in the reverse order, each at another multiple of SLOT, so that no two of them keep a
distance that a build by GCC or Clang has.
"""
from .common import JudgeError
from .generate import bits, _Printer

SLOT = 1 << 16   # one global's share: more than all globals of a module take in a build made as usual
PAGE = 4096      # what follows a global in its slot


def size_of(g):
    return 8 if g.kind == "ptr" else bits(g.type) // 8 * g.length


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
