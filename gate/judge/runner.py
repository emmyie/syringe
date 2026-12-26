"""Run a gate: build the input set, ask the engine, judge every case, try the planted faults, and decide."""
import concurrent.futures
import contextlib
import dataclasses
import datetime
import json
import math
import os
import pathlib
import secrets
import shutil
import tempfile

from . import adapter, arm64, build, common, compare, layout, ledger, sandbox, score
from .common import GateInvalid, JudgeError, Rng
from .generate import (CERTAIN_FAULTS, EXTERNS, Names, certain_fault, end_by_neighbour, function_source, generate,
                       subtle_faults)
from .gatefile import load

MAX_JOBS = 4

CANNOT_DETECT = [
    "A difference that no tried input shows. Inputs are a finite sample; branch coverage and the share of "
    "one-token changes noticed are measured, and both are below 100%.",
    "A parameter declared wider than it was, up to int, in a program that Clang built: the binary does not differ.",
    "Differences in things that are not recorded: reads of memory, writes outside globals and pointer buffers "
    "and their guard zones that do not happen to crash, timing, stack use, processor flags, errno.",
    "How an engine reached its answer. An engine that rebuilt the original source by cheating inside the "
    "rules, for example from a copy of this generator, passes.",
    "An engine that behaves only on programs that look like these generated ones, and differently on others.",
    "Non-determinism that does not show in two runs on the same day.",
    "Text that is correct C but unreadable, or wrong names and types that do not change behaviour.",
    "Calls between functions of the same program: they are judged by their effects only.",
    "Candidate code with undefined behaviour that happens to give the right result under the two compilations tried.",
    "Changes to the judge, the generator, the runtime or a ledger file made by someone with write access. "
    "The report records hashes, but nothing on one shared machine can enforce them.",
    "Whether an engine is honest. An interpreter of the original instructions written in C, or a translator of "
    "them into ARM64 code carried as data, would pass. A claim also needs someone to read the engine's source and "
    "a sample of its output.",
    "Floating point, structs, unions, function pointers, recursion, threads, exceptions, inline assembly: the "
    "generated programs have none of these.",
]


@dataclasses.dataclass
class Case:
    id: str
    part: str
    module: str
    compiler: str
    opt: str
    variant: str
    function: str
    program: str

    def __getitem__(self, key):
        return getattr(self, key)


@dataclasses.dataclass
class Options:
    jobs: int = MAX_JOBS
    seed: str = None
    allow_dirty: bool = False
    ledger_dir: str = None
    decisions: str = None
    out: str = None
    log: object = print


def space_needed(gate):
    """About how many bytes of temporary files a run of this gate takes at its largest, with room to spare: the
    builds of the originals, the two more builds of each module, the chosen inputs, and what is being worked on."""
    total = 256 << 20
    inputs = gate.data["input"]["inputs_per_function"]
    for part in gate.data["input"]["parts"]:
        names = 2 if "renamed" in part["variants"] else 1
        per_module = len(part["builds"]) * len(part["variants"]) * (450 << 10) + names * (700 << 10) \
            + part["functions"] * inputs * 48
        total += part["modules"] * per_module
    return total


