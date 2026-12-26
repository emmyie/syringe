"""The judge, broken on purpose. The self-check runs this to see that the gate then fails.

    python3 broken_judge.py NAME ARGUMENTS-OF-run.py...
"""
import atexit
import pathlib
import shutil
import sys
import tempfile

GATE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(GATE))
sys.dont_write_bytecode = True
sys.pycache_prefix = "/dev/null/none"

import run  # noqa: E402
from judge import build, compare, generate, harness, runner  # noqa: E402


def replace_once(text, old, new):
    if old not in text:
        raise SystemExit(f"broken_judge: cannot find {old!r}; the self-check is out of step with the judge")
    return text.replace(old, new)


def patch_runtime(name, old, new):
    folder = pathlib.Path(tempfile.mkdtemp(prefix="gate-broken-"))
    atexit.register(shutil.rmtree, folder, True)
    shutil.copytree(build.RUNTIME, folder, dirs_exist_ok=True)
    (folder / name).write_text(replace_once((folder / name).read_text(), old, new))
    build.RUNTIME = folder
    return folder


def patch_driver(change):
    real = harness.driver_source
    build.driver_source = lambda *args: change(real(*args))


def blind():
    """The comparison says yes to everything that runs."""
    compare.Candidate._run = lambda self, *args: ("passed", "")


def always_wrong():
    """The comparison says no to everything."""
    compare.Candidate._run = lambda self, *args: ("wrong", "no")


def forgets_return():
    patch_driver(lambda text: replace_once(text, 'gate_field("return", &result, sizeof result);', "(void)result;"))


def forgets_globals():
    def change(text):
        start = text.index("void gate_snapshot(void)")
        end = text.index("void gate_disturb(")      # what code outside does stays as it is
        return text[:start] + "void gate_snapshot(void)\n{\n}\n\n" + text[end:]
    patch_driver(change)


def forgets_memory():
    patch_driver(lambda text: "\n".join(
        line for line in text.split("\n")
        if 'gate_field("buffer_' not in line and 'gate_field("edge_' not in line))


def deaf_to_calls():
    """One outside function records nothing and changes nothing, so an extra call to it goes unseen."""
    patch_runtime("observers.c", '''    begin(1);
    gate_value("arg", (uint32_t)a);
    gate_value("arg", b);
    outside(b ^ (uint32_t)a);''', "    (void)a;\n    (void)b;\n    (void)begin;")


def dull_inputs():
    """Every input is zero."""
    patch_runtime("gate_rt.c", "value = drawn_value(value & mask) & mask;", "value = drawn_value(value & mask) & 0;")


def undefined_originals():
    """The generator writes a program with undefined behaviour."""
    real = generate.module_source

    def source(module, names, order_seed=None):
        text = real(module, names, order_seed)
        head = text.rindex("\n{\n") + 3
        return text[:head] + "    { volatile int big = 2147483647; volatile int more = big + 1; (void)more; }\n" \
            + text[head:]

    build.module_source = source


def two_minds():
    """The builds of the original do not agree."""
    real = runner.Inputs.prove_originals
    runner.Inputs.prove_originals = lambda self: (["the builds behave differently"], real(self)[1])


if __name__ == "__main__":
    {f.__name__: f for f in (blind, always_wrong, forgets_return, forgets_globals, forgets_memory, deaf_to_calls,
                             dull_inputs, undefined_originals, two_minds)}[sys.argv[1]]()
    sys.exit(run.main(sys.argv[2:]))
