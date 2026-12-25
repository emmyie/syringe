"""Make the answer lists of the fake engines: build the programs of a gate again and write down their source.

This is test equipment for the judge. It is not part of the judge and no real engine gets anything from it.
"""
import concurrent.futures
import json
import pathlib
import shutil
import sys
import tempfile

GATE = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(GATE), str(GATE / "fakes")]
sys.dont_write_bytecode = True
sys.pycache_prefix = "/dev/null/none"

import fake_common  # noqa: E402
from judge import build, common, gatefile, generate, runner  # noqa: E402


def answers_for(inputs, program):
    """address -> (entry, mutated entry or None) for one program."""
    made = inputs.builds[program]
    cases = [c for c in inputs.cases if c.program == program]
    module = inputs.modules[cases[0].module]
    result = {}
    for case in cases:
        function = module.function(case.function)
        address = hex(inputs.address(case))

        def entry(f, comment=""):
            symbols = [made.names(k) for k in [g.key for g in module.globals] + [x.key for x in module.functions]]
            if set(symbols) <= made.visible:
                answer = {"name": made.names(f.key), "refs": {},
                          "code": generate.function_source(module, f, made.names)}
            else:
                full = inputs.reference_answer(case, f)
                answer = {"name": full["name"], "code": full["code"],
                          "refs": {k: hex(v) for k, v in full["refs"].items()}}
            answer["code"] += comment
            return answer

        # A wrong answer that is certain to behave differently: a one-token change may change nothing.
        kinds = list(generate.CERTAIN_FAULTS)
        common.Rng(f"wrong|{case.module}|{case.function}").shuffle(kinds)
        changed = next((c for c in (generate.certain_fault(module, function, kind) for kind in kinds) if c), None)
        choose = changed and common.Rng(f"few|{case.module}|{case.function}").below(4) == 0
        result[address] = (entry(function), entry(changed, "/* planted */\n") if choose else None,
                           made.names(function.key), case)
    return result


def table_of(program):
    return fake_common.symbol_table({"program": str(program)})


def prepare(gate_path, seed, out, old_seed=None):
    """Write answers into out/answers."""
    gate = gatefile.load(gate_path)
    folder = pathlib.Path(out) / "answers"
    folder.mkdir(parents=True, exist_ok=True)
    root = common.repo_root()
    toolchain = build.Toolchain(common.find_clang(root))
    by_name, by_old_name = {}, {}
    for current in [seed] + ([old_seed] if old_seed else []):
        with tempfile.TemporaryDirectory(prefix="gate-fixture-") as temporary, \
                concurrent.futures.ThreadPoolExecutor(4) as pool:
            inputs = runner.Inputs(gate, current, toolchain, pathlib.Path(temporary), pool, lambda text: None)
            for number, program in enumerate(sorted(inputs.builds)):
                made = inputs.builds[program]
                digest = made.hashes["engine_input"]
                found = answers_for(inputs, program)
                if current != seed:
                    if made.variant == "plain":
                        for entry, _, name, _ in found.values():
                            by_old_name.setdefault(name, entry)
                    continue
                (folder / f"{digest}.json").write_text(json.dumps({a: v[0] for a, v in found.items()}))
                (folder / f"{digest}.wrong.json").write_text(json.dumps({a: v[1] for a, v in found.items() if v[1]}))
                if number % 3 == 0:
                    (folder / f"{digest}.crash").write_text("")
                if made.variant == "plain":
                    this = fake_common.fingerprint(table_of(made.engine_input))
                    by_name[this] = {name: entry for entry, _, name, _ in found.values()}
    (folder / "byname.json").write_text(json.dumps(by_name))
    (folder / "byname_old.json").write_text(json.dumps(by_old_name))


def engine_folder(script, answers, out):
    """A folder with one fake engine and its specification; returns the specification's path."""
    folder = pathlib.Path(out)
    folder.mkdir(parents=True)
    for name in ("fake_common.py", script):
        shutil.copyfile(GATE / "fakes" / name, folder / name)
    if answers:
        shutil.copytree(pathlib.Path(answers) / "answers", folder / "answers")
    spec = folder / "engine.json"
    spec.write_text(json.dumps({
        "name": script.removesuffix(".py"),
        # -I keeps the script's own folder off the import path, so it is added by hand.
        "argv": ["/usr/bin/python3", "-I", "-B", "-c",
                 "import runpy,sys; sys.path.insert(0, sys.argv[1]); sys.argv=sys.argv[2:]; "
                 "runpy.run_path(sys.argv[0], run_name='__main__')",
                 "{spec_dir}", "{spec_dir}/" + script, "{request}"],
        "read_only": ["{spec_dir}"]}, indent=1))
    return spec