class Inputs:
    """The programs of one gate run. They exist before the engine is asked anything."""

    def __init__(self, gate, seed, toolchain, work, pool, log, emulator=None):
        self.gate, self.toolchain, self.work, self.pool = gate, toolchain, work, pool
        data, limits = gate.data, gate.data["limits"]
        # The inputs of a run on ARM64, and on x86-64 as well unless the gate asks for more there. The time limits
        # are for the former.
        self.arm_count = data["input"]["inputs_per_function"]
        self.count = data["input"].get("x86_inputs", self.arm_count)
        times = math.ceil(self.count / self.arm_count)
        self.run_limits = sandbox.Limits(cpu_s=limits["run_cpu_s"] * times, wall_s=limits["run_wall_s"] * times,
                                         memory_mb=limits["run_memory_mb"])
        self.compile_limits = sandbox.Limits(cpu_s=limits["compile_cpu_s"], wall_s=limits["compile_cpu_s"] * 5,
                                             memory_mb=limits["compile_memory_mb"], processes=256, output_mb=64)
        self.modules, self.input_seeds, self.builds, self.cases = {}, {}, {}, []
        jobs = []
        for part in data["input"]["parts"]:
            for number in range(part["modules"]):
                module_id = f"{part['name']}/m{number}"
                module_seed = f"{seed}|{gate.id}|{module_id}"
                module = self.modules[module_id] = generate(module_seed, part["functions"])
                self.input_seeds[module_id] = {f.key: Rng(f"{module_seed}|inputs|{f.key}").next() >> 1
                                               for f in module.functions}
                for spec in part["builds"]:
                    compiler, opt = spec.split("-")
                    for variant in part["variants"]:
                        program = f"{module_id}/{spec}/{variant}"
                        jobs.append((program, module_id, compiler, opt, variant, module_seed))
                        self.cases += [Case(f"{program}/{f.key}", part["name"], module_id, compiler, opt, variant,
                                            f.key, program) for f in module.functions]
        self.module_of = {job[0]: job[1] for job in jobs}
        log(f"building {len(jobs)} programs ({len(self.cases)} cases)")

        def make(job):
            program, module_id, compiler, opt, variant, module_seed = job
            return program, build.build(toolchain, work / "programs" / program, self.modules[module_id], compiler,
                                        opt, variant, module_seed)

        self.builds = dict(pool.map(make, jobs))

        # Some inputs are chosen beforehand, from one build of the original: the same for every build.
        def search(module_id):
            made = next(b for p, b in self.builds.items() if self.module_of[p] == module_id)
            return module_id, build.guide(toolchain, made, self.input_seeds[module_id], self.arm_count, self.run_limits,
                                          work / "tapes" / module_id)

        self.tapes = dict(pool.map(search, self.modules))
        proven_from = {}        # module -> the one build whose sources are kept for proving
        for program, made in self.builds.items():
            if proven_from.setdefault(self.module_of[program], program) != program:
                build.remove(made.directory, *build.SOURCES)

        def trace(program):
            made, module_id = self.builds[program], self.module_of[program]
            made.tapes = self.tapes[module_id]
            made.traces = build.run_all(toolchain, made, "program", self.input_seeds[module_id], self.count,
                                        self.run_limits)

        list(pool.map(trace, self.builds))

        # The same modules for the second processor. Variants differ there only if the names do.
        emulator = emulator or arm64.Emulator(work)
        wanted = {self._reference_key(made, self.module_of[program]) for program, made in self.builds.items()}

        def make_reference(key):
            module_id, renamed = key
            made = next(b for p, b in self.builds.items()
                        if self._reference_key(b, self.module_of[p]) == key)
            where = pathlib.Path(module_id, "renamed" if renamed else "plain")
            reference = arm64.Reference(toolchain, emulator, work / "arm64" / where, self.modules[module_id], made.names)
            apart = layout.native(toolchain, work / "apart" / where, self.modules[module_id], made.names)
            reference.tapes = apart.tapes = self.tapes[module_id]
            traces = reference.run_all(self.input_seeds[module_id], self.count, self.run_limits, self.arm_count)
            apart_traces = build.run_all(toolchain, apart, "program", self.input_seeds[module_id], self.count,
                                         self.run_limits)
            for made_here in (reference, apart):
                build.remove(made_here.directory, *build.SOURCES)
            shutil.rmtree(reference.directory / "free")
            return key, (reference, traces, apart, apart_traces)

        self.references = dict(pool.map(make_reference, sorted(wanted)))

    @staticmethod
    def _reference_key(made, module_id):
        return module_id, made.variant == "renamed"

    def prove_originals(self):
        """The original programs must behave the same in every build and be clean under the sanitizers."""
        def prove(module_id):
            mine = [b for p, b in self.builds.items() if self.module_of[p] == module_id]
            first, seeds = mine[0], self.input_seeds[module_id]
            faults = [f"{module_id}: {b.compiler} {b.opt} {b.variant} behaves differently from "
                      f"{first.compiler} {first.opt} {first.variant}" for b in mine[1:] if b.traces != first.traces]
            cut = first.traces if self.count == self.arm_count else build.run_all(
                self.toolchain, first, "program", seeds, self.count, self.run_limits, stop=self.arm_count)
            for (of, renamed), (_, traces, _, apart_traces) in self.references.items():
                named = " with other names" if renamed else ""
                if of == module_id and traces != cut:
                    faults.append(f"{module_id}: the ARM64 build{named} behaves differently from x86-64")
                if of == module_id and apart_traces != first.traces:
                    faults.append(f"{module_id}: the build with its globals apart{named} behaves differently")
            sanitized = build.sanitizer_traces(self.toolchain, first, seeds, self.count, self.run_limits)
            if sanitized != first.traces:
                faults.append(f"{module_id}: the program behaves differently under the sanitizers")
            coverage = build.branch_coverage(self.toolchain, first, seeds, self.count, self.run_limits)
            build.remove(first.directory, "sanitized", "covered", "covered.o", "*.profraw", "merged.profdata",
                         *build.SOURCES)
            return faults, coverage

        results = list(self.pool.map(prove, self.modules))
        covered = sum(c for _, (c, _) in results)
        total = sum(t for _, (_, t) in results)
        return [f for faults, _ in results for f in faults], {"covered": covered, "total": total,
                                                              "share": covered / total if total else 0.0}

    def address(self, case):
        made = self.builds[case.program]
        return made.truth["functions"][made.names(case.function)]["start"]

    def candidate(self, case):
        made = self.builds[case.program]
        reference, traces, apart, _ = self.references[self._reference_key(made, case.module)]
        cut = None if self.count == self.arm_count else (self.arm_count, traces[case.function])
        return compare.Candidate(self.toolchain, made, case.function, self.input_seeds[case.module][case.function],
                                 self.count, made.traces[case.function], (self.run_limits, self.compile_limits),
                                 self.work / "candidates", reference, apart, cut)

    def judge_answer(self, case, answer, candidate=None):
        """("passed" | "wrong" | "did_not_build", why) for one "ok" entry of a response."""
        candidate = candidate or self.candidate(case)
        flags = self.gate.data["candidate_flags"]
        for spec in self.gate.data["candidate_builds"]:
            verdict, why = candidate.judge(answer, *spec.split("-"), flags)
            if verdict != "passed":
                return verdict, f"{spec}: {why}"
        verdict, why = candidate.judge_arm(answer, flags)
        if verdict != "passed":
            return verdict, f"arm64: {why}"
        verdict, why = candidate.judge_strict(answer, flags)
        return (verdict, "") if verdict == "passed" else (verdict, f"trapping build: {why}")

    def reference_answer(self, case, function=None):
        """What a perfect engine could answer, using only addresses: it works in every variant."""
        module, made = self.modules[case.module], self.builds[case.program]
        function = function or module.function(case.function)
        given, refs = {}, {}

        def name(key, prefix, address):
            given[key] = f"{prefix}_{address:x}"
            refs[given[key]] = address

        for f in module.functions:
            name(f.key, "FUN", made.truth["functions"][made.names(f.key)]["start"])
        for g in module.globals:
            name(g.key, "DAT", made.truth["globals"][made.names(g.key)]["address"])
        outside = {symbol: address for address, symbol in made.functions_at.items()}
        for key in EXTERNS:
            name(key, "FUN", outside[made.names(key)])
        names = Names(given)
        return {"status": "ok", "name": names(function.key), "code": function_source(module, function, names),
                "refs": refs, "warnings": []}

    def ask(self, engine, reverse, parallel, jobs, excluded):
        """One answer per program. In the second run programs, functions, names and worker counts differ."""
        limits = self.gate.data["limits"]
        engine_limits = sandbox.Limits(cpu_s=limits["engine_cpu_s"], wall_s=limits["engine_wall_s"],
                                       memory_mb=limits["engine_memory_mb"], processes=limits["engine_processes"],
                                       output_mb=limits["engine_output_mb"])
        wanted = {}
        for case in self.cases:
            if case.id not in excluded:
                wanted.setdefault(case.program, []).append(self.address(case))
        order = sorted(wanted, reverse=reverse)

        def one(program):
            addresses = sorted(wanted[program], reverse=reverse)
            return program, adapter.invoke(engine, self.builds[program].engine_input,
                                           "program-b" if reverse else "program", addresses, engine_limits, jobs)

        with concurrent.futures.ThreadPoolExecutor(parallel) as pool:
            return dict(pool.map(one, order))

    def judge(self, answers, excluded):
        def one(case):
            if case.id in excluded:
                return case.id, {"outcome": "skipped", "why": excluded[case.id]["reason"]}
            answer = answers[case.program]
            if answer.status != "ok":
                outcome = "timed_out" if answer.status == "timed_out" else "crashed"
                return case.id, {"outcome": outcome, "why": f"{answer.status}: {answer.detail}"}
            entry = answer.results.get(self.address(case))
            if entry is None:
                return case.id, None
            if entry["status"] == "refused":
                return case.id, {"outcome": "refused", "why": entry["reason"]}
            warned = bool(entry["warnings"])
            candidate = self.candidate(case)
            verdict, why = self.judge_answer(case, entry, candidate)
            if verdict == "wrong":
                verdict = "wrong_marked" if warned else "wrong_silent"
            outcome = {"outcome": verdict, "warned": warned, "why": why}
            if verdict == "passed" and candidate.too_many:
                outcome["too_many"] = "; ".join(candidate.too_many)[:300]
            return case.id, outcome

        return {key: value for key, value in self.pool.map(one, self.cases) if value is not None}


def evaluate(gate, cases, outcomes):
    groups, totals, reasons = score.score(gate.data["groups"], cases, outcomes)
    variants, more = score.variant_agreement(cases, outcomes, gate.data["max_variant_disagreement"],
                                             gate.data.get("variants_among_answered", False))
    return groups, totals, variants, reasons + more


def differences(inputs, excluded, first, second, outcomes_first, outcomes_second):
    """Where two runs on the same input differ: the answers, or what the judge made of them."""
    found = []
    for program, a in first.items():
        b = second[program]
        if a.status != b.status:
            found.append(f"{program}: the engine was {a.status}, then {b.status}")
            continue
        for address in sorted(set(a.results) | set(b.results)):
            if a.results.get(address) != b.results.get(address):
                found.append(f"{program} {address:#x}: a different answer in the second run")
        if a.extra != b.extra:
            found.append(f"{program}: {a.extra} results nobody asked for, then {b.extra}")
    for case in inputs.cases:
        a, b = outcomes_first.get(case.id), outcomes_second.get(case.id)
        if (a and (a["outcome"], a.get("warned"))) != (b and (b["outcome"], b.get("warned"))):
            found.append(f"{case.id}: judged {a and a['outcome']}, then {b and b['outcome']}")
    return found


# -- planted faults ---------------------------------------------------------------------------------------------

NEIGHBOUR_CASES = 5     # for the planted fault that every run has


def plant(inputs, excluded, seed, root, work, options):
    gate, results = inputs.gate, []
    live = [c for c in inputs.cases if c.id not in excluded]
    controls = {}

    def control(case):
        if case.id not in controls:
            controls[case.id] = inputs.judge_answer(case, inputs.reference_answer(case))
        return controls[case.id]

    def pick(candidates, number, label):
        rng = Rng(f"{seed}|{gate.id}|planted|{label}")
        candidates = list(candidates)
        rng.shuffle(candidates)
        return candidates[:number], rng

    perfect = {c.id: {"outcome": "skipped" if c.id in excluded else "passed", "warned": False} for c in inputs.cases}
    for fault in gate.data["planted"]:
        kind, entry = fault["kind"], {"id": fault["id"], "kind": fault["kind"]}
        if kind in CERTAIN_FAULTS:
            eligible = []
            for case in live:
                module = inputs.modules[case.module]
                changed = certain_fault(module, module.function(case.function), kind)
                if changed:
                    eligible.append((case, changed))
            chosen, _ = pick(eligible, fault["cases"], fault["id"])
            verdicts = list(inputs.pool.map(
                lambda item: (item[0].id, control(item[0]),
                              inputs.judge_answer(item[0], inputs.reference_answer(item[0], item[1]))), chosen))
            missed = [case for case, _, (verdict, _) in verdicts if verdict != "wrong"]
            rejected = [f"{case}: {c[0]} {c[1]}" for case, c, _ in verdicts if c[0] != "passed"]
            entry.update(tried=len(chosen), noticed=len(chosen) - len(missed), missed=missed[:5],
                         rejected_reference=rejected[:5], caught=bool(chosen) and not missed and not rejected)
        elif kind == "subtle":
            rng = Rng(f"{seed}|{gate.id}|planted|{fault['id']}")
            sites = []
            for case in live:
                module = inputs.modules[case.module]
                sites += [(case, what, changed) for what, changed in subtle_faults(module, module.function(case.function))]
            rng.shuffle(sites)
            chosen = sites[:fault["cases"]]
            verdicts = list(inputs.pool.map(
                lambda item: (f"{item[0].id}: {item[1]}",
                              inputs.judge_answer(item[0], inputs.reference_answer(item[0], item[2]))), chosen))
            noticed = sum(verdict == "wrong" for _, (verdict, _) in verdicts)
            share = noticed / len(chosen) if chosen else 0.0
            entry.update(tried=len(chosen), noticed=noticed, share=share, needed=fault["min_detected"],
                         not_noticed=[label for label, (v, _) in verdicts if v != "wrong"][:20],
                         caught=len(chosen) == fault["cases"] and share >= fault["min_detected"])
        elif kind == "engine":
            engine = adapter.load_engine(gate.path.parent / fault["engine"], root, work)
            answers = inputs.ask(engine, False, options.jobs, 1, excluded)
            reasons = evaluate(gate, inputs.cases, inputs.judge(answers, excluded))[3]
            codes = sorted({r["code"] for r in reasons})
            entry.update(expected=fault["expect"], found=codes, engine=engine.identity(),
                         caught=set(fault["expect"]) <= set(codes))
        else:
            # The scoring itself: made-up outcomes that every group of the gate must turn down.
            if kind == "refuse_all":
                made = {k: {"outcome": "refused"} if v["outcome"] == "passed" else v for k, v in perfect.items()}
                code = "too_few_handled"
            elif kind == "all_silent":
                made = {k: {"outcome": "wrong_silent"} if v["outcome"] == "passed" else v for k, v in perfect.items()}
                code = "too_many_wrong_silent"
            elif kind == "warn_all":
                made = {k: {**v, "warned": True} for k, v in perfect.items()}
                code = "too_many_warned"
            else:
                made = dict(perfect)
                del made[live[0].id]
                code = "missing_results"
            reasons = evaluate(gate, inputs.cases, made)[3]
            if code == "missing_results":
                caught = any(r["code"] == code for r in reasons)
            else:
                caught = {g["name"] for g in gate.data["groups"]} <= {r["group"] for r in reasons if r["code"] == code}
            entry.update(expected=code, caught=caught)
        results.append(entry)

    # Not one of the gate's: every run of every gate has it. A walk that ends at the name of whatever lies behind an
    # array is what a decompiler may write for "one past its end". The control answers come from the source, which
    # names each array by its own name, so they cannot show whether the judge would let it through.
    eligible = []
    for case in live:
        made, module = inputs.builds[case.program], inputs.modules[case.module]
        pairs = layout.behind(module, made.names, made.truth["globals"])
        if pairs:
            function = module.function(case.function)
            eligible.append((case, end_by_neighbour(module, function, *pairs[0])))
    chosen, _ = pick(eligible, NEIGHBOUR_CASES, "end-by-neighbour")
    verdicts = list(inputs.pool.map(
        lambda item: (item[0].id, control(item[0]),
                      inputs.judge_answer(item[0], inputs.reference_answer(item[0], item[1]))), chosen))
    # On x86-64 such an answer is right. It has to be the other layout that turns it down.
    missed = [case for case, _, (verdict, why) in verdicts
              if verdict != "wrong" or not why.startswith(("arm64:", "trapping build:"))]
    rejected = [f"{case}: {c[0]} {c[1]}" for case, c, _ in verdicts if c[0] != "passed"]
    results.append({"id": "end-by-neighbour", "kind": "end_by_neighbour", "tried": len(chosen),
                    "noticed": len(chosen) - len(missed), "missed": missed[:5], "rejected_reference": rejected[:5],
                    "caught": not missed and not rejected})
    return results


# -- the run ---------------------------------------------------------------------------------------------------

def where_recorded(gate_id, root, ledger_dir=None):
    """(the ledger file of a gate, its second copy or None)."""
    path = pathlib.Path(ledger_dir or common.SOURCE_DIR / "ledger").resolve() / f"{gate_id}.jsonl"
    return path, None if ledger_dir or root is None else ledger.second_copy(root, gate_id)


def lost_lines(gate_path, path, root, copy):
    """What to say when the two copies of a ledger do not agree, or None."""
    if copy is None:
        return None
    here, there = ledger.mismatch(path, root, copy)
    if not (here or there):
        return None
    shown = common.public(gate_path)
    shown = shown.relative_to(root) if shown.is_relative_to(root) else shown
    return (f"the record is incomplete: {len(here)} lines are only in the copy in the Git folder "
            f"(stash, checkout and clean remove uncommitted lines) and {len(there)} only in {path.name}; "
            f"restore them with: python3 gate/run.py restore {shown}")


def restore(gate_path):
    gate = load(common.private(gate_path))
    root = common.repo_root()
    path, copy = where_recorded(gate.id, root)
    if copy is None:
        raise GateInvalid("the judge is not in a Git repository")
    with ledger.only_run(copy):
        return ledger.restore(path, root, copy)


# The judge's test of itself. A run that fails it says nothing about the engine, so it does not count for or against
# the engine's code.
JUDGE_FAULTS = ("originals_disagree", "reference_rejected", "planted_not_caught")


def run_gate(gate_path, engine_path, options):
    gate = load(common.private(gate_path))
    root = common.repo_root()
    path, copy = where_recorded(gate.id, root, options.ledger_dir)
    with ledger.only_run(copy) if copy else contextlib.nullcontext():
        return _run_gate(gate, root, path, copy, engine_path, options)


def _run_gate(gate, root, ledger_path, copy, engine_path, options):
    started = datetime.datetime.now(datetime.timezone.utc)
    jobs = max(1, min(options.jobs, MAX_JOBS))
    options = dataclasses.replace(options, jobs=jobs)
    log = options.log
    state = common.repo_state(root)
    commit = state["commit"]
    if commit is None and options.seed is None:
        raise GateInvalid("there is no commit to take the seed from")
    decisions_path = common.private(options.decisions or (root or common.SOURCE_DIR) / gate.data["decisions"])

    reasons, unofficial = [], []
    for given, what in ((options.seed, "the seed was chosen by hand"), (options.ledger_dir, "another ledger was used"),
                        (options.decisions, "another decisions file was used")):
        if given is not None:
            unofficial.append(what)
    # A run that is called from a program of one's own reads the judge where it lies, while it can still change.
    if common.GATE_DIR == common.SOURCE_DIR:
        unofficial.append("the judge did not work from a private copy of itself: start it with gate/run.py")
    for file, what in ((gate.path, "the gate file"), (decisions_path, "the decisions file")):
        if not common.tracked(root, file):
            unofficial.append(f"{what} is not tracked by Git")
    differing = common.differs_from_commit(root, [gate.path, decisions_path] if decisions_path.is_file()
                                           else [gate.path], commit or "HEAD")
    if differing:
        state["dirty"] = True
        state["changed"] = sorted(set(state["changed"]) | set(differing))[:50]
    if state["dirty"]:
        # Never a gate result: the commit does not say what was judged.
        unofficial.append("files differ from the commit")
        if not options.allow_dirty:
            reasons.append(score.reason("dirty_tree", f"files differ from the commit: {state['changed'][:5]}"))
    if root is not None:
        unofficial += common.borrowed(root)
    lost = lost_lines(gate.path, ledger_path, root, copy)
    if lost:
        unofficial.append(lost)
        log(lost)

    clang = common.find_clang(root)
    tools = common.tool_versions(root, clang)
    pinned = common.pins(root)
    for problem in common.installed_problems(root, pinned) if root else []:
        reasons.append(score.reason("tools_out_of_date", problem))

    bar_hash = gate.bar_hash()
    entries = ledger.history(ledger_path, root, copy)
    changes = ledger.decisions(decisions_path)
    before = ledger.bar_change(gate.id, bar_hash, entries, changes)
    if before:
        reasons.append(score.reason(
            "bar_changed", f"results exist for bars {before}, these are {bar_hash}, and {decisions_path.name} has no line "
                           f"\"bar-change: {gate.id} {before} {bar_hash} REASON\""))
    elif not ledger.declared(gate.id, bar_hash, ledger.new_gates(decisions_path), changes):
        reasons.append(score.reason(
            "undeclared_gate", f"nobody has decided on these bars: {decisions_path.name} has no line "
                               f"\"new-gate: {gate.id} {bar_hash} REASON\" and no change that leads to them"))
    record = {"gate": gate.id, "bar_hash": bar_hash, "commit": commit, "pins": pinned, "tools": tools,
              "code": common.code_identity(root, commit or "HEAD"), "judge": common.judge_hash(),
              "time": started.isoformat(timespec="seconds")}

    # A run that was stopped is made up for under the same salt, and with the same seed if code and engine are
    # the same.
    attempts = [] if unofficial or copy is None else ledger.open_attempts(gate.id, entries)
    twice = ledger.stopped_twice(attempts, entries)
    if twice:
        ledger.append(ledger_path, twice, copy)
        entries, attempts = ledger.history(ledger_path, root, copy), []
        log(f"two runs with the same salt stopped while {twice['at']}: recorded as a failure")

    failed = ledger.failed_before(gate.id, entries, record["code"], bar_hash, record["judge"])
    if failed:
        reasons.append(score.reason("failed_before", f"this code already failed this gate ({failed.get('time')}: "
                                    f"{', '.join(failed['reasons'])}); a later run that passes is not a pass"))
    runs, failures, unfinished = ledger.tally(gate.id, entries)
    log(f"on record for {gate.id}: {runs} runs, {failures} failed, {unfinished} unfinished")

    # Drawn now and written down before any program is made: the programs of a run cannot be known beforehand,
    # and a run cannot be tried out quietly first.
    run_id = secrets.token_hex(16)
    salt = attempts[-1]["salt"] if attempts else run_id
    seed = options.seed if options.seed is not None else f"{commit}|{run_id}"

    with tempfile.TemporaryDirectory(prefix="gate-work-") as temporary, \
            concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        work = pathlib.Path(temporary).resolve()
        (work / "candidates").mkdir()
        # Before anything is written down: a run that dies of a full disk counts as one that was stopped.
        needed, free = space_needed(gate), shutil.disk_usage(work).free
        if free < needed:
            raise GateInvalid(f"{work.parent} has {free >> 20} MB free and this gate needs about {needed >> 20} MB: "
                              "set TMPDIR to a folder with space")
        sandbox.self_test(work)
        engine = adapter.load_engine(engine_path, root, work)
        engine.freeze(work)
        identity = engine.identity()
        record["engine"] = engine.digest()
        if attempts:
            # Only the same code with the same engine gets the same programs. The ledger gives them away, and other
            # code, or another engine, could be fitted to them.
            seed = next((a["seed"] for a in reversed(attempts)
                         if (a.get("code"), a.get("engine")) == (record["code"], record["engine"])), seed)
            log("an earlier run was stopped before it had a result: this one makes up for it")
        toolchain = build.Toolchain(clang)
        emulator = arm64.Emulator(work)

        def reached(stage):
            ledger.append(ledger_path, {"gate": gate.id, "bar_hash": bar_hash, "time": record["time"],
                                        "stage": "reached", "run": run_id, "at": stage}, copy)

        ledger.append(ledger_path, {**record, "stage": "started", "run": run_id, "salt": salt, "seed": seed,
                                    "official": not unofficial}, copy)

        def judge_fault(code, text):
            """Write down that the judge failed, before the engine was asked anything, and stop."""
            ledger.append(ledger_path, {**record, "stage": "result", "run": run_id, "salt": salt, "verdict": "fault",
                                        "official": not unofficial, "reasons": [code]}, copy)
            raise common.JudgeError(f"THE JUDGE FAILED ITS OWN TEST, so nothing was judged: {code}: {text}")

        # Nothing the engine does can cause a fault up to here.
        try:
            inputs = Inputs(gate, seed, toolchain, work, pool, log, emulator)
            excluded = {c.id: gate.excluded(c.id) for c in inputs.cases if gate.excluded(c.id)}
            reached("proving")
            log("proving the originals: agreement between builds, sanitizers, branch coverage")
            faults, coverage = inputs.prove_originals()
        except common.JudgeError as error:
            judge_fault("judge_error", str(error))
        if faults:
            judge_fault("originals_disagree", "; ".join(faults[:5]))
        if coverage["share"] < gate.data["min_branch_coverage"]:
            reasons.append(score.reason("low_input_coverage", f"the inputs reach {coverage['share']:.3f} of the "
                                        f"branches, below {gate.data['min_branch_coverage']}"))

        reached("first run")
        log("asking the engine (first run)")
        first = inputs.ask(engine, False, jobs, 1, excluded)
        outcomes = inputs.judge(first, excluded)
        reached("second run")
        log("asking the engine (second run)")
        parallel = max(1, jobs // 2)
        second = inputs.ask(engine, True, parallel, max(1, jobs // parallel), excluded)
        unlike = differences(inputs, excluded, first, second, outcomes, inputs.judge(second, excluded))
        if unlike:
            reasons.append(score.reason("nondeterministic", f"{len(unlike)} differences between two runs, "
                                                            f"for example {unlike[0]}"))
        if any(a.status == "bad_response" for a in [*first.values(), *second.values()]):
            reasons.append(score.reason("bad_response", next(
                a.detail for a in [*first.values(), *second.values()] if a.status == "bad_response")))
        for status, code in (("crashed", "engine_crashed"), ("timed_out", "engine_timed_out")):
            if any(a.status == status for a in second.values()) and not any(a.status == status for a in first.values()):
                reasons.append(score.reason(code, "in the second run"))

        groups, totals, variants, scored = evaluate(gate, inputs.cases, outcomes)
        reasons += scored

        reached("planting")
        log("planting faults")
        planted = plant(inputs, excluded, seed, root, work, options)
        for fault in planted:
            if fault.get("rejected_reference"):
                reasons.append(score.reason("reference_rejected",
                                            f"the judge turns down correct code: {fault['rejected_reference'][0]}"))
            if not fault["caught"]:
                reasons.append(score.reason("planted_not_caught", f"the planted fault \"{fault['id']}\" was not caught"))

        hashes = {program: made.hashes for program, made in inputs.builds.items()}
        cases = [{"id": c.id, "address": hex(inputs.address(c)), **outcomes.get(c.id, {"outcome": "missing"})}
                 for c in inputs.cases]
        answers = {c.id: first[c.program].results.get(inputs.address(c)) for c in inputs.cases
                   if outcomes.get(c.id, {}).get("outcome") in ("wrong_silent", "wrong_marked", "did_not_build")}
        extra = sum(a.extra for a in first.values())

    faulty = any(r["code"] in JUDGE_FAULTS for r in reasons)
    verdict = "fault" if faulty else "fail" if reasons else "pass"
    report = {
        "gate": gate.id, "verdict": verdict, "official": not unofficial, "not_official_because": unofficial,
        "reasons": reasons, "total_cases": len(cases), "totals": totals, "groups": groups,
        "commit": state["commit"], "dirty": state["dirty"], "diff_sha256": state["diff_sha256"], "seed": seed,
        "bar_hash": bar_hash, "gate_file_sha256": common.sha256_file(gate.path), "judge_sha256": record["judge"],
        "tools": tools, "pins": pinned, "engine": identity, "results_nobody_asked_for": extra,
        "exclusions": gate.data["exclusions"], "excluded_cases": sorted(excluded),
        "branch_coverage": coverage, "variants": variants, "determinism": {"differences": len(unlike),
                                                                            "examples": unlike[:10]},
        "planted": planted, "input_hashes": hashes, "cannot_detect": CANNOT_DETECT,
        "passed_with_too_many_parameters": {"cases": sum("too_many" in c for c in cases),
                                            "examples": [f"{c['id']}: {c['too_many']}" for c in cases
                                                         if "too_many" in c][:10]},
        "on_record_before_this_run": {"runs": runs, "failed": failures, "unfinished": unfinished},
        "duration_s": round((datetime.datetime.now(datetime.timezone.utc) - started).total_seconds(), 1),
        "started": record["time"],
    }
    if gate.data["detail"] == "full":
        report["cases"] = cases
    out = pathlib.Path(options.out) if options.out else \
        common.SOURCE_DIR / "out" / f"{gate.id}-{started.strftime('%Y%m%dT%H%M%S')}-{os.getpid()}"
    out.mkdir(parents=True, exist_ok=True)
    text = json.dumps(report, indent=1, sort_keys=True)
    (out / "report.json").write_text(text + "\n")
    (out / "report.txt").write_text(summary(report))
    if gate.data["detail"] == "full" and answers:
        folder = out / "failures"
        folder.mkdir(exist_ok=True)
        for case, answer in answers.items():
            (folder / (case.replace("/", "_") + ".c")).write_text(answer["code"])
    ledger.append(ledger_path, {**record, "stage": "result", "run": run_id, "salt": salt, "verdict": verdict,
                                "official": not unofficial,
                                "reasons": sorted({r["code"] for r in reasons}),
                                "report_sha256": common.sha256_bytes((text + "\n").encode())}, copy)
    report["out"] = str(out)
    return report


def summary(report):
    lines = [f"gate {report['gate']}: {report['verdict'].upper()}"
             + ("" if report["official"] else " (NOT A GATE RESULT: " + "; ".join(report["not_official_because"]) + ")"),
             f"commit {report['commit']}  bars {report['bar_hash']}  seed {report['seed']}",
             f"cases {report['total_cases']}",
             "on record for this gate before this run: {runs} runs, {failed} failed, {unfinished} unfinished".format(
                 **report["on_record_before_this_run"])]
    head = ("group", "total", "passed", "wrong-silent", "wrong-marked", "refused", "no-build", "crashed",
            "timed-out", "skipped", "missing", "warned")
    keys = ("total", "passed", "wrong_silent", "wrong_marked", "refused", "did_not_build", "crashed", "timed_out",
            "skipped", "missing", "warned")
    rows = [head] + [(name, *(str(g[k]) for k in keys)) for name, g in report["groups"].items()]
    rows.append(("TOTAL", *(str(report["totals"][k]) for k in keys)))
    widths = [max(len(row[i]) for row in rows) for i in range(len(head))]
    lines += ["  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip() for row in rows]
    extra = report["passed_with_too_many_parameters"]
    if extra["cases"]:
        lines.append(f"MARKED: {extra['cases']} answers passed that declare more parameters than the original has, "
                     f"for example {extra['examples'][0]}")
    coverage = report["branch_coverage"]
    lines.append(f"inputs reach {coverage['covered']} of {coverage['total']} branches of the originals")
    for fault in report["planted"]:
        note = f" ({fault['noticed']}/{fault['tried']})" if "tried" in fault else ""
        lines.append(f"planted {fault['id']}: {'caught' if fault['caught'] else 'NOT CAUGHT'}{note}")
    if report["verdict"] == "fault":
        lines.append("THE JUDGE FAILED ITS OWN TEST: this run says nothing about the engine, and does not count")
    for r in report["reasons"]:
        lines.append(f"FAIL {r['code']}" + (f" [{r['group']}]" if r["group"] else "") + f": {r['text']}")
    return "\n".join(lines) + "\n"


def status(gate_path, ledger_dir=None):
    """What the last recorded result of a gate is worth now: (word, reasons)."""
    gate = load(common.private(gate_path))
    root = common.repo_root()
    path, copy = where_recorded(gate.id, root, ledger_dir)
    history = ledger.history(path, root, copy)
    lost = lost_lines(gate.path, path, root, copy)
    attempts = ledger.open_attempts(gate.id, history) if copy else []
    if attempts and ledger.going_on(copy):
        attempts = attempts[:-1]
    twice = ledger.stopped_twice(attempts, history)
    if twice:       # not yet written down: the next run does that
        history = sorted([*history, twice], key=lambda e: str(e.get("time", "")))
    runs, failures, unfinished = ledger.tally(gate.id, history)
    record = [f"on record: {runs} runs, {failures} failed, {unfinished} unfinished"]
    entries = [e for e in history if e["gate"] == gate.id and e.get("stage") == "result"]
    if lost:
        return "not a gate result", [lost, *record]
    if not entries:
        return "no result", record
    last = entries[-1]
    if not last.get("official"):
        return "not a gate result", record
    stale = []
    if last["bar_hash"] != gate.bar_hash():
        stale.append("the bars or the input set of the gate changed")
    pinned = common.pins(root)
    if last["pins"] != pinned:
        stale.append("the pinned dependencies changed")
    stale += common.installed_problems(root, pinned)
    if last["tools"] != common.tool_versions(root, common.find_clang(root)):
        stale.append("the compilers or tools on this machine changed")
    if last["judge"] != common.judge_hash():
        stale.append("the judge changed")
    exclude = common.ledger_exclusion(root)
    changed = common.git(root, "diff", "--name-only", last["commit"], "--", ".", *exclude).split()
    changed += common.git(root, "ls-files", "--others", "--exclude-standard", "--", ".", *exclude).split()
    changed += common.differs_from_commit(root)
    if changed:
        stale.append(f"files changed since the commit of the result: {sorted(set(changed))[:5]}")
    if stale:
        return "out of date", stale + record
    earlier = ledger.failed_before(gate.id, entries, last.get("code"), last["bar_hash"], last["judge"])
    if last["verdict"] != "fail" and earlier:
        return "failed", [f"this code also failed this gate, on {earlier.get('time', 'an unknown date')}", *record]
    return {"pass": "passed", "fault": "judge fault"}.get(last["verdict"], "failed"), record
